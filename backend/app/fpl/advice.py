"""Turn projections and a manager's squad into concrete recommendations."""

from __future__ import annotations

import itertools
import math
import threading
from typing import Any

import numpy as np

from .client import FplError, client
from .optimizer import DISCOUNT, best_squad, lineup, squad_points
from .planner import PlanWeek, plan_transfers
from .service import Snapshot, service
from .team import MAX_FREE, Team, apply_edits, load_team

HIT_COST = 4
HIT_MARGIN = 2.0          # a paid transfer must beat its cost by this much ("only when clearly worth it")
FREE_VALUE = 1.5          # points a banked free transfer is worth later
MAX_MOVES = 5
RIVAL_TILT = 0.2          # mini-league mode moves a player's value by at most +/-10%
MAX_RIVALS = 11
# Outside an expiring window a chip should clear these before it is worth using now.
CHIP_BAR = {"3xc": 9.0, "bboost": 16.0, "freehit": 16.0, "wildcard": 18.0}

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
    return [{"out": s.players[o]["id"], "in": s.players[i]["id"], "gain": round(float(s.xp[i, start:].sum() - s.xp[o, start:].sum()), 1), "reason": _why(s, o, i, start)} for o, i in zip(outs, ins)]


def _why(s: Snapshot, out: int, new: int, start: int = 0) -> str:
    a, b = s.players[out], s.players[new]
    bits = []
    if a["status"] == "u":
        bits.append(f"{a['web_name']} has left the club")
    elif a["status"] in ("i", "s", "d") and a["news"]:
        bits.append(f"{a['web_name']}: {a['news'][0].lower()}{a['news'][1:]}")
    elif s.proj["start"][out, 0] < 0.5:
        bits.append(f"{a['web_name']} is only {s.proj['start'][out, 0]:.0%} likely to start")
    diff = s.xp[new, start:].sum() - s.xp[out, start:].sum()
    span = len(s.gws) - start
    if diff >= 0.5:
        bits.append(f"{b['web_name']} projects {diff:.1f} more points {f'over {span} gameweeks' if span > 1 else 'that week'}")
    else:
        bits.append(f"{b['web_name']} frees up £{(a['now_cost'] - b['now_cost']) / 10:.1f}m for the rest of the plan" if a["now_cost"] > b["now_cost"] else f"{b['web_name']} fits the rest of the plan better")
    return ". ".join(bits) + "."


