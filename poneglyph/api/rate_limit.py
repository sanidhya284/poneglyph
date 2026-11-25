"""Per-client rate limits for POST /check (P21, ADR 0034).

Two limits, both kept in this process's memory (one API process on one box, ADR 0008):
  - TokenBucketLimiter: a burst of `capacity` requests, refilled at `per_minute`.
  - DailyCounter: at most `limit` requests per UTC day that reach the LLM; resets at
    00:00 UTC, the same day boundary as the neuron quota (poneglyph/llm/budget.py).
Each keeps at most `max_clients` keys and forgets the least recently seen first, so a flood of
addresses can't grow memory without bound. Keys are never logged or stored. The clock is
injected so tests don't sleep.
"""

import math
import threading
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta


@dataclass(frozen=True)
class Decision:
    allowed: bool
    retry_after_seconds: int  # 0 when allowed


@dataclass
class _Bucket:
    tokens: float
    updated: float


class TokenBucketLimiter:
    def __init__(
        self,
        capacity: int,
        per_minute: float,
        max_clients: int,
        clock: Callable[[], float],
    ) -> None:
        self._capacity = capacity
        self._per_second = per_minute / 60
        self._max_clients = max_clients
        self._clock = clock
        self._buckets: OrderedDict[str, _Bucket] = OrderedDict()
        self._lock = threading.Lock()

    def take(self, key: str) -> Decision:
        """Spend one token for `key` if it has one."""
        with self._lock:
            now = self._clock()
            bucket = self._buckets.pop(key, None)
            if bucket is None:
                bucket = _Bucket(tokens=float(self._capacity), updated=now)
            elapsed = max(0.0, now - bucket.updated)
            bucket.tokens = min(float(self._capacity), bucket.tokens + elapsed * self._per_second)
            bucket.updated = now
            self._buckets[key] = bucket  # most recently seen goes last
            while len(self._buckets) > self._max_clients:
                self._buckets.popitem(last=False)
            if bucket.tokens >= 1:
                bucket.tokens -= 1
                return Decision(True, 0)
            wait = (1 - bucket.tokens) / self._per_second
            return Decision(False, max(1, math.ceil(wait)))

    def __len__(self) -> int:
        return len(self._buckets)


def seconds_until_utc_midnight(now: datetime) -> int:
    utc = now.astimezone(UTC)
    midnight = utc.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    return max(1, math.ceil((midnight - utc).total_seconds()))


class DailyCounter:
    def __init__(self, limit: int, max_clients: int, clock: Callable[[], datetime]) -> None:
        self._limit = limit
        self._max_clients = max_clients
        self._clock = clock
        self._counts: OrderedDict[str, tuple[date, int]] = OrderedDict()
        self._lock = threading.Lock()

    def take(self, key: str) -> Decision:
        """Count one LLM-reaching request for `key` today (UTC), if under the limit."""
        with self._lock:
            now = self._clock()
            today = now.astimezone(UTC).date()
            day, count = self._counts.pop(key, (today, 0))
            if day != today:
                count = 0
            if count >= self._limit:
                self._counts[key] = (today, count)
                return Decision(False, seconds_until_utc_midnight(now))
            self._counts[key] = (today, count + 1)
            while len(self._counts) > self._max_clients:
                self._counts.popitem(last=False)
            return Decision(True, 0)

    def __len__(self) -> int:
        return len(self._counts)
