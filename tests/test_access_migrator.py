# -*- coding: utf-8 -*-
"""اختبارات ترحيل Access: ترتيب الخطوات، النسخة الاحتياطية، والتحقق قبل التبديل."""
import contextlib

import pandas as pd
import pytest

import access_migrator
from access_migrator import AccessToSQL, MigrationResult, TableResult


class FakePyodbc:
    """بديل pyodbc في الاختبار (الجهاز مش لازم يكون عليه ODBC)."""

    def __init__(self, connector=None):
        self.connector = connector or (lambda *a, **k: object())

    def connect(self, *args, **kwargs):
        return self.connector(*args, **kwargs)


class Result:
    def __init__(self, value=0):
        self.value = value

    def scalar(self):
        return self.value

    def fetchall(self):
        return self.value if isinstance(self.value, list) else []


class FakeConn:
    def __init__(self, engine):
        self.engine = engine

    def execute(self, statement, params=None):
        sql = str(statement)
        self.engine.executed.append(sql)
        params = params or {}

        if "INFORMATION_SCHEMA.TABLES" in sql:
            return Result(1 if params.get("t") in self.engine.existing_tables else 0)
        if "INFORMATION_SCHEMA.COLUMNS" in sql:
            return Result([(c,) for c in self.engine.columns.get(params.get("t"), [])])
        if sql.strip().upper().startswith("SELECT COUNT(*)"):
            name = sql.split("FROM")[-1].strip().strip("[]")
            return Result(self.engine.staged_rows.get(name, 0))
        if self.engine.fail_on and self.engine.fail_on in sql:
            raise RuntimeError("boom")
        return Result(0)


class FakeEngine:
    def __init__(self, existing_tables=(), columns=None, fail_on=None):
        self.existing_tables = set(existing_tables)
        self.columns = columns or {}
        self.staged_rows = {}
        self.executed = []
        self.fail_on = fail_on

    @contextlib.contextmanager
    def begin(self):
        yield FakeConn(self)

    @contextlib.contextmanager
    def connect(self):
        yield FakeConn(self)

    def dispose(self):
        pass


@pytest.fixture
def engine():
    return FakeEngine(existing_tables={"TargetTable"}, columns={"TargetTable": ["A", "B"]})


def make_migrator(engine, monkeypatch, tables, frames, failing_table=None):
    migrator = AccessToSQL("x.accdb", "srv", "db", logger_callback=lambda msg, level="INFO": None,
                           sql_engine=engine)

    monkeypatch.setattr(access_migrator, "pyodbc", FakePyodbc())
    monkeypatch.setattr(migrator, "get_access_tables", lambda: (tables, "conn"))

    def fake_read_sql(query, conn, **kwargs):
        name = query.split("[")[1].rstrip("]") if "[" in query else ""
        if failing_table and name == failing_table:
            raise RuntimeError("read failed")
        return frames[name].copy()

    monkeypatch.setattr(access_migrator.pd, "read_sql", fake_read_sql)

    def fake_to_sql(self, name, con, if_exists="fail", index=True, **kwargs):
        engine.staged_rows[name] = len(self)

    monkeypatch.setattr(pd.DataFrame, "to_sql", fake_to_sql)
    return migrator


class TestPublishReplace:
    def test_backup_then_promote_in_one_transaction(self, engine):
        migrator = AccessToSQL("x", "s", "d", sql_engine=engine)
        backups = []
        with migrator.sql_engine.begin() as conn:
            migrator._publish_table(conn, "STG_1", "TargetTable", "replace", backups)

        renames = [sql for sql in engine.executed if "sp_rename" in sql]
        assert len(renames) == 2
        assert "prev" in renames[0] and "TargetTable" in renames[0]
        assert renames[1].count("STG_1") == 1
        assert backups and backups[0].startswith("TargetTable__prev_")
        assert not any("DROP TABLE" in sql for sql in engine.executed)

    def test_force_append_does_not_replace_again(self, engine):
        migrator = AccessToSQL("x", "s", "d", sql_engine=engine)
        backups = []
        with migrator.sql_engine.begin() as conn:
            migrator._publish_table(conn, "STG_2", "TargetTable", "replace", backups, force_append=True)

        assert not any("sp_rename" in sql for sql in engine.executed)
        assert any("INSERT INTO" in sql for sql in engine.executed)


class TestPublishAppend:
    def test_adds_missing_columns_before_insert(self, engine):
        engine.columns = {"TargetTable": ["A"], "STG_3": ["A", "B"]}
        migrator = AccessToSQL("x", "s", "d", sql_engine=engine)
        with migrator.sql_engine.begin() as conn:
            migrator._publish_table(conn, "STG_3", "TargetTable", "append", [])

        alters = [sql for sql in engine.executed if "ALTER TABLE" in sql]
        assert len(alters) == 1 and "[B]" in alters[0]
        assert any("INSERT INTO" in sql for sql in engine.executed)

    def test_creates_table_when_missing(self):
        engine = FakeEngine(existing_tables=set(), columns={"STG_4": ["A"]})
        migrator = AccessToSQL("x", "s", "d", sql_engine=engine)
        with migrator.sql_engine.begin() as conn:
            migrator._publish_table(conn, "STG_4", "NewTable", "append", [])
        assert any("sp_rename" in sql for sql in engine.executed)


