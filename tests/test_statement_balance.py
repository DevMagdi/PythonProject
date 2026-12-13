# -*- coding: utf-8 -*-
"""
اختبارات حساب كشف الحساب.

الباج اللي الاختبارات دي بتحرسه: استعلام الشاشة كان `SELECT TOP 5000 ... ORDER BY
ndatm ASC`، يعني أقدم 5000 حركة. الرصيد الجاري والرصيد الختامي كانوا بيتحسبوا
على الجزء ده بس، فأي عميل عنده أكتر من 5000 حركة كان بياخد رصيد غلط وكشف ناقص
من غير أي تنبيه.

الاختبارات بتقارن الحساب الجديد بالخوارزمية القديمة حرف بحرف (عشان نتأكد إن
الأرقام ماتغيرتش)، وبتتأكد إن مفيش سقف في الاستعلام، وإن الإجماليات بتتحسب
على كل الصفوف.
"""
import os
import random
from collections import namedtuple

import pytest

import statement_balance as sb

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

Record = namedtuple("Record", "ngl ncur ndatm nbian namt ncod1 nsb nseq ncod2")


# ---------------------------------------------------------------------------
# الخوارزمية القديمة — مرجع للمقارنة (منقولة حرفياً من الشاشة قبل التعديل)
# ---------------------------------------------------------------------------
def legacy_opening(history_rows):
    balance = 0.0
    for row in history_rows:
        code = str(row["ncod1"]).strip()
        amount = float(row["namt"] or 0.0)
        absolute = abs(amount)
        if code in ("3", "4"):
            balance -= absolute
        elif code in ("1", "2"):
            balance += absolute
        else:
            balance = balance - absolute if amount < 0 else balance + absolute
        if balance < 0 and str(row["ndatm"]).strip() <= "20160630":
            balance = 0.0
    return balance


def legacy_statement(rows, opening, pbal, date_from):
    running = opening
    passed_cutoff = bool(date_from) and date_from > "20160630"
    out = []
    for item in rows:
        if not passed_cutoff and item["ndatm_raw"] > "20160630":
            out.append({"balance": pbal, "is_settlement": True})
            running = pbal
            passed_cutoff = True
        running += item["credit"] - item["debit"]
        if running < 0 and item["ndatm_raw"] <= "20160630":
            running = 0.0
        item["balance"] = running
        out.append(item)
    return out


def movement(ndatm, ncod1, namt):
    credit, debit = sb.credit_debit(ncod1, namt)
    return {
        "ndatm_raw": ndatm,
        "ndatm_fmt": ndatm,
        "desc": "حركة",
        "credit": credit,
        "debit": debit,
        "trx_name": str(ncod1),
        "gl_main_name": "",
        "gl_sub": "",
        "nseq": "",
        "doc_code": "",
        "doc_name": "",
        "ncod1": ncod1,
        "namt": namt,
    }


# ---------------------------------------------------------------------------
# 1. قواعد الإشارة
# ---------------------------------------------------------------------------
class TestCreditDebit:
    @pytest.mark.parametrize("code,amount,expected", [
        ("1", 250.0, (250.0, 0.0)),
        ("2", 250.0, (250.0, 0.0)),
        ("3", 250.0, (0.0, 250.0)),
        ("4", 250.0, (0.0, 250.0)),
        ("3", -250.0, (0.0, 250.0)),   # الخصم بيتاخد بالمطلق زي القديم
        ("9", 250.0, (250.0, 0.0)),
        ("9", -250.0, (0.0, 250.0)),
        ("", 0.0, (0.0, 0.0)),
        (None, None, (0.0, 0.0)),
        ("1", "150.5", (150.5, 0.0)),
        ("3", "abc", (0.0, 0.0)),
    ])
    def test_credit_debit(self, code, amount, expected):
        assert sb.credit_debit(code, amount) == expected

    def test_signed_delta_matches_credit_minus_debit(self):
        for code in ("1", "2", "3", "4", "7"):
            for amount in (-100.0, 0.0, 75.5):
                credit, debit = sb.credit_debit(code, amount)
                assert sb.signed_delta(code, amount) == credit - debit


