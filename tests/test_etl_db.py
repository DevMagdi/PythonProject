# -*- coding: utf-8 -*-
"""اختبارات طبقة SQL الخاصة بالـ ETL (بتتأكد من شكل الأوامر بدون SQL Server)."""
import contextlib

import pandas as pd
from etl_db import SqlTarget


class FakeResult:
    def __init__(self, rows=None, scalar_value=0, rowcount=-1):
        self.rows = rows or []
        self._scalar = scalar_value
        self.rowcount = rowcount

    def fetchall(self):
        return self.rows

    def scalar(self):
        return self._scalar


class FakeConn:
    def __init__(self, engine):
        self.engine = engine

    def execute(self, statement, params=None):
        sql = str(statement)
        self.engine.statements.append((sql, params or {}))
        if "INFORMATION_SCHEMA.COLUMNS" in sql:
            table = (params or {}).get("t")
            return FakeResult(rows=[(c,) for c in self.engine.columns.get(table, [])])
        if sql.strip().upper().startswith("SELECT COUNT(*)"):
            return FakeResult(scalar_value=self.engine.count_value)
        if sql.strip().upper().startswith("INSERT INTO"):
            return FakeResult(rowcount=self.engine.insert_rowcount)
        return FakeResult()


class FakeEngine:
    def __init__(self, columns=None, count_value=0, insert_rowcount=0):
        self.statements = []
        self.columns = columns or {}
        self.count_value = count_value
        self.insert_rowcount = insert_rowcount

    @contextlib.contextmanager
    def begin(self):
        yield FakeConn(self)

    @contextlib.contextmanager
    def connect(self):
        yield FakeConn(self)


def sql_text(engine):
    return "\n".join(sql for sql, _ in engine.statements)


class TestInitSystemTables:
    def test_index_table_is_scoped_per_destination(self):
        engine = FakeEngine()
        SqlTarget(engine).init_system_tables()
        text = sql_text(engine)
        assert "SYS_ROW_INDEX" in text
        assert "PRIMARY KEY (DESTINATION, SYS_HASH)" in text
        assert "SYS_FILES_LOG" in text
        assert "SYS_RUNS" in text

    def test_missing_log_columns_are_added(self):
        engine = FakeEngine(columns={"SYS_FILES_LOG": ["ID", "FILE_NAME"]})
        SqlTarget(engine).init_system_tables()
        alters = [sql for sql, _ in engine.statements if "ALTER TABLE" in sql]
        assert any("REJECT_COUNT" in sql for sql in alters)
        assert any("RUN_ID" in sql for sql in alters)
        assert any("MESSAGE" in sql for sql in alters)


class TestEnsureTable:
    def test_creates_table_with_text_columns(self):
        engine = FakeEngine(columns={})
        SqlTarget(engine).ensure_table("TBL_X", ["CBR", "CNO"])
        create = [sql for sql, _ in engine.statements if "CREATE TABLE" in sql]
        assert create and "NVARCHAR(MAX)" in create[0]
        assert "SYS_HASH" in create[0]

    def test_adds_only_missing_columns(self):
        engine = FakeEngine(columns={"TBL_X": ["CBR", "CNO", "SYS_HASH"]})
        SqlTarget(engine).ensure_table("TBL_X", ["CBR", "CNO", "CNEW"])
        alters = [sql for sql, _ in engine.statements if "ALTER TABLE" in sql]
        assert len(alters) == 1
        assert "[CNEW]" in alters[0]


class TestPublish:
    def test_publish_filters_by_destination_and_updates_index(self):
        engine = FakeEngine(insert_rowcount=7)
        target = SqlTarget(engine)
        inserted = target.publish("TBL_X", "STG_X_1", "TBL_X", ["CBR", "CNO", "SYS_HASH"])

        assert inserted == 7
        inserts = [(sql, params) for sql, params in engine.statements if sql.strip().upper().startswith("INSERT")]
        assert len(inserts) == 2
        data_sql, data_params = inserts[0]
        index_sql, index_params = inserts[1]
        assert "M.DESTINATION = :dest" in data_sql
        assert "SYS_ROW_INDEX" in index_sql
        assert data_params["dest"] == "TBL_X"
        assert index_params["dest"] == "TBL_X"

    def test_count_new_uses_distinct_rows(self):
        engine = FakeEngine(count_value=3)
        target = SqlTarget(engine)
        assert target.count_new("STG_X_1", "TBL_X", ["CBR", "SYS_HASH"]) == 3
        sql = sql_text(engine)
        assert "SELECT DISTINCT" in sql
        assert "M.DESTINATION = :dest" in sql


