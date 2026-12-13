# -*- coding: utf-8 -*-
"""اختبارات تشغيل الـ ETL كامل على ملفات حقيقية مع مستهدف وهمي (بدون SQL Server)."""
import os

import pytest

from etl import ETLOrchestrator
from etl_logic import FileOutcome
from tests.fake_target import FakeTarget

HEADER = "CBR,CNO,CCER,CDAT1,CAMT,CNAME,CDAT10"
ROW_A = "1,000123,55,2024-01-31,100.50,أحمد محمد,"
ROW_B = "2,000124,56,2024-02-01,200.00,محمد علي,2024-03-01"


def write_csv(folder, name, lines):
    path = os.path.join(str(folder), name)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")
    return path


def make_orchestrator(folder, target, logs=None):
    messages = logs if logs is not None else []

    def callback(msg, level="INFO"):
        messages.append(msg)

    orch = ETLOrchestrator("server", "db", None, None, str(folder), callback, target=target)
    return orch, messages


@pytest.fixture(autouse=True)
def _chdir_tmp(tmp_path, monkeypatch):
    """الـ ETL بيكتب FibLogSystem.log في مجلد العمل — نخليه في مجلد مؤقت."""
    workdir = tmp_path / "workdir"
    workdir.mkdir()
    monkeypatch.chdir(workdir)
    return workdir


class TestHashAcrossDifferentHeaders:
    """
    نفس الصف من ملفين مختلفين في الهيدر لازم يتسجل مرة واحدة.

    الهاش بيتحسب على أعمدة الوجهة (global schema) مش على أعمدة الملف. قبل
    الإصلاح كان الهاش على أعمدة الملف بس، فالصف اللي جاي من ملف ناقص عمود
    كان بياخد هاش مختلف والفهرس بيعتبره صف جديد ويكتبه تاني.
    """

    def test_the_same_row_from_a_file_missing_a_column_is_not_inserted_twice(self, tmp_path):
        folder = tmp_path / "Data"
        folder.mkdir()
        # نفس الصف: CBR=1, CNO=000123. الملف الأول فيه CAMT فاضي، والتاني
        # العمود نفسه مش موجود.
        write_csv(folder, "a_full.csv", ["CBR,CNO,CAMT", "1,000123,"])
        write_csv(folder, "b_short.csv", ["CBR,CNO", "1,000123"])

        target = FakeTarget()
        orch, messages = make_orchestrator(folder, target)
        report = orch.run()

        rows = target.data_rows("TBL_Data")
        assert len(rows) == 1, [r.get("CNO") for r in rows]
        assert report.total_new == 1
        assert report.total_already_stored == 1
        assert report.ok, report.summary_lines()

    def test_a_row_with_a_real_amount_is_still_a_different_row(self, tmp_path):
        """عمود غايب = "مفيش قيمة" — مش نفس صف فيه مبلغ حقيقي."""
        folder = tmp_path / "Data"
        folder.mkdir()
        write_csv(folder, "a_full.csv", ["CBR,CNO,CAMT", "1,000123,100.50"])
        write_csv(folder, "b_short.csv", ["CBR,CNO", "1,000123"])

        target = FakeTarget()
        orch, _messages = make_orchestrator(folder, target)
        orch.run()
        assert len(target.data_rows("TBL_Data")) == 2


