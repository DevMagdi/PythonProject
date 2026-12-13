# -*- coding: utf-8 -*-
"""اختبارات أدوات مشتركة: معرّفات SQL، المبالغ، التواريخ، RequestGate."""
import threading

import pytest

from utils import (
    RequestGate,
    format_date_value,
    format_money,
    parse_money,
    qualified_table,
    quote_identifier,
    strip_qualified_name,
)


class TestQuoteIdentifier:
    def test_simple_name(self):
        assert quote_identifier("TBL_Branches") == "[TBL_Branches]"

    def test_strips_existing_brackets(self):
        assert quote_identifier("[dbo]") == "[dbo]"

    def test_allows_arabic_and_spaces(self):
        assert quote_identifier("جدول الحركات 2024") == "[جدول الحركات 2024]"

    @pytest.mark.parametrize("bad", [
        "TBL; DROP TABLE X",
        "TBL]",
        "[TBL",
        "TBL'--",
        "TBL\x00",
        "TBL\nDROP",
        "",
        "   ",
        None,
    ])
    def test_rejects_injection_shapes(self, bad):
        with pytest.raises(ValueError):
            quote_identifier(bad)

    def test_rejects_too_long(self):
        with pytest.raises(ValueError):
            quote_identifier("T" * 200)


class TestQualifiedTable:
    def test_default_schema(self):
        assert qualified_table("Movements") == "[dbo].[Movements]"

    def test_custom_schema(self):
        assert qualified_table("Movements", "reporting") == "[reporting].[Movements]"

    def test_schema_is_validated_too(self):
        with pytest.raises(ValueError):
            qualified_table("Movements", "dbo; DROP TABLE X")


class TestStripQualifiedName:
    @pytest.mark.parametrize("raw,expected", [
        ("[dbo].[TBL_1]", "TBL_1"),
        ("dbo.TBL_1", "TBL_1"),
        ("TBL_1", "TBL_1"),
        ("  [TBL_1]  ", "TBL_1"),
        ("", ""),
        (None, ""),
    ])
    def test_strips(self, raw, expected):
        assert strip_qualified_name(raw) == expected


class TestMoney:
    def test_format_money(self):
        assert format_money(1234.5) == "1,234.50"
        assert format_money("12") == "12.00"
        assert format_money(None) == "0.00"

    def test_parse_money(self):
        assert parse_money("1,234.50") == 1234.50
        assert parse_money("(لا يوجد)") == 0.0
        assert parse_money(None) == 0.0
        assert parse_money("-99.5") == -99.5

    def test_round_trip(self):
        assert format_money(parse_money("2,000.75")) == "2,000.75"


class TestDateValue:
    def test_eight_digits(self):
        assert format_date_value("20240131") == "2024-01-31"

    def test_datetime_with_time(self):
        assert format_date_value("2024-01-31 00:00:00") == "2024-01-31"

    def test_keeps_text_when_not_a_date(self):
        assert format_date_value("غير متاح") == "غير متاح"

    def test_empty(self):
        assert format_date_value("") == ""


class TestRequestGate:
    def test_begin_increments(self):
        gate = RequestGate()
        assert gate.begin() == 1
        assert gate.begin() == 2

    def test_only_latest_is_current(self):
        gate = RequestGate()
        first = gate.begin()
        second = gate.begin()
        assert not gate.is_current(first)
        assert gate.is_current(second)

    def test_invalidate_cancels_everything(self):
        gate = RequestGate()
        token = gate.begin()
        gate.invalidate()
        assert not gate.is_current(token)

    def test_thread_safety(self):
        gate = RequestGate()
        tokens = []
        lock = threading.Lock()

        def worker():
            for _ in range(100):
                token = gate.begin()
                with lock:
                    tokens.append(token)

        threads = [threading.Thread(target=worker) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert len(tokens) == 800
        assert len(set(tokens)) == 800
        assert max(tokens) == 800
