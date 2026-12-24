"""Live FPL data -> projections, cached and refreshed on demand."""

from __future__ import annotations

import json
import logging
import re
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ..model import store
from . import odds, teams as strength
from .client import client
from .evaluate import evaluate
from .projections import COMPONENTS, DEF, DEFCON_MIN, STATS, TEAM_NAMES, Panel, fixture_context, project_gameweeks

log = logging.getLogger("epl.fpl")

HORIZON = 5
FIVE_BOOKINGS_UNTIL = 19
REFRESH_SECONDS = 900
LAST_SEASON = Path(__file__).with_name("last_season.json")
POS_NAMES = {1: "GKP", 2: "DEF", 3: "MID", 4: "FWD"}
LIVE_KEYS = {
    "minutes": "minutes", "starts": "starts", "goals": "goals_scored", "assists": "assists", "xg": "expected_goals",
    "xa": "expected_assists", "saves": "saves", "bonus": "bonus", "yellow": "yellow_cards", "red": "red_cards", "points": "total_points",
}
RETURN_DATE = re.compile(r"(?:back|until)\s+(\d{1,2})\s+([A-Z][a-z]{2})")


@dataclass
class Snapshot:
    """Everything needed to answer FPL requests, for one refresh."""

    players: list[dict[str, Any]]          # raw FPL elements, same order as every array
    index: dict[int, int]                  # FPL element id -> array index
    pos: np.ndarray
    team: np.ndarray                       # FPL team id
    price: np.ndarray                      # £m
    allowed: np.ndarray                    # can be bought
    gws: list[int]
    proj: dict[str, np.ndarray]
    rates: dict[str, np.ndarray]
    panel: Panel
    model: strength.TeamModel
    matches: pd.DataFrame                  # past results with xG blended in
    form: dict[str, dict[str, Any]]
    fixtures: list[dict[str, Any]]
    fixture_view: dict[tuple[int, int], list[dict[str, Any]]]   # (team id, gw) -> fixtures
    teams: dict[int, dict[str, Any]]
    events: dict[int, dict[str, Any]]
    chips: list[dict[str, Any]]
    current_gw: int | None
    built_at: datetime

    @property
    def xp(self) -> np.ndarray:
        return self.proj["total"]


