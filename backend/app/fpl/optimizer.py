"""Squad and transfer optimisation (exact, via the HiGHS solver bundled with SciPy)."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_matrix

from .evaluate import FORMATION, best_eleven

SQUAD = {1: 2, 2: 5, 3: 5, 4: 3}
CLUB_LIMIT = 3
# Roughly one starter a week does not play, so the first substitute often comes on.
SUB_CHANCE = (0.5, 0.2, 0.05)
KEEPER_SUB_CHANCE = 0.03
BENCH_WEIGHT = 0.25      # the same idea averaged over outfield subs, for the solver
DISCOUNT = 0.92          # each gameweek further out counts slightly less
SOLVER_SECONDS = 12


@dataclass
class Lineup:
    starters: list[int]
    bench: list[int]
    captain: int
    vice: int
    points: float          # starters + captain bonus
    bench_points: float
    cover: float           # expected points from auto-subs


def lineup(squad: np.ndarray, xp: np.ndarray, pos: np.ndarray) -> Lineup:
    """Best XI, captain and bench order for one gameweek. ``squad`` holds player indices."""
    local = best_eleven(xp[squad], pos[squad])
    starters = squad[local]
    starters = starters[np.argsort(-xp[starters], kind="stable")]
    rest = np.array([i for i in squad if i not in set(starters.tolist())], dtype=int)
    keepers, outfield = rest[pos[rest] == 1], rest[pos[rest] != 1]
    bench = [*keepers.tolist(), *outfield[np.argsort(-xp[outfield], kind="stable")].tolist()]
    return Lineup(
        starters=sorted(starters.tolist(), key=lambda i: (pos[i], -xp[i])),
        bench=bench,
        captain=int(starters[0]),
        vice=int(starters[1]),
        points=float(xp[starters].sum() + xp[starters[0]]),
        bench_points=float(xp[rest].sum()),
        cover=float(sum(w * xp[i] for w, i in zip(SUB_CHANCE, bench[len(keepers):])) + KEEPER_SUB_CHANCE * xp[keepers].sum()),
    )


def squad_points(squad: np.ndarray, xp: np.ndarray, pos: np.ndarray) -> np.ndarray:
    """Projected points per gameweek with the best XI and captain, including likely auto-subs."""
    weeks = (lineup(squad, xp[:, g], pos) for g in range(xp.shape[1]))
    return np.array([w.points + w.cover for w in weeks])


def candidates(xp: np.ndarray, price: np.ndarray, pos: np.ndarray, allowed: np.ndarray, owned: np.ndarray, per_pos: int = 14) -> np.ndarray:
    """Shortlist worth considering: best overall, best value and best next week in each position."""
    total = xp.sum(1)
    keep = set(owned.tolist())
    for p in SQUAD:
        idx = np.flatnonzero((pos == p) & allowed)
        for score in (total[idx], total[idx] / np.sqrt(price[idx]), xp[idx, 0]):
            keep.update(idx[np.argsort(-score)[: per_pos if p != 1 else 6]].tolist())
        keep.update(idx[np.argsort(price[idx] - 1e-3 * total[idx])[:4]].tolist())  # cheapest, to free up cash
    ids = np.array(sorted(keep))
    # Drop anyone with six or more cheaper-or-equal players who project better every single week.
    # Six leaves room for the squad slots and the three-per-club rule.
    out = []
    for i in ids:
        better = (pos[ids] == pos[i]) & allowed[ids] & (price[ids] <= price[i]) & (xp[ids] > xp[i]).all(1)
        if i in owned or better.sum() < 6:
            out.append(i)
    return np.array(out)


def best_squad(
    xp: np.ndarray,
    pos: np.ndarray,
    team: np.ndarray,
    buy: np.ndarray,
    allowed: np.ndarray,
    budget: float,
    owned: np.ndarray | None = None,
    sell: np.ndarray | None = None,
    max_transfers: int = 15,
    banned: tuple[int, ...] = (),
    bench_weight: float = BENCH_WEIGHT,
    locked: tuple[int, ...] = (),
) -> np.ndarray | None:
    """Best 15 to hold across the gameweeks in ``xp`` using at most ``max_transfers`` changes.

    ``budget`` is money in the bank when ``owned`` is given (sales add ``sell`` prices), or the
    full budget when building from scratch.
    """
    owned = np.array([], dtype=int) if owned is None else owned
    ids = candidates(xp, buy, pos, allowed, np.union1d(owned, np.array(locked, dtype=int)).astype(int))
    ids = np.array([i for i in ids if i not in banned or i in owned])
    n, t = len(ids), xp.shape[1]
    is_owned = np.isin(ids, owned)
    weights = DISCOUNT ** np.arange(t)
    v = xp[ids] * weights

    # Variables: x[i] in squad, y[i,g] starts, c[i,g] captain.
    size = n * (1 + 2 * t)
    obj = np.zeros(size)
    bench = np.where(pos[ids] == 1, KEEPER_SUB_CHANCE, bench_weight)
    obj[:n] = -bench * v.sum(1)
    obj[n : n + n * t] = -((1 - bench)[:, None] * v).T.ravel()
    obj[n + n * t :] = -v.T.ravel()

    rows, cols, vals, lo, hi = [], [], [], [], []
    count = 0

    def add(idx, coef, low, high) -> None:
        nonlocal count
        idx = np.asarray(idx)
        rows.append(np.full(len(idx), count))
        cols.append(idx)
        vals.append(np.broadcast_to(np.asarray(coef, float), len(idx)))
        lo.append(low)
        hi.append(high)
        count += 1

    x = np.arange(n)
    for p, k in SQUAD.items():
        add(x[pos[ids] == p], 1, k, k)
    for club in np.unique(team[ids]):
        m = team[ids] == club
        # A real-life move can leave a manager with four from one club; FPL lets them keep it.
        add(x[m], 1, 0, max(CLUB_LIMIT, int((m & is_owned).sum())))
    if len(owned):
        cost = np.where(is_owned, sell[ids], buy[ids])
        add(x, cost, -np.inf, budget + float(sell[owned].sum()) + 1e-6)
        if max_transfers < 15:
            add(x[~is_owned], 1, 0, max_transfers)
    else:
        add(x, buy[ids], -np.inf, budget + 1e-6)
    for g in range(t):
        y = n + g * n + np.arange(n)
        c = n + n * t + g * n + np.arange(n)
        add(y, 1, 11, 11)
        add(c, 1, 1, 1)
        for p, (low, high) in FORMATION.items():
            add(y[pos[ids] == p], 1, low, high)
        for i in range(n):
            add([y[i], x[i]], [1, -1], -np.inf, 0)
            add([c[i], y[i]], [1, -1], -np.inf, 0)

    a = coo_matrix((np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))), shape=(count, size)).tocsc()
    upper = np.ones(size)
    upper[:n][~allowed[ids] & ~is_owned] = 0
    lower = np.zeros(size)
    lower[:n][np.isin(ids, locked)] = 1
    integrality = np.zeros(size)
    integrality[:n] = 1
    res = milp(obj, constraints=LinearConstraint(a, lo, hi), bounds=Bounds(lower, upper), integrality=integrality, options={"time_limit": SOLVER_SECONDS, "mip_rel_gap": 1e-3})
    if res.x is None:
        return None
    return ids[res.x[:n] > 0.5]
