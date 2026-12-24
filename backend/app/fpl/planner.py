"""Plan transfers across several gameweeks at once, including when to save them."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_matrix

from .evaluate import FORMATION
from .optimizer import BENCH_WEIGHT, CLUB_LIMIT, DISCOUNT, KEEPER_SUB_CHANCE, SQUAD, candidates

MAX_FREE = 5
MAX_WEEKLY = 5
PLAN_SECONDS = 35      # the free server is slow; the best plan found so far is used if time runs out


@dataclass
class PlanWeek:
    outs: list[int]
    ins: list[int]
    squad: np.ndarray
    bank: float
    free_before: int
    hits: int
    chip: str | None = None


def plan_transfers(
    value: np.ndarray,
    pos: np.ndarray,
    team: np.ndarray,
    buy: np.ndarray,
    sell: np.ndarray,
    allowed: np.ndarray,
    owned: np.ndarray,
    bank: float,
    free: int,
    hit_price: float,
    free_value: float,
    move_cost: float = 1e-3,
    per_pos: int = 6,
    seconds: float = PLAN_SECONDS,
    free_hit: dict[int, float] | None = None,
    wildcard: tuple[int, ...] = (),
    use_chips: int = 0,
) -> list[PlanWeek] | None:
    """Best sequence of transfers over the gameweeks in ``value`` ([player, gameweek]).

    Prices are held at today's level. ``hit_price`` is what a paid transfer must earn back and
    ``free_value`` is the worth of each free transfer still banked at the end.

    ``free_hit`` gives the points a Free Hit squad would score in each week it may be played, and
    ``wildcard`` the weeks a Wildcard may be played. Exactly ``use_chips`` of the two are used. Both
    leave the number of banked free transfers unchanged.
    """
    ids = candidates(value, buy, pos, allowed, owned, per_pos)
    n, t = len(ids), value.shape[1]
    mine = np.isin(ids, owned)
    weight = DISCOUNT ** np.arange(t)
    v = value[ids] * weight
    bench = np.where(pos[ids] == 1, KEEPER_SUB_CHANCE, BENCH_WEIGHT)
    income = np.where(mine, sell[ids], buy[ids])

    # Blocks of [gameweek, player]: x squad, y starts, c captain, a bought, b sold. Then per week: h hits, f free.
    def at(block: int, g: int) -> np.ndarray:
        return block * n * t + g * n + np.arange(n)

    h0 = 5 * n * t
    f0 = h0 + t                       # f[g] is the number of free transfers before week g; f[t] is what is left
    z0 = f0 + t + 1                   # Free Hit played in week g
    w0 = z0 + t                       # Wildcard played in week g
    size = w0 + t
    free_hit = free_hit or {}
    obj = np.zeros(size)
    for g in range(t):
        obj[at(0, g)] = -bench * v[:, g]
        obj[at(1, g)] = -(1 - bench) * v[:, g]
        obj[at(2, g)] = -v[:, g]
        obj[at(3, g)] = move_cost     # a move has to earn this much before it is worth the bother
        obj[w0 + g] = 0.0
        obj[h0 + g] = hit_price * weight[g]
        # The Free Hit squad scores instead of this one, so take back this squad's bench credit too.
        obj[z0 + g] = float((bench * v[:, g])[mine].sum()) - weight[g] * free_hit.get(g, 0.0)
    obj[f0 + t] = -free_value

    rows, cols, vals, lo, hi = [], [], [], [], []
    count = 0

    def add(idx, coef, low, high) -> None:
        nonlocal count
        idx = np.atleast_1d(idx)
        rows.append(np.full(len(idx), count))
        cols.append(idx)
        vals.append(np.broadcast_to(np.asarray(coef, float), len(idx)))
        lo.append(low)
        hi.append(high)
        count += 1

    def add_each(blocks: list[tuple[np.ndarray, float]], low, high) -> None:
        """One constraint per player."""
        nonlocal count
        for idx, coef in blocks:
            rows.append(count + np.arange(n))
            cols.append(idx)
            vals.append(np.full(n, coef))
        lo.extend(np.broadcast_to(low, n))
        hi.extend(np.broadcast_to(high, n))
        count += n

    clubs = [(team[ids] == club, max(CLUB_LIMIT, int(((team[ids] == club) & mine).sum()))) for club in np.unique(team[ids])]
    for g in range(t):
        x, y, c, a, b = (at(k, g) for k in range(5))
        for p, k in SQUAD.items():
            add(x[pos[ids] == p], 1, k, k)
        for m, limit in clubs:
            if m.sum() > CLUB_LIMIT:
                add(x[m], 1, 0, limit)
        if g == 0:
            add_each([(x, 1), (a, -1), (b, 1)], mine.astype(float), mine.astype(float))
        else:
            add_each([(x, 1), (at(0, g - 1), -1), (a, -1), (b, 1)], 0.0, 0.0)
        add_each([(y, 1), (x, -1)], -np.inf, 0.0)
        add_each([(c, 1), (y, -1)], -np.inf, 0.0)
        z, w = z0 + g, w0 + g
        add(np.append(y, z), np.append(np.ones(n), 11), 11, 11)
        add(np.append(c, z), 1, 1, 1)
        for p, (low, high) in FORMATION.items():
            ys = y[pos[ids] == p]
            add(np.append(ys, z), np.append(np.ones(len(ys)), low), low, high)
        # Money: everything spent so far must be covered by the bank plus everything sold so far.
        add(np.concatenate([at(3, k) for k in range(g + 1)] + [at(4, k) for k in range(g + 1)]),
            np.concatenate([np.tile(buy[ids], g + 1), np.tile(-income, g + 1)]), -np.inf, bank + 1e-6)
        # Free transfers: hits cover any shortfall, then one is added up to the cap.
        add(np.concatenate([a, [h0 + g, f0 + g, w]]), np.concatenate([np.ones(n), [-1, -1, -15]]), -np.inf, 0)
        add(np.concatenate([a, [h0 + g, f0 + g, f0 + g + 1, w]]), np.concatenate([np.ones(n), [-1, -1, 1, -15]]), -np.inf, 1)
        add(np.array([f0 + g + 1, f0 + g, z, w]), np.array([1, -1, 1, 1]), -np.inf, 1)
        add(np.concatenate([a, [z, w]]), np.concatenate([np.ones(n), [MAX_WEEKLY, MAX_WEEKLY - 15]]), -np.inf, MAX_WEEKLY)
        add(np.array([z, w]), 1, 0, 1)

    add(np.arange(z0, z0 + t), 1, 0, 1)
    add(np.arange(w0, w0 + t), 1, 0, 1)
    add(np.arange(z0, w0 + t), 1, use_chips, use_chips)

    low, up = np.zeros(size), np.ones(size)
    for g in range(t):
        up[z0 + g] = float(g in free_hit)
        up[w0 + g] = float(g in wildcard)
    for g in range(t):
        up[at(3, g)[~allowed[ids]]] = 0
        up[h0 + g] = MAX_WEEKLY
    # A player who has been sold is not bought back, so selling prices stay correct.
    for i in np.flatnonzero(mine):
        for g in range(t):
            up[at(3, g)[i]] = 0
    up[f0 : f0 + t + 1] = MAX_FREE
    low[f0] = up[f0] = free
    whole = np.zeros(size)
    whole[: n * t] = 1
    whole[at(3, 0)[0] : h0] = 1
    whole[h0:] = 1
    matrix = coo_matrix((np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))), shape=(count, size)).tocsc()
    res = milp(obj, constraints=LinearConstraint(matrix, lo, hi), bounds=Bounds(low, up), integrality=whole, options={"time_limit": seconds, "mip_rel_gap": 1e-3})
    if res.x is None:
        return None

    weeks, held, cash, left = [], set(owned.tolist()), bank, free
    for g in range(t):
        squad = ids[res.x[at(0, g)] > 0.5]
        now = set(squad.tolist())
        outs, ins = sorted(held - now), sorted(now - held)
        own = set(owned.tolist())
        cash += sum(sell[i] if i in own else buy[i] for i in outs) - sum(buy[i] for i in ins)
        chip = "freehit" if res.x[z0 + g] > 0.5 else "wildcard" if res.x[w0 + g] > 0.5 else None
        hits = 0 if chip else max(0, len(ins) - left)
        weeks.append(PlanWeek(outs, ins, squad, round(float(cash), 1), left, hits, chip))
        if not chip:
            left = min(MAX_FREE, max(0, left - len(ins)) + 1)
        held = now
    return weeks
