# -*- coding: utf-8 -*-
"""اختبارات السجل المركزي: التقنيع، الطابور، البديل المحلي، رقم الربط."""
import datetime
import json
import os
import time

import audit_log
from audit_log import (
    FileSink,
    LEVEL_ERROR,
    LEVEL_SQL,
    StepLogger,
    describe_statement,
    mask_params,
    mask_sql,
    mask_value,
)


class RecordingSink:
    """وجهة وهمية بتسجل اللي وصلها."""

    def __init__(self, fail=False):
        self.records = []
        self.fail = fail
        self.batches = 0

    def write_batch(self, records):
        if self.fail:
            raise RuntimeError("db down")
        self.batches += 1
        self.records.extend(records)
        return len(records)


class TestMasking:
    def test_value_keeps_shape_not_content(self):
        masked = mask_value("Mohamed Magdy")
        assert "Mohamed" not in masked
        assert masked.startswith("text(13)")
        assert mask_value("Mohamed Magdy") == masked  # نفس البصمة لنفس القيمة

    def test_different_values_have_different_tokens(self):
        assert mask_value("1234567890") != mask_value("1234567891")

    def test_empty_and_null(self):
        assert mask_value(None) == "NULL"
        assert mask_value("") == "empty"
        assert mask_value(True) == "bool:True"

    def test_params_dict_is_masked(self):
        text = mask_params({"client_no": "300083", "name": "أحمد علي"})
        assert "300083" not in text
        assert "أحمد" not in text
        assert "client_no" in text

    def test_params_list_and_scalar(self):
        assert "55555" not in mask_params(["55555", "x"])
        assert "77777" not in mask_params("77777")

    def test_sql_literals_are_masked(self):
        sql = "SELECT * FROM [dbo].[TBL_Clients] WHERE CNAME = N'محمد مجدي' AND CNO = 300083"
        masked = mask_sql(sql)
        assert "محمد" not in masked
        assert "300083" not in masked
        assert "TBL_Clients" in masked
        assert "WHERE CNAME = '***'" in masked

    def test_password_in_text_is_masked(self):
        assert "secret" not in mask_sql("PWD=secret;SERVER=x")

    def test_long_sql_is_truncated(self):
        assert len(mask_sql("SELECT 1 " * 2000)) <= 4001

    def test_describe_statement(self):
        assert describe_statement("SELECT * FROM [dbo].[TBL_Branches]") == "SELECT dbo.TBL_Branches"
        assert describe_statement("INSERT INTO [dbo].[T] (A) VALUES (1)") == "INSERT dbo.T"


class TestStepLogger:
    def test_records_go_through_the_sink(self):
        sink = RecordingSink()
        logger = StepLogger(sink=sink, file_sink=None)
        logger.start()
        logger.step(screen="customer", step="search", description="بحث")
        logger.flush(timeout=2)
        logger.stop()
        assert len(sink.records) == 1
        record = sink.records[0]
        assert record["SCREEN"] == "customer"
        assert record["STEP"] == "search"
        assert record["USER_NAME"] == logger.user
        assert record["MACHINE"]
        assert record["SESSION_ID"]
        assert isinstance(record["TS"], datetime.datetime)

    def test_sql_step_masks_before_queueing(self):
        sink = RecordingSink()
        logger = StepLogger(sink=sink)
        logger.start()
        logger.sql_step("SELECT * FROM T WHERE CNO = :cno", {"cno": "300083"}, duration_ms=7)
        logger.flush(timeout=2)
        logger.stop()
        record = sink.records[0]
        assert record["LEVEL"] == LEVEL_SQL
        assert "300083" not in (record["PARAMS_MASKED"] or "")
        assert record["DURATION_MS"] == 7
        assert record["SQL_TEXT"].startswith("SELECT")

    def test_db_failure_falls_back_to_local_file(self, tmp_path):
        sink = RecordingSink(fail=True)
        files = FileSink(directory=str(tmp_path))
        logger = StepLogger(sink=sink, file_sink=files)
        logger.start()
        logger.step(screen="x", step="y", description="خطوة")
        logger.flush(timeout=2)
        logger.stop()
        written = list(tmp_path.glob("steps-*.log"))
        assert written, "لازم يكتب في الملف البديل لما الداتابيز تفشل"
        line = written[0].read_text(encoding="utf-8").strip().splitlines()[-1]
        assert json.loads(line)["DESCRIPTION"] == "خطوة"

    def test_queue_overflow_drops_instead_of_blocking(self):
        logger = StepLogger(sink=None, file_sink=None, queue_size=50)  # مفيش worker
        started = time.perf_counter()
        for index in range(200):
            logger.step(screen="x", step="y", description=f"خطوة {index}")
        elapsed = time.perf_counter() - started
        stats = logger.stats()
        assert stats["dropped"] > 0
        assert stats["queued"] <= 50
        assert elapsed < 2.0  # مش بيستنى الكتابة ولا بيعمل block

    def test_errors_are_recorded_with_status(self):
        sink = RecordingSink()
        logger = StepLogger(sink=sink)
        logger.start()
        logger.step(screen="gl", step="search", description="فشل", status="ERROR", level=LEVEL_ERROR,
                    detail="boom")
        logger.flush(timeout=2)
        logger.stop()
        assert sink.records[0]["STATUS"] == "ERROR"
        assert sink.records[0]["LEVEL"] == LEVEL_ERROR
        assert sink.records[0]["DETAIL"] == "boom"


