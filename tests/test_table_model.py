# -*- coding: utf-8 -*-
"""
اختبارات منطق الجدول المشترك — الترتيب والفلترة والإجماليات والنسخ.

الشاشات كانت بتعرض كل صف ككارت، فمكانش فيه ترتيب ولا نسخ ولا إجماليات.
الموديول ده هو الجزء اللي بيتختبر من غير شاشة.
"""
import pytest

import gui.table_model as tm


def cols():
    return [
        tm.column("date", "التاريخ", tm.DATE, 120),
        tm.column("name", "الاسم", tm.TEXT, 200),
        tm.column("amount", "المبلغ", tm.MONEY, 120),
        tm.column("count", "العدد", tm.NUMBER, 90),
    ]


class TestColumns:
    def test_rejects_unknown_kind(self):
        with pytest.raises(ValueError):
            tm.column("x", "س", "kinda")

    def test_rtl_order_puts_the_first_column_last_in_display(self):
        columns = cols()
        display = tm.rtl_columns(columns)
        assert [c.key for c in display] == ["count", "amount", "name", "date"]
        assert display[-1].key == columns[0].key

    def test_widths_follow_the_logical_order(self):
        assert tm.column_min_widths(cols()) == [120, 200, 120, 90]


class TestArabicSorting:
    def test_ignores_diacritics_and_unifies_alef(self):
        assert tm.arabic_key("أَحْمَد") == tm.arabic_key("احمد")

    def test_unifies_teh_marbuta_and_yeh(self):
        assert tm.arabic_key("فاطمة") == tm.arabic_key("فاطمه")
        assert tm.arabic_key("مصطفى") == tm.arabic_key("مصطفي")

    def test_names_sort_together(self):
        rows = [{"name": "احمد"}, {"name": "أحمد"}, {"name": "باسم"}]
        ordered = [r["name"] for r in tm.sort_rows(rows, cols(), "name")]
        assert ordered[2] == "باسم"
        assert set(ordered[:2]) == {"احمد", "أحمد"}


class TestNumericSorting:
    def test_numbers_sort_as_numbers_not_text(self):
        rows = [{"count": 10}, {"count": 9}, {"count": 100}]
        assert [r["count"] for r in tm.sort_rows(rows, cols(), "count")] == [9, 10, 100]

    def test_money_sorts_numerically(self):
        rows = [{"amount": "1,200.50"}, {"amount": 900}, {"amount": 2000}]
        # النص المنسّق بيتحول لرقم قبل المقارنة
        ordered = tm.sort_rows([{"amount": 1200.5}, {"amount": 900}, {"amount": 2000}], cols(), "amount")
        assert [r["amount"] for r in ordered] == [900, 1200.5, 2000]

    def test_descending(self):
        rows = [{"count": 1}, {"count": 5}]
        assert [r["count"] for r in tm.sort_rows(rows, cols(), "count", ascending=False)] == [5, 1]

    def test_unknown_column_is_refused(self):
        with pytest.raises(KeyError):
            tm.sort_rows([], cols(), "nope")

    def test_sort_is_stable_for_equal_values(self):
        rows = [{"count": 1, "name": "أ"}, {"count": 1, "name": "ب"}, {"count": 1, "name": "ج"}]
        assert [r["name"] for r in tm.sort_rows(rows, cols(), "count")] == ["أ", "ب", "ج"]


class TestFormatting:
    def test_money_has_thousands_and_two_decimals(self):
        assert tm.cell_text(1234567.891, tm.MONEY) == "1,234,567.89"

    def test_money_empty_stays_empty(self):
        assert tm.cell_text(None, tm.MONEY) == ""
        assert tm.cell_text("", tm.MONEY) == ""

    def test_number_without_decimals(self):
        assert tm.cell_text(1500.0, tm.NUMBER) == "1,500"

    def test_text_none_is_empty(self):
        assert tm.cell_text(None, tm.TEXT) == ""


class TestFilter:
    def test_finds_any_cell(self):
        rows = [{"name": "محمد", "amount": 10}, {"name": "سعيد", "amount": 20}]
        assert len(tm.filter_rows(rows, "سعيد", cols())) == 1

    def test_matches_without_hamza(self):
        rows = [{"name": "أحمد"}]
        assert len(tm.filter_rows(rows, "احمد", cols())) == 1

    def test_empty_query_returns_everything(self):
        rows = [{"name": "أ"}]
        assert tm.filter_rows(rows, "   ", cols()) == rows

    def test_no_match(self):
        assert tm.filter_rows([{"name": "أ"}], "zzz", cols()) == []