def _when(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def return_date(news: str, now: datetime) -> datetime | None:
    """Parse 'Expected back 16 Jan' / 'Suspended until 30 Dec' into the nearest sensible date."""
    m = RETURN_DATE.search(news or "")
    if not m:
        return None
    for year in (now.year, now.year + 1):
        try:
            d = datetime.strptime(f"{m[1]} {m[2]} {year}", "%d %b %Y").replace(tzinfo=timezone.utc)
        except ValueError:
            return None
        if (now - d).days < 60:
            return d
    return None


def availability(player: dict[str, Any], kickoffs: list[datetime | None], now: datetime, gws: list[int] | None = None) -> list[float]:
    """Chance the player is available for each upcoming gameweek (None = blank gameweek)."""
    out = _fitness(player, kickoffs, now)
    for risk in player.get("scout_risks") or []:
        if risk["property"] == "loan_ineligible" and gws and risk.get("gameweek") in gws:
            out[gws.index(risk["gameweek"])] = 0.0
        elif risk["property"] == "suspension_risk":
            # One booking from a ban. He misses the match after the booking, and only once.
            nineties = player.get("minutes", 0) / 90
            booked = min(0.35, (player.get("yellow_cards", 0) + 1.5) / (nineties + 10))
            for g in range(1, len(out)):
                # Five bookings only bring a ban in a club's first 19 matches.
                if gws and player.get("yellow_cards", 0) < 5 and gws[g - 1] > FIVE_BOOKINGS_UNTIL:
                    break
                out[g] *= 1 - booked * (1 - booked) ** (g - 1)
    return out


def _fitness(player: dict[str, Any], kickoffs: list[datetime | None], now: datetime) -> list[float]:
    status, chance = player["status"], player["chance_of_playing_next_round"]
    if status == "a":
        return [1.0] * len(kickoffs)
    if status in ("u", "n") or player.get("removed"):
        # On loan / left the club, or ineligible only for the next match.
        return [0.0] * len(kickoffs) if status == "u" else [0.0] + [1.0] * (len(kickoffs) - 1)
    if status == "d":
        first = (50 if chance is None else chance) / 100
        return [min(1.0, 1 - (1 - first) * 0.45**g) for g in range(len(kickoffs))]
    back = return_date(player["news"], now)
    out, played = [], 0
    for g, kick in enumerate(kickoffs):
        if back is None:
            # No return date: a slow, uncertain ramp for injuries; suspensions clear quickly.
            out.append(0.0 if g == 0 else ((0.0, 0.15, 0.3, 0.4, 0.5)[min(g, 4)] if status == "i" else 1.0))
        elif kick is None or kick.date() < back.date():
            out.append(0.0)
        else:
            # Players returning from injury are usually eased in.
            out.append(1.0 if status == "s" else (0.55, 0.8, 0.95)[min(played, 2)])
            played += 1
    return out


class FplService:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._snap: Snapshot | None = None
        self._time = 0.0
        self._accuracy: tuple[int, dict[str, Any]] | None = None
        self._accuracy_lock = threading.Lock()

    def snapshot(self) -> Snapshot:
        if self._snap and time.time() - self._time < REFRESH_SECONDS and not self._deadline_passed():
            return self._snap
        with self._lock:
            if self._snap and time.time() - self._time < REFRESH_SECONDS and not self._deadline_passed():
                return self._snap
            try:
                self._snap = self._build()
                self._time = time.time()
            except Exception:
                if self._snap is None:
                    raise
                log.exception("FPL refresh failed; serving the previous projections")
                self._time = time.time() - REFRESH_SECONDS + 60
            return self._snap

    def _deadline_passed(self) -> bool:
        """The first projected gameweek has locked, so the advice should move on (checked at most once a minute)."""
        s = self._snap
        return bool(s and time.time() - self._time > 60 and _when(s.events[s.gws[0]]["deadline_time"]) < datetime.now(timezone.utc))

    # ------------------------------------------------------------------ build
    def _build(self) -> Snapshot:
        store.ensure()
        now = datetime.now(timezone.utc)
        boot = client.get("bootstrap-static/", ttl=300)
        fixtures = client.get("fixtures/", ttl=300)
        players = [p for p in boot["elements"] if p["element_type"] in POS_NAMES]
        teams = {t["id"]: t for t in boot["teams"]}
        events = {e["id"]: e for e in boot["events"]}
        for t in teams.values():
            if t["code"] not in TEAM_NAMES:
                log.warning("%s (code %s) is not in TEAM_NAMES; using the promoted-team prior", t["name"], t["code"])

        upcoming = [e for e in events if _when(events[e]["deadline_time"]) > now]
        gws = sorted(upcoming)[:HORIZON]
        if not gws:
            raise RuntimeError("The FPL season has finished. Projections return when next season's game opens.")
        panel, match_xg = self._panel(players, teams, fixtures, gws[0], boot["total_players"])
        results, season = self._results(fixtures, teams)
        xg = {**strength.past_xg(), **{(season, h, a): v for (h, a), v in match_xg.items()}}
        matches = strength.blend(results, xg)
        names = {t["code"]: TEAM_NAMES.get(t["code"], str(t["code"])) for t in teams.values()}
        market = {(names[h], names[a]): v for (h, a), v in odds.upcoming().items() if h in names and a in names}
        model = strength.TeamModel(strength.fit(matches, pd.Timestamp(now)), market)

        by_gw: dict[int, list[tuple[int, int, bool]]] = {}
        view: dict[tuple[int, int], list[dict[str, Any]]] = {}
        kicks: dict[tuple[int, int], datetime] = {}
        for f in fixtures:
            gw = f["event"]
            if gw not in gws:
                continue
            for me, opp, home in ((f["team_h"], f["team_a"], True), (f["team_a"], f["team_h"], False)):
                by_gw.setdefault(gw, []).append((teams[me]["code"], teams[opp]["code"], home))
                ctx = fixture_context(model, teams[me]["code"], teams[opp]["code"], home)
                view.setdefault((me, gw), []).append({
                    "opp": teams[opp]["short_name"], "home": home, "kickoff": f["kickoff_time"],
                    "goals_for": round(ctx["goals_for"], 2), "goals_against": round(ctx["goals_against"], 2), "clean_sheet": round(ctx["clean_sheet"], 3),
                })
                if f["kickoff_time"]:
                    kicks[(me, gw)] = min(kicks.get((me, gw), _when(f["kickoff_time"])), _when(f["kickoff_time"]))

        avail = np.array([availability(p, [kicks.get((p["team"], g)) for g in gws], now, gws) for p in players])
        proj, rates = project_gameweeks(panel, model, by_gw, gws, avail, self._start_until(players, events, panel.games.shape[1]))
        current = next((e["id"] for e in boot["events"] if e["is_current"]), None)
        log.info("Projected %d players for GW%d-%d", len(players), gws[0], gws[-1])
        return Snapshot(
            players=players, index={p["id"]: i for i, p in enumerate(players)}, pos=panel.pos,
            team=np.array([p["team"] for p in players]), price=np.array([p["now_cost"] / 10 for p in players]),
            allowed=np.array([bool(p.get("can_select", True)) and p["status"] != "u" and not p.get("removed") for p in players]),
            gws=gws, proj=proj, rates=rates, panel=panel, model=model, matches=matches, form=strength.form(results, xg, season), fixtures=fixtures, fixture_view=view, teams=teams, events=events,
            chips=boot["chips"], current_gw=current, built_at=now,
        )

    @staticmethod
    def _start_until(players: list[dict[str, Any]], events: dict[int, dict[str, Any]], rounds: int) -> np.ndarray:
        """For injured/suspended players, judge their place in the side from before the news broke."""
        out = np.full(len(players), rounds)
        for i, p in enumerate(players):
            if p["status"] in ("i", "s", "d") and p.get("news_added"):
                before = sum(1 for g in range(1, rounds + 1) if _when(events[g]["deadline_time"]) < _when(p["news_added"]))
                # Injuries are picked up during a match, so that match still counts.
                out[i] = min(rounds, max(before, 1))
        return out

    @staticmethod
    def _results(fixtures: list[dict[str, Any]], teams: dict[int, dict[str, Any]]) -> tuple[pd.DataFrame, int]:
        """Past seasons from Football-Data, plus this season straight from FPL, which updates within minutes."""
        season = min(_when(f["kickoff_time"]) for f in fixtures if f["kickoff_time"]).year
        past = store.played(store.df)
        cols = ["season", "kickoff", "home_team", "away_team", "home_goals", "away_goals"]
        now = pd.DataFrame(
            [(season, pd.Timestamp(f["kickoff_time"]), TEAM_NAMES.get(teams[f["team_h"]]["code"], str(teams[f["team_h"]]["code"])),
              TEAM_NAMES.get(teams[f["team_a"]]["code"], str(teams[f["team_a"]]["code"])), float(f["team_h_score"]), float(f["team_a_score"]))
             for f in fixtures if f["finished"] or f["finished_provisional"]], columns=cols)
        return pd.concat([past.loc[past["season"] < season, cols], now], ignore_index=True), season

    @staticmethod
    def _panel(players: list[dict[str, Any]], teams: dict[int, dict[str, Any]], fixtures: list[dict[str, Any]], next_gw: int, managers: int) -> tuple[Panel, dict[tuple[str, str], tuple[float, float]]]:
        rounds = next_gw - 1
        done = [f for f in fixtures if f["event"] and f["event"] <= rounds and (f["finished"] or f["finished_provisional"])]
        settled = {g for g in range(1, rounds + 1) if all(f["finished"] for f in fixtures if f["event"] == g)}
        live: list[Any] = [None] * rounds
        for group, ttl in ((sorted(settled), 24 * 3600), ([g for g in range(1, rounds + 1) if g not in settled], 120)):
            for g, data in zip(group, client.get_many([f"event/{g}/live/" for g in group], ttl)):
                live[g - 1] = data
        if any(x is None for x in live):
            raise RuntimeError("Could not load every past gameweek from FPL")

        n = len(players)
        index = {p["id"]: i for i, p in enumerate(players)}
        pos = np.array([p["element_type"] for p in players])
        team = np.array([p["team"] for p in players])
        stats = {s: np.zeros((n, rounds)) for s in STATS}
        sides: dict[tuple[int, int], list[float]] = {}     # (fixture, team) -> [xG, minutes]
        for g, data in enumerate(live):
            for e in data["elements"]:
                i = index.get(e["id"])
                if i is None:
                    continue
                raw = e["stats"]
                for s, key in LIVE_KEYS.items():
                    stats[s][i, g] = float(raw[key])
                if len(e["explain"]) == 1:
                    side = sides.setdefault((e["explain"][0]["fixture"], int(team[i])), [0.0, 0.0])
                    side[0] += float(raw["expected_goals"])
                    side[1] += raw["minutes"]
                stats["full"][i, g] = sum(1 for x in e["explain"] for s in x["stats"] if s["identifier"] == "minutes" and s["value"] >= 60)
                hits = sum(1 for x in e["explain"] for s in x["stats"] if s["identifier"] == "defensive_contribution" and s["points"] > 0)
                if not hits and pos[i] >= DEF and len(e["explain"]) == 1:
                    hits = int(raw["defensive_contribution"] >= DEFCON_MIN[int(pos[i])])
                stats["defcon_hit"][i, g] = hits
        played = np.zeros((max(teams) + 1, rounds))
        for f in done:
            played[f["team_h"], f["event"] - 1] += 1
            played[f["team_a"], f["event"] - 1] += 1

        match_xg = {}
        for f in done:
            h, a = sides.get((f["id"], f["team_h"])), sides.get((f["id"], f["team_a"]))
            # Skip matches with players missing from the data (double gameweeks, mid-season moves).
            if h and a and h[1] > 850 and a[1] > 850:
                match_xg[(TEAM_NAMES.get(teams[f["team_h"]]["code"], ""), TEAM_NAMES.get(teams[f["team_a"]]["code"], ""))] = (h[0], a[0])

        owned = np.array([float(p["selected_by_percent"]) / 100 for p in players])
        net = np.array([p["transfers_in_event"] - p["transfers_out_event"] for p in players]) / np.maximum(owned * managers, managers * 0.002)
        # Injury news already lowers a flagged player's chances; don't count the sell-off as well.
        net[[p["status"] != "a" for p in players]] = 0.0

        saved = json.loads(LAST_SEASON.read_text())
        blank = [0.0] * len(saved["stats"])
        table = np.array([saved["players"].get(str(p["code"]), blank) for p in players], float)
        prior = {s: table[:, saved["stats"].index(s)] for s in STATS}
        return Panel(
            pos=pos,
            price=np.array([(p["now_cost"] - p["cost_change_start"]) / 10 for p in players]),
            team=np.array([teams[t]["code"] for t in team]),
            games=played[team],
            stats=stats,
            prior=prior,
            owned=owned,
            net=net,
        ), match_xg

    # ------------------------------------------------------------------ views
    def player_view(self, s: Snapshot, i: int) -> dict[str, Any]:
        p = s.players[i]
        trend = p.get("price_change_projections") or []
        return {
            "id": p["id"], "code": p["code"], "name": p["web_name"], "full_name": f"{p['first_name']} {p['second_name']}",
            "team": s.teams[p["team"]]["short_name"], "team_code": p["team_code"], "pos": POS_NAMES[p["element_type"]],
            "price": p["now_cost"] / 10, "owned": float(p["selected_by_percent"]), "form": float(p["form"]), "points": p["total_points"],
            "status": p["status"], "chance": p["chance_of_playing_next_round"], "news": p["news"],
            "xp": [round(float(v), 2) for v in s.xp[i]], "xp_total": round(float(s.xp[i].sum()), 1),
            "minutes": round(float(s.proj["minutes"][i, 0])), "start": round(float(s.proj["start"][i, 0]), 2),
            "parts": {c: round(float(s.proj[c][i, 0]), 2) for c in COMPONENTS},
            "fixtures": [[{k: f[k] for k in ("opp", "home", "goals_for", "clean_sheet")} for f in s.fixture_view.get((p["team"], g), [])] for g in s.gws],
            "price_trend": int(trend[0]["likelihood"]) if trend else 0,
            "price_progress": round(float(p.get("price_change_percent") or 0)), "price_week": p["cost_change_event"] / 10, "price_season": p["cost_change_start"] / 10,
            "net_transfers": p["transfers_in_event"] - p["transfers_out_event"],
            "penalties": p.get("penalties_order") == 1,
            "xg90": round(float(s.rates["xg"][i]), 2), "xa90": round(float(s.rates["xa"][i]), 2),
            "ban_risk": any(r["property"] == "suspension_risk" for r in p.get("scout_risks") or []),
            "buyable": bool(s.allowed[i]),
        }

    def overview(self) -> dict[str, Any]:
        s = self.snapshot()
        show = [i for i in range(len(s.players)) if s.allowed[i]]
        players = sorted((self.player_view(s, i) for i in show), key=lambda p: -p["xp_total"])
        return {"gameweeks": self.gameweeks(s), "players": players, "clubs": self.clubs(s), "updated_at": s.built_at.isoformat(),
                "sources": {"odds": sum(1 for f in s.fixtures if f["event"] == s.gws[0] and (TEAM_NAMES.get(s.teams[f["team_h"]]["code"]), TEAM_NAMES.get(s.teams[f["team_a"]]["code"])) in s.model.odds),
                            "matches": sum(1 for f in s.fixtures if f["event"] == s.gws[0]), "xg_through": s.gws[0] - 1}}

    @staticmethod
    def clubs(s: Snapshot, ahead: int = 8) -> list[dict[str, Any]]:
        """Fixture outlook per club, further out than the player projections."""
        gws = list(range(s.gws[0], min(s.gws[0] + ahead, max(s.events) + 1)))
        rows = {t: {"team": v["short_name"], "name": v["name"], "games": [[] for _ in gws]} for t, v in s.teams.items()}
        for f in s.fixtures:
            if f["event"] not in gws:
                continue
            for me, opp, home in ((f["team_h"], f["team_a"], True), (f["team_a"], f["team_h"], False)):
                ctx = fixture_context(s.model, s.teams[me]["code"], s.teams[opp]["code"], home)
                rows[me]["games"][f["event"] - gws[0]].append({"opp": s.teams[opp]["short_name"], "home": home, "goals_for": round(ctx["goals_for"], 2), "clean_sheet": round(ctx["clean_sheet"], 3)})
        return [{**r, "first_gw": gws[0], "form": s.form.get(TEAM_NAMES.get(s.teams[t]["code"], ""))} for t, r in rows.items()]

    @staticmethod
    def gameweeks(s: Snapshot) -> list[dict[str, Any]]:
        return [{"gw": g, "deadline": s.events[g]["deadline_time"]} for g in s.gws]

    def player_history(self, player_id: int) -> dict[str, Any]:
        s = self.snapshot()
        i = s.index.get(player_id)
        if i is None:
            raise KeyError(player_id)
        data = client.get(f"element-summary/{player_id}/", ttl=1800)
        return {
            "player": self.player_view(s, i),
            "matches": [
                {"gw": h["round"], "opp": s.teams[h["opponent_team"]]["short_name"], "home": h["was_home"], "points": h["total_points"], "minutes": h["minutes"],
                 "goals": h["goals_scored"], "assists": h["assists"], "clean_sheet": h["clean_sheets"], "bonus": h["bonus"],
                 "xgi": round(float(h["expected_goals"]) + float(h["expected_assists"]), 2), "price": h["value"] / 10}
                for h in data["history"]
            ],
            "seasons": [
                {"season": h["season_name"], "points": h["total_points"], "minutes": h["minutes"], "goals": h["goals_scored"], "assists": h["assists"],
                 "clean_sheets": h["clean_sheets"], "bonus": h["bonus"], "price": h["start_cost"] / 10}
                for h in reversed(data["history_past"])
            ],
        }

    def accuracy(self) -> dict[str, Any]:
        """This season's projections re-made week by week with only earlier data, vs what happened."""
        s = self.snapshot()
        rounds = s.panel.games.shape[1]
        with self._accuracy_lock:
            if self._accuracy and self._accuracy[0] == rounds:
                return self._accuracy[1]
            codes = {t: v["code"] for t, v in s.teams.items()}
            fixtures: dict[int, list[tuple[int, int, bool]]] = {}
            for f in s.fixtures:
                if f["event"] and f["event"] <= rounds and (f["finished"] or f["finished_provisional"]):
                    fixtures.setdefault(f["event"], []).extend([(codes[f["team_h"]], codes[f["team_a"]], True), (codes[f["team_a"]], codes[f["team_h"]], False)])
            starts = {g: pd.Timestamp(s.events[g]["deadline_time"]) for g in range(1, rounds + 1)}
            result = evaluate(s.panel, fixtures, starts, s.matches)
            self._accuracy = (rounds, result)
            return result


service = FplService()
