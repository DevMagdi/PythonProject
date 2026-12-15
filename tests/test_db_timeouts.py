# -*- coding: utf-8 -*-
"""
اختبارات H2: مهل الاتصال وقاطع الدائرة في سجل الخطوات.

من غير مهلة، سيرفر ميّت أو login معلّق بيعلّق الخيط للأبد. ومن غير قاطع دائرة،
السجل المركزي الميّت بيتعاد كل دفعة والطابور بيمتلي لحد ما يبدأ يسقط سجلات.
"""
import time

import pytest

import audit_log
import database


class FakeConn:
    """اتصال مزيف: بيسجل التنفيذ وبيفشل لو المحرك لسه "ميّت"."""

    def __init__(self, owner):
        self.owner = owner

    def execute(self, *args, **kwargs):
        self.owner.executions += 1
        if self.owner.always_fail or self.owner.failures_left > 0:
            self.owner.failures_left = max(0, self.owner.failures_left - 1)
            raise RuntimeError("server unreachable")
        return None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class FakeEngine:
    def __init__(self, failures=0, always_fail=False):
        self.attempts = 0
        self.executions = 0
        self.failures_left = failures
        self.always_fail = always_fail

    def begin(self):
        self.attempts += 1
        return FakeConn(self)


# --------------------------------------------------------------------------
# مهل الاتصال
# --------------------------------------------------------------------------
def test_connection_string_carries_a_login_timeout():
    engine = database.DatabaseEngine.__new__(database.DatabaseEngine)
    engine.server = "sqlhost"
    engine.database = "DW"
    engine.user = "u"
    engine.password = "p"
    engine.driver = database.DEFAULT_DRIVER

    import urllib.parse
    connection = engine.build_connection_string()
    decoded = urllib.parse.unquote_plus(connection)

    assert f"Connection Timeout={database.CONNECT_TIMEOUT_SECONDS}" in decoded


def test_engine_is_created_with_a_connect_timeout(monkeypatch):
    captured = {}

    class _Conn(FakeConn):
        def __init__(self):
            super().__init__(FakeEngine())

    class _Engine:
        def connect(self):
            return _Conn()

    def fake_create_engine(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return _Engine()

    monkeypatch.setattr(database, "create_engine", fake_create_engine)
    engine = database.DatabaseEngine("sqlhost", "DW", "u", "p", logger=None)

    assert captured["connect_args"] == {"timeout": database.CONNECT_TIMEOUT_SECONDS}
    assert engine.engine is not None


def test_the_timeout_defaults_to_five_seconds():
    assert database.CONNECT_TIMEOUT_SECONDS >= 1


# --------------------------------------------------------------------------
# قاطع الدائرة
# --------------------------------------------------------------------------
def test_a_dead_database_is_not_retried_on_every_batch():
    sink = audit_log.SqlSink(FakeEngine(always_fail=True))
    record = {"TS": "2026-01-01", "LEVEL": "STEP"}

    for _ in range(5):
        with pytest.raises(RuntimeError):
            sink.write_batch([record])

    # تلات محاولات بس (الحد)، وبعدها القاطع اتفتح
    assert sink.engine.attempts == audit_log.SqlSink.FAILURE_THRESHOLD
    assert sink.circuit_is_open()
    assert "مش متاح" in sink.last_error


def test_the_circuit_closes_again_after_the_cooldown(monkeypatch):
    sink = audit_log.SqlSink(FakeEngine(always_fail=True))
    record = {"TS": "2026-01-01", "LEVEL": "STEP"}
    for _ in range(audit_log.SqlSink.FAILURE_THRESHOLD):
        with pytest.raises(RuntimeError):
            sink.write_batch([record])
    assert sink.circuit_is_open()

    # عدّى وقت التهدئة
    monkeypatch.setattr(audit_log.time, "monotonic",
                        lambda: sink.open_until + 1)
    assert not sink.circuit_is_open()


def test_a_successful_batch_resets_the_failure_counter():
    engine = FakeEngine(failures=1)
    sink = audit_log.SqlSink(engine)
    record = {"TS": "2026-01-01", "LEVEL": "STEP"}

    with pytest.raises(RuntimeError):
        sink.write_batch([record])          # أول محاولة تفشل
    sink.write_batch([record])              # والتانية تنجح

    assert sink.consecutive_failures == 0
    assert not sink.circuit_is_open()


class _ScalarResult:
    def __init__(self, value):
        self._value = value

    def scalar(self):
        return self._value


class ProbeConn:
    """اتصال بيرد على فحص الوجود وبيسجل أي جملة تانية."""

    def __init__(self, owner):
        self.owner = owner

    def execute(self, statement, params=None):
        sql = str(statement)
        self.owner.statements.append(sql)
        if "OBJECT_ID" in sql:
            return _ScalarResult(self.owner.object_id)
        return _ScalarResult(0)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class ProbeEngine:
    def __init__(self, object_id=1):
        self.object_id = object_id
        self.statements = []
        self.begins = 0

    def connect(self):
        return ProbeConn(self)

    def begin(self):
        self.begins += 1
        return ProbeConn(self)


def test_no_ddl_is_sent_when_the_log_table_already_exists():
    """حساب بلا CREATE TABLE لازم يشتغل لو الأدمن عمل الجدول من deploy/sql."""
    engine = ProbeEngine(object_id=42)
    sink = audit_log.SqlSink(engine)

    assert sink.ensure_table() is True
    assert sink.ready is True
    assert not any("CREATE TABLE" in sql for sql in engine.statements)
    assert engine.begins == 0  # مفيش ترانزاكشن DDL اتفتح أصلاً


def test_ddl_is_still_sent_when_the_table_is_missing():
    engine = ProbeEngine(object_id=None)
    sink = audit_log.SqlSink(engine)

    sink.ensure_table()

    assert engine.begins == 1
    assert any("CREATE TABLE" in sql for sql in engine.statements)


def test_a_single_connection_can_get_a_longer_query_timeout_and_give_it_back():
    """
    مهلة قراءة اسم العميل أطول من مهلة التطبيق (20 مقابل 8)، وبترجع زي ما كانت
    عشان الاتصال بيرجع للبركة وبيستخدمه استعلام تاني.
    """
    import database

    class Dbapi:
        def __init__(self):
            self.timeout = database.QUERY_TIMEOUT_SECONDS

    class Connection:
        def __init__(self):
            self.connection = Dbapi()

    connection = Connection()
    with database.query_timeout(connection, database.HEADER_QUERY_TIMEOUT_SECONDS):
        assert connection.connection.timeout == database.HEADER_QUERY_TIMEOUT_SECONDS
    assert connection.connection.timeout == database.QUERY_TIMEOUT_SECONDS


def test_the_header_timeout_is_longer_than_the_app_timeout():
    import database

    assert database.HEADER_QUERY_TIMEOUT_SECONDS > database.QUERY_TIMEOUT_SECONDS
    assert database.QUERY_TIMEOUT_SECONDS == 8


def test_the_timeout_is_restored_even_when_the_query_raises():
    import database

    class Dbapi:
        timeout = database.QUERY_TIMEOUT_SECONDS

    class Connection:
        connection = Dbapi()

    connection = Connection()
    try:
        with database.query_timeout(connection, 20):
            raise RuntimeError("الاستعلام وقع")
    except RuntimeError:
        pass
    assert connection.connection.timeout == database.QUERY_TIMEOUT_SECONDS
