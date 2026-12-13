# -*- coding: utf-8 -*-
"""
اختبارات قواعد الحركة في الأستاذ العام.

الشاشة بقت بتعرض كل حركة بنوعها (إضافة/خصم) ومبلغها، ومفيش أي رصيد، فالنوع
لازم يطلع صح من كود الحركة في كل الحالات — بما فيها الأكواد غير المعروفة.
"""
import pytest

import ledger
from ledger import (
    ADDITION,
    CREDIT,
    DEBIT,
    DEDUCTION,
    movement_amount,
    movement_direction,
    movement_type,
    movement_type_label,
    normalize_code,
    summarize,
    to_amount,
)


class TestDirectionFromCode:
    @pytest.mark.parametrize("code", ["1", "4", 1, 4, " 1 ", "4.0"])
    def test_credit_codes_are_additions(self, code):
        assert movement_direction(code, 0) == CREDIT
        assert movement_type(code, 100) == ADDITION

    @pytest.mark.parametrize("code", ["2", "3", 2, 3, " 3 ", "2.0"])
    def test_debit_codes_are_deductions(self, code):
        assert movement_direction(code, 0) == DEBIT
        assert movement_type(code, 100) == DEDUCTION

    def test_code_wins_over_the_sign(self):
        # الكود هو المصدر: كود دائن بيفضل إضافة حتى لو المبلغ بالسالب
        assert movement_type("1", -500) == ADDITION
        assert movement_type("2", 500) == DEDUCTION


class TestUnknownCodes:
    def test_negative_amount_is_an_addition(self):
        assert movement_type("9", -250.0) == ADDITION

    def test_positive_amount_is_a_deduction(self):
        assert movement_type("9", 250.0) == DEDUCTION

    def test_zero_amount_is_an_addition(self):
        assert movement_type("", 0) == ADDITION

    def test_missing_code_uses_the_sign(self):
        assert movement_type(None, -10) == ADDITION
        assert movement_type(None, 10) == DEDUCTION


class TestAmounts:
    def test_amount_is_always_positive(self):
        assert movement_amount(-1234.5) == 1234.5
        assert movement_amount(1234.5) == 1234.5

    def test_text_amounts_from_the_grid(self):
        assert to_amount("1,234.50") == 1234.5
        assert to_amount("") == 0.0
        assert to_amount(None) == 0.0
        assert to_amount("abc") == 0.0

    def test_nan_is_zero(self):
        assert to_amount(float("nan")) == 0.0


class TestCodeNormalisation:
    def test_strips_data_dot_zero(self):
        assert normalize_code("4.0") == "4"
        assert normalize_code(3) == "3"
        assert normalize_code(None) == ""


class TestLabels:
    def test_arabic_and_english(self):
        assert movement_type_label("1", 10) == "إضافة"
        assert movement_type_label("2", 10) == "خصم"
        assert movement_type_label("1", 10, lang="en") == "Addition"
        assert movement_type_label("2", 10, lang="en") == "Deduction"


class TestSummarize:
    def test_totals_are_movement_sums_not_balances(self):
        rows = [
            {"movement": ADDITION, "amount": 100.0},
            {"movement": DEDUCTION, "amount": 40.0},
            {"movement": ADDITION, "amount": 60.0},
        ]
        summary = summarize(rows)
        assert summary["count"] == 3
        assert summary["additions"] == 160.0
        assert summary["deductions"] == 40.0

    def test_empty(self):
        assert summarize([]) == {"count": 0, "additions": 0.0, "deductions": 0.0}


class TestNoBalanceAnywhere:
    def test_ledger_module_has_no_balance_logic(self):
        """قواعد الحركة مفيهاش أي حساب رصيد — ده شرط الشاشة الجديدة."""
        with open(ledger.__file__, encoding="utf-8") as handle:
            source = handle.read()
        for forbidden in ("running_balance", "opening_balance", "closing_balance", "balance +="):
            assert forbidden not in source, forbidden


class TestBuildMovementRows:
    """تحويل صفوف الاستعلام لصفوف الشاشة — بالبيانات اللي بتيجي فعلاً من SQL."""

    def test_dataframe_rows(self):
        import pandas as pd

        from ledger import build_movement_rows

        frame = pd.DataFrame({
            "ADATM": ["20240115", "20240116", "20240117"],
            "ABIAN": ["إيداع", None, "شيك"],
            "AAMT": [-1000.0, 250.5, 0.0],
            "ASEQ": [11, 12, 13],
            "ACOD1": ["1", "2", "9"],
        })
        rows = build_movement_rows(frame.itertuples(index=False))
        assert [r["movement"] for r in rows] == [ADDITION, DEDUCTION, ADDITION]
        assert [r["amount"] for r in rows] == [1000.0, 250.5, 0.0]
        assert rows[0]["nseq"] == "11"
        assert rows[1]["desc"] == ""
        assert rows[2]["code"] == "9"

    def test_nan_date_becomes_empty(self):
        from ledger import build_movement_rows

        rows = build_movement_rows([{"ADATM": float("nan"), "ABIAN": "x", "AAMT": 5,
                                     "ASEQ": None, "ACOD1": "2"}])
        assert rows[0]["date"] == ""
        assert rows[0]["nseq"] == ""
        assert rows[0]["movement"] == DEDUCTION

    def test_no_balance_key_in_rows(self):
        from ledger import build_movement_rows

        rows = build_movement_rows([{"ADATM": "20240101", "ABIAN": "x", "AAMT": 1,
                                     "ASEQ": 1, "ACOD1": "1"}])
        assert "balance" not in rows[0]
        assert set(rows[0]) == {"date", "nseq", "desc", "movement", "amount", "code"}
