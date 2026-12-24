"""Explain a transfer in football terms, and say how far to trust it."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from .projections import DEF, GKP, MID
from .service import Snapshot

# From replaying 228 squads over 2025/26 and 2026/27: what suggestions delivered as a share of what they
# promised, and how widely results spread around that. Picking the best-looking option flatters it, and
# the effect grows with the number of choices made at once.
DELIVERED = {1: 1.0, 2: 0.73}
DELIVERED_MORE = 0.70
FREE_HIT_DELIVERED = 0.6
SPREAD = {1: 13.5, 2: 19.0}
SPREAD_MORE = 23.0
FREE_HIT_RANGE = (-16, 25)


def realistic(gain: float, moves: int) -> float:
    """Shrink a projected gain to what moves like it have really delivered."""
    return gain if gain <= 0 or moves == 0 else gain * DELIVERED.get(moves, DELIVERED_MORE)


def confidence(gain: float, moves: int) -> float:
    """Chance that the moves leave you better off, given a realistic gain."""
    if moves == 0:
        return 0.5
    return 0.5 * (1 + math.erf(gain / SPREAD.get(moves, SPREAD_MORE) / math.sqrt(2)))


def _team_outlook(s: Snapshot, i: int, start: int) -> tuple[float, float, int]:
    """(goals expected, average clean-sheet chance, home games) over the remaining horizon."""
    games = [f for g in s.gws[start:] for f in s.fixture_view.get((int(s.team[i]), g), [])]
    return sum(f["goals_for"] for f in games), float(np.mean([f["clean_sheet"] for f in games])) if games else 0.0, sum(f["home"] for f in games)


def cautions(s: Snapshot, i: int) -> list[str]:
    p = s.players[i]
    out = []
    if any(r["property"] == "suspension_risk" for r in p.get("scout_risks") or []):
        out.append(f"{p['web_name']} is one booking from a ban")
    if p["status"] != "a" and p["news"]:
        out.append(f"{p['web_name']}: {p['news'][0].lower()}{p['news'][1:]}")
    elif s.proj["start"][i, 0] < 0.75:
        out.append(f"{p['web_name']} is only {s.proj['start'][i, 0]:.0%} likely to start")
    return out


def explain(s: Snapshot, out: int, new: int, start: int = 0) -> dict[str, Any]:
    """Reasons for and against swapping ``out`` for ``new`` from horizon week ``start``."""
    a, b = s.players[out], s.players[new]
    x, y = a["web_name"], b["web_name"]
    diff = float(s.xp[new, start:].sum() - s.xp[out, start:].sum())
    if diff < 0.5 and a["now_cost"] > b["now_cost"]:
        return {"reasons": [f"Frees up £{(a['now_cost'] - b['now_cost']) / 10:.1f}m to pay for the other move"], "cautions": cautions(s, new)}

    found: list[tuple[float, str]] = []
    if a["status"] == "u":
        found.append((9, f"{x} has left the club"))
    elif a["status"] != "a" and a["news"]:
        found.append((8, f"{x}: {a['news'][0].lower()}{a['news'][1:]}"))
    p_out, p_in = float(s.proj["start"][out, start:].mean()), float(s.proj["start"][new, start:].mean())
    if p_in - p_out > 0.08:
        found.append((10 * (p_in - p_out), f"{y} is more certain to start ({p_in:.0%} against {p_out:.0%})"))
    if s.pos[new] >= MID:
        involved = s.rates["xg"] + s.rates["xa"]
        if involved[new] - involved[out] > 0.05:
            found.append((8 * (involved[new] - involved[out]), f"{y} gets better chances: {involved[new]:.2f} xG and xA per 90 minutes against {involved[out]:.2f}"))
    goals_a, clean_a, home_a = _team_outlook(s, out, start)
    goals_b, clean_b, home_b = _team_outlook(s, new, start)
    ta, tb = s.teams[a["team"]]["name"], s.teams[b["team"]]["name"]
    if s.pos[new] in (GKP, DEF):
        if clean_b - clean_a > 0.03:
            found.append((12 * (clean_b - clean_a), f"{tb} average a {clean_b:.0%} clean sheet chance, {ta} {clean_a:.0%}"))
        threat = s.rates["xg"] + s.rates["xa"]
        if threat[new] - threat[out] > 0.05:
            found.append((8 * (threat[new] - threat[out]), f"{y} is a bigger goal threat: {threat[new]:.2f} xG and xA per 90 minutes against {threat[out]:.2f}"))
    elif goals_b - goals_a > 0.6:
        found.append((0.6 * (goals_b - goals_a), f"{tb} should score more in this run: {goals_b:.1f} goals against {goals_a:.1f} for {ta}"))
    if s.rates["defcon_hit"][new] - s.rates["defcon_hit"][out] > 0.12:
        found.append((3 * float(s.rates["defcon_hit"][new] - s.rates["defcon_hit"][out]), f"{y} earns defensive points more often"))
    if s.rates["bonus"][new] - s.rates["bonus"][out] > 0.15:
        found.append((2 * float(s.rates["bonus"][new] - s.rates["bonus"][out]), f"{y} picks up more bonus points"))
    if home_b - home_a >= 1:
        found.append((0.3 * (home_b - home_a), f"{y} has {home_b} home game{'s' if home_b != 1 else ''}, {x} has {home_a}"))
    if b.get("penalties_order") == 1 and a.get("penalties_order") != 1:
        found.append((1.0, f"{y} takes penalties"))
    found.sort(key=lambda r: -r[0])
    reasons = [text for _, text in found[:3]] or [f"{y} projects slightly better across the board"]
    return {"reasons": reasons, "cautions": cautions(s, new)}
