"""Small cached client for the public (no login) FPL API."""

from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import requests

BASE = "https://fantasy.premierleague.com/api/"
TIMEOUT = 20
MAX_ENTRIES = 600


class FplError(RuntimeError):
    def __init__(self, message: str, status: int = 503) -> None:
        super().__init__(message)
        self.status = status


class FplClient:
    def __init__(self) -> None:
        self._session = requests.Session()
        self._session.headers["User-Agent"] = "Mozilla/5.0 (compatible; fpl-projections)"
        self._cache: dict[str, tuple[float, Any]] = {}
        self._lock = threading.Lock()

    def get(self, path: str, ttl: float = 600) -> Any:
        """GET with a TTL cache. Falls back to a stale copy if FPL is down."""
        hit = self._cache.get(path)
        if hit and time.time() - hit[0] < ttl:
            return hit[1]
        try:
            res = self._session.get(BASE + path, timeout=TIMEOUT)
            if res.status_code == 404:
                raise FplError("Not found on FPL. Check the ID.", 404)
            res.raise_for_status()
            data = res.json()
        except FplError:
            raise
        except (requests.RequestException, ValueError) as exc:
            if hit:
                return hit[1]
            raise FplError("The FPL site is not responding. It goes offline briefly around each deadline.") from exc
        with self._lock:
            if len(self._cache) >= MAX_ENTRIES:
                for key in sorted(self._cache, key=lambda k: self._cache[k][0])[: MAX_ENTRIES // 4]:
                    del self._cache[key]
            self._cache[path] = (time.time(), data)
        return data

    def get_many(self, paths: list[str], ttl: float = 600) -> list[Any]:
        """Fetch in parallel; individual failures come back as None."""

        def one(path: str) -> Any:
            try:
                return self.get(path, ttl)
            except FplError:
                return None

        with ThreadPoolExecutor(max_workers=6) as pool:
            return list(pool.map(one, paths))


client = FplClient()