class TestGarbageFilterIsNotSilent:
    """
    مسار الفلتر (ملف من غير هيدر معروف) — الشيل بيتعدّ، والتشغيل مابيقولش JOB DONE.

    المسار ده بيتفعّل لما detect_header_row مالقاش أعمدة معروفة، فبنشغّله
    بالتحكم في الاتنين دول بدل ما نعتمد على شكل ملف معيّن.
    """

    def _orchestrator_without_headers(self, folder, target, monkeypatch):
        """
        أوركستريتور بيتبنى بخريطة أعمدة معروفة، والمرحلة الأولى بتتخطى.

        في الواقع الخريطة بتيجي من ملفات ليها هيدر، والمسار ده بيتفعّل للملف
        اللي مفيش فيه هيدر معروف. بنحاكي الحالتين مع بعض.
        """
        import etl

        orch, messages = make_orchestrator(folder, target)

        def fake_scan():
            orch.global_schema_map = {"CBR": ""}
            orch.table_name = "TBL_Data"
            return True

        monkeypatch.setattr(orch, "_phase_1_global_scan", fake_scan)
        monkeypatch.setattr(etl, "detect_header_row", lambda frame, known: (None, []))
        return orch, messages

    def test_a_real_customer_code_in_column_one_is_not_filtered(self, tmp_path, monkeypatch):
        """
        العمود الأول فيه أكواد عملاء — مش سطور إعدادات.

        قبل الإصلاح كان أي قيمة فيها "code" أو "0" بتتشال كسطر إعدادات.
        """
        import etl

        # ملف عمود واحد: سطر الإعدادات بيوصل كخلية واحدة "d,f" (بعلامات تنصيص
        # عشان الفاصلة متتقريش كعمود جديد)، وبعده أكواد عملاء حقيقية.
        folder = tmp_path / "Data"
        folder.mkdir()
        write_csv(folder, "no_header.csv", ['"d,f"', "CustomerCode", "CODE123", "1"])

        target = FakeTarget()
        orch, _messages = self._orchestrator_without_headers(folder, target, monkeypatch)

        report = orch.run()

        assert report.total_filtered == 1          # سطر الإعدادات بس
        assert report.total_new == 3               # والتلاتة الحقيقيين دخلوا
        assert len(target.data_rows("TBL_Data")) == 3
        assert any("أسطر مش بيانات: 1" in line for line in report.summary_lines())

    def test_a_run_that_filtered_rows_does_not_say_job_done(self, tmp_path, monkeypatch):
        import etl

        folder = tmp_path / "Data"
        folder.mkdir()
        write_csv(folder, "no_header.csv", ['"d,f"', "1"])

        target = FakeTarget()
        orch, messages = self._orchestrator_without_headers(folder, target, monkeypatch)

        report = orch.run()

        assert report.total_filtered == 1
        assert not report.ok
        assert not any("🏁 JOB DONE" in m for m in messages)
        assert any("مشاكل" in m for m in messages)


class TestHappyPath:
    def test_imports_rows_and_keeps_leading_zeros(self, tmp_path):
        folder = tmp_path / "Data"
        folder.mkdir()
        write_csv(folder, "a.csv", [HEADER, ROW_A, ROW_B])

        target = FakeTarget()
        orch, messages = make_orchestrator(folder, target)
        report = orch.run()

        assert report.ok, report.summary_lines()
        assert report.total_new == 2
        rows = target.data_rows("TBL_Data")
        assert [r["CNO"] for r in rows] == ["000123", "000124"]
        # المبالغ نص زي ما هي (مفيش round)
        assert rows[0]["CAMT"] == "100.50"
        assert any("🏁 JOB DONE" in m for m in messages)

    def test_file_ledger_records_success(self, tmp_path):
        folder = tmp_path / "Data"
        folder.mkdir()
        write_csv(folder, "a.csv", [HEADER, ROW_A])

        target = FakeTarget()
        orch, _ = make_orchestrator(folder, target)
        orch.run()

        assert target.files[-1]["file_name"] == "a.csv"
        assert target.files[-1]["status"] == FileOutcome.COMPLETED
        assert target.files[-1]["row_count"] == 1
        assert target.runs[orch.run_id]["status"] == "OK"

    def test_rerun_is_deduplicated(self, tmp_path):
        folder = tmp_path / "Data"
        folder.mkdir()
        write_csv(folder, "a.csv", [HEADER, ROW_A, ROW_B])

        target = FakeTarget()
        orch, _ = make_orchestrator(folder, target)
        first = orch.run()
        assert first.total_new == 2

        orch2, _ = make_orchestrator(folder, target)
        second = orch2.run()

        assert second.total_new == 0
        # إعادة الاستيراد: الصفوف موجودة بالفعل — مش تكرار جديد، ومفيش داتا ضاعت
        assert second.total_already_stored == 2
        assert second.total_duplicates == 0
        assert len(target.data_rows("TBL_Data")) == 2
        assert "موجود بالفعل: 2" in target.files[-1]["message"]

    def test_same_rows_in_two_destinations_are_both_kept(self, tmp_path):
        """فهرس التكرار بقى لكل جدول على حدة — مش واحد للكل."""
        folder_a = tmp_path / "BranchA"
        folder_b = tmp_path / "BranchB"
        folder_a.mkdir()
        folder_b.mkdir()
        write_csv(folder_a, "a.csv", [HEADER, ROW_A])
        write_csv(folder_b, "b.csv", [HEADER, ROW_A])

        target = FakeTarget()
        orch_a, _ = make_orchestrator(folder_a, target)
        assert orch_a.run().total_new == 1

        orch_b, _ = make_orchestrator(folder_b, target)
        report_b = orch_b.run()

        assert report_b.total_new == 1, "الصف نفسه لازم يتسجل في الجدول التاني"
        assert len(target.data_rows("TBL_BranchA")) == 1
        assert len(target.data_rows("TBL_BranchB")) == 1

    def test_new_column_evolves_existing_table(self, tmp_path):
        folder = tmp_path / "Data"
        folder.mkdir()
        write_csv(folder, "a.csv", [HEADER, ROW_A])

        target = FakeTarget()
        orch, _ = make_orchestrator(folder, target)
        orch.run()

        write_csv(folder, "b.csv", [HEADER + ",CDAT11", ROW_A + ",2024-05-05"])
        orch2, _ = make_orchestrator(folder, target)
        report = orch2.run()

        assert report.ok
        assert "CDAT11" in target.tables["TBL_Data"]["columns"]


