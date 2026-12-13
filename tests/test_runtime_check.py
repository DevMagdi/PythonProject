# -*- coding: utf-8 -*-
"""اختبارات فحص البيئة واختيار درايفر SQL."""
import pytest

import runtime_check
from runtime_check import (
    check_python_version,
    missing_modules,
    optional_missing,
    pick_sql_driver,
    startup_report,
)


class TestPythonVersion:
    def test_supported(self):
        assert check_python_version((3, 10)) is None
        assert check_python_version((3, 12)) is None

    def test_too_old(self):
        assert check_python_version((3, 9)) is not None

    def test_too_new(self):
        assert check_python_version((3, 13)) is not None


class TestMissingModules:
    def test_all_present(self):
        assert missing_modules(importer=lambda name: object()) == []

    def test_reports_package_names(self):
        def importer(name):
            if name == "pandas":
                raise ImportError("nope")
            return object()

        missing = missing_modules(importer=importer)
        assert missing == ["pandas"]

    def test_optional_missing(self):
        def importer(name):
            raise ImportError("nope")

        missing = optional_missing(importer=importer)
        assert any("xlrd" in item for item in missing)


class TestDriverPick:
    def test_preferred_present(self):
        driver, note = pick_sql_driver(["ODBC Driver 17 for SQL Server", "SQL Server"])
        assert driver == "ODBC Driver 17 for SQL Server"
        assert note is None

    def test_falls_back_to_newer(self):
        driver, note = pick_sql_driver(["ODBC Driver 18 for SQL Server"])
        assert driver == "ODBC Driver 18 for SQL Server"
        assert note

    def test_none_available(self):
        driver, note = pick_sql_driver(["SQLite3"])
        assert driver is None
        assert "ODBC" in note


class TestStartupReport:
    def test_require_tk_is_passed_through(self, monkeypatch):
        seen = {}

        def fake_collect(require_tk=True):
            seen["require_tk"] = require_tk
            return []

        monkeypatch.setattr(runtime_check, "collect_problems", fake_collect)
        monkeypatch.setattr(runtime_check, "available_sql_drivers",
                            lambda driver_lister=None: ["ODBC Driver 17 for SQL Server"])
        monkeypatch.setattr(runtime_check, "optional_missing", lambda importer=None: [])

        runtime_check.startup_report(require_tk=False)
        assert seen["require_tk"] is False

    def test_driver_is_set_for_database_module(self, monkeypatch):
        monkeypatch.delenv("DB_DRIVER", raising=False)
        monkeypatch.setattr(runtime_check, "collect_problems", lambda require_tk=True: [])
        monkeypatch.setattr(runtime_check, "available_sql_drivers",
                            lambda driver_lister=None: ["ODBC Driver 18 for SQL Server"])
        monkeypatch.setattr(runtime_check, "optional_missing", lambda importer=None: [])

        problems, warnings = startup_report()

        import os
        assert os.environ["DB_DRIVER"] == "ODBC Driver 18 for SQL Server"
        assert problems == []
        assert warnings
