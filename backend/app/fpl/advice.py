"""Turn projections and a manager's squad into concrete recommendations."""

from __future__ import annotations

import itertools
import math
import threading
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from .client import FplError, client
from .optimizer import DISCOUNT, best_squad, lineup, squad_points
from .planner import PlanWeek, plan_transfers
from .reasons import FREE_HIT_DELIVERED, FREE_HIT_RANGE, confidence, explain, realistic
from .service import Snapshot, service
from .team import MAX_FREE, Team, apply_edits, available_chips, load_team

HIT_COST = 4
# Set from simulated seasons (2025/26 and 2026/27): points hits did not pay off on average, and asking about
# 4.5 points of a move scored as well as moving at every chance, with fewer transfers.
HIT_MARGIN = 4.0          # a paid transfer must beat its cost by this much ("only when clearly worth it")
FREE_VALUE = 3.0          # points a banked free transfer is worth later
MOVE_COST = 1.5           # and what any move must earn on top
MAX_MOVES = 5
RIVAL_TILT = 0.2          # mini-league mode moves a player's value by at most +/-10%
MAX_RIVALS = 11
# Outside an expiring window a chip should clear these before it is worth using now.
CHIP_BAR = {"3xc": 9.0, "bboost": 16.0}

_solver = threading.Semaphore(2)


# ------------------------------------------------------------------ mini-league
def rivals_view(s: Snapshot, team: Team, league_id: int, stance: str) -> tuple[dict[str, Any], np.ndarray]:
    me = team.entry["id"]
    league = next((x for x in team.entry["leagues"]["classic"] if x["id"] == league_id), None)
    if league is None:
        raise FplError("Your team isn't in that league.", 400)
    page = max(1, math.ceil((league.get("entry_rank") or 1) / 50))
    table = client.get(f"leagues-classic/{league_id}/standings/?page_standings={page}", ttl=300)["standings"]["results"]
    mine = next((k for k, r in enumerate(table) if r["entry"] == me), None)
    if mine is None:
        raise FplError("Your team isn't in the league table yet.", 404)
    order = sorted(range(len(table)), key=lambda k: (abs(k - mine), k))
    chosen = {k for k in order[:9]} | ({0, 1, 2} if page == 1 else set())
    rows = [table[k] for k in sorted(chosen) if k != mine and k < len(table)][:MAX_RIVALS]
    my_total = table[mine]["total"]
    picks = client.get_many([f"entry/{r['entry']}/event/{s.current_gw}/picks/" for r in rows], ttl=1800)
    own = np.zeros(len(s.players))
    squad = set(team.squad)
    seen = 0
    view = []
    for r, p in zip(rows, picks):
        if not p:
            continue
        seen += 1
        theirs = [x["element"] for x in p["picks"] if x["element"] in s.index]
        own[[s.index[x] for x in theirs]] += 1
        only = sorted((x for x in theirs if x not in squad), key=lambda x: -s.xp[s.index[x]].sum())
        cap = next((x["element"] for x in p["picks"] if x["is_captain"]), None)
        view.append({"entry": r["entry"], "manager": r["player_name"], "team": r["entry_name"], "rank": r["rank"], "total": r["total"], "gap": r["total"] - my_total,
                     "shared": len(squad & set(theirs)), "captain": s.players[s.index[cap]]["web_name"] if cap in s.index else None,
                     "threats": [s.players[s.index[x]]["web_name"] for x in only[:3]]})
    own = own / max(seen, 1)
    leading = table[mine]["rank"] == 1
    if stance == "auto":
        stance = "protect" if leading else "chase"
    tilt = RIVAL_TILT * ((own - 0.5) if stance == "protect" else (0.5 - own))
    if not seen:
        tilt = np.zeros(len(own))
    return {"id": league_id, "name": league["name"], "rank": table[mine]["rank"], "stance": stance, "rivals": view,
            "ownership": {str(s.players[i]["id"]): round(float(own[i]), 2) for i in np.flatnonzero(own)}}, 1 + tilt


