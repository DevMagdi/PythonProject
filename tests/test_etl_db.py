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

    def fetchone(self):
        return self.rows[0] if self.rows else None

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
        if "AS offered" in sql:
            # جملة عد شكل الدفعة (offered, candidates) — صف واحد بعمودين
            return FakeResult(rows=[self.engine.shape_row])
        if sql.strip().upper().startswith("SELECT COUNT(*)"):
            return FakeResult(scalar_value=self.engine.count_value)
        if sql.strip().upper().startswith("INSERT INTO"):
            return FakeResult(rowcount=self.engine.insert_rowcount)
        return FakeResult()


class FakeEngine:
    def __init__(self, columns=None, count_value=0, insert_rowcount=0, shape_row=(0, 0)):
        self.statements = []
        self.columns = columns or {}
        self.count_value = count_value
        self.insert_rowcount = insert_rowcount
        self.shape_row = shape_row  # (offered, candidates) لدفعة النشر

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
        SqlTarget(engine).record_file("run1", "a.csv", "COMPLETED_WITH_REJECTS", 10, 2,
                                      "مكرر: 3 | موجود بالفعل: 1 | سطر تالف")
        sql, params = [item for item in engine.statements if "INSERT INTO SYS_FILES_LOG" in item[0]][0]
        assert params["rows"] == 10
        assert params["rejects"] == 2
        assert params["status"] == "COMPLETED_WITH_REJECTS"
        assert params["run_id"] == "run1"
        # عدد الصفوف المتطابقة بيتكتب في العمود الموجود (MESSAGE) — مفيش عمود جديد
        assert "مكرر: 3" in params["message"]
        assert "(RUN_ID, FILE_NAME, ROW_COUNT, REJECT_COUNT, STATUS, MESSAGE)" in sql

    def test_completed_file_exists_checks_success_statuses(self):
        engine = FakeEngine(count_value=1)
        assert SqlTarget(engine).completed_file_exists("a.csv") is True
        sql = sql_text(engine)
        assert "COMPLETED_WITH_REJECTS" in sql


class TestPublishWithExpected:
    """H4: العد والكتابة في ترانزاكشن واحدة، والترويسة بتتكتب مرة واحدة."""

    def test_count_and_insert_share_one_transaction(self):
        engine = FakeEngine(columns={}, count_value=3, insert_rowcount=3, shape_row=(3, 3))
        result = SqlTarget(engine).publish_with_expected(
            "TBL_X", "STG_X", "TBL_X", ["CBR", "SYS_HASH"])

        assert (result.expected, result.inserted) == (3, 3)
        text_sql = sql_text(engine)
        # جملة العد بقت جوه نفس الاتصال (مفيش اتصال تاني للعد)
        assert "SELECT COUNT(*)" in text_sql
        assert "INSERT INTO" in text_sql
        # العد بياخد نفس القفل اللي الكتابة بتاخده (عد الدفعة + عد الهاشات + الكتابة + الفهرس)
        assert text_sql.count("WITH (UPDLOCK, HOLDLOCK)") >= 2

    def test_publish_still_returns_only_the_inserted_count(self):
        engine = FakeEngine(columns={}, count_value=2, insert_rowcount=2, shape_row=(2, 2))
        assert SqlTarget(engine).publish("TBL_X", "STG_X", "TBL_X", ["CBR", "SYS_HASH"]) == 2

    def test_unknown_rowcount_returns_expected_and_none(self):
        engine = FakeEngine(columns={}, count_value=5, insert_rowcount=-1, shape_row=(5, 5))
        result = SqlTarget(engine).publish_with_expected(
            "TBL_X", "STG_X", "TBL_X", ["CBR", "SYS_HASH"])
        assert result.expected == 5
        assert result.inserted is None
        # مفيش عدد مكتوب، فمفيش ادعاء إن فيه صفوف اتشالت
        assert result.collapsed == 0