class TestCorrelation:
    def test_steps_of_one_action_share_an_id(self):
        sink = RecordingSink()
        logger = StepLogger(sink=sink)
        logger.start()
        with logger.action_scope("customer", "search", "بحث عن عميل"):
            correlation = logger.current_correlation()
            logger.step(screen="customer", step="query", description="استعلام")
        logger.step(screen="customer", step="other", description="خطوة تانية")
        logger.flush(timeout=2)
        logger.stop()

        ids = [record["CORRELATION_ID"] for record in sink.records]
        assert correlation
        assert ids[0] == correlation          # بداية العملية
        assert ids[1] == correlation          # الاستعلام جوه العملية
        assert ids[2] == correlation          # نهاية العملية
        assert ids[3] != correlation          # عملية جديدة

    def test_correlation_travels_to_worker_threads(self):
        sink = RecordingSink()
        logger = StepLogger(sink=sink)
        logger.start()
        import threading

        def worker():
            logger.step(screen="customer", step="sql", description="من thread تاني")

        with logger.action_scope("customer", "search"):
            correlation = logger.current_correlation()
            thread = threading.Thread(target=worker)
            thread.start()
            thread.join()
        logger.flush(timeout=2)
        logger.stop()
        worker_records = [r for r in sink.records if r["STEP"] == "sql"]
        assert worker_records and worker_records[0]["CORRELATION_ID"] == correlation


class TestFileSink:
    def test_rotation_keeps_a_bounded_number_of_files(self, tmp_path):
        sink = FileSink(directory=str(tmp_path), max_bytes=2000, keep=2)
        for index in range(200):
            sink.write_batch([{"DESCRIPTION": "x" * 100, "index": index}])
        files = sorted(p.name for p in tmp_path.iterdir())
        assert len(files) <= 3, files

    def test_old_files_are_purged(self, tmp_path):
        old = tmp_path / "steps-20200101.log"
        old.write_text("{}\n", encoding="utf-8")
        sink = FileSink(directory=str(tmp_path), retention_days=7)
        sink.write_batch([{"DESCRIPTION": "new"}])
        assert not old.exists()

    def test_unwritable_directory_does_not_raise(self, tmp_path):
        blocker = tmp_path / "file"
        blocker.write_text("x", encoding="utf-8")
        sink = FileSink(directory=str(blocker / "sub"))
        assert sink.write_batch([{"DESCRIPTION": "x"}]) == 0
        assert sink.last_error


class TestGlobalLogger:
    def test_configure_and_reset(self, tmp_path, monkeypatch):
        monkeypatch.setenv("FGS_USER_DATA_DIR", str(tmp_path))
        audit_log.reset_for_tests()
        logger = audit_log.configure(audit_settings={"enabled": True, "local_file_fallback": True})
        assert audit_log.get_step_logger() is logger
        logger.stop()
        audit_log.reset_for_tests()
        assert audit_log.get_step_logger() is not logger
        audit_log.reset_for_tests()