# ------------------------------------------------------------------ transfers
def _moves(s: Snapshot, before: np.ndarray, after: np.ndarray, start: int = 0) -> list[dict[str, Any]]:
    outs = sorted(set(before.tolist()) - set(after.tolist()), key=lambda i: (s.pos[i], s.xp[i].sum()))
    ins = sorted(set(after.tolist()) - set(before.tolist()), key=lambda i: (s.pos[i], s.xp[i].sum()))
    return [{"out": s.players[o]["id"], "in": s.players[i]["id"], "gain": round(float(s.xp[i, start:].sum() - s.xp[o, start:].sum()), 1), **explain(s, o, i, start)} for o, i in zip(outs, ins)]


def transfer_options(s: Snapshot, team: Team, tilt: np.ndarray, chips: ChipPlan) -> tuple[list[dict[str, Any]], list[dict[str, Any]], np.ndarray, list[PlanWeek] | None]:
    owned = np.array([s.index[p] for p in team.squad])
    sell = s.price.copy()
    for p, v in team.sell.items():
        sell[s.index[p]] = v
    value = s.xp * tilt[:, None]
    weights = DISCOUNT ** np.arange(len(s.gws))
    base_plain, base_value = squad_points(owned, s.xp, s.pos), squad_points(owned, value, s.pos)
    free = team.free_transfers

    def solve(k: int, banned: tuple[int, ...] = ()) -> np.ndarray | None:
        return best_squad(value, s.pos, s.team, s.price, s.allowed, team.bank, owned, sell, k, banned)

    def describe(squad: np.ndarray) -> dict[str, Any]:
        moves = _moves(s, owned, squad)
        k = len(moves)
        hits = max(0, k - free)
        plain = squad_points(squad, s.xp, s.pos) - base_plain
        gain = float((weights * (squad_points(squad, value, s.pos) - base_value)).sum())
        banked = min(MAX_FREE, max(0, free - k) + 1)
        expected = realistic(float(plain.sum()), k)
        new = set(squad.tolist()) - set(owned.tolist())
        gone = set(owned.tolist()) - set(squad.tolist())
        return {
            "transfers": k, "moves": moves, "hit": hits * HIT_COST, "gain": round(expected, 1), "gain_next": round(realistic(float(plain[0]), k), 1),
            "net": round(expected - hits * HIT_COST, 1), "confidence": round(confidence(expected - hits * HIT_COST, k), 2), "bank": round(team.bank + sum(sell[i] for i in gone) - sum(s.price[i] for i in new), 1),
            "free_next": banked, "_score": gain - hits * (HIT_COST + HIT_MARGIN) + FREE_VALUE * banked - MOVE_COST * k, "_squad": squad,
        }

    options = [describe(owned)]
    # One paid transfer is worth checking; two only when the squad is short of available players.
    missing = int((s.proj["start"][owned, 0] < 0.25).sum())
    most = min(MAX_MOVES, free + (2 if missing >= free + 2 else 1))
    for k in range(1, most + 1):
        squad = solve(k)
        if squad is not None:
            opt = describe(squad)
            if opt["transfers"] == k:      # fewer moves means an extra transfer adds nothing
                options.append(opt)
    best = max(options, key=lambda o: o["_score"])

    # The multi-week plan can also see "save now, double move next week", so it has the final say.
    plan = plan_transfers(value, s.pos, s.team, s.price, sell, s.allowed, owned, team.bank, free, HIT_COST + HIT_MARGIN, FREE_VALUE, MOVE_COST,
                          free_hit=chips.free_hit, wildcard=chips.wildcard, use_chips=chips.rebuilds)
    # A Free Hit or Wildcard this week replaces ordinary transfers, so there is nothing to match.
    if plan and not plan[0].chip:
        first = set(plan[0].squad.tolist())
        best = next((o for o in options if set(o["_squad"].tolist()) == first), None)
        if best is None:
            best = describe(plan[0].squad)
            options.append(best)
            options.sort(key=lambda o: o["transfers"])

    alternatives = []
    single = next((o for o in options if o["transfers"] == 1), None)
    banned: tuple[int, ...] = ()
    while single and len(alternatives) < 3:
        banned += (s.index[single["moves"][0]["in"]],)
        squad = solve(1, banned)
        if squad is None:
            break
        single = describe(squad)
        if single["transfers"] != 1 or single["gain"] <= 0:
            break
        alternatives.append(single)
    alternatives.sort(key=lambda o: -o["gain"])
    squad = chips.free_hit_squads[0] if plan and plan[0].chip == "freehit" else plan[0].squad if plan and plan[0].chip else best["_squad"]
    for o in options:
        o["recommended"] = o is best
    for o in (*options, *alternatives):
        o.pop("_score")
        o.pop("_squad")
    return options, alternatives, squad, plan