def transfer_options(s: Snapshot, team: Team, tilt: np.ndarray) -> tuple[list[dict[str, Any]], list[dict[str, Any]], np.ndarray, list[PlanWeek] | None]:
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
        new = set(squad.tolist()) - set(owned.tolist())
        gone = set(owned.tolist()) - set(squad.tolist())
        return {
            "transfers": k, "moves": moves, "hit": hits * HIT_COST, "gain": round(float(plain.sum()), 1), "gain_next": round(float(plain[0]), 1),
            "net": round(float(plain.sum()) - hits * HIT_COST, 1), "bank": round(team.bank + sum(sell[i] for i in gone) - sum(s.price[i] for i in new), 1),
            "free_next": banked, "_score": gain - hits * (HIT_COST + HIT_MARGIN) + FREE_VALUE * banked, "_squad": squad,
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
    plan = plan_transfers(value, s.pos, s.team, s.price, sell, s.allowed, owned, team.bank, free, HIT_COST + HIT_MARGIN, FREE_VALUE)
    if plan:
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
    squad = best["_squad"]
    for o in options:
        o["recommended"] = o is best
    for o in (*options, *alternatives):
        o.pop("_score")
        o.pop("_squad")
    return options, alternatives, squad, plan


def plan_view(s: Snapshot, team: Team, plan: list[PlanWeek]) -> dict[str, Any]:
    held = np.array([s.index[p] for p in team.squad])
    base = squad_points(held, s.xp, s.pos)
    weeks, net = [], 0.0
    for g, w in enumerate(plan):
        points = float(squad_points(w.squad, s.xp[:, [g]], s.pos)[0])
        gain = points - float(base[g]) - HIT_COST * w.hits
        net += gain
        x = lineup(w.squad, s.xp[:, g], s.pos)
        weeks.append({"gw": s.gws[g], "moves": _moves(s, held, w.squad, g), "free": w.free_before, "hit": w.hits * HIT_COST, "bank": w.bank,
                      "points": round(x.points, 1), "gain": round(gain, 1), "captain": s.players[x.captain]["id"]})
        held = w.squad
    return {"weeks": weeks, "net": round(net, 1)}


# ------------------------------------------------------------------ chips
def chip_advice(s: Snapshot, team: Team, squads: list[np.ndarray], budget: float, plan: list[PlanWeek] | None = None) -> tuple[list[dict[str, Any]], np.ndarray | None]:
    """Projected gain of each remaining chip in each gameweek, and when to use it."""
    active = [c for c in team.chips if c["from"] <= s.gws[-1]]
    teams = [lineup(squads[g], s.xp[:, g], s.pos) for g in range(len(s.gws))]
    now = np.array([t.points + t.cover for t in teams])
    names = {c["name"] for c in active}
    wild = None
    wild_gain = np.zeros(len(s.gws))
    if "wildcard" in names:
        wild = best_squad(s.xp, s.pos, s.team, s.price, s.allowed, budget)
        if wild is not None:
            wild_gain = squad_points(wild, s.xp, s.pos) - now
    hit_gain = {}
    if "freehit" in names:
        usable = {g for c in active if c["name"] == "freehit" for g in range(len(s.gws)) if c["from"] <= s.gws[g] <= c["until"]}
        for g in usable:
            one = best_squad(s.xp[:, [g]], s.pos, s.team, s.price, s.allowed, budget, bench_weight=0.02)
            hit_gain[g] = 0.0 if one is None else float(squad_points(one, s.xp[:, [g]], s.pos)[0] - now[g])

    def free_hit_cost(g: int) -> float:
        """A Free Hit week earns no free transfer and pushes back any moves planned around it."""
        if not plan:
            return FREE_VALUE
        cost = FREE_VALUE if plan[g].free_before < MAX_FREE else 0.0
        if plan[g].ins:
            cost += 2.0
        if g + 1 < len(plan) and len(plan[g + 1].ins) > plan[g].free_before:
            cost += HIT_COST
        return cost

    def gain(name: str, g: int) -> float:
        if name == "3xc":
            return float(s.xp[teams[g].captain, g])
        if name == "bboost":
            return teams[g].bench_points - teams[g].cover
        if name == "freehit":
            return hit_gain.get(g, 0.0) - free_hit_cost(g)
        return float(wild_gain[g:].sum())

    out, seen = [], set()
    for c in active:
        if c["name"] in seen:             # the second-half copy is only relevant once the first is gone
            out.append({**c, "weeks": [], "advice": "later", "play_gw": None, "gain": None, "note": f"Opens in GW{c['from']}."})
            continue
        seen.add(c["name"])
        weeks = [{"gw": gw, "gain": round(max(0.0, gain(c["name"], g)), 1)} for g, gw in enumerate(s.gws) if c["from"] <= gw <= c["until"]]
        out.append({**c, "weeks": weeks, "advice": "hold", "play_gw": None, "gain": None, "note": ""})

    # Chips that expire inside the horizon: find the best one-per-gameweek schedule.
    expiring = [c for c in out if c["weeks"] and c["until"] <= s.gws[-1]]
    best, plan = -1.0, None
    for combo in itertools.product(*[[None, *c["weeks"]] for c in expiring]):
        gws = [w["gw"] for w in combo if w]
        if len(gws) == len(set(gws)) and (total := sum(w["gain"] for w in combo if w)) > best:
            best, plan = total, combo
    for c, w in zip(expiring, plan or ()):
        if w and w["gain"] >= 1:
            c.update(advice="play" if w["gw"] == s.gws[0] else "plan", play_gw=w["gw"], gain=w["gain"], note=f"Expires after GW{c['until']}. GW{w['gw']} is its best slot, worth about {w['gain']:.0f} points." + (" Until then it doubles as injury cover." if w["gw"] > s.gws[0] else ""))
        elif max(x["gain"] for x in c["weeks"]) < 1:
            c.update(note=f"No week shows a clear gain. Keep it as injury cover, but it expires after GW{c['until']}.")
        else:
            c.update(note=f"Expires after GW{c['until']}, but only one chip can be used per gameweek and the others are worth more.")
    for c in out:
        if c in expiring or not c["weeks"]:
            continue
        top = max(c["weeks"], key=lambda w: w["gain"])
        c.update(gain=top["gain"])
        if top["gain"] >= CHIP_BAR[c["name"]]:
            c.update(advice="play" if top["gw"] == s.gws[0] else "plan", play_gw=top["gw"], note=f"GW{top['gw']} looks strong, worth about {top['gain']:.0f} points.")
        else:
            c.update(note=f"Best in view is GW{top['gw']} (+{top['gain']:.0f}). Hold for a double gameweek or a better spot before GW{c['until']}.")
    # Never tell someone to play two chips in the same gameweek.
    for gw in s.gws:
        clash = sorted((c for c in out if c["play_gw"] == gw), key=lambda c: (c not in expiring, -(c["gain"] or 0)))
        for c in clash[1:]:
            c.update(advice="hold", play_gw=None, note=f"Also suits GW{gw}, but {clash[0]['label']} is the better use of that week.")
    return out, wild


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


def advise(entry_id: int, made: list[dict[str, Any]], bank: float | None, free: int | None, league_id: int | None, stance: str) -> dict[str, Any]:
    s = service.snapshot()
    team = apply_edits(s, load_team(s, entry_id), made, bank, free)
    league, tilt = (None, np.ones(len(s.players))) if league_id is None else rivals_view(s, team, league_id, stance)
    owned = np.array([s.index[p] for p in team.squad])
    budget = team.bank + sum(team.sell.values())
    with _solver:
        options, alternatives, after, plan = transfer_options(s, team, tilt)
        chosen = next(o for o in options if o["recommended"])
        chips, wild = chip_advice(s, team, [w.squad for w in plan] if plan else [after] * len(s.gws), budget, plan)
    outlook = plan_view(s, team, plan) if plan else None
    value = s.xp[:, 0] * tilt
    before_view, after_view = _lineup_view(s, owned, value), _lineup_view(s, after, value)

    ids = {int(i) for i in owned} | {int(i) for i in after} | {s.index[p["element"]] for p in team.picks if p["element"] in s.index}
    for o in (*options, *alternatives):
        ids |= {s.index[m["in"]] for m in o["moves"]}
    for w in outlook["weeks"] if outlook else ():
        ids |= {s.index[x] for m in w["moves"] for x in (m["in"], m["out"])} | {s.index[w["captain"]]}
    wildcard = None
    if wild is not None and any(c["name"] == "wildcard" and c["weeks"] for c in chips):
        ids |= {int(i) for i in wild}
        wildcard = {"squad": [s.players[i]["id"] for i in sorted(wild, key=lambda i: (s.pos[i], -s.xp[i].sum()))], "cost": round(float(s.price[wild].sum()), 1)}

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
        "bank": team.bank, "free_transfers": team.free_transfers, "pending": team.pending, "pending_hit": team.hits_taken * HIT_COST, "budget": round(budget, 1),
        "plan": outlook, "options": options, "alternatives": alternatives, "recommended": chosen["transfers"],
        "lineup_now": before_view, "lineup": after_view, "chips": chips, "wildcard": wildcard, "alerts": alerts, "league": league,
        "players": {str(s.players[i]["id"]): service.player_view(s, i) for i in ids},
        "rules": {"hit_margin": HIT_MARGIN, "free_value": FREE_VALUE},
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