# ---------------------------------------------------------------------------
# 2. تصفير المكشوف
# ---------------------------------------------------------------------------
class TestFloor:
    def test_floor_applies_at_or_before_cutoff(self):
        assert sb.apply_floor(-10.0, "20160630") == 0.0
        assert sb.apply_floor(-10.0, "20100101") == 0.0

    def test_floor_does_not_apply_after_cutoff(self):
        assert sb.apply_floor(-10.0, "20160701") == -10.0
        assert sb.apply_floor(-10.0, "20240101") == -10.0

    def test_positive_balance_untouched(self):
        assert sb.apply_floor(10.0, "20100101") == 10.0


# ---------------------------------------------------------------------------
# 3. الرصيد الافتتاحي: الجديد = القديم
# ---------------------------------------------------------------------------
class TestOpeningBalance:
    def test_matches_legacy_on_random_history(self):
        rng = random.Random(20261213)
        for _ in range(200):
            rows = []
            for _ in range(rng.randint(0, 40)):
                rows.append({
                    "ndatm": rng.choice(["20150101", "20160630", "20160701", "20180101", "20230101"]),
                    "ncod1": rng.choice(["1", "2", "3", "4", "9", ""]),
                    "namt": rng.choice([-500.0, -12.5, 0.0, 30.0, 1000.0]),
                })
            rows.sort(key=lambda r: r["ndatm"])
            assert sb.opening_balance(rows) == legacy_opening(rows)

    def test_split_by_cutoff_equals_full_loop(self):
        """الجزء اللي بعد 2016-06-30 ممكن يتجمع في SQL من غير فرق في النتيجة."""
        rng = random.Random(7)
        for _ in range(100):
            rows = []
            for _ in range(rng.randint(1, 30)):
                rows.append({
                    "ndatm": rng.choice(["20120101", "20160630", "20170301", "20200101"]),
                    "ncod1": rng.choice(["1", "2", "3", "4"]),
                    "namt": rng.choice([-300.0, 120.0, 45.5]),
                })
            rows.sort(key=lambda r: r["ndatm"])
            historical = [r for r in rows if r["ndatm"] <= sb.CUTOFF]
            after = [r for r in rows if r["ndatm"] > sb.CUTOFF]

            split = sb.opening_balance_from_totals(
                sb.opening_balance(historical),
                sum(sb.signed_delta(r["ncod1"], r["namt"]) for r in after),
            )
            assert split == legacy_opening(rows)

    def test_records_path_matches_dict_path(self):
        rows = [{"ndatm": "20150101", "ncod1": "3", "namt": 500.0},
                {"ndatm": "20150601", "ncod1": "1", "namt": 200.0},
                {"ndatm": "20160701", "ncod1": "1", "namt": 75.0},
                {"ndatm": "20180101", "ncod1": "3", "namt": 1000.0}]
        records = [Record("1010", "1", r["ndatm"], "b", r["namt"], r["ncod1"], "1", "1", "") for r in rows]
        assert sb.opening_balance_records(records) == sb.opening_balance(rows)
        assert sb.opening_balance_records(records) == legacy_opening(rows)

    def test_negative_balance_before_cutoff_is_floored_then_grows(self):
        rows = [
            {"ndatm": "20160101", "ncod1": "3", "namt": 500.0},   # -500 -> 0
            {"ndatm": "20160201", "ncod1": "1", "namt": 200.0},   # 200
        ]
        assert sb.opening_balance(rows) == 200.0


