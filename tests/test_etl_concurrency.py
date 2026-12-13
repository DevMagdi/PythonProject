# -*- coding: utf-8 -*-
"""اختبارات التشغيل المتزامن للـ ETL (سيتركس: أكتر من مستخدم في نفس الوقت)."""
import contextlib

import pytest

from etl_db import SqlTarget, acquire_app_lock, is_transient_conflict
from etl_logic import staging_table_name


class FakeResult:
    def __init__(self, rowcount=-1, scalar_value=0, rows=None):
        self.rowcount = rowcount
        self._scalar = scalar_value
        self._rows = rows or []

    def scalar(self):
        return self._scalar

    def fetchall(self):
        return self._rows

    def fetchone(self):
        return self._rows[0] if self._rows else None


class FlakyConn:
    def __init__(self, engine):
        self.engine = engine

    def execute(self, statement, params=None):
        self.engine.statements.append((str(statement), params or {}))
        if "INFORMATION_SCHEMA.COLUMNS" in str(statement):
            return FakeResult()
        if "AS offered" in str(statement):
            # عد شكل الدفعة: نفس عدد الصفوف، ومفيش صفوف موجودة من قبل
            return FakeResult(rows=[(self.engine.rowcount, self.engine.rowcount)])
        return FakeResult(rowcount=self.engine.rowcount)


class FlakyEngine:
    """محرك بيرمي خطأ مؤقت عدد محدد من المرات بعدين ينجح."""

    def __init__(self, failures=0, message="deadlock 1205", rowcount=3):
        self.failures = failures
        self.message = message
        self.statements = []
        self.rowcount = rowcount
        self.calls = 0

    @contextlib.contextmanager
    def begin(self):
        self.calls += 1
        if self.failures > 0:
            self.failures -= 1
            raise RuntimeError(self.message)
        yield FlakyConn(self)

    @contextlib.contextmanager
    def connect(self):
        yield FlakyConn(self)


class TestStagingNames:
    def test_two_runs_get_different_staging_tables(self):
        first = staging_table_name("TBL_MOV", "20260101_120000_aaaaaa")
        second = staging_table_name("TBL_MOV", "20260101_120000_bbbbbb")
        assert first != second
        assert first.startswith("STG_TBL_MOV_")
        assert len(first) <= 120


class TestTransientConflicts:
    @pytest.mark.parametrize("message", [
        "Transaction was deadlocked on lock resources (1205)",
        "Lock request time out period exceeded. (1222)",
        "There is already an object named 'TBL_X' in the database. (2714)",
    ])
    def test_known_conflicts(self, message):
        assert is_transient_conflict(RuntimeError(message)) is True

    def test_real_errors_are_not_retried(self):
        assert is_transient_conflict(RuntimeError("Invalid column name 'XYZ'")) is False


class TestPublishConcurrency:
    def test_dedupe_filter_locks_the_index_range(self):
        engine = FlakyEngine()
        SqlTarget(engine).publish("TBL_X", "STG_X_run1", "TBL_X", ["CBR", "SYS_HASH"])
        sql = "\n".join(statement for statement, _ in engine.statements)
        assert "WITH (UPDLOCK, HOLDLOCK)" in sql

    def test_deadlock_is_retried_and_the_run_succeeds(self):
        engine = FlakyEngine(failures=1, rowcount=5)
        inserted = SqlTarget(engine).publish("TBL_X", "STG_X_run1", "TBL_X", ["CBR", "SYS_HASH"])
        assert inserted == 5
        assert engine.calls == 2  # محاولة فاشلة + محاولة ناجحة

    def test_persistent_deadlock_raises_instead_of_looping(self):
        engine = FlakyEngine(failures=99)
        with pytest.raises(RuntimeError):
            SqlTarget(engine).publish("TBL_X", "STG_X_run1", "TBL_X", ["CBR"])

    def test_ensure_table_tolerates_concurrent_creation(self):
        engine = FlakyEngine(failures=1, message="There is already an object named 'TBL_X'. (2714)")
        SqlTarget(engine).ensure_table("TBL_X", ["CBR"])
        assert engine.calls == 2

    def test_count_new_does_not_lock(self):
        engine = FlakyEngine()
        SqlTarget(engine).count_new("STG_X_run1", "TBL_X", ["CBR", "SYS_HASH"])
        sql = "\n".join(statement for statement, _ in engine.statements)
        assert "UPDLOCK" not in sql


class TestApplicationLock:
    def test_returns_true_when_granted(self):
        engine = FlakyEngine()
        engine.rowcount = 0
        with engine.begin() as conn:
            assert acquire_app_lock(conn, "FGS_ACCESS_MIGRATE:TBL_X") is True
        sql = "\n".join(statement for statement, _ in engine.statements)
        assert "sp_getapplock" in sql
        assert "@LockOwner = 'Transaction'" in sql

    def test_returns_false_when_another_user_holds_it(self):
        class LockedConn(FlakyConn):
            def execute(self, statement, params=None):
                self.engine.statements.append((str(statement), params or {}))
                return FakeResult(scalar_value=-1)

        class LockedEngine(FlakyEngine):
            @contextlib.contextmanager
            def begin(self):
                yield LockedConn(self)

        with LockedEngine().begin() as conn:
            assert acquire_app_lock(conn, "FGS_ACCESS_MIGRATE:TBL_X") is False


class TestConcurrentRunsKeepRowsApart:
    def test_two_runs_stage_and_publish_without_duplicating(self):
        """تشغيلين لنفس الملف: الصفوف متتكررش والاتنين ما بيفشلوش."""
        import pandas as pd
        from tests.fake_target import FakeTarget

        target = FakeTarget()
        rows = {"CBR": ["001"], "CNO": ["123"], "SYS_HASH": ["h1"]}
        first_staging = staging_table_name("TBL_MOV", "run_aaaaaa")
        second_staging = staging_table_name("TBL_MOV", "run_bbbbbb")

        target.stage(pd.DataFrame(rows), first_staging)
        target.stage(pd.DataFrame(rows), second_staging)
        assert target.publish("TBL_MOV", first_staging, "TBL_MOV", ["CBR", "CNO", "SYS_HASH"]) == 1
        assert target.publish("TBL_MOV", second_staging, "TBL_MOV", ["CBR", "CNO", "SYS_HASH"]) == 0
        assert len(target.data_rows("TBL_MOV")) == 1