class TestTotals:
    def test_sums_money_and_numbers_only(self):
        rows = [{"name": "أ", "amount": 100.5, "count": 2},
                {"name": "ب", "amount": 200.25, "count": 3}]
        totals, count = tm.totals_row(rows, cols())
        assert count == 2
        assert round(totals["amount"], 2) == 300.75
        assert totals["count"] == 5
        assert "name" not in totals

    def test_display_puts_the_row_count_in_the_first_cell(self):
        rows = [{"name": "أ", "amount": 100.0, "count": 1}]
        cells, count = tm.totals_display(rows, cols())
        assert count == 1
        assert cells["date"] == "1"
        assert cells["amount"] == "100.00"

    def test_bad_values_do_not_crash_the_totals(self):
        rows = [{"amount": "abc", "count": None}, {"amount": 50, "count": 1}]
        totals, count = tm.totals_row(rows, cols())
        assert totals["amount"] == 50
        assert totals["count"] == 1


class TestCopy:
    def test_tsv_has_a_header_and_one_line_per_row(self):
        rows = [{"date": "2024-01-01", "name": "أحمد", "amount": 10.0, "count": 1},
                {"date": "2024-01-02", "name": "سعيد", "amount": 20.0, "count": 2}]
        text = tm.copy_text(rows, cols())
        lines = text.split("\n")
        assert lines[0].split("\t") == ["التاريخ", "الاسم", "المبلغ", "العدد"]
        assert len(lines) == 3
        assert lines[1].split("\t")[2] == "10.00"


class TestSortState:
    def test_first_click_is_ascending(self):
        state = tm.SortState().toggle("name")
        assert state.key == "name" and state.ascending is True

    def test_second_click_flips(self):
        state = tm.SortState().toggle("name").toggle("name")
        assert state.ascending is False

    def test_new_column_restarts_ascending(self):
        state = tm.SortState("name", False).toggle("amount")
        assert state.key == "amount" and state.ascending is True

    def test_apply_without_a_key_keeps_the_order(self):
        rows = [{"count": 3}, {"count": 1}]
        assert [r["count"] for r in tm.SortState().apply(rows, cols())] == [3, 1]

    def test_heading_shows_the_arrow_only_on_the_sorted_column(self):
        state = tm.SortState("count", True)
        assert state.heading("العدد", "count").endswith("▲")
        assert state.heading("الاسم", "name") == "الاسم"
        assert tm.SortState("count", False).heading("العدد", "count").endswith("▼")


def test_row_tags_puts_the_style_tag_on_the_row():
    from gui.table_model import row_tags

    assert row_tags({"status": "ملغي 🛑"}, lambda row: "cancelled", 0) == ("cancelled",)
    assert row_tags({"status": "x"}, lambda row: None, 0) == ()
    assert row_tags({"status": "x"}, None, 1) == ("odd",)


def test_row_tags_keeps_zebra_striping_alongside_the_style():
    from gui.table_model import row_tags

    assert row_tags({}, lambda row: "active", 1) == ("active", "odd")
    assert row_tags({}, lambda row: "active", 0) == ("active",)


def test_negative_row_style_only_fires_below_zero():
    from gui.table_model import negative_row_style

    assert negative_row_style({"balance": -0.01}) == "negative"
    assert negative_row_style({"balance": 0}) is None
    assert negative_row_style({"balance": 1500.0}) is None
    assert negative_row_style({}) is None
    assert negative_row_style({"balance": None}) is None
    assert negative_row_style({"balance": "مش رقم"}) is None
    assert negative_row_style({"other": -5}, "balance") is None


# =========================================================
# 📐 توزيع العروض على عرض الشاشة
# =========================================================
class TestColumnLimits:
    def test_defaults_come_from_the_declared_width(self):
        minimum, weight = tm.column_limits(tm.column("x", "س", tm.TEXT, 200))
        assert minimum == 120          # 60% من 200
        assert weight == 200

    def test_declared_minimum_and_weight_win(self):
        col = tm.column("x", "س", tm.TEXT, 200, min_width=150, weight=6)
        assert tm.column_limits(col) == (150, 6)

    def test_a_minimum_wider_than_the_declared_width_wins(self):
        # المحتوى بيكسب: عمود فيه نص طويل ما ينفعش يبقى أضيق من نصه
        col = tm.column("x", "س", tm.TEXT, 100, min_width=400)
        assert tm.column_limits(col)[0] == 400

    def test_old_columns_still_build_with_four_values(self):
        col = tm.Column("x", "س", tm.TEXT, 120)
        assert (col.min_width, col.weight) == (None, None)


