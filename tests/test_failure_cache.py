# -*- coding: utf-8 -*-
"""
فشل الاتصال بيتكاش: الشاشات ماتدفعش مهلة الاتصال من أول وجديد كل مرة.
"""
import database


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def test_a_recent_failure_is_returned_without_reconnecting():
    clock = FakeClock()
    cache = database.FailureCache(ttl_seconds=20, clock=clock)
    cache.remember(("srv", "db", "u", "p"), "الاتصال فشل")

    assert cache.failure(("srv", "db", "u", "p")) == "الاتصال فشل"


def test_the_failure_expires_so_the_user_can_try_again():
    clock = FakeClock()
    cache = database.FailureCache(ttl_seconds=20, clock=clock)
    cache.remember(("srv", "db", "u", "p"), "الاتصال فشل")

    clock.now += 19
    assert cache.failure(("srv", "db", "u", "p")) is not None
    clock.now += 2
    assert cache.failure(("srv", "db", "u", "p")) is None


def test_changing_the_settings_bypasses_the_cache():
    clock = FakeClock()
    cache = database.FailureCache(ttl_seconds=20, clock=clock)
    cache.remember(("srv", "db", "u", "p"), "الاتصال فشل")

    assert cache.failure(("other", "db", "u", "p")) is None


def test_a_success_clears_the_cache():
    clock = FakeClock()
    cache = database.FailureCache(ttl_seconds=20, clock=clock)
    cache.remember(("srv", "db", "u", "p"), "الاتصال فشل")
    cache.clear()

    assert cache.failure(("srv", "db", "u", "p")) is None


def test_an_empty_cache_returns_nothing():
    assert database.FailureCache().failure(("srv", "db", "u", "p")) is None


def test_the_connection_helper_uses_the_cache():
    """الملف نفسه: لازم الكاش يتقرا قبل بناء محرك جديد."""
    import io
    import os
    import re

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    source = io.open(os.path.join(root, "gui", "main_window.py"), encoding="utf-8").read()
    assert "FailureCache()" in source
    assert re.search(r"recent_failure = failure_cache\.failure\(key\)", source)
    assert "failure_cache.remember(key, self._db_last_error)" in source
    assert source.index("recent_failure = failure_cache.failure(key)") < source.index("db_instance = DatabaseEngine(")