class TestMigrate:
    def test_successful_migration(self, engine, monkeypatch):
        frames = {"T1": pd.DataFrame({"A": [1, 2]}), "T2": pd.DataFrame({"A": [3]})}
        migrator = make_migrator(engine, monkeypatch, ["T1", "T2"], frames)
        result = migrator.migrate(mode="replace", target_table="TargetTable")

        assert isinstance(result, MigrationResult)
        assert result.ok, result.summary_lines()
        assert result.total_rows == 3
        assert all(t.status == TableResult.SUCCESS for t in result.tables)
        assert any("sp_rename" in sql for sql in engine.executed)

    def test_read_failure_stops_before_touching_existing_tables(self, engine, monkeypatch):
        frames = {"T1": pd.DataFrame({"A": [1]}), "T2": pd.DataFrame({"A": [2]})}
        migrator = make_migrator(engine, monkeypatch, ["T1", "T2"], frames, failing_table="T2")
        result = migrator.migrate(mode="replace", target_table="TargetTable")

        assert not result.ok
        assert not any("sp_rename" in sql for sql in engine.executed)
        assert not any("DROP TABLE" in sql and "STG" not in sql for sql in engine.executed)
        failed = [t for t in result.tables if t.status == TableResult.FAILED]
        assert failed and failed[0].name == "T2"

    def test_publish_failure_reports_failure(self, engine, monkeypatch):
        frames = {"T1": pd.DataFrame({"A": [1]})}
        migrator = make_migrator(engine, monkeypatch, ["T1"], frames)
        engine.fail_on = "sp_rename"
        result = migrator.migrate(mode="replace", target_table="TargetTable")

        assert not result.ok
        assert result.error

    def test_no_tables(self, engine, monkeypatch):
        migrator = make_migrator(engine, monkeypatch, [], {})
        result = migrator.migrate(mode="replace")
        assert not result.ok
        assert result.error


class TestConnectionErrors:
    def test_missing_pyodbc_gives_clear_error(self, monkeypatch):
        monkeypatch.setattr(access_migrator, "pyodbc", None)
        migrator = AccessToSQL("x", "s", "d", sql_engine=FakeEngine())
        tables, conn_str = migrator.get_access_tables()
        assert tables == []
        assert conn_str is None

    def test_missing_engine_raises_with_message(self, monkeypatch):
        class BrokenDatabaseEngine:
            def __init__(self, *args, **kwargs):
                self.engine = None
                self.last_error = "مفيش ODBC Driver"

        monkeypatch.setattr(access_migrator, "DatabaseEngine", BrokenDatabaseEngine)
        with pytest.raises(access_migrator.AccessConnectionError) as excinfo:
            AccessToSQL("x.accdb", "srv", "db")
        assert "ODBC" in str(excinfo.value)

    def test_access_connection_is_closed_on_error(self, monkeypatch):
        closed = {"value": False}

        class Conn:
            def cursor(self):
                raise RuntimeError("no driver")

            def close(self):
                closed["value"] = True

        monkeypatch.setattr(access_migrator, "pyodbc", FakePyodbc(lambda *a, **k: Conn()))
        migrator = AccessToSQL("x", "s", "d", sql_engine=FakeEngine())
        tables, conn_str = migrator.get_access_tables()
        assert tables == []
        assert conn_str is None
        assert closed["value"]


class TestRenameTargetsAreQuoted:
    """H7: اسم الجدول جاي من ملف Access — لازم يمر على quote_identifier."""

    def test_plain_name_is_bracketed(self):
        assert AccessToSQL._rename_target("TargetTable") == "[dbo].[TargetTable]"

    def test_a_name_with_a_quote_is_refused(self):
        with pytest.raises(ValueError):
            AccessToSQL._rename_target("tbl'x")

    def test_a_name_with_a_bracket_is_refused(self):
        with pytest.raises(ValueError):
            AccessToSQL._rename_target("tbl]; DROP TABLE x --")

    def test_the_rename_statement_is_quoted_end_to_end(self, engine):
        migrator = AccessToSQL("x", "s", "d", sql_engine=engine)
        backups = []
        with migrator.sql_engine.begin() as conn:
            migrator._publish_table(conn, "STG_9", "TargetTable", "replace", backups)

        renames = [sql for sql in engine.executed if "sp_rename" in sql]
        assert renames
        for statement in renames:
            assert "N'[dbo].[" in statement
        # الاسم الجديد كمان مقتبس، مش نص خام
        assert all("N'[" in statement.split(",", 1)[1] for statement in renames)

    def test_an_injected_table_name_never_reaches_sp_rename(self, engine):
        migrator = AccessToSQL("x", "s", "d", sql_engine=engine)
        with pytest.raises(ValueError):
            with migrator.sql_engine.begin() as conn:
                migrator._publish_table(conn, "STG_9", "tbl]; DROP TABLE x --", "replace", [])
        assert not any("sp_rename" in sql for sql in engine.executed)