class TestFitWidths:
    def columns(self):
        return [
            tm.column("name", "اسم الشركة", tm.TEXT, 300, min_width=200, weight=6),
            tm.column("a", "قيمة", tm.MONEY, 120, min_width=100, weight=1),
            tm.column("b", "قيمة", tm.MONEY, 120, min_width=100, weight=1),
        ]

    def test_widths_always_fill_the_available_space(self):
        for available in (600, 700, 830, 1000, 1400):
            widths = tm.fit_widths(self.columns(), available)
            assert sum(widths) == available

    def test_the_wide_column_gets_the_bigger_share_of_extra_space(self):
        widths = tm.fit_widths(self.columns(), 700)
        assert widths[0] > widths[1]

    def test_narrow_space_shrinks_to_the_declared_minimums(self):
        widths = tm.fit_widths(self.columns(), 400)
        assert widths == [200, 100, 100]

    def test_below_the_minimums_it_returns_them_and_the_table_scrolls(self):
        assert tm.fit_widths(self.columns(), 300) == [200, 100, 100]

    def test_zero_or_missing_space_keeps_the_declared_widths(self):
        assert tm.fit_widths(self.columns(), 0) == [300, 120, 120]
        assert tm.fit_widths([], 500) == []


class TestWrapLabel:
    def measure(self, text):
        return len(text) * 10

    def test_short_label_stays_on_one_line(self):
        assert tm.wrap_label("تاريخ السعر", 200, self.measure) == ["تاريخ السعر"]

    def test_long_label_wraps_on_word_boundaries(self):
        lines = tm.wrap_label("القيمة الاسمية للسهم بالدولار الأمريكي", 120, self.measure)
        assert len(lines) > 1
        assert " ".join(lines) == "القيمة الاسمية للسهم بالدولار الأمريكي"
        assert all(self.measure(line) <= 120 for line in lines)

    def test_max_lines_folds_the_rest_into_the_last_line(self):
        lines = tm.wrap_label("القيمة الاسمية للسهم بالدولار الأمريكي", 120, self.measure,
                              max_lines=2)
        assert len(lines) == 2
        assert lines[-1].endswith("الأمريكي")

    def test_one_word_wider_than_the_column_stays_whole(self):
        assert tm.wrap_label("الأمريكي", 10, self.measure) == ["الأمريكي"]

    def test_empty_label_has_no_lines(self):
        assert tm.wrap_label("", 100, self.measure) == []
        assert tm.wrap_label(None, 100, self.measure) == []


class TestValueCap:
    """سقف عرض القيمة: اسم شركة طويل ما يتقصش، والرقم ما يبلعش الشاشة."""

    def test_a_text_column_can_grow_past_the_old_160_percent_cap(self):
        # 340 * 1.6 = 544 كانت سقف عمود الاسم، وأي اسم أطول كان بيتقص.
        col = tm.column("company_name", "اسم الشركة", tm.TEXT, 340, min_width=340)
        assert tm.value_cap(col) == tm.TEXT_VALUE_CAP
        assert tm.value_cap(col) > int(340 * 1.6)

    def test_a_money_column_keeps_the_160_percent_cap(self):
        col = tm.column("coupon_net", "صافي قيمة الكوبون", tm.MONEY, 110)
        assert tm.value_cap(col) == int(110 * 1.6)

    def test_a_date_column_keeps_the_160_percent_cap(self):
        col = tm.column("price_date", "تاريخ السعر", tm.DATE, 110)
        assert tm.value_cap(col) == int(110 * 1.6)

    def test_an_explicit_max_width_wins_over_the_kind_default(self):
        col = tm.column("company_name", "اسم الشركة", tm.TEXT, 340, max_width=520)
        assert col.max_width == 520
        assert tm.value_cap(col) == 520

    def test_max_width_is_optional_and_columns_stay_backwards_compatible(self):
        old = tm.Column(key="k", label="l", kind=tm.TEXT, width=120)
        assert old.max_width is None
        assert tm.value_cap(old) == tm.TEXT_VALUE_CAP
        four = tm.column("k", "l")
        assert four.min_width is None and four.weight is None and four.max_width is None