class TestDuplicateRowsAreReported:
    """
    صفوف متطابقة بالحرف بتتشال وقت النشر (عشان إعادة الاستيراد آمنة)، بس
    لازم تتعد وتظهر للمستخدم — مش تختفي من غير رقم.
    """

    def test_two_identical_rows_in_one_file_are_counted(self, tmp_path):
        folder = tmp_path / "Data"
        folder.mkdir()
        # إيداعين متطابقين في نفس الكشف
        write_csv(folder, "statement.csv", [HEADER, ROW_A, ROW_A])

        target = FakeTarget()
        orch, messages = make_orchestrator(folder, target)
        report = orch.run()

        assert report.total_new == 1
        assert report.total_duplicates == 1, "الصف المتطابق لازم يتعد"
        assert len(target.data_rows("TBL_Data")) == 1
        # الرقم اتسجل في سجل الملفات
        assert "مكرر: 1" in target.files[-1]["message"]
        # والتقرير بيقوله للمستخدم مش بيسكت عنه
        lines = report.summary_lines()
        assert any("مكرر: 1" in line for line in lines)
        assert any("صف مطابق اتشال" in line for line in lines)

    def test_clean_run_says_nothing_about_duplicates(self, tmp_path):
        folder = tmp_path / "Data"
        folder.mkdir()
        write_csv(folder, "a.csv", [HEADER, ROW_A, ROW_B])

        target = FakeTarget()
        orch, _ = make_orchestrator(folder, target)
        report = orch.run()

        assert report.total_duplicates == 0
        assert not any("صف مطابق اتشال" in line for line in report.summary_lines())
        assert target.files[-1]["message"] == ""

    def test_same_row_in_two_files_of_one_run_is_counted_as_already_stored(self, tmp_path):
        """نفس الحركة في ملفين في نفس التشغيل: واحدة تتسجل، والتانية تتعد."""
        folder = tmp_path / "Data"
        folder.mkdir()
        write_csv(folder, "a.csv", [HEADER, ROW_A])
        write_csv(folder, "b.csv", [HEADER, ROW_A])

        target = FakeTarget()
        orch, _ = make_orchestrator(folder, target)
        report = orch.run()

        assert report.total_new == 1
        assert report.total_duplicates == 0
        assert report.total_already_stored == 1
        assert len(target.data_rows("TBL_Data")) == 1
        # الصف اللي في الملف التاني ليه رقم متسجل
        assert any("موجود بالفعل: 1" in f["message"] for f in target.files)

    def test_the_run_summary_in_the_runs_table_carries_the_duplicate_count(self, tmp_path):
        folder = tmp_path / "Data"
        folder.mkdir()
        write_csv(folder, "a.csv", [HEADER, ROW_A, ROW_A])

        target = FakeTarget()
        orch, _ = make_orchestrator(folder, target)
        orch.run()

        summary = target.runs[orch.run_id]["summary"]
        assert "مكرر: 1" in summary


