# -*- coding: utf-8 -*-
"""اختبارات فحص البيئة واختيار درايفر SQL."""
import os
import subprocess
import sys

import runtime_check
from runtime_check import (
    check_python_version,
    missing_modules,
    optional_missing,
    pick_sql_driver,
    startup_report,
)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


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


class TestTkCheck:
    """
    الفحص مايسقطش على نفسه.

    الباج اللي الاختبارات دي بتحرسه: `check_tk` كان بيعمل `import importlib`
    وينده `importlib.util.find_spec`، و`importlib.util` مش موجود كخاصية إلا لو
    حد استورده قبله. على بايثون نضيف كان بيطلع
    `module 'importlib' has no attribute 'util'`، و`except Exception` كان
    بيحوّله لرسالة «Tk مش متاح» — يعني التطبيق كان بيقول للمستخدم إن tkinter
    ناقص من غير ما يجرّب يفتحه أصلاً.

    الاختبار بيشتغل في subprocess عشان يعيد حالة البدء النضيف: pytest نفسه
    بيستورد `importlib.util`، فجوه نفس العملية الفحص هينجح لأسباب مش بتاعة
    الكود.
    """

    SCRIPT = (
        "import sys, importlib\n"
        "sys.modules.pop('importlib.util', None)\n"
        "if hasattr(importlib, 'util'):\n"
        "    del importlib.util\n"
        "import runtime_check\n"
        "print(runtime_check.check_tk())\n"
    )

    def _run(self):
        return subprocess.run(
            [sys.executable, "-c", self.SCRIPT],
            cwd=ROOT, capture_output=True, text=True,
        )

    def test_the_check_works_without_importlib_util_already_imported(self):
        result = self._run()
        assert result.returncode == 0, result.stderr
        output = result.stdout.strip()
        assert "importlib" not in output, output

    def test_a_fresh_start_reports_tk_honestly(self):
        """إما None (Tk موجود) أو رسالة بتقول إن tkinter هو الناقص."""
        result = self._run()
        output = result.stdout.strip()
        assert output == "None" or output.startswith("Tk مش متاح في نسخة بايثون دي (tkinter"), output

    def test_a_broken_check_is_never_reported_as_a_missing_tk(self, monkeypatch):
        """لو الفحص نفسه وقع، الرسالة لازم تقول كده ومش تدّعي إن tkinter ناقص."""
        import importlib.util as real_util

        def boom(name):
            raise RuntimeError("فحص مكسور")

        monkeypatch.setattr(real_util, "find_spec", boom)
        message = runtime_check.check_tk()
        assert message is not None
        assert "تعذر فحص Tk" in message
        assert "ثبّت tkinter" not in message
        assert "RuntimeError" in message
