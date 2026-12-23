"""Rebuild a manager's current squad, money and free transfers from public FPL data."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .client import FplError, client
from .service import Snapshot

MAX_FREE = 5
CHIP_LABELS = {"wildcard": "Wildcard", "freehit": "Free Hit", "bboost": "Bench Boost", "3xc": "Triple Captain"}


@dataclass
class Team:
    entry: dict[str, Any]
    history: dict[str, Any]
    picks: list[dict[str, Any]]            # what counted in the latest gameweek
    squad: list[int]                       # FPL ids held going into the next gameweek
    sell: dict[int, float]                 # selling price in £m
    bank: float
    free_transfers: int
    chips: list[dict[str, Any]]
    pending: list[dict[str, int]] = field(default_factory=list)
    hits_taken: int = 0
    lineup: dict[str, Any] | None = None   # the team as last picked, before any auto-subs


def free_transfers(history: dict[str, Any]) -> int:
    """One per gameweek, up to five banked. A Wildcard or Free Hit week leaves the total unchanged."""
    chips = {c["event"]: c["name"] for c in history["chips"]}
    free = 1
    for week in history["current"][1:]:
        if chips.get(week["event"]) not in ("wildcard", "freehit"):
            free = min(MAX_FREE, max(0, free - week["event_transfers"]) + 1)
    return free


def selling_price(bought: int, now: int) -> int:
    """You keep half of any rise (rounded down to 0.1) and take all of any fall. Prices in tenths."""
    return bought + (now - bought) // 2 if now > bought else now


def purchase_prices(squad: list[int], transfers: list[dict[str, Any]], free_hits: set[int], started: int, s: Snapshot) -> dict[int, int]:
    bought: dict[int, int] = {}
    for t in sorted(transfers, key=lambda t: t["time"]):
        if t["event"] not in free_hits:            # Free Hit signings are handed back
            bought[t["element_in"]] = t["element_in_cost"]
    originals = [p for p in squad if p not in bought]
    for p in originals:
        raw = s.players[s.index[p]]
        bought[p] = raw["now_cost"] - raw["cost_change_start"]
    if started > 1:                                # joined late: use the price in their first gameweek
        for p, data in zip(originals, client.get_many([f"element-summary/{p}/" for p in originals], ttl=6 * 3600)):
            first = next((h["value"] for h in (data or {}).get("history", []) if h["round"] >= started), None)
            if first:
                bought[p] = first
    return bought


def available_chips(s: Snapshot, used: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for c in s.chips:
        if c["stop_event"] < s.gws[0] or c["name"] not in CHIP_LABELS:
            continue
        if any(u["name"] == c["name"] and c["start_event"] <= u["event"] <= c["stop_event"] for u in used):
            continue
        out.append({"name": c["name"], "label": CHIP_LABELS[c["name"]], "from": c["start_event"], "until": c["stop_event"]})
    return out


def picked_lineup(held: dict[str, Any]) -> dict[str, Any] | None:
    """The starting XI, bench order and captains as the manager set them.

    FPL swaps players around after automatic substitutions, but the next gameweek starts from
    the original line-up, so those swaps are reversed here.
    """
    place = {p["element"]: p["position"] for p in held["picks"]}
    for sub in reversed(held.get("automatic_subs") or []):
        a, b = sub["element_in"], sub["element_out"]
        if a in place and b in place:
            place[a], place[b] = place[b], place[a]
    order = sorted(place, key=place.get)  # type: ignore[arg-type]
    captain = next((p["element"] for p in held["picks"] if p["is_captain"]), None)
    vice = next((p["element"] for p in held["picks"] if p["is_vice_captain"]), None)
    if len(order) != 15 or captain is None or vice is None:
        return None
    return {"starters": order[:11], "bench": order[11:], "captain": captain, "vice": vice}


def load_team(s: Snapshot, entry_id: int) -> Team:
    entry = client.get(f"entry/{entry_id}/", ttl=300)
    history = client.get(f"entry/{entry_id}/history/", ttl=300)
    if not history["current"] or not s.current_gw:
        raise FplError("This team has not played a gameweek yet, so there is no public squad to load.", 404)
    transfers = client.get(f"entry/{entry_id}/transfers/", ttl=300)
    free_hits = {c["event"] for c in history["chips"] if c["name"] == "freehit"}
    latest = history["current"][-1]["event"]
    shown = client.get(f"entry/{entry_id}/event/{latest}/picks/", ttl=300)
    held = shown
    if latest in free_hits:
        # The Free Hit squad disappears, so go back to the last ordinary one.
        prior = [w["event"] for w in history["current"] if w["event"] not in free_hits]
        if prior:
            held = client.get(f"entry/{entry_id}/event/{prior[-1]}/picks/", ttl=3600)
    squad = [p["element"] for p in held["picks"] if p["element"] in s.index]
    if len(squad) != 15:
        raise FplError("FPL returned an incomplete squad for this team. Try again after the deadline has been processed.", 503)
    bought = purchase_prices(squad, transfers, free_hits, entry.get("started_event") or 1, s)
    return Team(
        entry=entry, history=history, picks=shown["picks"], squad=squad,
        sell={p: selling_price(bought[p], s.players[s.index[p]]["now_cost"]) / 10 for p in squad},
        bank=held["entry_history"]["bank"] / 10, free_transfers=free_transfers(history), chips=available_chips(s, history["chips"]), lineup=picked_lineup(held),
    )


def apply_edits(s: Snapshot, team: Team, made: list[dict[str, Any]], bank: float | None, free: int | None) -> Team:
    """Apply transfers the manager has already made this week, plus any manual corrections."""
    for move in made:
        out, new = move["out"], move["in"]
        if out not in team.squad:
            raise FplError("One of the transfers you entered removes a player who isn't in your squad.", 400)
        if new not in s.index or new in team.squad:
            raise FplError("One of the transfers you entered adds a player you already own or who doesn't exist.", 400)
        a, b = s.players[s.index[out]], s.players[s.index[new]]
        if a["element_type"] != b["element_type"]:
            raise FplError(f"{a['web_name']} and {b['web_name']} play in different positions.", 400)
        team.squad[team.squad.index(out)] = new
        paid = round((move.get("paid") or b["now_cost"] / 10) * 10)
        sold = team.sell.pop(out)
        team.bank += (move.get("sold") or sold) - paid / 10
        team.sell[new] = selling_price(paid, b["now_cost"]) / 10
    clubs: dict[int, int] = {}
    for p in team.squad:
        club = s.players[s.index[p]]["team"]
        clubs[club] = clubs.get(club, 0) + 1
    if made and max(clubs.values()) > 3:
        raise FplError("Those transfers leave you with more than three players from one club.", 400)
    team.hits_taken = max(0, len(made) - team.free_transfers)
    team.free_transfers = max(0, team.free_transfers - len(made))
    team.pending = made
    if bank is not None:
        team.bank = bank
    if free is not None:
        team.free_transfers = free
    team.bank = round(team.bank, 1)
    if team.bank < -0.01:
        raise FplError(f"Those transfers cost £{-team.bank:.1f}m more than you have. If that's wrong, set your bank by hand.", 400)
    return team
