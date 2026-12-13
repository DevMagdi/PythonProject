# -*- coding: utf-8 -*-
"""اختبارات منطق الـ ETL النقي: الهيدر، التطبيع، الهاش، الرفض، التقرير."""
import pandas as pd
import pytest

from etl_logic import (
    FileOutcome,
    RejectLog,
    RunReport,
    align_columns,
    clean_header,
    compute_row_hashes,
    detect_header_row,
    garbage_mask,
    prepare_chunk,
    staging_table_name,
)


class TestCleanHeader:
    @pytest.mark.parametrize("raw,expected", [
        ("CBR", "CBR"),
        (" cbr ", "cbr"),
        ("CBR No.", "CBR_No"),
        ("رقم المستند", "رقم_المستند"),
        ("", "UNK"),
        (None, "UNK"),
        (float("nan"), "UNK"),
    ])
    def test_clean(self, raw, expected):
        assert clean_header(raw) == expected


class TestDetectHeader:
    def test_finds_known_row(self):
        df = pd.DataFrame([["", "", ""], ["CBR", "CNO", "CCER"], ["1", "2", "3"]])
        index, cols = detect_header_row(df, {"CBR", "CNO"})
        assert index == 1
        assert cols == ["CBR", "CNO", "CCER"]

    def test_returns_none_when_unknown(self):
        df = pd.DataFrame([["a", "b"], ["c", "d"]])
        index, cols = detect_header_row(df, {"CBR"})
        assert index is None
        assert cols == []

    def test_empty_frame(self):
        index, cols = detect_header_row(pd.DataFrame(), {"CBR"})
        assert index is None


class TestAlignColumns:
    def test_same_count(self):
        df = pd.DataFrame([["1", "2"], ["3", "4"]])
        aligned, reason = align_columns(df, ["CBR", "CNO"])
        assert reason is None
        assert list(aligned.columns) == ["CBR", "CNO"]

    def test_mismatch_is_reported_not_swallowed(self):
        df = pd.DataFrame([["1", "2", "3"]])
        aligned, reason = align_columns(df, ["CBR", "CNO"])
        assert aligned is None
        assert "3" in reason and "2" in reason


class TestGarbageMask:
    def test_flags_excel_junk(self):
        series = pd.Series(["d,f", "FDW", "000123", "0.0", "عادي"])
        mask = garbage_mask(series)
        assert list(mask) == [True, True, False, True, False]


class TestPrepareChunk:
    def test_keeps_leading_zeros(self):
        df = pd.DataFrame({"CNO": ["000123", "001"], "CAMT": ["100.50", "5"]})
        out = prepare_chunk(df, ["CNO", "CAMT"])
        assert list(out["CNO"]) == ["000123", "001"]
        assert list(out["CAMT"]) == ["100.50", "5"]

    def test_does_not_round_numbers(self):
        df = pd.DataFrame({"CAMT": ["1234567890123456789", "1.239"]})
        out = prepare_chunk(df, ["CAMT"])
        assert list(out["CAMT"]) == ["1234567890123456789", "1.239"]

    def test_formats_date_columns(self):
        df = pd.DataFrame({"CDATE1": ["2024-01-31 00:00:00", "غير متاح"]})
        out = prepare_chunk(df, ["CDATE1"])
        assert list(out["CDATE1"]) == ["2024-01-31", "غير متاح"]

    def test_non_date_columns_are_untouched(self):
        df = pd.DataFrame({"CDAT1": ["2024-01-31 00:00:00"]})
        out = prepare_chunk(df, ["CDAT1"])
        assert list(out["CDAT1"]) == ["2024-01-31 00:00:00"]

    def test_empty_frame(self):
        assert prepare_chunk(pd.DataFrame(), ["CBR"]).empty