# ---------------------------------------------------------------------------
# 4. بناء الكشف: الرصيد الجاري وسطر رصيد منقول
# ---------------------------------------------------------------------------
class TestStatementRows:
    def test_matches_legacy_when_statement_starts_after_cutoff(self):
        rows = [movement("20230101", "1", 100.0), movement("20230102", "3", 40.0)]
        sb.sort_rows(rows)
        new = sb.build_statement_rows(rows, opening=50.0, pbal_val=50.0, date_from="20230101")
        legacy = legacy_statement([dict(r) for r in rows], 50.0, 50.0, "20230101")
        assert [r["balance"] for r in new] == [r["balance"] for r in legacy]
        assert [r["balance"] for r in new] == [150.0, 110.0]

    def test_inserts_settlement_row_and_resets_to_pbal(self):
        # سطر «رصيد منقول» بيتحط قبل أول حركة بعد 2016-06-30، زي القديم بالحرف
        rows = [movement("20150101", "1", 100.0), movement("20170101", "3", 30.0)]
        sb.sort_rows(rows)
        out = sb.build_statement_rows(rows, opening=0.0, pbal_val=900.0, date_from="20150101")

        assert out[0]["balance"] == 100.0       # الحركة القديمة على الرصيد الافتتاحي
        assert out[1]["is_settlement"] is True
        assert out[1]["balance"] == 900.0       # الرصيد اتصفّر على PBAL
        assert out[1]["desc"] == sb.SETTLEMENT_DESC
        assert out[2]["balance"] == 870.0       # 900 - 30

    def test_settlement_row_matches_legacy_balances(self):
        rows = [movement("20150101", "1", 100.0), movement("20170301", "3", 30.0),
                movement("20180101", "1", 5.0)]
        sb.sort_rows(rows)
        new = sb.build_statement_rows(rows, 0.0, 900.0, "20150101")
        legacy = legacy_statement([dict(r) for r in rows], 0.0, 900.0, "20150101")
        assert [r["balance"] for r in new] == [r["balance"] for r in legacy]

    def test_no_settlement_row_when_statement_starts_after_cutoff(self):
        rows = [movement("20230101", "1", 10.0)]
        out = sb.build_statement_rows(rows, 0.0, 0.0, "20230101")
        assert len(out) == 1
        assert not any(r.get("is_settlement") for r in out)

    def test_floor_still_applies_inside_statement_before_cutoff(self):
        rows = [movement("20150101", "3", 500.0), movement("20150201", "1", 50.0)]
        sb.sort_rows(rows)
        out = sb.build_statement_rows(rows, 0.0, 0.0, "20150101")
        assert out[0]["balance"] == 0.0
        assert out[1]["balance"] == 50.0


# ---------------------------------------------------------------------------
# 5. الباج نفسه: 6000 حركة لازم تتحسب كلها
# ---------------------------------------------------------------------------
class TestNoSilentCap:
    def _rows(self, count):
        rows = []
        for index in range(count):
            day = 1 + (index % 28)
            rows.append(movement(f"2023{1 + (index // 28) % 12:02d}{day:02d}", "1", 10.0))
        return rows

    def test_closing_balance_covers_all_rows(self):
        rows = self._rows(6000)
        sb.sort_rows(rows)
        out = sb.build_statement_rows(rows, 0.0, 0.0, "20230101")
        totals = sb.totals(out)

        assert totals["count"] == 6000
        assert totals["credit_total"] == 60000.0
        assert totals["closing_balance"] == 60000.0
        assert out[-1]["balance"] == 60000.0

    def test_totals_ignore_settlement_row(self):
        rows = [movement("20150101", "1", 10.0), movement("20170101", "1", 10.0)]
        sb.sort_rows(rows)
        out = sb.build_statement_rows(rows, 0.0, 0.0, "20150101")
        totals = sb.totals(out)
        assert totals["count"] == 2
        assert totals["credit_total"] == 20.0

    def test_summary_text_states_the_truth(self):
        assert sb.summary_text(6000, 6000) == "6,000 حركة مطابقة"
        assert "معروض 500" in sb.summary_text(6000, 500)
        assert "6,000" in sb.summary_text(6000, 500)


# ---------------------------------------------------------------------------
# 6. الاستعلامات: مفيش TOP ومفيش سقف
# ---------------------------------------------------------------------------
class TestQueries:
    def test_movements_query_has_no_cap(self):
        sql = sb.movements_query("dbo.TBL_ACC_1", True, True)
        assert "TOP" not in sql.upper()
        assert "NCLNT = :client_no" in sql
        assert "ndatm >= :date_from" in sql
        assert "ndatm <= :date_to" in sql
        assert sql.rstrip().endswith("ORDER BY ndatm ASC")

    def test_movements_query_without_dates(self):
        sql = sb.movements_query("dbo.TBL_ACC_1", False, False)
        assert "date_from" not in sql
        assert "date_to" not in sql

    def test_history_queries_are_split_at_cutoff(self):
        floor_sql = sb.history_floor_query("dbo.TBL_ACC_1")
        totals_sql = sb.history_totals_query("dbo.TBL_ACC_1")
        assert f"ndatm <= '{sb.CUTOFF}'" in floor_sql
        assert f"ndatm > '{sb.CUTOFF}'" in totals_sql
        assert "TOP" not in floor_sql.upper()
        assert "TOP" not in totals_sql.upper()
        assert "SUM(" in totals_sql.upper()

    def test_totals_query_takes_absolute_value_by_code(self):
        sql = sb.history_totals_query("t")
        assert "ABS(ISNULL(namt, 0))" in sql


