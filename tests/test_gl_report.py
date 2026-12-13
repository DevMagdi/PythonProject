# -*- coding: utf-8 -*-
"""اختبارات تجهيز تقرير الأستاذ العام — نفس التجهيز للشاشة والتصدير، وبدون أرصدة."""
import gl_report
from gl_report import parse_date_safe, prepare_report
from ledger import ADDITION, DEDUCTION, build_movement_rows


def sample_rows():
    return build_movement_rows([
        {"ADATM": "20240115", "ABIAN": "إيداع", "AAMT": -1000.0, "ASEQ": 11, "ACOD1": "1"},
        {"ADATM": "20240116", "ABIAN": "شيك", "AAMT": 250.5, "ASEQ": 12, "ACOD1": "2"},
        {"ADATM": "20240116", "ABIAN": "عمولة", "AAMT": 40.0, "ASEQ": 13, "ACOD1": "3"},
        {"ADATM": "20240120", "ABIAN": "تحويل", "AAMT": -600.0, "ASEQ": 14, "ACOD1": "4"},
    ])


class TestReportShape:
    def test_rows_have_the_legacy_five_columns(self):
        report = prepare_report(sample_rows(), {"gl_acc_name": "حساب", "branch_name": "فرع"})
        assert all(len(row) == 5 for row in report["rows"])
        date_text, nseq, desc, movement, amount = report["rows"][0]
        assert date_text == "20240115"
        assert nseq == "11"
        assert desc == "إيداع"
        assert movement == ADDITION
        assert amount == 1000.0

    def test_no_balance_anywhere_in_the_report(self):
        report = prepare_report(sample_rows(), {})
        for key in ("opening", "closing", "balance", "running"):
            assert not any(key in name for name in report), key
        assert "balance" not in str(report["totals"])

    def test_totals_are_movement_sums(self):
        report = prepare_report(sample_rows(), {})
        assert report["totals"]["count"] == 4
        assert report["totals"]["additions"] == 1600.0
        assert report["totals"]["deductions"] == 290.5

    def test_movement_types_are_derived_per_row(self):
        report = prepare_report(sample_rows(), {})
        assert [row[3] for row in report["rows"]] == [ADDITION, DEDUCTION, DEDUCTION, ADDITION]


class TestDates:
    def test_dates_are_inferred_when_meta_is_empty(self):
        report = prepare_report(sample_rows(), {})
        assert report["date_from"] == "2024-01-15"
        assert report["date_to"] == "2024-01-20"

    def test_meta_dates_win(self):
        report = prepare_report(sample_rows(), {"date_from": "2024-01-01", "date_to": "2024-01-31"})
        assert report["date_from"] == "2024-01-01"
        assert report["date_to"] == "2024-01-31"

    def test_parse_date_safe(self):
        assert parse_date_safe("20240115").isoformat() == "2024-01-15"
        assert parse_date_safe("2024-01-15 00:00:00").isoformat() == "2024-01-15"
        assert parse_date_safe("15/01/2024").isoformat() == "2024-01-15"
        assert parse_date_safe("") is None
        assert parse_date_safe("مش تاريخ") is None


class TestDailyAndTop:
    def test_daily_totals_split_by_movement(self):
        report = prepare_report(sample_rows(), {})
        assert report["daily"]["20240116"] == {"additions": 0.0, "deductions": 290.5}
        assert report["daily"]["20240115"] == {"additions": 1000.0, "deductions": 0.0}
        assert report["daily_days"] == ["20240115", "20240116", "20240120"]

    def test_top_five_per_type(self):
        rows = build_movement_rows([
            {"ADATM": "20240101", "ABIAN": f"إضافة {i}", "AAMT": -float(i), "ASEQ": i, "ACOD1": "1"}
            for i in range(1, 8)
        ])
        report = prepare_report(rows, {})
        assert len(report["top_additions"]) == 5
        assert [r[4] for r in report["top_additions"]] == [7.0, 6.0, 5.0, 4.0, 3.0]
        assert report["top_deductions"] == []


class TestEmpty:
    def test_empty_rows(self):
        report = prepare_report([], {})
        assert report["rows"] == []
        assert report["totals"] == {"count": 0, "additions": 0.0, "deductions": 0.0}
        assert report["daily_days"] == []

    def test_module_has_no_balance_logic(self):
        with open(gl_report.__file__, encoding="utf-8") as handle:
            source = handle.read()
        for forbidden in ("running_balance", "opening_balance", "closing_balance"):
            assert forbidden not in source, forbidden
