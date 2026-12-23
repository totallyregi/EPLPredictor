"""Fantasy Premier League endpoints."""

from __future__ import annotations

import logging
import threading
import time
from typing import Any, Callable, Literal

from fastapi import APIRouter, HTTPException, Path
from pydantic import BaseModel, Field

from ...fpl.advice import advise, build_squad
from ...fpl.client import FplError
from ...fpl.service import service

router = APIRouter(prefix="/fpl")
log = logging.getLogger("epl.fpl")

_answers: dict[str, tuple[float, dict[str, Any]]] = {}
ANSWER_SECONDS = 300
_busy: dict[str, threading.Lock] = {}


class Move(BaseModel):
    out: int
    in_: int = Field(alias="in")
    sold: float | None = Field(default=None, ge=3, le=20)
    paid: float | None = Field(default=None, ge=3, le=20)


class SquadRequest(BaseModel):
    budget: float = Field(default=100, ge=70, le=130)
    weeks: int = Field(default=5, ge=1, le=5)
    locked: list[int] = Field(default_factory=list, max_length=15)
    banned: list[int] = Field(default_factory=list, max_length=50)


class AdviceRequest(BaseModel):
    entry_id: int = Field(gt=0)
    made: list[Move] = Field(default_factory=list, max_length=15)
    bank: float | None = Field(default=None, ge=0, le=100)
    free_transfers: int | None = Field(default=None, ge=0, le=5)
    league_id: int | None = Field(default=None, gt=0)
    stance: Literal["auto", "chase", "protect"] = "auto"
    chips: list[Literal["wildcard", "freehit", "bboost", "3xc"]] | None = Field(default=None, max_length=4)


def _run(fn: Callable[[], dict[str, Any]]) -> dict[str, Any]:
    try:
        return fn()
    except FplError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Unknown player.") from exc
    except RuntimeError as exc:
        log.exception("FPL request failed")
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/overview")
def overview() -> dict[str, Any]:
    """Projected points for every relevant player over the next five gameweeks."""
    return _run(service.overview)


@router.get("/player/{player_id}")
def player(player_id: int = Path(gt=0)) -> dict[str, Any]:
    """Match-by-match points this season and totals for past seasons."""
    return _run(lambda: service.player_history(player_id))


@router.get("/accuracy")
def accuracy() -> dict[str, Any]:
    """How the projections would have done this season, using only data available at the time."""
    return _run(service.accuracy)


def _cached(key: str, fn: Callable[[], dict[str, Any]]) -> dict[str, Any]:
    """Remember answers briefly. If a slow request is retried, the retry waits for the first instead of starting again."""
    lock = _busy.setdefault(key, threading.Lock())
    with lock:
        hit = _answers.get(key)
        if hit and time.time() - hit[0] < ANSWER_SECONDS:
            return hit[1]
        result = _run(fn)
        if len(_answers) > 100:
            _answers.clear()
            _busy.clear()
        _answers[key] = (time.time(), result)
        return result


@router.post("/advice")
def advice(req: AdviceRequest) -> dict[str, Any]:
    """Squad tracker plus transfer, captain, line-up and chip recommendations."""
    made = [{"out": m.out, "in": m.in_, "sold": m.sold, "paid": m.paid} for m in req.made]
    return _cached(req.model_dump_json(), lambda: advise(req.entry_id, made, req.bank, req.free_transfers, req.league_id, req.stance, req.chips))


@router.post("/squad")
def squad(req: SquadRequest) -> dict[str, Any]:
    """Best possible squad for a budget, for Wildcards, Free Hits and new teams."""
    return _cached("squad" + req.model_dump_json(), lambda: build_squad(req.budget, req.weeks, req.locked, req.banned))
