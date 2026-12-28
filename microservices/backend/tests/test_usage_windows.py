"""When a rolling limit is reached, and when it frees up again."""

from __future__ import annotations

import datetime as dt

import pytest

from app.config.settings import Settings
from app.services.budget import _wait, _window

NOW = dt.datetime(2026, 1, 8, 12, 0, tzinfo=dt.UTC)


def _ago(tokens: int, **ago) -> tuple[dt.datetime, int]:
    return NOW - dt.timedelta(**ago), tokens


def test_old_use_stops_counting():
    use = [_ago(500, hours=5, minutes=5), _ago(300, hours=4)]
    window = _window("5h", use, 400, NOW)
    assert (window.used, window.exhausted) == (300, False)
    assert _window("24h", use, 1000, NOW).used == 800


def test_frees_up_when_enough_has_left_the_window():
    use = [_ago(10, hours=4), _ago(500, hours=3), _ago(500, hours=1)]
    # 1010 used of 600: the first two have to leave, not only the oldest
    window = _window("5h", use, 600, NOW)
    assert window.frees_at == NOW + dt.timedelta(hours=2, minutes=5)


def test_zero_is_no_limit():
    assert not _window("7d", [_ago(10**12, hours=1)], 0, NOW).exhausted


@pytest.mark.parametrize(
    ("text", "value"),
    [("1M", 10**6), ("1.5m", 1_500_000), ("500k", 500_000), ("0", 0), (" 42 ", 42)],
)
def test_short_numbers(text, value):
    base = {"secret_key": "x" * 32, "database_url": "postgresql+asyncpg://x"}
    assert Settings(**base, usage_limit_5h=text, _env_file=None).usage_limit_5h == value


def test_bad_numbers_stop_the_start():
    base = {"secret_key": "x" * 32, "database_url": "postgresql+asyncpg://x"}
    for text in ("-1", "lots"):
        with pytest.raises(ValueError):
            Settings(**base, usage_limit_5h=text, _env_file=None)


def test_wait_is_readable():
    assert [_wait(s) for s in (5, 61, 3600, 5400, 90000)] == [
        "1 min", "2 min", "1 h", "1 h 30 min", "1 d 1 h"
    ]