def plan_view(s: Snapshot, team: Team, plan: list[PlanWeek], chips: ChipPlan, rows: list[dict[str, Any]]) -> dict[str, Any]:
    held = np.array([s.index[p] for p in team.squad])
    base = squad_points(held, s.xp, s.pos)
    weeks, net = [], 0.0
    made = 0
    for g, w in enumerate(plan):
        made += len(w.ins)
        playing = chips.free_hit_squads[g] if w.chip == "freehit" else w.squad
        chip = next((c for c in rows if c["play_gw"] == s.gws[g]), None)
        extra = chip["gain"] or 0.0 if chip and chip["name"] in ("3xc", "bboost") else 0.0
        scored = chips.free_hit[g] if w.chip == "freehit" else float(squad_points(playing, s.xp[:, [g]], s.pos)[0])
        gain = realistic(scored - float(base[g]), 0 if w.chip == "freehit" else made) + extra - HIT_COST * w.hits
        net += gain
        x = lineup(playing, s.xp[:, g], s.pos)
        weeks.append({"gw": s.gws[g], "moves": _moves(s, held, w.squad, g), "free": w.free_before, "hit": w.hits * HIT_COST, "bank": w.bank,
                      "points": round(x.points + extra, 1), "chip": chip["label"] if chip else None,
                      "chip_squad": [s.players[i]["id"] for i in sorted(playing, key=lambda i: (s.pos[i], -s.xp[i, g]))] if w.chip else None, "gain": round(gain, 1), "captain": s.players[x.captain]["id"]})
        held = w.squad
    return {"weeks": weeks, "net": round(net, 1)}


# ------------------------------------------------------------------ chips
@dataclass
class ChipPlan:
    """Which chips are left, and which must be used before they expire inside the horizon."""

    current: list[dict[str, Any]]                 # the set that can be used now
    upcoming: list[dict[str, Any]]                # the next set, once it resets
    window: list[int]                             # horizon weeks in which the current set is usable
    expiring: bool                                # the current set runs out inside the horizon
    free_hit: dict[int, float] = field(default_factory=dict)
    free_hit_squads: dict[int, np.ndarray] = field(default_factory=dict)
    wildcard: tuple[int, ...] = ()
    rebuilds: int = 0                             # Free Hit / Wildcard to fit into the transfer plan


def chip_plan(s: Snapshot, team: Team, budget: float) -> ChipPlan:
    now = [c for c in team.chips if c["from"] <= s.gws[0]]
    until = next((c["stop_event"] for c in s.chips if c["start_event"] <= s.gws[0] <= c["stop_event"]), s.gws[-1])
    window = [g for g, gw in enumerate(s.gws) if gw <= until]
    plan = ChipPlan(now, [c for c in team.chips if c["from"] > s.gws[0]], window, until <= s.gws[-1])
    names = {c["name"] for c in now}
    held = np.array([s.index[p] for p in team.squad])
    if not plan.expiring:
        return plan
    if "freehit" in names:
        for g in window:
            # Transfers already made this week would be absorbed by a Free Hit and then undone.
            if g == 0 and team.pending:
                continue
            squad = best_squad(s.xp[:, [g]], s.pos, s.team, s.price, s.allowed, budget, bench_weight=0.02)
            if squad is not None:
                # Count a Free Hit at what past ones delivered, not at the flattering best-case total.
                own = float(squad_points(held, s.xp[:, [g]], s.pos)[0])
                best = float(squad_points(squad, s.xp[:, [g]], s.pos)[0])
                plan.free_hit[g] = own + FREE_HIT_DELIVERED * max(0.0, best - own)
                plan.free_hit_squads[g] = squad
    if "wildcard" in names:
        plan.wildcard = tuple(window)
    # One chip a week: leave room for Bench Boost and Triple Captain.
    others = len(names & {"bboost", "3xc"})
    wanted = int(bool(plan.free_hit)) + int(bool(plan.wildcard))
    slots = max(0, len(window) - others)
    if plan.free_hit and not plan.wildcard:
        slots = min(slots, len(plan.free_hit))
    plan.rebuilds = min(wanted, slots)
    return plan


