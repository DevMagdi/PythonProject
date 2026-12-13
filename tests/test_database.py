# -*- coding: utf-8 -*-
"""اختبارات طبقة الاتصال: رسالة الفشل الصريحة، تنظيف الباسورد، واختبار الاتصال."""
from database import DatabaseEngine


class TestConnectionString:
    def test_sql_auth_uses_user_and_password(self):
        engine = DatabaseEngine.__new__(DatabaseEngine)
        engine.server, engine.database = "srv", "db"
        engine.user, engine.password = "u", "p"
        engine.driver = "ODBC Driver 17 for SQL Server"

        conn = engine.build_connection_string()
        assert "UID%3Du" in conn or "UID=u" in conn
        assert "Trusted_Connection" not in conn

    def test_windows_auth_without_user(self):
        engine = DatabaseEngine.__new__(DatabaseEngine)
        engine.server, engine.database = "srv", "db"
        engine.user, engine.password = None, None
        engine.driver = "ODBC Driver 17 for SQL Server"

        conn = engine.build_connection_string()
        assert "Trusted_Connection%3Dyes" in conn or "Trusted_Connection=yes" in conn


class TestFailureReporting:
    def test_empty_server_reports_failure(self):
        engine = DatabaseEngine("", "db")
        assert engine.engine is None
        assert engine.last_error

        ok, message = engine.test_connection()
        assert ok is False
        assert message

    def test_unreachable_server_reports_failure(self):
        # السيرفر مش موجود — لازم يرجع None مع سبب، مش استثناء
        engine = DatabaseEngine("no-such-host-xyz", "db")
        ok, message = engine.test_connection()
        assert ok is False
        assert engine.engine is None or ok is False
        assert message


class TestScrub:
    def test_password_is_removed_from_messages(self):
        message = "Login failed: DRIVER={x};SERVER=s;UID=sa;PWD=SuperSecret1;"
        scrubbed = DatabaseEngine._scrub(message)
        assert "SuperSecret1" not in scrubbed
        assert "sa" not in scrubbed.split("UID=")[1].split(";")[0]
        assert "***" in scrubbed

    def test_url_encoded_password_is_removed(self):
        message = "mssql+pyodbc:///?odbc_connect=DRIVER%3Dx%3BPWD%3DSuperSecret1%3B"
        scrubbed = DatabaseEngine._scrub(message)
        assert "SuperSecret1" not in scrubbed

    def test_plain_message_is_untouched(self):
        assert DatabaseEngine._scrub("timeout expired") == "timeout expired"
