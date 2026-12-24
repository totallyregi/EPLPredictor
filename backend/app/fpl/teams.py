"""Team strength for FPL: match xG blended with goals, then averaged with bookmaker odds.

Chosen by walk-forward tests on 2025/26 and 2026/27: xG beat goals alone, heavier weighting of recent
form and club-by-club home advantage did not help, and averaging with odds was the most reliable.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ..model import FittedModel, fit_model

XG_WEIGHT = 0.7
PRIOR = 8.0
ODDS_WEIGHT = 0.5
PAST_XG = Path(__file__).with_name("match_xg.json")


@dataclass
class TeamModel:
    """A fitted model whose fixtures are averaged with the odds wherever they are known."""

    fitted: FittedModel
    odds: dict[tuple[str, str], tuple[float, float]] = field(default_factory=dict)

    @property
    def attack(self) -> dict[str, float]:
        return self.fitted.attack

    @property
    def defence(self) -> dict[str, float]:
        return self.fitted.defence

    @property
    def mu_home(self) -> float:
        return self.fitted.mu_home

    @property
    def mu_away(self) -> float:
        return self.fitted.mu_away

    def expected_goals(self, home: str, away: str) -> tuple[float, float]:
        h, a = self.fitted.expected_goals(home, away)
        market = self.odds.get((home, away))
        if market is None:
            return h, a
        w = ODDS_WEIGHT
        return float(h ** (1 - w) * market[0] ** w), float(a ** (1 - w) * market[1] ** w)


def past_xg() -> dict[tuple[int, str, str], tuple[float, float]]:
    if not PAST_XG.exists():
        return {}
    return {(int(s), h, a): (x, y) for s, h, a, x, y in json.loads(PAST_XG.read_text())}


def blend(played: pd.DataFrame, xg: dict[tuple[int, str, str], tuple[float, float]]) -> pd.DataFrame:
    """Replace goals with a mix of xG and goals where match xG is known."""
    out = played.copy()
    got = [xg.get((int(r.season), r.home_team, r.away_team)) for r in out.itertuples()]
    for col, k in (("home_goals", 0), ("away_goals", 1)):
        goals = out[col].to_numpy(float)
        out[col] = [g if x is None else XG_WEIGHT * x[k] + (1 - XG_WEIGHT) * g for g, x in zip(goals, got)]
    return out


def fit(blended: pd.DataFrame, as_of: pd.Timestamp) -> FittedModel:
    return fit_model(blended[blended["kickoff"] < as_of], as_of, prior_strength=PRIOR)


def form(matches: pd.DataFrame, xg: dict[tuple[int, str, str], tuple[float, float]], season: int) -> dict[str, dict[str, Any]]:
    """Recent results and home/away averages per club, for display."""
    rows: dict[str, list[dict[str, Any]]] = {}
    for r in matches[matches["season"] == season].sort_values("kickoff").itertuples():
        x = xg.get((int(r.season), r.home_team, r.away_team), (None, None))
        for me, gf, ga, xf, xa, home in ((r.home_team, r.home_goals, r.away_goals, x[0], x[1], True), (r.away_team, r.away_goals, r.home_goals, x[1], x[0], False)):
            rows.setdefault(me, []).append({"res": "W" if gf > ga else "L" if gf < ga else "D", "gf": gf, "ga": ga, "xf": gf if xf is None else xf, "xa": ga if xa is None else xa, "home": home})

    def avg(games: list[dict[str, Any]], key: str) -> float | None:
        return round(float(np.mean([g[key] for g in games])), 2) if games else None

    out = {}
    for team, games in rows.items():
        last, home, away = games[-5:], [g for g in games if g["home"]], [g for g in games if not g["home"]]
        out[team] = {"results": "".join(g["res"] for g in last), "xg_for": avg(last, "xf"), "xg_against": avg(last, "xa"),
                     "home_for": avg(home, "xf"), "home_against": avg(home, "xa"), "away_for": avg(away, "xf"), "away_against": avg(away, "xa")}
    return out