def chip_advice(s: Snapshot, chips: ChipPlan, plan: list[PlanWeek] | None, squads: list[np.ndarray]) -> list[dict[str, Any]]:
    """When to use each chip. A set that is about to expire is always given a week; otherwise wait for a strong one."""
    weeks = range(len(s.gws))
    teams = [lineup(squads[g], s.xp[:, g], s.pos) for g in weeks]
    gains = {
        "3xc": {g: float(s.xp[teams[g].captain, g]) for g in weeks},
        "bboost": {g: teams[g].bench_points - teams[g].cover for g in weeks},
        "freehit": {g: v - teams[g].points - teams[g].cover for g, v in chips.free_hit.items()},
    }
    fixed = {w.chip: g for g, w in enumerate(plan or []) if w.chip}
    chosen: dict[str, int] = dict(fixed)
    if chips.expiring:
        # Without a transfer plan (the solver ran out of time) every chip is placed here instead.
        loose = [c["name"] for c in chips.current if c["name"] in ("3xc", "bboost") or not plan]
        open_weeks = [g for g in chips.window if g not in fixed.values()]
        best = (-1, -1.0)
        for combo in itertools.product([None, *open_weeks], repeat=len(loose)):
            used = [g for g in combo if g is not None]
            if len(used) != len(set(used)):
                continue
            score = (len(used), sum(gains.get(n, {}).get(g, 0.0) for n, g in zip(loose, combo) if g is not None))
            if score > best:
                best = score
                chosen = {**fixed, **{n: g for n, g in zip(loose, combo) if g is not None}}

    out = []
    for c in chips.current:
        name = c["name"]
        row = {**c, "set": "current", "weeks": [{"gw": s.gws[g], "gain": round(max(0.0, gains[name][g]), 1)} for g in chips.window if g in gains.get(name, {})],
               "advice": "hold", "play_gw": None, "gain": None}
        if name in chosen:
            g = chosen[name]
            gain = gains.get(name, {}).get(g)
            row.update(advice="play" if g == 0 else "plan", play_gw=s.gws[g], gain=None if gain is None else round(max(0.0, gain), 1))
            row["note"] = _use_note(s, name, g, gain, c["until"])
        elif chips.expiring:
            row.update(advice="lost", note=f"There aren't enough gameweeks left to use this before it's lost after GW{c['until']}. Only one chip can be played each week, and the others are worth more.")
        else:
            row.update(_wait_for(s, name, gains, chips.window, c["until"]))
        out.append(row)
    clash: set[int] = set()
    for row in sorted(out, key=lambda r: -(r["gain"] or 0)):
        if row["advice"] in ("play", "plan") and not chips.expiring:
            if row["play_gw"] in clash:
                row.update(advice="hold", play_gw=None, note=f"Also suits GW{row['play_gw']}, but another chip is the better use of that week.")
            else:
                clash.add(row["play_gw"])
    for c in chips.upcoming:
        out.append({**c, "set": "next", "weeks": [], "advice": "later", "play_gw": None, "gain": None, "note": f"Available from GW{c['from']} to GW{c['until']}."})
    return out


def _use_note(s: Snapshot, name: str, g: int, gain: float | None, until: int) -> str:
    gw = s.gws[g]
    lost = f"It's lost after GW{until}."
    if gain is None:
        return f"Use it in GW{gw}. {lost}"
    worth = max(0.0, gain)
    if name != "freehit":
        return f"Use it in GW{gw}, worth about {worth:.0f} points. {lost}"
    games = {t: len(s.fixture_view.get((t, gw), [])) for t in s.teams}
    blanks, doubles = sum(n == 0 for n in games.values()), sum(n > 1 for n in games.values())
    if blanks or doubles:
        why = f"{blanks} clubs have no match" if blanks else f"{doubles} clubs play twice"
        return f"Use it in GW{gw}, when {why}. Worth about {worth:.0f} points on average. {lost}"
    low, high = FREE_HIT_RANGE
    return (f"A Free Hit pays off most when your players have no match, and there's no week like that before it's lost after GW{until}. "
            f"So the average gain is small, about {worth:.0f} points in GW{gw}, though past ones ranged from {low} to +{high}. "
            f"Use it sooner if several of your players are ruled out.")


