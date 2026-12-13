# -*- coding: utf-8 -*-
"""
إضافات المستودع: جدول الرفض اللي بيحفظ الصف نفسه، وجدول التسميات اللي بياخد
صف الترويسة العربي بره جدول البيانات.

الجدولين إضافيين: لو الحساب مالوش صلاحية إنشائهم، التشغيل بيكمل ويتكتب تحذير.
"""
import os

import pytest

from etl import ETLOrchestrator
from etl_logic import RejectLog
from tests.fake_target import FakeTarget

HEADER = "CBR,CNO,CCER,CDAT1,CAMT,CNAME,CDAT10"
ROW_A = "1,000123,55,2024-01-31,100.50,أحمد محمد,"
BAD_ROW = "2,000124,56,2024-02-01,200.00,اسم,2024-05-01,زيادة"


def write_lines(folder, name, lines):
    path = os.path.join(str(folder), name)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")
    return path


def make_orchestrator(folder, target, logs=None):
    messages = logs if logs is not None else []
    return ETLOrchestrator(
        "server", "db", None, None, str(folder),
        lambda msg, level="INFO": messages.append(msg),
        target=target,
    ), messages


@pytest.fixture(autouse=True)
def _chdir_tmp(tmp_path, monkeypatch):
    workdir = tmp_path / "workdir"
    workdir.mkdir()
    monkeypatch.chdir(workdir)


class TestColumnLabels:
    def test_labels_are_stored_in_their_own_table(self, tmp_path):
        folder = tmp_path / "Data"
        folder.mkdir()
        write_lines(folder, "a.csv", [HEADER, ROW_A])

        target = FakeTarget()
        orch, _ = make_orchestrator(folder, target)
        report = orch.run()

        assert report.ok, report.summary_lines()
        labels = target.labels.get("TBL_Data", {})
        assert "CBR" in labels

    def test_no_decor_row_is_inserted_into_the_fact_table(self, tmp_path):
        folder = tmp_path / "Data"
        folder.mkdir()
        write_lines(folder, "a.csv", [HEADER, ROW_A])

        target = FakeTarget()
        orch, _ = make_orchestrator(folder, target)
        orch.run()

        rows = target.tables["TBL_Data"]["rows"]
        assert all(row.get("SYS_FILE") != "HEADER" for row in rows)
        assert all(row.get("SYS_HASH") != "HEADER_DECOR_ARABIC_ONLY" for row in rows)


class TestRejectedRows:
    def test_a_bad_line_is_stored_with_its_text(self, tmp_path):
        folder = tmp_path / "Data"
        folder.mkdir()
        write_lines(folder, "a.csv", [HEADER, ROW_A, BAD_ROW])

        target = FakeTarget()
        orch, _ = make_orchestrator(folder, target)
        orch.run()

        assert target.rejected, "مفيش صف مرفوض اتسجل"
        entry = target.rejected[0]
        assert entry["file_name"] == "a.csv"
        assert entry["destination"] == "TBL_Data"
        assert "تالف" in entry["reason"]
        assert "000124" in entry["row"]

    def test_reject_log_keeps_a_bounded_sample(self):
        log = RejectLog()
        for index in range(RejectLog.SAMPLE_LIMIT + 10):
            log.add(1, "سبب", sample=f"row-{index}")

        assert log.count == RejectLog.SAMPLE_LIMIT + 10
        assert len(log.samples) == RejectLog.SAMPLE_LIMIT
        assert log.samples[0]["row"] == "row-0"

    def test_merge_keeps_samples(self):
        first, second = RejectLog(), RejectLog()
        first.add(2, "سبب", sample="a")
        second.add(3, "سبب تاني", sample="b")

        first.merge(second)
        assert first.count == 5
        assert [s["row"] for s in first.samples] == ["a", "b"]


class TestBestEffort:
    def test_the_run_survives_a_target_without_the_new_tables(self, tmp_path):
        folder = tmp_path / "Data"
        folder.mkdir()
        write_lines(folder, "a.csv", [HEADER, ROW_A])

        class NoExtras(FakeTarget):
            def record_column_labels(self, table, labels):
                raise RuntimeError("جدول التسميات مش موجود")

            def record_rejects(self, *args, **kwargs):
                raise RuntimeError("جدول الرفض مش موجود")

        target = NoExtras()
        orch, messages = make_orchestrator(folder, target)
        report = orch.run()

        assert report.ok, report.summary_lines()
        assert any("تعذر تسجيل تسميات الأعمدة" in m for m in messages)
