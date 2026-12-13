# -*- coding: utf-8 -*-
"""
مهل الاستعلام والقفل على الاتصال.

قبل كده كان فيه مهلة تسجيل الدخول بس. استعلام واحد على جدول كبير كان ممكن
يمسك خيط السيتركس بلا نهاية، ومفيش LOCK_TIMEOUT فاستعلام يستنى قفل حد تاني
بلا حد.
"""
import ast
import io
import os

import database


class FakeCursor:
    def __init__(self):
        self.statements = []
        self.closed = False

    def execute(self, sql):
        self.statements.append(sql)

    def close(self):
        self.closed = True


class FakeConnection:
    def __init__(self, timeout_works=True):
        self.cursor_obj = FakeCursor()
        self.timeout = None
        self._timeout_works = timeout_works

    def cursor(self):
        return self.cursor_obj

    def __setattr__(self, name, value):
        if name == "timeout" and not getattr(self, "_timeout_works", True):
            raise AttributeError("timeout مش مدعوم")
        object.__setattr__(self, name, value)


def test_it_sets_the_lock_timeout_on_the_connection():
    conn = FakeConnection()
    applied = database.apply_statement_timeouts(conn, lock_timeout_ms=7000, query_timeout_seconds=45)
    assert conn.cursor_obj.statements == ["SET LOCK_TIMEOUT 7000"]
    assert applied["lock_timeout_ms"] == 7000


def test_it_sets_the_statement_timeout():
    conn = FakeConnection()
    database.apply_statement_timeouts(conn, query_timeout_seconds=45)
    assert conn.timeout == 45


def test_a_driver_without_timeout_support_does_not_break_the_connection():
    conn = FakeConnection(timeout_works=False)
    applied = database.apply_statement_timeouts(conn, lock_timeout_ms=1000, query_timeout_seconds=30)
    assert applied["lock_timeout_ms"] == 1000
    assert "query_timeout_error" in applied


def test_the_defaults_are_sane():
    assert database.QUERY_TIMEOUT_SECONDS >= 5
    assert database.LOCK_TIMEOUT_MS >= 1000


def test_the_engine_attaches_the_timeouts_on_every_connection():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    source = io.open(os.path.join(root, "database.py"), encoding="utf-8").read()
    tree = ast.parse(source)
    engine_init = next((n for n in ast.walk(tree)
                        if isinstance(n, ast.FunctionDef) and n.name == "_create_engine"), None)
    assert engine_init is not None
    names = {n.attr for n in ast.walk(engine_init) if isinstance(n, ast.Attribute)}
    assert "listen" in names, "مفيش ربط لمهل الاستعلام على المحرك"
    assert "apply_statement_timeouts" in source