def _wait_for(s: Snapshot, name: str, gains: dict[str, dict[int, float]], window: list[int], until: int) -> dict[str, Any]:
    options = {g: v for g, v in gains.get(name, {}).items() if g in window}
    if not options:
        return {"note": f"No rush: it lasts until GW{until}. Save it for a run of injuries, blank gameweeks or a big fixture swing."}
    g = max(options, key=options.get)  # type: ignore[arg-type]
    gain = round(options[g], 1)
    if gain >= CHIP_BAR[name]:
        return {"advice": "play" if g == 0 else "plan", "play_gw": s.gws[g], "gain": gain, "note": f"GW{s.gws[g]} looks strong, worth about {gain:.0f} points."}
    return {"gain": gain, "note": f"Best in view is GW{s.gws[g]} (+{gain:.0f}). Hold for a double gameweek or a better week before GW{until}."}


# ------------------------------------------------------------------ everything together
def _lineup_view(s: Snapshot, squad: np.ndarray, xp: np.ndarray) -> dict[str, Any]:
    x = lineup(squad, xp, s.pos)
    pid = lambda i: s.players[i]["id"]  # noqa: E731
    top = sorted(x.starters, key=lambda i: -xp[i])[:4]
    return {"starters": [pid(i) for i in x.starters], "bench": [pid(i) for i in x.bench], "captain": pid(x.captain), "vice": pid(x.vice),
            "points": round(float(s.xp[x.starters, 0].sum() + s.xp[x.captain, 0]), 1), "captain_options": [pid(i) for i in top]}


def _tracker(s: Snapshot, team: Team) -> dict[str, Any]:
    e, cur = team.entry, team.history["current"]
    live = client.get(f"event/{cur[-1]['event']}/live/", ttl=120)
    pts = {x["id"]: x["stats"]["total_points"] for x in live["elements"]}
    picks = [{"id": p["element"], "points": pts.get(p["element"], 0) * max(p["multiplier"], 1), "played": p["multiplier"] > 0, "captain": p["is_captain"], "vice": p["is_vice_captain"]} for p in team.picks]
    return {
        "name": e["name"], "manager": f"{e['player_first_name']} {e['player_last_name']}", "points": cur[-1]["total_points"], "rank": cur[-1]["overall_rank"],
        "last_gw": cur[-1]["event"], "value": cur[-1]["value"] / 10,
        "weeks": [{"gw": w["event"], "points": w["points"] - w["event_transfers_cost"], "average": s.events[w["event"]]["average_entry_score"], "rank": w["overall_rank"],
                   "bench": w["points_on_bench"], "transfers": w["event_transfers"], "hit": w["event_transfers_cost"]} for w in cur],
        "chips_used": [{"gw": c["event"], "name": c["name"]} for c in team.history["chips"]],
        "last_picks": picks,
        "seasons": [{"season": h["season_name"], "points": h["total_points"], "rank": h["rank"]} for h in team.history["past"][-5:]],
        "leagues": [{"id": x["id"], "name": x["name"], "rank": x["entry_rank"], "size": x.get("rank_count")} for x in e["leagues"]["classic"] if x["league_type"] == "x"],
    }