class TestStaging:
    def test_stage_uses_the_given_table(self, monkeypatch):
        engine = FakeEngine()
        calls = {}

        def fake_to_sql(self, name, con, if_exists="fail", index=True, **kwargs):
            calls["name"] = name
            calls["if_exists"] = if_exists

        monkeypatch.setattr(pd.DataFrame, "to_sql", fake_to_sql)
        SqlTarget(engine).stage(pd.DataFrame({"A": ["1"]}), "STG_X_run1")
        assert calls == {"name": "STG_X_run1", "if_exists": "replace"}


class TestLedger:
    def test_record_file_writes_counts_and_reason(self):
        engine = FakeEngine()
        SqlTarget(engine).record_file("run1", "a.csv", "COMPLETED_WITH_REJECTS", 10, 2, "سطر تالف")
        sql, params = [item for item in engine.statements if "INSERT INTO SYS_FILES_LOG" in item[0]][0]
        assert params["rows"] == 10
        assert params["rejects"] == 2
        assert params["status"] == "COMPLETED_WITH_REJECTS"
        assert params["run_id"] == "run1"

    def test_completed_file_exists_checks_success_statuses(self):
        engine = FakeEngine(count_value=1)
        assert SqlTarget(engine).completed_file_exists("a.csv") is True
        sql = sql_text(engine)
        assert "COMPLETED_WITH_REJECTS" in sql


class TestPublishWithExpected:
    """H4: العد والكتابة في ترانزاكشن واحدة، والترويسة بتتكتب مرة واحدة."""

    def test_count_and_insert_share_one_transaction(self):
        engine = FakeEngine(columns={}, count_value=3, insert_rowcount=3)
        expected, inserted = SqlTarget(engine).publish_with_expected(
            "TBL_X", "STG_X", "TBL_X", ["CBR", "SYS_HASH"])

        assert (expected, inserted) == (3, 3)
        text_sql = sql_text(engine)
        # جملة العد بقت جوه نفس الاتصال (مفيش اتصال تاني للعد)
        assert "SELECT COUNT(*)" in text_sql
        assert "INSERT INTO" in text_sql
        # العد بياخد نفس القفل اللي الكتابة بتاخده
        assert text_sql.count("WITH (UPDLOCK, HOLDLOCK)") >= 2

    def test_publish_still_returns_only_the_inserted_count(self):
        engine = FakeEngine(columns={}, count_value=2, insert_rowcount=2)
        assert SqlTarget(engine).publish("TBL_X", "STG_X", "TBL_X", ["CBR", "SYS_HASH"]) == 2

    def test_unknown_rowcount_returns_expected_and_none(self):
        engine = FakeEngine(columns={}, count_value=5, insert_rowcount=-1)
        expected, inserted = SqlTarget(engine).publish_with_expected(
            "TBL_X", "STG_X", "TBL_X", ["CBR", "SYS_HASH"])
        assert expected == 5
        assert inserted is None

    def test_the_decor_row_is_inserted_only_if_absent(self):
        engine = FakeEngine(columns={})
        SqlTarget(engine).insert_decor_row("TBL_X", {"CBR": "BR", "SYS_HASH": "HEADER_DECOR_ARABIC_ONLY"})

        statement, params = engine.statements[-1]
        assert "NOT EXISTS" in statement
        assert "WITH (UPDLOCK, HOLDLOCK)" in statement
        assert params["header_hash"] == "HEADER_DECOR_ARABIC_ONLY"
        assert "HEADER_DECOR_ARABIC_ONLY" not in statement  # القيمة parameter مش نص


class TestSystemTablesWithoutDdl:
    def test_no_create_table_when_the_admin_already_made_them(self):
        engine = FakeEngine(columns={}, count_value=3)  # التلاتة موجودين
        SqlTarget(engine)._init_system_tables_once()

        text_sql = sql_text(engine)
        assert "CREATE TABLE" not in text_sql
        # لسه بيتأكد من الأعمدة الناقصة (من غير ما يبعت ALTER لو مفيش ناقص)
        assert "INFORMATION_SCHEMA.COLUMNS" in text_sql

    def test_create_table_is_sent_when_they_are_missing(self):
        engine = FakeEngine(columns={}, count_value=0)
        SqlTarget(engine)._init_system_tables_once()

        assert "CREATE TABLE" in sql_text(engine)


def test_a_racing_alter_table_is_treated_as_transient():
    """2705 (عمود مكرر) بيحصل لما اتنين يضيفوا نفس العمود في نفس اللحظة."""
    from etl_db import is_transient_conflict

    error = Exception("[Microsoft][ODBC Driver 18 for SQL Server][SQL Server]"
                      "Column names in each table must be unique (2705)")
    assert is_transient_conflict(error) is True
    assert is_transient_conflict("2705") is True
    assert is_transient_conflict(Exception("Syntax error near 'FROM'")) is False