# ---------------------------------------------------------------------------
# 6.b بناء الصفوف من قاعدة البيانات
# ---------------------------------------------------------------------------
class TestRowsFromRecords:
    def test_matches_credit_debit_for_every_code_and_sign(self):
        for code in ("1", "2", "3", "4", "9", "", " 3 "):
            for amount in (-250.0, -0.5, 0.0, 12.25, 1000.0):
                record = Record("1010", "1", "20230101", "بيان", amount, code, "1", "7", "12")
                row = sb.rows_from_records([record])[0]
                assert (row["credit"], row["debit"]) == sb.credit_debit(code, amount)

    def test_formats_date_and_keeps_names(self):
        record = Record("1010", "1", "20230105", "بيان", 50.0, "1", "2", "9", "12")
        row = sb.rows_from_records([record], {"1": "قبض"}, {"1010": "جاري"}, {"12": "سند"})[0]
        assert row["ndatm_fmt"] == "2023-01-05"
        assert row["trx_name"] == "قبض"
        assert row["gl_main_name"] == "جاري"
        assert row["doc_name"] == "سند"
        assert row["nseq"] == "9"

    def test_unknown_codes_fall_back_to_the_code(self):
        record = Record("9999", "1", "20230105", "بيان", 50.0, "77", "2", "9", "")
        row = sb.rows_from_records([record])[0]
        assert row["trx_name"] == "77"
        assert row["gl_main_name"] == "9999"
        assert row["doc_name"] == ""

    def test_missing_column_falls_back_instead_of_crashing(self):
        class NoGl:
            ndatm, nbian, namt, ncod1, nsb, nseq, ncod2 = "20230105", "بيان", 50.0, "1", "2", "9", ""

        row = sb.rows_from_records([NoGl()])[0]
        assert row["credit"] == 50.0
        assert row["gl_main_name"] == ""

    def test_string_amounts_still_work(self):
        record = Record("1010", "1", "20230105", "بيان", "150.5", "3", "2", "9", "")
        row = sb.rows_from_records([record])[0]
        assert row["debit"] == 150.5


class TestSlowPaths:
    def test_build_accepts_string_credit_debit(self):
        rows = [{"ndatm_raw": "20230101", "credit": "100.5", "debit": "0"},
                {"ndatm_raw": "20230102", "credit": "0", "debit": "50"}]
        out = sb.build_statement_rows(rows, 0.0, 0.0, "20230101")
        assert [r["balance"] for r in out] == [100.5, 50.5]

    def test_build_accepts_missing_dates(self):
        rows = [{"credit": 10.0, "debit": 0.0}]
        out = sb.build_statement_rows(rows, 0.0, 0.0, None)
        assert out[0]["balance"] == 10.0


# ---------------------------------------------------------------------------
# 7. الترتيب
# ---------------------------------------------------------------------------
class TestSortRows:
    def test_credit_before_debit_on_same_day(self):
        rows = [movement("20230101", "3", 10.0), movement("20230101", "1", 10.0)]
        sb.sort_rows(rows)
        assert rows[0]["credit"] == 10.0
        assert rows[1]["debit"] == 10.0

    def test_orders_by_date_first(self):
        rows = [movement("20230102", "1", 1.0), movement("20230101", "1", 1.0)]
        sb.sort_rows(rows)
        assert [r["ndatm_raw"] for r in rows] == ["20230101", "20230102"]


# ---------------------------------------------------------------------------
# 8. حراسة على الشاشة نفسها: مفيش سقف صامت في الكود
# ---------------------------------------------------------------------------
class TestScreenUsesFullSet:
    def _source(self):
        with open(os.path.join(ROOT, "gui", "pages", "nuwairy.py"), encoding="utf-8") as handle:
            return handle.read()

    def test_statement_query_has_no_top(self):
        source = self._source()
        assert "TOP 5000" not in source
        assert "TOP 1000" not in source

    def test_screen_uses_shared_module(self):
        assert "import statement_balance" in self._source()