class TestMalformedData:
    def test_bad_csv_line_is_counted_not_silently_skipped(self, tmp_path):
        folder = tmp_path / "Data"
        folder.mkdir()
        bad_row = "3,000125,57,2024-02-02,300.00,علي,extra,fields"
        write_csv(folder, "a.csv", [HEADER, ROW_A, bad_row, ROW_B])

        target = FakeTarget()
        orch, messages = make_orchestrator(folder, target)
        report = orch.run()

        assert report.total_rejects >= 1
        assert not report.ok
        outcome = report.files[0]
        assert outcome.status == FileOutcome.COMPLETED_WITH_REJECTS
        assert outcome.rejects.reasons
        # مفيش JOB DONE لما فيه صفوف مرفوضة
        assert not any("🏁 JOB DONE" in m for m in messages)
        assert any("مشاكل" in m and "🏁 JOB DONE" not in m for m in messages)


class TestWriteFailures:
    def test_publish_failure_marks_file_failed(self, tmp_path):
        folder = tmp_path / "Data"
        folder.mkdir()
        write_csv(folder, "a.csv", [HEADER, ROW_A])

        target = FakeTarget()
        target.fail_publish = True
        orch, messages = make_orchestrator(folder, target)
        report = orch.run()

        assert not report.ok
        assert report.files[0].status == FileOutcome.FAILED
        assert "write failed" in report.files[0].error
        assert not any("🏁 JOB DONE" in m for m in messages)
        assert target.files[-1]["status"] == FileOutcome.FAILED

    def test_staging_failure_marks_file_failed(self, tmp_path):
        folder = tmp_path / "Data"
        folder.mkdir()
        write_csv(folder, "a.csv", [HEADER, ROW_A])

        target = FakeTarget()
        target.fail_stage = True
        orch, _ = make_orchestrator(folder, target)
        report = orch.run()

        assert report.files[0].status == FileOutcome.FAILED
        assert not report.ok

    def test_staging_table_is_per_run(self, tmp_path):
        folder = tmp_path / "Data"
        folder.mkdir()
        write_csv(folder, "a.csv", [HEADER, ROW_A])

        target = FakeTarget()
        orch, _ = make_orchestrator(folder, target)
        orch.run()

        assert all(staging.startswith("STG_TBL_Data_") for staging in target.staged)
        assert all(orch.run_id in staging for staging in target.staged)


class TestUnknownRowCount:
    def test_unknown_rowcount_falls_back_to_expected_count(self, tmp_path):
        folder = tmp_path / "Data"
        folder.mkdir()
        write_csv(folder, "a.csv", [HEADER, ROW_A, ROW_B])

        target = FakeTarget()
        original_publish = target.publish

        def publish_returning_none(*args, **kwargs):
            original_publish(*args, **kwargs)
            return None  # السيرفر مابلّغش بعدد الصفوف

        target.publish = publish_returning_none

        orch, _ = make_orchestrator(folder, target)
        report = orch.run()

        assert report.files[0].new_rows == 2
        assert report.ok


class TestEmptyAndUnsupported:
    def test_empty_folder_reports_fatal(self, tmp_path):
        folder = tmp_path / "Empty"
        folder.mkdir()

        target = FakeTarget()
        orch, _ = make_orchestrator(folder, target)
        report = orch.run()

        assert not report.ok
        assert report.fatal_error

    def test_unsupported_extension_marks_failed(self, tmp_path):
        folder = tmp_path / "Data"
        folder.mkdir()
        write_csv(folder, "a.csv", [HEADER, ROW_A])
        with open(os.path.join(str(folder), "x.txt"), "w", encoding="utf-8") as handle:
            handle.write("hello")

        target = FakeTarget()
        orch, _ = make_orchestrator(folder, target)
        orch.run()

        outcome = orch._process_file(
            os.path.join(str(folder), "x.txt"), 1, 1,
            set(orch.global_schema_map.keys()), ["CBR"],
        )
        assert outcome.status == FileOutcome.FAILED
        assert "صيغة ملف غير مدعومة" in outcome.error
