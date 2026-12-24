"""Walk-forward test of the FPL projections, plus the last-season file the live app uses.

    python -m backend.scripts.fpl_backtest priors --season 2025-26   # rebuild last-season player and match xG files (once a year)
    python -m backend.scripts.fpl_backtest score                     # score 2025/26 (tuning season)
    python -m backend.scripts.fpl_backtest tune                      # search settings on 2025/26 only

Player history comes from github.com/vaastav/Fantasy-Premier-League.
"""

from __future__ import annotations

import argparse
import itertools
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from backend.app.data.storage import processed_file_path
from backend.app.fpl import teams as strength
from backend.app.fpl.evaluate import evaluate
from backend.app.fpl.projections import STATS, TEAM_NAMES, Panel, Params
from backend.app.model import MatchStore

SOURCE = "https://raw.githubusercontent.com/vaastav/Fantasy-Premier-League/master/data"
MATCH_XG = Path(__file__).resolve().parents[1] / "app" / "fpl" / "match_xg.json"
PRIORS = Path(__file__).resolve().parents[1] / "app" / "fpl" / "last_season.json"
POS = {"GK": 1, "GKP": 1, "DEF": 2, "MID": 3, "FWD": 4}


def load_season(season: str, cache: Path | None = None) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    def read(remote: str, local: str) -> pd.DataFrame:
        path = cache / local if cache else None
        return pd.read_csv(path if path and path.exists() else f"{SOURCE}/{season}/{remote}")

    gw = read("gws/merged_gw.csv", f"gw_{season}.csv").drop_duplicates(["element", "fixture"])
    gw = gw[gw["position"].isin(POS)].copy()
    raw = read("players_raw.csv", f"pr_{season}.csv")[["id", "code"]]
    teams = read("teams.csv", f"teams_{season}.csv")[["id", "name", "code"]]
    gw = gw.merge(raw.rename(columns={"id": "element"}), on="element")
    gw["pos"] = gw["position"].map(POS)
    dc = gw["defensive_contribution"] if "defensive_contribution" in gw else pd.Series(0, index=gw.index)
    gw["defcon_hit"] = ((gw["pos"] == 2) & (dc >= 10)) | ((gw["pos"] > 2) & (dc >= 12))
    gw["full"] = gw["minutes"] >= 60
    gw = gw.rename(columns={"goals_scored": "goals", "expected_goals": "xg", "expected_assists": "xa", "yellow_cards": "yellow", "red_cards": "red", "total_points": "points"})
    gw["team_code"] = gw["team"].map(dict(zip(teams["name"], teams["code"])))
    gw["opp_code"] = gw["opponent_team"].map(dict(zip(teams["id"], teams["code"])))
    return gw, raw, teams


def season_totals(gw: pd.DataFrame) -> pd.DataFrame:
    return gw.groupby("code")[list(STATS)].sum().astype(float)


def add_match_xg(gw: pd.DataFrame, season: int) -> None:
    """Add a season's match xG (summed from players) to match_xg.json, keeping the two latest seasons."""
    sides = gw.groupby(["fixture", "was_home"]).agg(xg=("xg", "sum"), team=("team_code", "first"), opp=("opp_code", "first")).reset_index()
    home, away = sides[sides["was_home"]].set_index("fixture"), sides[~sides["was_home"]].set_index("fixture")
    rows = [[season, TEAM_NAMES[h.team], TEAM_NAMES[h.opp], round(h.xg, 2), round(away.xg[h.Index], 2)] for h in home.itertuples() if h.Index in away.index]
    kept = [[s, h, a, x, y] for (s, h, a), (x, y) in strength.past_xg().items() if season - 1 <= s != season]
    MATCH_XG.write_text(json.dumps(kept + rows, separators=(",", ":")))
    print(f"Wrote xG for {len(rows)} matches in {season}")


def build_panel(gw: pd.DataFrame, prior: pd.DataFrame | None) -> tuple[Panel, dict[int, list[tuple[int, int, bool]]], dict[int, pd.Timestamp]]:
    codes = np.sort(gw["code"].unique())
    last = int(gw["GW"].max())
    first = gw.sort_values("GW").groupby("code").first().loc[codes]
    team = gw.sort_values("GW").groupby("code")["team_code"].last().loc[codes].to_numpy(int)
    row = {c: i for i, c in enumerate(codes)}
    r, c = gw["code"].map(row).to_numpy(), gw["GW"].to_numpy(int) - 1
    stats = {}
    for s in STATS:
        stats[s] = np.zeros((len(codes), last))
        np.add.at(stats[s], (r, c), gw[s].to_numpy(float))
    games = np.zeros((len(codes), last))
    np.add.at(games, (r, c), 1.0)
    priors = {} if prior is None else {s: prior[s].reindex(codes).fillna(0).to_numpy() for s in STATS}
    fx = gw.drop_duplicates(["fixture", "team_code"])
    fixtures: dict[int, list] = {}
    for x in fx.itertuples():
        fixtures.setdefault(int(x.GW), []).append((int(x.team_code), int(x.opp_code), bool(x.was_home)))
    starts = pd.to_datetime(gw["kickoff_time"], utc=True).groupby(gw["GW"]).min().to_dict()
    return Panel(first["pos"].to_numpy(int), first["value"].to_numpy(float) / 10, team, games, stats, priors), fixtures, starts


def tuning_data(cache: Path | None):
    prev, _, _ = load_season("2024-25", cache)
    cur, _, _ = load_season("2025-26", cache)
    df = pd.read_csv(processed_file_path("matches.csv"))
    df["kickoff"] = pd.to_datetime(df["kickoff"], utc=True)
    prior = season_totals(prev)
    # Defensive points did not exist in 2024/25, so leave them out of that prior's rate.
    return (*build_panel(cur, prior), strength.blend(MatchStore.played(df), strength.past_xg()))


_DATA = None


def _init(cache):
    global _DATA
    _DATA = tuning_data(cache)


def _score(params: Params) -> tuple[Params, dict]:
    return params, evaluate(*_DATA, params=params)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["priors", "score", "tune"])
    ap.add_argument("--season", default="2025-26")
    ap.add_argument("--cache", type=Path, default=None, help="folder of already-downloaded CSVs")
    args = ap.parse_args()
    if args.command == "priors":
        gw = load_season(args.season, args.cache)[0]
        add_match_xg(gw, int(args.season[:4]))
        totals = season_totals(gw)
        totals = totals[totals["minutes"] > 0]
        payload = {"season": args.season, "stats": list(STATS), "players": {str(c): [round(float(v), 2) for v in r] for c, r in zip(totals.index, totals.to_numpy())}}
        PRIORS.write_text(json.dumps(payload, separators=(",", ":")))
        print(f"Wrote {len(totals)} players to {PRIORS}")
        return
    if args.command == "score":
        _init(args.cache)
        print(json.dumps(_score(Params())[1]["summary"], indent=1))
        return
    grid = [Params(rate_half_life=a, start_half_life=b, last_season=c, shrink_90s=d, start_prior=e, finishing=f)
            for a, b, c, d, e, f in itertools.product((8, 14, 25), (1.5, 2.5, 4), (0.3, 0.6), (4, 8), (0.5,), (0.1, 0.3))]
    with ProcessPoolExecutor(max_workers=4, initializer=_init, initargs=(args.cache,)) as pool:
        res = list(pool.map(_score, grid))
    for p, r in sorted(res, key=lambda x: x[1]["summary"]["model"]["rmse"])[:8]:
        print(r["summary"]["model"], p)


if __name__ == "__main__":
    main()
