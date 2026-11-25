"""Rate limiters (P21): a fake clock, no sleeping."""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from poneglyph.api.rate_limit import DailyCounter, TokenBucketLimiter


class Clock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


def test_burst_then_refusal_then_refill() -> None:
    clock = Clock()
    limiter = TokenBucketLimiter(capacity=5, per_minute=6, max_clients=100, clock=clock)
    assert all(limiter.take("a").allowed for _ in range(5))
    refused = limiter.take("a")
    assert not refused.allowed and refused.retry_after_seconds == 10  # 6/min = 1 per 10 s
    clock.t += 9.9
    assert not limiter.take("a").allowed
    clock.t += 0.2
    assert limiter.take("a").allowed
    assert not limiter.take("a").allowed


def test_refill_never_exceeds_capacity() -> None:
    clock = Clock()
    limiter = TokenBucketLimiter(capacity=2, per_minute=6, max_clients=100, clock=clock)
    clock.t += 3600
    assert limiter.take("a").allowed and limiter.take("a").allowed
    assert not limiter.take("a").allowed


def test_keys_are_independent() -> None:
    limiter = TokenBucketLimiter(capacity=1, per_minute=6, max_clients=100, clock=Clock())
    assert limiter.take("a").allowed and not limiter.take("a").allowed
    assert limiter.take("b").allowed


def test_least_recently_seen_key_is_forgotten_first() -> None:
    limiter = TokenBucketLimiter(capacity=1, per_minute=6, max_clients=2, clock=Clock())
    limiter.take("a")
    limiter.take("b")
    limiter.take("a")  # a is now the most recent
    limiter.take("c")  # evicts b
    assert len(limiter) == 2
    assert limiter.take("b").allowed  # b starts fresh
    assert not limiter.take("c").allowed


class DayClock:
    def __init__(self) -> None:
        self.now = datetime(2026, 11, 25, 23, 59, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


def test_daily_counter_refuses_the_26th_and_resets_at_utc_midnight() -> None:
    clock = DayClock()
    counter = DailyCounter(limit=25, max_clients=100, clock=clock)
    assert all(counter.take("a").allowed for _ in range(25))
    refused = counter.take("a")
    assert not refused.allowed and refused.retry_after_seconds == 60
    assert counter.take("b").allowed  # another client is unaffected
    clock.now = datetime(2026, 11, 25, 23, 59, 59, tzinfo=UTC)
    assert not counter.take("a").allowed
    clock.now += timedelta(seconds=1)  # 00:00:00 UTC
    assert counter.take("a").allowed


def test_daily_counter_uses_the_utc_day_for_other_time_zones() -> None:
    clock = DayClock()
    counter = DailyCounter(limit=1, max_clients=100, clock=clock)
    assert counter.take("a").allowed
    # 05:29 on the 26th in India is still 23:59 on the 25th in UTC: the same day.
    clock.now = datetime(2026, 11, 26, 5, 29, 30, tzinfo=ZoneInfo("Asia/Kolkata"))
    assert not counter.take("a").allowed


def test_daily_counter_is_bounded() -> None:
    counter = DailyCounter(limit=1, max_clients=2, clock=DayClock())
    for key in ("a", "b", "c"):
        counter.take(key)
    assert len(counter) == 2
    assert counter.take("a").allowed  # a was forgotten
