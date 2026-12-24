"""Expected FPL points for every player in every upcoming fixture.

Each scoring action is projected separately and summed. Team-level numbers (goals,
clean sheets) come from the site's Dixon-Coles match model, so FPL projections and
match predictions share the same foundations. Player rates blend this season (recency weighted),
last season, and what players of that position and price usually do.

Everything here is pure numpy so the same code runs live and in the backtest.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any

import numpy as np
from scipy.stats import poisson

from ..model import PROMOTED_PRIOR, score_matrix

GKP, DEF, MID, FWD = 1, 2, 3, 4
STATS = ("minutes", "starts", "full", "goals", "assists", "xg", "xa", "saves", "bonus", "yellow", "red", "defcon_hit", "points")
GOAL_PTS = np.array([0, 10, 6, 5, 4], float)
CS_PTS = np.array([0, 4, 4, 1, 0], float)
CONCEDE = np.array([0, 1, 1, 0, 0], float)
DEFCON_MIN = {DEF: 10, MID: 12, FWD: 12}

# FPL team code -> Football-Data.org name used by the match model.
TEAM_NAMES = {
    3: "Arsenal FC", 7: "Aston Villa FC", 91: "AFC Bournemouth", 94: "Brentford FC", 36: "Brighton & Hove Albion FC",
    90: "Burnley FC", 8: "Chelsea FC", 9: "Coventry City FC", 31: "Crystal Palace FC", 11: "Everton FC", 54: "Fulham FC",
    88: "Hull City AFC", 40: "Ipswich Town FC", 2: "Leeds United FC", 13: "Leicester City FC", 14: "Liverpool FC",
    43: "Manchester City FC", 1: "Manchester United FC", 4: "Newcastle United FC", 17: "Nottingham Forest FC",
    20: "Southampton FC", 56: "Sunderland AFC", 6: "Tottenham Hotspur FC", 21: "West Ham United FC",
    39: "Wolverhampton Wanderers FC", 49: "Sheffield United FC", 102: "Luton Town FC",
}


@dataclass(frozen=True)
class Params:
    """Chosen on 2025/26 only (see backend/scripts/fpl_backtest.py)."""

    rate_half_life: float = 20.0      # gameweeks, for per-90 rates
    start_half_life: float = 1.5      # gameweeks, for who is starting
    last_season: float = 0.3          # weight of a last-season minute vs a minute today
    shrink_90s: float = 8.0           # 90s of "typical player at this price" mixed in
    start_prior: float = 0.5          # gameweeks of prior mixed into start probability
    finishing: float = 0.2            # share of goals (vs xG) in the scoring rate
    fixture_power: float = 1.0        # how strongly fixtures move attacking returns


# Will he start? Logistic weights fitted on 2025/26 and checked on 2026/27, where
# they cut log-loss from 0.487 to 0.416. "net" is this week's transfers in minus out relative to owners:
# managers react to press conferences and leaks before minutes change. Later weeks use a flatter version.
START_FEATURES = ("prior", "mins1", "mins3", "starts1", "starts3", "season", "owned", "net", "price", "keeper", "keeper_starts1")
START_NEXT = (-0.936, np.array([0.278, 2.708, 2.166, -1.248, -1.493, 1.229, 0.089, 5.617, -0.190, -0.369, 0.612]))
START_LATER = (-0.569, np.array([0.250, 1.907, 1.214, -0.917, -1.332, 1.257, 0.069, 0.0, -0.230, -0.650, 0.961]))
TYPICAL_OWNERSHIP = 0.02


@dataclass
class Panel:
    """Per-player, per-gameweek history. Arrays are [player, gameweek]."""

    pos: np.ndarray
    price: np.ndarray                       # start-of-season price, in £m
    team: np.ndarray                        # FPL team code
    games: np.ndarray                       # completed fixtures for the player's team
    stats: dict[str, np.ndarray]
    prior: dict[str, np.ndarray] = field(default_factory=dict)  # last-season totals per player
    owned: np.ndarray | None = None         # share of managers owning each player
    net: np.ndarray | None = None           # this week's net transfers relative to owners

    def before(self, gw: int) -> "Panel":
        """History available before gameweek ``gw`` (1-based)."""
        return replace(self, games=self.games[:, : gw - 1], stats={k: v[:, : gw - 1] for k, v in self.stats.items()}, owned=None, net=None)


def _price_curve(rate: np.ndarray, weight: np.ndarray, price: np.ndarray, pos: np.ndarray) -> np.ndarray:
    """Weighted straight-line fit of a rate on price within each position."""
    out = np.zeros(len(rate))
    for p in (GKP, DEF, MID, FWD):
        m = pos == p
        w = weight[m]
        if w.sum() <= 0:
            continue
        x, y = price[m], rate[m]
        mx, my = (w * x).sum() / w.sum(), (w * y).sum() / w.sum()
        var = (w * (x - mx) ** 2).sum()
        slope = (w * (x - mx) * (y - my)).sum() / var if var > 1e-9 else 0.0
        # Rates should not fall below a sliver of the position average.
        out[m] = np.maximum(my + slope * (x - mx), 0.15 * my)
    return out


def player_rates(panel: Panel, params: Params = Params(), start_until: np.ndarray | None = None) -> dict[str, np.ndarray]:
    """Per-90 rates and minutes expectations for a fit, available player.

    ``start_until`` optionally gives, per player, how many gameweeks of history to use for
    the starting probability, so an injury lay-off is not read as being dropped.
    """
    n, rounds = panel.games.shape
    s, prior = panel.stats, panel.prior
    zeros = np.zeros(n)
    age = np.arange(rounds)[::-1]
    w = np.power(0.5, age / params.rate_half_life)
    evidence = (s["minutes"] * w).sum(1) / 90 + params.last_season * prior.get("minutes", zeros) / 90

    this_season = (s["minutes"] * w).sum(1) / 90

    def per90(stat: str) -> np.ndarray:
        # A stat nobody recorded last season (a new rule) must not count as 500 players scoring zero.
        known = prior.get(stat, zeros).any()
        nineties = this_season + (params.last_season * prior.get("minutes", zeros) / 90 if known else 0)
        total = (s[stat] * w).sum(1) + params.last_season * prior.get(stat, zeros)
        raw = np.divide(total, nineties, out=np.zeros(n), where=nineties > 0)
        typical = _price_curve(raw, nineties, panel.price, panel.pos)
        return (total + params.shrink_90s * typical) / (nineties + params.shrink_90s)

    rates = {k: per90(k) for k in ("goals", "assists", "xg", "xa", "saves", "bonus", "yellow", "red", "defcon_hit")}
    rates["goal_rate"] = (1 - params.finishing) * rates["xg"] + params.finishing * rates["goals"]
    # FPL awards more assists than xA suggests (rebounds, penalties won); scale to the league level.
    lift = rates["assists"] @ evidence / max(rates["xa"] @ evidence, 1e-9)
    rates["assist_rate"] = 0.8 * rates["xa"] * lift + 0.2 * rates["assists"]

    if start_until is None:
        start_until = np.full(n, rounds)
    back = start_until[:, None] - 1 - np.arange(rounds)[None, :]
    ws = np.where(back >= 0, np.power(0.5, np.maximum(back, 0) / params.start_half_life), 0.0)
    team_games = (ws * panel.games).sum(1)
    starts = (ws * s["starts"]).sum(1)
    prior_rate = np.clip(prior.get("starts", zeros) / 38, 0, 0.95)
    typical_start = _price_curve(np.divide(starts, team_games, out=np.zeros(n), where=team_games > 0), team_games + 1e-6, panel.price, panel.pos)
    prior_rate = np.where(prior.get("minutes", zeros) > 0, 0.5 * prior_rate + 0.5 * typical_start, typical_start)
    p_start = np.clip((starts + params.start_prior * prior_rate) / (team_games + params.start_prior), 0, 0.97)

    benched = np.maximum(team_games - starts, 0)
    subbed = (ws * np.where((s["minutes"] > 0) & (s["starts"] == 0), 1.0, 0.0)).sum(1)
    outfield_sub = np.where(panel.pos == GKP, 0.01, 0.35)
    p_sub = np.clip((subbed + 1.0 * outfield_sub * np.minimum(1, p_start * 3)) / (benched + 1.0), 0, 0.95)

    started = s["starts"] > 0
    full = (w * np.where(started, np.minimum(s["full"], s["starts"]), 0)).sum(1)
    start_mins = (w * np.where(started, s["minutes"], 0)).sum(1)
    default_full = np.where(panel.pos == GKP, 0.99, np.where(panel.pos == DEF, 0.93, 0.87))
    default_mins = np.where(panel.pos == GKP, 90.0, np.where(panel.pos == DEF, 85.0, 78.0))
    # With fewer than three gameweeks there is no recent pattern to read, so keep the simple estimate.
    p_next = p_later = p_start
    if rounds >= 3:
        feats = start_features(panel, p_start, start_until)
        p_next, p_later = start_probability(feats, START_NEXT), start_probability(feats, START_LATER)
    rates.update(
        p_start=p_next,
        p_start_later=p_later,
        p_sub=p_sub,
        p_full=(full + 4 * default_full) / ((w * s["starts"]).sum(1) + 4),
        start_mins=np.minimum((start_mins + 4 * default_mins) / ((w * s["starts"]).sum(1) + 4), 90),
        evidence=evidence,
    )
    return rates


def start_features(panel: Panel, prior_start: np.ndarray, start_until: np.ndarray) -> np.ndarray:
    n, rounds = panel.games.shape
    back = start_until[:, None] - 1 - np.arange(rounds)[None, :]

    def recent(stat: str, weeks: int) -> np.ndarray:
        m = (back >= 0) & (back < weeks)
        return (panel.stats[stat] * m).sum(1) / np.maximum((panel.games * m).sum(1), 1)

    p = np.clip(prior_start, 0.01, 0.99)
    owned = np.full(n, TYPICAL_OWNERSHIP) if panel.owned is None else panel.owned
    net = np.zeros(n) if panel.net is None else np.clip(panel.net, -1, 1)
    keeper = (panel.pos == GKP) * 1.0
    last = recent("starts", 1)
    return np.column_stack([np.log(p / (1 - p)), recent("minutes", 1) / 90, recent("minutes", 3) / 90, last, recent("starts", 3), recent("starts", max(rounds, 1)),
                            np.log(owned + 0.0005), net, panel.price / 10, keeper, keeper * last])


def start_probability(features: np.ndarray, weights: tuple[float, np.ndarray]) -> np.ndarray:
    return np.clip(1 / (1 + np.exp(-(weights[0] + features @ weights[1]))), 0.0, 0.97)


def expected_steps(lam: np.ndarray, step: int) -> np.ndarray:
    """E[floor(X / step)] for X ~ Poisson(lam)."""
    return sum(poisson.sf(j * step - 1, lam) for j in range(1, 6))


def fixture_context(model: Any, team_code: int, opp_code: int, home: bool) -> dict[str, float]:
    """What the match model says about one side of a fixture."""
    team, opp = TEAM_NAMES.get(team_code, str(team_code)), TEAM_NAMES.get(opp_code, str(opp_code))
    lam_h, lam_a = model.expected_goals(team, opp) if home else model.expected_goals(opp, team)
    m = score_matrix(lam_h, lam_a)
    mu = (model.mu_home + model.mu_away) / 2
    gf, ga = (lam_h, lam_a) if home else (lam_a, lam_h)
    return {
        "goals_for": gf,
        "goals_against": ga,
        "clean_sheet": float(m[:, 0].sum() if home else m[0, :].sum()),
        # Relative to this team's average match, since player rates already include team quality.
        "attack": gf / (mu * model.attack.get(team, PROMOTED_PRIOR[0])),
        "pressure": ga / (mu * model.defence.get(team, PROMOTED_PRIOR[1])),
    }


COMPONENTS = ("appearance", "goals", "assists", "clean_sheet", "conceded", "saves", "defcon", "bonus", "cards")


def project_fixture(rates: dict[str, np.ndarray], pos: np.ndarray, ctx: dict[str, np.ndarray], avail: np.ndarray, params: Params = Params(), later: bool = False) -> dict[str, np.ndarray]:
    """Expected points by component for one fixture per player. ``ctx`` holds per-player arrays."""
    p_start = rates["p_start_later" if later else "p_start"]
    start = p_start * avail
    sub = (1 - p_start) * rates["p_sub"] * avail
    p60 = start * rates["p_full"]
    mins = start * rates["start_mins"] + sub * 20
    share = mins / 90
    attack = ctx["attack"] ** params.fixture_power
    # Points for conceding and saves are counted over the whole match, so scale by time on pitch.
    out = {
        "appearance": start + sub + p60,
        "goals": rates["goal_rate"] * share * attack * GOAL_PTS[pos],
        "assists": rates["assist_rate"] * share * attack * 3,
        # Players subbed off after 60 minutes keep a clean sheet even if the team concedes later.
        "clean_sheet": p60 * ctx["clean_sheet"] ** (rates["start_mins"] / 90) * CS_PTS[pos],
        "conceded": -CONCEDE[pos] * share * expected_steps(ctx["goals_against"], 2),
        "saves": np.where(pos == GKP, share * expected_steps(rates["saves"] * ctx["pressure"], 3), 0.0),
        "defcon": 2 * rates["defcon_hit"] * share,
        "bonus": rates["bonus"] * share * np.where(pos >= MID, attack, np.sqrt(np.clip(ctx["clean_sheet"] / 0.27, 0.3, 2.5))),
        "cards": -(rates["yellow"] + 3 * rates["red"]) * share,
    }
    out["total"] = sum(out[c] for c in COMPONENTS)
    out["minutes"] = mins
    out["start"] = start
    return out


def project_gameweeks(
    panel: Panel,
    model: Any,
    fixtures: dict[int, list[tuple[int, int, bool]]],
    gws: list[int],
    availability: np.ndarray | None = None,
    start_until: np.ndarray | None = None,
    params: Params = Params(),
) -> tuple[dict[str, np.ndarray], dict[str, np.ndarray]]:
    """Project several gameweeks. ``fixtures[gw]`` lists (team, opponent, home) rows, both sides.

    Returns ({component: [player, gw]}, rates). Double gameweeks sum, blanks are zero.
    """
    n = len(panel.pos)
    rates = player_rates(panel, params, start_until)
    out = {k: np.zeros((n, len(gws))) for k in (*COMPONENTS, "total", "minutes", "start")}
    for g, gw in enumerate(gws):
        avail = np.ones(n) if availability is None else availability[:, g]
        for team, opp, home in fixtures.get(gw, []):
            idx = np.flatnonzero(panel.team == team)
            if not len(idx):
                continue
            ctx = {k: np.full(len(idx), v) for k, v in fixture_context(model, team, opp, home).items()}
            res = project_fixture({k: v[idx] for k, v in rates.items()}, panel.pos[idx], ctx, avail[idx], params, later=g > 0)
            for k in out:
                if k == "start":
                    out[k][idx, g] = np.maximum(out[k][idx, g], res[k])
                else:
                    out[k][idx, g] += res[k]
    return out, rates