class TestPublishCountsWhatItCollapsed:
    """
    الصفوف اللي بتتشال وقت النشر لازم تتعد وتتوضح: كام صف متطابق جوه الدفعة
    (ده اللي بيضيع)، وكام صف ليه نسخة في الجدول من قبل (إعادة استيراد آمنة).
    """

    def test_identical_rows_in_the_batch_are_counted_as_collapsed(self):
        # 5 صفوف في الدفعة، 3 منهم مش مسجلين في الفهرس، و2 منهم متطابقين
        engine = FakeEngine(columns={}, count_value=2, insert_rowcount=2, shape_row=(5, 3))
        result = SqlTarget(engine).publish_with_expected(
            "TBL_X", "STG_X", "TBL_X", ["CNO", "CAMT", "SYS_HASH"])

        assert result.collapsed == 1, "صف واحد متطابق كان لازم يتعد"
        assert result.already_stored == 2
        assert result.written == 2

    def test_reimport_counts_as_already_stored_not_as_duplicate(self):
        # كل الصفوف موجودة في الفهرس من قبل: مفيش صف متطابق جديد
        engine = FakeEngine(columns={}, count_value=0, insert_rowcount=0, shape_row=(4, 0))
        result = SqlTarget(engine).publish_with_expected(
            "TBL_X", "STG_X", "TBL_X", ["CNO", "SYS_HASH"])

        assert result.collapsed == 0
        assert result.already_stored == 4

    def test_the_counts_are_read_with_the_same_lock_as_the_write(self):
        engine = FakeEngine(columns={}, count_value=1, insert_rowcount=1, shape_row=(2, 1))
        SqlTarget(engine).publish_with_expected(
            "TBL_X", "STG_X", "TBL_X", ["CNO", "SYS_HASH"])

        shape_sql = [sql for sql, _ in engine.statements if "AS offered" in sql][0]
        assert "WITH (UPDLOCK, HOLDLOCK)" in shape_sql
        # جملة واحدة بترجّع العدّين، مش اتنين
        assert shape_sql.count("SELECT COUNT(*)") == 2
        assert "UNION" not in shape_sql.upper()

    def test_publishing_sends_no_ddl_at_all(self):
        """ممنوع أي تغيير في شكل الجدول أثناء النشر — القاعدة فيها داتا."""
        engine = FakeEngine(columns={}, count_value=1, insert_rowcount=1, shape_row=(1, 1))
        SqlTarget(engine).publish_with_expected(
            "TBL_X", "STG_X", "TBL_X", ["CNO", "SYS_HASH"])

        upper = sql_text(engine).upper()
        for ddl in ("ALTER TABLE", "CREATE TABLE", "CREATE INDEX", "DROP "):
            assert ddl not in upper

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


class TestPublishSemanticsOnTheSameRows:
    """
    نفس الأرقام اللي اختبار SQL Server بيتوقعها، بس هنا بدون سيرفر.

    نفس الدفعة لما تتنشر مرتين: الأولى بتكتب، والتانية بتحسبهم ``already_stored``.
    """

    def _target_with_rows(self, count):
        import pandas as pd

        from tests.fake_target import FakeTarget

        target = FakeTarget()
        frame = pd.DataFrame([
            {"CNO": f"{index:06d}", "SYS_HASH": f"H{index:04d}"}
            for index in range(count)
        ])
        target.stage(frame, "STG_A")
        return target

    def test_first_publish_writes_and_second_counts_already_stored(self):
        target = self._target_with_rows(200)
        columns = ["CNO", "SYS_HASH"]

        first = target.publish_with_expected("TBL_X", "STG_A", "TBL_X", columns)
        second = target.publish_with_expected("TBL_X", "STG_A", "TBL_X", columns)

        assert (first.expected, first.written, first.collapsed, first.already_stored) == (200, 200, 0, 0)
        # اللي بينشر تاني بيلاقي الصفوف موجودة: مفيش جديد، والـ200 كلهم موجودين بالفعل
        assert (second.expected, second.written, second.collapsed, second.already_stored) == (0, 0, 0, 200)
        # ومجموع الاتنين = 200: محدش اتكتب مرتين ومحدش ضاع
        assert first.written + second.written == 200
        assert first.already_stored + second.already_stored == 200
