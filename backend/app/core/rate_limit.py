"""In-memory sliding-window rate limiting.

Deliberately process-local. The app runs a single uvicorn worker and every
test suite gets its own process, so a dict keyed by string is both sufficient
and the only option that needs no new dependency. If the deployment ever moves
to several workers this has to become a shared store (Redis, or a Postgres
counter) *before* the limits are relied on - two workers each allowing ten
attempts is twenty.
"""

from __future__ import annotations

from collections import deque
from threading import Lock
from time import monotonic

from fastapi import Request

from app.core.config import settings

# A key space larger than this means someone is spraying distinct keys (many
# usernames, or many source addresses) purely to grow the table. Drop it all
# rather than let memory become the denial of service.
MAX_KEYS = 10_000


class SlidingWindowCounter:
    """Counts events per key over a rolling window."""

    def __init__(self, max_events: int, window_seconds: float) -> None:
        self.max_events = max_events
        self.window_seconds = window_seconds
        self._events: dict[str, deque[float]] = {}
        self._lock = Lock()

    def _live(self, key: str, now: float) -> deque[float] | None:
        """The key's events still inside the window, pruning the stale ones."""
        hits = self._events.get(key)
        if hits is None:
            return None
        cutoff = now - self.window_seconds
        while hits and hits[0] <= cutoff:
            hits.popleft()
        if not hits:
            # Finished with this key; forget it instead of accumulating.
            del self._events[key]
            return None
        return hits

    def blocked(self, key: str) -> bool:
        """True once the key has spent its budget for this window."""
        with self._lock:
            hits = self._live(key, monotonic())
            return hits is not None and len(hits) >= self.max_events

    def record(self, key: str) -> None:
        with self._lock:
            now = monotonic()
            if len(self._events) >= MAX_KEYS and key not in self._events:
                self._events.clear()
            hits = self._live(key, now)
            if hits is None:
                hits = self._events.setdefault(key, deque())
            hits.append(now)

    def clear(self, key: str) -> None:
        """Forget a key - used when the thing being counted stops failing."""
        with self._lock:
            self._events.pop(key, None)

    def reset(self) -> None:
        """Forget everything. Diagnostics and tests; nothing user-facing."""
        with self._lock:
            self._events.clear()


def client_ip(request: Request) -> str:
    """The caller's source address.

    Behind a reverse proxy every request arrives from the proxy itself, so the
    real client only exists in `X-Forwarded-For` - but that header is honoured
    only when `TRUST_FORWARDED_FOR` is on. Trusting it unconditionally would
    let a direct client name any address it liked and walk past a per-IP
    limit, which is worse than the limit being wrong in the first place.
    """
    if settings.TRUST_FORWARDED_FOR:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


# Login failures, two ways round: per account (stops one password being
# guessed) and per source address (stops one attacker spreading attempts over
# many usernames). Successful sign-ins clear both.
login_failures = SlidingWindowCounter(
    max_events=settings.LOGIN_MAX_FAILURES,
    window_seconds=settings.LOGIN_FAILURE_WINDOW_SECONDS,
)
login_failures_per_ip = SlidingWindowCounter(
    max_events=settings.LOGIN_MAX_FAILURES_PER_IP,
    window_seconds=settings.LOGIN_FAILURE_WINDOW_SECONDS,
)
