"""Bookmaker odds for upcoming matches, turned into expected goals.

Odds move with line-ups, injuries, form and motivation, so they carry real-world team news that
no free feed offers directly. Football-Data.co.uk publishes them without a key.
"""

from __future__ import annotations

import csv
import io
import logging
import time

import numpy as np
import requests
from scipy.optimize import least_squares

from ..model import score_matrix

log = logging.getLogger("epl.fpl")

URL = "https://www.football-data.co.uk/fixtures.csv"
TTL = 3 * 3600
RETRY = 15 * 60
# Football-Data.co.uk club name -> FPL team code
CLUBS = {
    "Arsenal": 3, "Aston Villa": 7, "Bournemouth": 91, "Brentford": 94, "Brighton": 36, "Burnley": 90, "Chelsea": 8, "Coventry": 9,
    "Crystal Palace": 31, "Everton": 11, "Fulham": 54, "Hull": 88, "Ipswich": 40, "Leeds": 2, "Leicester": 13, "Liverpool": 14,
    "Man City": 43, "Man United": 1, "Newcastle": 4, "Nott'm Forest": 17, "Southampton": 20, "Sunderland": 56, "Tottenham": 6,
    "West Ham": 21, "Wolves": 39,
}

_cache: tuple[float, dict[tuple[int, int], tuple[float, float]]] = (0.0, {})


def implied_goals(home: float, draw: float, away: float, over: float, under: float) -> tuple[float, float]:
    """Expected goals for each side that best explain the win/draw/loss and over/under 2.5 prices."""
    p = np.array([1 / home, 1 / draw, 1 / away])
    p /= p.sum()                                     # strip the bookmaker's margin
    p_over = (1 / over) / (1 / over + 1 / under)

    def miss(x: np.ndarray) -> list[float]:
        m = score_matrix(*np.exp(x))
        i, j = np.indices(m.shape)
        return [np.tril(m, -1).sum() - p[0], np.triu(m, 1).sum() - p[2], m[(i + j) > 2].sum() - p_over]

    h, a = np.exp(least_squares(miss, np.log([1.5, 1.2])).x)
    return float(h), float(a)


def parse(text: str) -> dict[tuple[int, int], tuple[float, float]]:
    out = {}
    for row in csv.DictReader(io.StringIO(text.lstrip("\ufeff"))):
        if row.get("Div") != "E0" or row.get("HomeTeam") not in CLUBS or row.get("AwayTeam") not in CLUBS:
            continue
        try:
            prices = [float(row[k]) for k in ("AvgH", "AvgD", "AvgA", "Avg>2.5", "Avg<2.5")]
        except (KeyError, TypeError, ValueError):
            continue
        if min(prices) > 1:
            out[(CLUBS[row["HomeTeam"]], CLUBS[row["AwayTeam"]])] = implied_goals(*prices)
    return out


def upcoming() -> dict[tuple[int, int], tuple[float, float]]:
    """(home code, away code) -> expected goals. Empty or stale if the site is down; never raises."""
    global _cache
    until, data = _cache
    if time.time() < until:
        return data
    try:
        res = requests.get(URL, timeout=15, headers={"User-Agent": "Mozilla/5.0 (compatible; fpl-projections)"})
        res.raise_for_status()
        data = parse(res.content.decode("utf-8-sig", errors="replace"))
        _cache = (time.time() + TTL, data)
        log.info("Loaded odds for %d Premier League matches", len(data))
    except (requests.RequestException, ValueError):
        log.warning("Could not refresh match odds; using the xG model alone where none are held")
        _cache = (time.time() + RETRY, data)
    return data
