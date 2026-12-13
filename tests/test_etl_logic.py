# -*- coding: utf-8 -*-
"""اختبارات منطق الـ ETL النقي: الهيدر، التطبيع، الهاش، الرفض، التقرير."""
import pandas as pd
import pytest

from etl_logic import (
    DATE_ORDER_DAY_FIRST,
    DATE_ORDER_ISO,
    DATE_ORDER_MONTH_FIRST,
    DateFormatError,
    FileOutcome,
    duplicate_cell_text,
    file_log_message,
    parse_file_log_message,
    RejectLog,
    RunReport,
    align_columns,
    blank_row_mask,
    clean_header,
    compute_row_hashes,
    detect_date_order,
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
        """سطور إعدادات Excel بس — المطابقة على القيمة الكاملة."""
        series = pd.Series(["d,f", "FDW", "???", "Code", "000123", "عادي"])
        mask = garbage_mask(series)
        assert list(mask) == [True, True, True, True, False, False]

    @pytest.mark.parametrize("value", [
        "CustomerCode",   # كان بيتشال: "Code" جزء من النص
        "CODE123",        # كان بيتشال
        "Coding",         # كان بيتشال
        "code_client",    # كان بيتشال
        "0",              # كان بيتشال: اختبار الصفر على العمود الأول
        "0.00",           # كان بيتشال
        "0.5",            # كان بيتشال: ^0\.0 كانت بتقري 0.5 كسطر إعدادات
        "00",
    ])
    def test_real_values_are_not_garbage(self, value):
        """أي قيمة حقيقية في العمود الأول لازم تفضل — دي بيانات عميل."""
        assert list(garbage_mask(pd.Series([value]))) == [False]

    def test_blank_row_mask_only_when_the_whole_row_is_empty(self):
        frame = pd.DataFrame([
            ["", "", ""],
            ["0", "0.0", ""],
            ["0", "", "بيانات"],
            ["", "", "5"],
        ])
        assert list(blank_row_mask(frame)) == [True, True, False, False]

    def test_blank_row_mask_keeps_a_zero_customer_code_with_data(self):
        """كود عميل "0" مع بيانات في باقي الأعمدة مش صف فاضي."""
        frame = pd.DataFrame([["0", "100.50", "أحمد"]])
        assert list(blank_row_mask(frame)) == [False]

    def test_blank_row_mask_empty_frame(self):
        assert len(blank_row_mask(pd.DataFrame())) == 0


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
        df = pd.DataFrame({"CDATE1": ["2024-01-31 00:00:00", "2024-02-01"]})
        out = prepare_chunk(df, ["CDATE1"])
        assert list(out["CDATE1"]) == ["2024-01-31", "2024-02-01"]

    def test_an_empty_date_cell_stays_empty(self):
        """الخلية الفاضية "مفيش تاريخ" — مش قيمة غلط ومش خطأ."""
        df = pd.DataFrame({"CDATE1": ["2024-01-31", ""]})
        out = prepare_chunk(df, ["CDATE1"])
        assert list(out["CDATE1"]) == ["2024-01-31", ""]

    def test_non_date_columns_are_untouched(self):
        df = pd.DataFrame({"CDAT1": ["2024-01-31 00:00:00"]})
        out = prepare_chunk(df, ["CDAT1"])
        assert list(out["CDAT1"]) == ["2024-01-31 00:00:00"]

    def test_empty_frame(self):
        assert prepare_chunk(pd.DataFrame(), ["CBR"]).empty


class TestDateOrder:
    """
    الترتيب بيتحدد من قيم العمود، والقيمة النهائية لازم تكون هي التاريخ الصح.

    الأرقام دي من ملف بنك مصري حقيقي: "05/03/2026" هو 5 مارس مش 3 مايو.
    """

    def test_day_first_slash_dates_resolve_to_the_right_day(self):
        df = pd.DataFrame({"VALUE_DATE": ["05/03/2026", "13/03/2026", "31/12/2026"]})
        out = prepare_chunk(df, ["VALUE_DATE"])
        assert list(out["VALUE_DATE"]) == ["2026-03-05", "2026-03-13", "2026-12-31"]

    def test_a_day_above_twelve_proves_the_column_is_day_first(self):
        series = pd.Series(["01/02/2026", "25/02/2026"])
        assert detect_date_order(series) == DATE_ORDER_DAY_FIRST

    def test_a_month_above_twelve_proves_the_column_is_month_first(self):
        series = pd.Series(["02/25/2026", "03/01/2026"])
        assert detect_date_order(series) == DATE_ORDER_MONTH_FIRST

    def test_an_ambiguous_column_is_day_first(self):
        """كله تحت 13: مفيش دليل، والافتراضي المقصود يوم أولاً."""
        series = pd.Series(["05/03/2026", "07/04/2026"])
        assert detect_date_order(series) == DATE_ORDER_DAY_FIRST

    def test_an_ambiguous_column_is_read_the_same_way_in_every_row(self):
        df = pd.DataFrame({"VALUE_DATE": ["05/03/2026", "07/04/2026"]})
        out = prepare_chunk(df, ["VALUE_DATE"])
        assert list(out["VALUE_DATE"]) == ["2026-03-05", "2026-04-07"]

    def test_iso_column_is_detected_as_iso(self):
        series = pd.Series(["2026-03-05", "2026-12-31"])
        assert detect_date_order(series) == DATE_ORDER_ISO

    def test_iso_values_are_not_shifted(self):
        df = pd.DataFrame({"POSTING_DATE": ["2026-03-05", "2026-12-31"]})
        out = prepare_chunk(df, ["POSTING_DATE"])
        assert list(out["POSTING_DATE"]) == ["2026-03-05", "2026-12-31"]

    def test_compact_yyyymmdd_is_supported(self):
        df = pd.DataFrame({"DOC_DATE": ["20260305", "20261231"]})
        out = prepare_chunk(df, ["DOC_DATE"])
        assert list(out["DOC_DATE"]) == ["2026-03-05", "2026-12-31"]

    def test_iso_and_day_first_in_one_column_end_up_in_one_format(self):
        """ملف مختلط: المهم إن العمود مايطلعش بنوعين تاريخ في الآخر."""
        df = pd.DataFrame({"VALUE_DATE": ["2026-03-05", "13/03/2026"]})
        out = prepare_chunk(df, ["VALUE_DATE"])
        assert list(out["VALUE_DATE"]) == ["2026-03-05", "2026-03-13"]

    def test_an_unparseable_value_stops_the_file_and_names_the_value(self):
        df = pd.DataFrame({"VALUE_DATE": ["05/03/2026", "غير متاح", "مش تاريخ"]})
        with pytest.raises(DateFormatError) as error:
            prepare_chunk(df, ["VALUE_DATE"])
        message = str(error.value)
        assert "VALUE_DATE" in message
        assert "غير متاح" in message
        # الرقم في الرسالة = عدد القيم الغلط، مش عدد صفوف الملف
        assert "2" in message

    def test_a_nonsense_date_is_not_silently_kept_as_text(self):
        df = pd.DataFrame({"VALUE_DATE": ["31/02/2026"]})
        with pytest.raises(DateFormatError):
            prepare_chunk(df, ["VALUE_DATE"])

    def test_the_order_is_pinned_across_chunks(self):
        """
        الدفعة الأولى كلها تحت 13 (ملتبس)، والتانية فيها 25.

        من غير التثبيت، الدفعة الأولى كانت هتتقري يوم أولاً والتانية تتقرر
        من جديد — القرار بيتاخد مرة واحدة للعمود، والنتيجة واحدة في الدفعتين.
        """
        resolved = {}
        first = prepare_chunk(pd.DataFrame({"VALUE_DATE": ["05/03/2026"]}),
                              ["VALUE_DATE"], resolved=resolved)
        second = prepare_chunk(pd.DataFrame({"VALUE_DATE": ["25/03/2026"]}),
                               ["VALUE_DATE"], resolved=resolved)
        assert list(first["VALUE_DATE"]) == ["2026-03-05"]
        assert list(second["VALUE_DATE"]) == ["2026-03-25"]
        assert resolved == {"VALUE_DATE": DATE_ORDER_DAY_FIRST}

    def test_non_date_columns_never_raise_on_text(self):
        df = pd.DataFrame({"CNAME": ["غير متاح"]})
        out = prepare_chunk(df, ["CNAME"])
        assert list(out["CNAME"]) == ["غير متاح"]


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

    def test_null_and_empty_string_are_the_same_value(self):
        """
        خلية فاضية وخلية مش موجودة = "مفيش قيمة".

        قبل كده كانوا هاشين مختلفين، فالصف اللي جاي من ملف فيه العمود فاضي
        وملف تاني العمود نفسه مش موجود كان بيتكتب مرتين.
        """
        a = pd.DataFrame({"CNO": [None]})
        b = pd.DataFrame({"CNO": [""]})
        assert compute_row_hashes(a, "T", ["CNO"]) == compute_row_hashes(b, "T", ["CNO"])

    def test_hash_is_stable_across_different_column_sets(self):
        """
        نفس الصف من إطار بعمودين وإطار بعمود واحد، بنفس الـ schema = نفس الهاش.

        ده جوهر الإصلاح: الهاش على أعمدة الوجهة مش على أعمدة الملف.
        """
        schema = ["CNO", "CAMT"]
        two_columns = pd.DataFrame({"CNO": ["1"], "CAMT": [""]})
        one_column = pd.DataFrame({"CNO": ["1"]})
        assert (compute_row_hashes(two_columns, "T", ["CNO", "CAMT"], schema=schema)
                == compute_row_hashes(one_column, "T", ["CNO"], schema=schema))

    def test_schema_order_does_not_matter(self):
        df = pd.DataFrame({"CNO": ["1"], "CAMT": ["5"]})
        assert (compute_row_hashes(df, "T", ["CNO", "CAMT"], schema=["CNO", "CAMT"])
                == compute_row_hashes(df, "T", ["CNO", "CAMT"], schema=["CAMT", "CNO"]))

    def test_a_different_value_in_a_missing_column_still_differs(self):
        """عمود غايب قيمته "مفيش قيمة" — مش نفس صف فيه مبلغ حقيقي."""
        schema = ["CNO", "CAMT"]
        with_amount = pd.DataFrame({"CNO": ["1"], "CAMT": ["5"]})
        without = pd.DataFrame({"CNO": ["1"]})
        assert (compute_row_hashes(with_amount, "T", ["CNO", "CAMT"], schema=schema)
                != compute_row_hashes(without, "T", ["CNO"], schema=schema))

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


class TestDuplicateReporting:
    """الصفوف المتطابقة اللي بتتشال: عدّها، وتوضيحها في التقرير والسجل."""

    def _outcome(self, duplicates=0, already=0, rejects=0, error=""):
        outcome = FileOutcome("statement.csv")
        outcome.status = FileOutcome.COMPLETED
        outcome.new_rows = 5
        outcome.duplicate_rows = duplicates
        outcome.already_stored = already
        if rejects:
            outcome.rejects.add(rejects, "سطر تالف")
        outcome.error = error
        return outcome

    def test_file_summary_names_both_numbers(self):
        text = self._outcome(duplicates=2, already=7).summary()
        assert "2 مكرر" in text
        assert "7 موجود بالفعل" in text

    def test_run_report_totals(self):
        report = RunReport("run1")
        report.add(self._outcome(duplicates=2, already=7))
        report.add(self._outcome(duplicates=1, already=0))
        assert report.total_duplicates == 3
        assert report.total_already_stored == 7

    def test_summary_lines_say_out_loud_that_rows_were_dropped(self):
        report = RunReport("run1")
        report.add(self._outcome(duplicates=2, already=7))
        text = "\n".join(report.summary_lines())

        assert "مكرر: 2" in text
        assert "موجود بالفعل: 7" in text
        # سطر تحذير صريح عن الصفوف اللي مش هتتسجل
        assert "2 صف مطابق اتشال" in text
        # وسطر مختلف لإعادة الاستيراد الآمنة
        assert "إعادة استيراد آمنة" in text

    def test_a_run_that_filtered_rows_is_not_ok(self):
        """
        صف اتشال كسطر إعدادات = التشغيل مش ناجح.

        قبل كده filtered_rows مكانش بيتحسب في RunReport.ok، فالتقرير كان
        بيقول JOB DONE وصفوف حقيقية اتشالت في نفس التشغيل.
        """
        report = RunReport("run1")
        outcome = self._outcome()
        outcome.filtered_rows = 3
        report.add(outcome)
        assert not report.ok
        assert report.total_filtered == 3
        text = "\n".join(report.summary_lines())
        assert "أسطر مش بيانات: 3" in text
        assert "3 سطر اتشال" in text

    def test_a_clean_run_has_no_filtered_rows(self):
        report = RunReport("run1")
        report.add(self._outcome())
        assert report.ok
        assert report.total_filtered == 0

    def test_no_warning_line_when_nothing_was_dropped(self):
        report = RunReport("run1")
        report.add(self._outcome())
        text = "\n".join(report.summary_lines())
        assert "اتشال" not in text
        assert "إعادة استيراد" not in text

    def test_log_message_carries_the_numbers_before_the_reason(self):
        message = file_log_message(self._outcome(duplicates=2, already=7, rejects=1))
        assert message.startswith("مكرر: 2")
        assert "موجود بالفعل: 7" in message
        assert "سطر تالف" in message

    def test_log_message_keeps_the_numbers_even_if_the_column_truncates(self):
        """عمود MESSAGE قصير (1000 حرف) — الرقم لازم يبقى في أول النص."""
        long_reason = "س" * 2000
        outcome = FileOutcome("statement.csv")
        outcome.duplicate_rows = 4
        outcome.already_stored = 9
        outcome.rejects.add(1, long_reason)
        message = file_log_message(outcome)[:1000]
        assert "مكرر: 4" in message
        assert "موجود بالفعل: 9" in message

    def test_message_round_trips_through_the_parser(self):
        message = file_log_message(self._outcome(duplicates=3, already=12, rejects=1))
        assert parse_file_log_message(message) == (3, 12)

    def test_old_log_lines_have_no_numbers(self):
        assert parse_file_log_message("سطر تالف (2)") == (None, None)
        assert parse_file_log_message("") == (None, None)
        assert parse_file_log_message(None) == (None, None)

    def test_empty_message_when_nothing_to_say(self):
        assert file_log_message(self._outcome()) == ""

    def test_dashboard_cell_shows_the_numbers_or_a_dash(self):
        assert duplicate_cell_text(file_log_message(self._outcome(duplicates=3))) == "3"
        assert duplicate_cell_text(
            file_log_message(self._outcome(duplicates=3, already=12))
        ) == "3 (+12 موجود)"
        # سطر قديم من قبل الميزة: مفيش رقم متسجل — «-» مش صفر
        assert duplicate_cell_text("سطر تالف (2)") == "-"
