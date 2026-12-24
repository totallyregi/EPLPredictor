"""Walk-forward scoring: project each gameweek using only what was known before it."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from . import teams
from .projections import Panel, Params, project_gameweeks

FORMATION = {1: (1, 1), 2: (3, 5), 3: (2, 5), 4: (1, 3)}


def best_eleven(score: np.ndarray, pos: np.ndarray) -> np.ndarray:
    """Indices of the best legal XI by score (no budget)."""
    order = np.argsort(-score, kind="stable")
    chosen: list[int] = []
    count = {p: 0 for p in FORMATION}
    for p, (lo, _) in FORMATION.items():
        for i in order[pos[order] == p][:lo]:
            chosen.append(int(i))
            count[p] += 1
    taken = set(chosen)
    for i in order:
        if len(chosen) == 11:
            break
        p = int(pos[i])
        if int(i) not in taken and count[p] < FORMATION[p][1]:
            chosen.append(int(i))
            count[p] += 1
    return np.array(chosen)


def _rank_corr(a: np.ndarray, b: np.ndarray) -> float:
    return float(pd.Series(a).rank().corr(pd.Series(b).rank()))


def evaluate(panel: Panel, fixtures: dict[int, list], starts: dict[int, pd.Timestamp], played: pd.DataFrame,
             first_gw: int = 4, params: Params = Params()) -> dict[str, Any]:
    """``played`` holds blended goals (see teams.blend). Odds, injury news and transfer trends are left out
    because they were not recorded week by week.

    Compare the model with two simple methods on players who featured in the last three gameweeks."""
    last = panel.games.shape[1]
    actual = panel.stats["points"]
    acc: dict[str, list] = {"model": [], "last5": [], "season_avg": []}
    picks: dict[str, list] = {k: [] for k in acc}
    caps: dict[str, list] = {k: [] for k in acc}
    actuals: list[np.ndarray] = []
    corr: dict[str, list] = {k: [] for k in acc}
    weeks = []
    for gw in range(first_gw, last + 1):
        if gw not in starts or not fixtures.get(gw):
            continue
        hist = panel.before(gw)
        model = teams.fit(played, starts[gw])
        proj, _ = project_gameweeks(hist, model, fixtures, [gw], params=params)
        pool = (hist.stats["minutes"][:, -3:].sum(1) > 0) & (panel.games[:, gw - 1] > 0)
        games = panel.games[:, gw - 1]
        last5 = hist.stats["points"][:, -5:].sum(1) / np.maximum(hist.games[:, -5:].sum(1), 1) * games
        avg = hist.stats["points"].sum(1) / np.maximum(hist.games.sum(1), 1) * games
        scores = {"model": proj["total"][:, 0], "last5": last5, "season_avg": avg}
        y = actual[pool, gw - 1]
        actuals.append(y)
        row: dict[str, Any] = {"gw": gw}
        for k, s in scores.items():
            acc[k].append(s[pool])
            corr[k].append(_rank_corr(s[pool], y))
            xi = best_eleven(np.where(pool, s, -9), panel.pos)
            pts = float(actual[xi, gw - 1].sum())
            picks[k].append(pts)
            caps[k].append(float(actual[int(np.argmax(np.where(pool, s, -9))), gw - 1]))
            row[k] = pts
        weeks.append(row)
    if not weeks:
        return {"summary": {}, "weeks": [], "calibration": []}
    y = np.concatenate(actuals)
    summary = {}
    for k in acc:
        p = np.concatenate(acc[k])
        summary[k] = {
            "rmse": round(float(np.sqrt(np.mean((p - y) ** 2))), 4),
            "mae": round(float(np.mean(np.abs(p - y))), 3),
            "rank_corr": round(float(np.mean(corr[k])), 3),
            "xi_points": round(float(np.mean(picks[k])), 1),
            "captain_points": round(float(np.mean(caps[k])), 2),
            "bias": round(float(np.mean(p - y)), 3),
        }
    p = np.concatenate(acc["model"])
    calibration = []
    for lo, hi in ((0, 1), (1, 2), (2, 3), (3, 4), (4, 5), (5, 20)):
        m = (p >= lo) & (p < hi)
        if m.sum() >= 15:
            calibration.append({"band": f"{lo}+" if hi == 20 else f"{lo}–{hi}", "predicted": round(float(p[m].mean()), 2), "actual": round(float(y[m].mean()), 2), "n": int(m.sum())})
    return {"summary": summary, "weeks": weeks, "calibration": calibration, "player_weeks": int(len(y))}