class TestRowHashes:
    def test_same_values_same_hash(self):
        a = pd.DataFrame({"CNO": ["1"], "CAMT": ["5"]})
        b = pd.DataFrame({"CNO": ["1"], "CAMT": ["5"]})
        assert compute_row_hashes(a, "TBL_A", ["CNO", "CAMT"]) == compute_row_hashes(b, "TBL_A", ["CNO", "CAMT"])

    def test_different_values_different_hash(self):
        a = pd.DataFrame({"CNO": ["1"], "CAMT": ["5"]})
        b = pd.DataFrame({"CNO": ["1"], "CAMT": ["6"]})
        assert compute_row_hashes(a, "TBL_A", ["CNO", "CAMT"]) != compute_row_hashes(b, "TBL_A", ["CNO", "CAMT"])

    def test_concatenation_collision_is_gone(self):
        """['AB','C'] و ['A','BC'] كانوا بيطلعوا نفس الهاش في الطريقة القديمة."""
        a = pd.DataFrame({"C1": ["AB"], "C2": ["C"]})
        b = pd.DataFrame({"C1": ["A"], "C2": ["BC"]})
        assert compute_row_hashes(a, "TBL_A", ["C1", "C2"]) != compute_row_hashes(b, "TBL_A", ["C1", "C2"])

    def test_destination_scoping(self):
        df = pd.DataFrame({"CNO": ["1"]})
        assert compute_row_hashes(df, "TBL_A", ["CNO"]) != compute_row_hashes(df, "TBL_B", ["CNO"])

    def test_null_vs_empty_string_differ(self):
        a = pd.DataFrame({"CNO": [None]})
        b = pd.DataFrame({"CNO": [""]})
        assert compute_row_hashes(a, "T", ["CNO"]) != compute_row_hashes(b, "T", ["CNO"])

    def test_hash_is_sha256_hex(self):
        df = pd.DataFrame({"CNO": ["1"]})
        digest = compute_row_hashes(df, "T", ["CNO"])[0]
        assert len(digest) == 64
        int(digest, 16)

    def test_empty_frame(self):
        assert compute_row_hashes(pd.DataFrame(), "T", ["CNO"]) == []


class TestStagingName:
    def test_includes_run_and_destination(self):
        assert staging_table_name("TBL_Folder", "20240101_120000_abcdef") == "STG_TBL_Folder_20240101_120000_abcdef"

    def test_sanitises(self):
        name = staging_table_name("TBL-With Spaces!", "run-1")
        assert name == "STG_TBL_With_Spaces_run_1"

    def test_shortened(self):
        assert len(staging_table_name("T" * 200, "run")) <= 120


class TestRejectLog:
    def test_counts_and_reasons(self):
        log = RejectLog()
        log.add(2, "سطر تالف")
        log.add(1, "عدد أعمدة مختلف")
        log.add(0, "مش مهم")
        assert log.count == 3
        assert log.reasons == {"سطر تالف": 2, "عدد أعمدة مختلف": 1}
        assert "سطر تالف" in log.describe()

    def test_merge(self):
        a = RejectLog()
        a.add(1, "x")
        b = RejectLog()
        b.add(2, "x")
        a.merge(b)
        assert a.count == 3 and a.reasons["x"] == 3

    def test_describe_empty(self):
        assert RejectLog().describe() == ""


class TestRunReport:
    def _outcome(self, status, new_rows=0, rejects=0):
        outcome = FileOutcome("f.csv")
        outcome.status = status
        outcome.new_rows = new_rows
        if rejects:
            outcome.rejects.add(rejects, "سبب")
        return outcome

    def test_ok_when_clean(self):
        report = RunReport("run1")
        report.add(self._outcome(FileOutcome.COMPLETED, new_rows=10))
        assert report.ok
        assert report.total_new == 10

    def test_not_ok_when_file_failed(self):
        report = RunReport("run1")
        report.add(self._outcome(FileOutcome.FAILED))
        assert not report.ok
        assert len(report.failed_files) == 1

    def test_not_ok_when_rows_rejected(self):
        report = RunReport("run1")
        report.add(self._outcome(FileOutcome.COMPLETED_WITH_REJECTS, new_rows=5, rejects=2))
        assert not report.ok
        assert report.total_rejects == 2

    def test_not_ok_when_stopped_or_fatal(self):
        report = RunReport("run1")
        report.add(self._outcome(FileOutcome.COMPLETED, new_rows=1))
        report.stopped = True
        assert not report.ok
        report.stopped = False
        report.fatal_error = "خطأ"
        assert not report.ok

    def test_summary_lines_mention_every_file(self):
        report = RunReport("run1")
        report.add(self._outcome(FileOutcome.COMPLETED, new_rows=3))
        report.add(self._outcome(FileOutcome.FAILED))
        text = "\n".join(report.summary_lines())
        assert "f.csv" in text
        assert "FAILED" in text