def advise(entry_id: int, made: list[dict[str, Any]], bank: float | None, free: int | None, league_id: int | None, stance: str, chips_left: list[str] | None = None) -> dict[str, Any]:
    s = service.snapshot()
    team = load_team(s, entry_id)
    # What FPL shows publicly, so the page can rebuild the squad while transfers are being entered.
    base = {"squad": [{"id": p, "sell": team.sell[p]} for p in team.squad], "bank": team.bank, "free_transfers": team.free_transfers, "lineup": team.lineup}
    detected = [c["name"] for c in team.chips if c["from"] <= s.gws[0]]
    if chips_left is not None:
        team.chips = [c for c in available_chips(s, []) if c["from"] > s.gws[0] or c["name"] in chips_left]
    team = apply_edits(s, team, made, bank, free)
    league, tilt = (None, np.ones(len(s.players))) if league_id is None else rivals_view(s, team, league_id, stance)
    owned = np.array([s.index[p] for p in team.squad])
    budget = team.bank + sum(team.sell.values())
    with _solver:
        chips = chip_plan(s, team, budget)
        options, alternatives, after, plan = transfer_options(s, team, tilt, chips)
    chosen = next(o for o in options if o["recommended"])
    rows = chip_advice(s, chips, plan, [w.squad for w in plan] if plan else [after] * len(s.gws))
    outlook = plan_view(s, team, plan, chips, rows) if plan else None
    value = s.xp[:, 0] * tilt
    before_view, after_view = _lineup_view(s, owned, value), _lineup_view(s, after, value)

    ids = {int(i) for i in owned} | {int(i) for i in after} | {s.index[p["element"]] for p in team.picks if p["element"] in s.index} | {s.index[p["id"]] for p in base["squad"]}
    for o in (*options, *alternatives):
        ids |= {s.index[m["in"]] for m in o["moves"]}
    for w in outlook["weeks"] if outlook else ():
        ids |= {s.index[x] for m in w["moves"] for x in (m["in"], m["out"])} | {s.index[w["captain"]]}
        ids |= {s.index[x] for x in w["chip_squad"] or ()}

    alerts = []
    for i in owned:
        p = s.players[i]
        trend = (p.get("price_change_projections") or [{}])[0].get("likelihood", 0)
        if p["news"]:
            alerts.append({"id": p["id"], "kind": "news", "text": p["news"]})
        if trend <= -4:
            alerts.append({"id": p["id"], "kind": "price", "text": "Price likely to fall soon"})
    return {
        "gameweeks": service.gameweeks(s), "team": _tracker(s, team),
        "squad": [{"id": s.players[i]["id"], "sell": team.sell[s.players[i]["id"]]} for i in sorted(owned, key=lambda i: s.pos[i])],
        "base": base, "bank": team.bank, "free_transfers": team.free_transfers, "pending": team.pending, "pending_hit": team.hits_taken * HIT_COST, "budget": round(budget, 1),
        "plan": outlook, "options": options, "alternatives": alternatives, "recommended": chosen["transfers"],
        "lineup_now": before_view, "lineup": after_view, "chips": rows, "chips_until": s.gws[chips.window[-1]] if chips.expiring else None, "chips_detected": detected, "alerts": alerts, "league": league,
        "players": {str(s.players[i]["id"]): service.player_view(s, i) for i in ids},
        "rules": {"hit_margin": HIT_MARGIN, "free_value": FREE_VALUE, "move_cost": MOVE_COST},
    }


def build_squad(budget: float, weeks: int, locked: list[int], banned: list[int]) -> dict[str, Any]:
    """Best 15 from scratch for the next ``weeks`` gameweeks, around any must-have players."""
    s = service.snapshot()
    keep, drop = tuple(s.index[p] for p in locked), tuple(s.index[p] for p in banned)
    clash = [s.players[i]["web_name"] for i in keep if not s.allowed[i]]
    if clash:
        raise FplError(f"{', '.join(clash)} can't be bought right now.", 400)
    xp = s.xp[:, :weeks]
    with _solver:
        squad = best_squad(xp, s.pos, s.team, s.price, s.allowed, budget, banned=drop, locked=keep)
    if squad is None:
        raise FplError("No legal squad fits those choices. Raise the budget or remove a must-have player.", 400)
    return {
        "gameweeks": service.gameweeks(s)[:weeks], "lineup": _lineup_view(s, squad, s.xp[:, 0]), "cost": round(float(s.price[squad].sum()), 1),
        "points": round(float(sum(lineup(squad, xp[:, g], s.pos).points for g in range(weeks))), 1),
        "players": {str(s.players[i]["id"]): service.player_view(s, i) for i in squad},
    }
