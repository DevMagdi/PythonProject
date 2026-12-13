# -*- coding: utf-8 -*-
"""اختبارات ربط السجل بمحرك SQL — كل جملة بتتسجل بقيمها مقنّعة."""
import sqlalchemy

import audit_log
from audit_log import StepLogger, install_sql_logging


class RecordingSink:
    def __init__(self):
        self.records = []
        self.reentrant_calls = 0

    def write_batch(self, records):
        self.records.extend(records)
        return len(records)


def make_engine():
    return sqlalchemy.create_engine("sqlite://")


class TestSqlLogging:
    def setup_method(self):
        self.sink = RecordingSink()
        self.logger = StepLogger(sink=self.sink, file_sink=None)
        self.logger.start()
        self.engine = make_engine()
        install_sql_logging(self.engine, self.logger)

    def teardown_method(self):
        self.logger.flush(timeout=2)
        self.logger.stop()
        self.engine.dispose()

    def test_statement_and_params_are_logged_masked(self):
        self.logger.set_screen("customer")
        with self.engine.begin() as conn:
            conn.execute(sqlalchemy.text("CREATE TABLE t (cno TEXT, cname TEXT)"))
        with self.engine.begin() as conn:
            conn.execute(sqlalchemy.text("INSERT INTO t (cno, cname) VALUES (:cno, :cname)"),
                         {"cno": "300083", "cname": "محمد مجدي"})
        self.logger.flush(timeout=2)

        sql_records = [r for r in self.sink.records if r["LEVEL"] == "SQL"]
        assert sql_records, self.sink.records
        insert_record = [r for r in sql_records if "INSERT" in (r["SQL_TEXT"] or "")][-1]
        assert insert_record["SCREEN"] == "customer"
        assert insert_record["STEP"] == "sql"
        assert "300083" not in (insert_record["PARAMS_MASKED"] or "")
        assert "محمد" not in (insert_record["PARAMS_MASKED"] or "")
        assert insert_record["DURATION_MS"] is not None

    def test_step_context_overrides_screen(self):
        self.logger.set_screen("customer")
        with self.logger.step_scope("gl_inquiry", "search"):
            with self.engine.begin() as conn:
                conn.execute(sqlalchemy.text("SELECT 1"))
        self.logger.flush(timeout=2)
        record = [r for r in self.sink.records if r["LEVEL"] == "SQL"][-1]
        assert record["SCREEN"] == "gl_inquiry"

    def test_failed_statement_is_logged_as_error(self):
        try:
            with self.engine.begin() as conn:
                conn.execute(sqlalchemy.text("SELECT * FROM table_that_does_not_exist"))
        except Exception:
            pass
        self.logger.flush(timeout=2)
        errors = [r for r in self.sink.records if r["STATUS"] == "ERROR"]
        assert errors, self.sink.records
        assert "table_that_does_not_exist" in (errors[-1]["SQL_TEXT"] or "")

    def test_audit_writes_do_not_log_themselves(self):
        """كتابة السجل نفسها مش بتتسجل — منع التكرار اللانهائي."""
        engine = self.engine
        logger = self.logger

        class SelfWritingSink:
            def __init__(self):
                self.calls = 0

            def write_batch(self, records):
                self.calls += 1
                # أي استعلام جوه كتابة السجل لازم يتجاهله الهوك
                with engine.begin() as conn:
                    conn.execute(sqlalchemy.text("SELECT 1"))
                return len(records)

        sink = SelfWritingSink()
        logger.sink = sink
        with self.engine.begin() as conn:
            conn.execute(sqlalchemy.text("SELECT 1"))
        logger.flush(timeout=3)
        assert sink.calls >= 1
        # لو الحماية مش شغالة كان الطابور هيكبر باستمرار
        assert logger.stats()["queued"] == 0


class TestInstallTwice:
    def test_install_is_idempotent(self):
        engine = make_engine()
        logger = StepLogger(sink=RecordingSink(), file_sink=None)
        logger.start()
        assert install_sql_logging(engine, logger) is True
        assert install_sql_logging(engine, logger) is True
        with engine.begin() as conn:
            conn.execute(sqlalchemy.text("SELECT 1"))
        logger.flush(timeout=2)
        logger.stop()
        engine.dispose()

    def test_none_engine_is_safe(self):
        assert install_sql_logging(None, StepLogger(sink=None, file_sink=None)) is False


class TestReset:
    def test_reset_for_tests(self):
        audit_log.reset_for_tests()
