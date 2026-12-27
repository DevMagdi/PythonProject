# -*- coding: utf-8 -*-
"""
الجدول المشترك على نافذة Tk حقيقية: شريط العنوان اللي بيلف، وتوزيع العروض
على عرض الشاشة، والسكرول الأفقي لما الشاشة تضيق.

اللي بيثبته:
- الجدول الافتراضي (كل الشاشات القديمة) زي ما هو: عناوين ttk بسطر واحد
  وعروض ثابتة، ومفيش شريط عنوان مرسوم.
- الجدول المرن بيلف العناوين الطويلة بدل ما يقصها، وكل كلمة في العنوان بتبان.
- مجموع عروض الأعمدة بيساوي عرض الجدول، ومفيش سكرول أفقي طالما المساحة كفاية.
- لما الشاشة تضيق عن أقل عرض لكل عمود، السكرول الأفقي بيظهر بدل القص.
- العمود ما بيضيقش أكتر من أوسع قيمة فيه (الرقم المقطوع يتقرأ غلط).
- النقر على العنوان بيرتب زي ttk بالظبط.

اللي مش بيثبته: شكل الخط على ويندوز (الاختبارات دي بتقيس الهندسة مش شكل الحرف).
"""
import os
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ui_display  # noqa: E402

pytest.importorskip("tkinter", reason="tkinter مش متاح على الجهاز ده")
ctk = pytest.importorskip("customtkinter", reason="customtkinter مش متاح على الجهاز ده")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from gui.components import DataTable  # noqa: E402
from gui.table_model import DATE, MONEY, TEXT, column  # noqa: E402

LONG_LABEL = "القيمة الاسمية للسهم بالدولار الأمريكي"


def columns():
    """نفس شكل أعمدة شاشة شركات الأوراق المالية: تسعة، أربعة منها بعنوان طويل."""
    return [
        column("company_name", "اسم الشركة", TEXT, 380, min_width=260, weight=6),
        column("nominal_usd", LONG_LABEL, MONEY, 125, min_width=100, weight=1),
        column("nominal_egp", "القيمة الاسمية للسهم بالجنيه المصري", MONEY, 125,
               min_width=100, weight=1),
        column("market_usd", "القيمة السوقية للسهم بالدولار الأمريكي", MONEY, 125,
               min_width=100, weight=1),
        column("market_egp", "القيمة السوقية للسهم بالجنيه المصري", MONEY, 125,
               min_width=100, weight=1),
        column("price_date", "تاريخ السعر", DATE, 105, min_width=90, weight=1),
        column("coupon_no", "رقم الكوبون المرفق", TEXT, 95, min_width=78, weight=1),
        column("last_coupon_date", "تاريخ صرف آخر كوبون", DATE, 115, min_width=94, weight=1),
        column("coupon_net", "صافي قيمة الكوبون", MONEY, 105, min_width=88, weight=1),
    ]


def rows():
    return [
        {"company_name": "شركة النيل للأوراق المالية", "nominal_usd": 0.0, "nominal_egp": 11.9,
         "market_usd": 4.41, "market_egp": 10.5, "price_date": "2000-12-25", "coupon_no": "4",
         "last_coupon_date": "2000-11-25", "coupon_net": 0.0},
        {"company_name": "شركة الأهرام للسمسرة في الأوراق المالية", "nominal_usd": 1000.0,
         "nominal_egp": 0.0, "market_usd": 1190.0, "market_egp": 0.0, "price_date": "—",
         "coupon_no": "0", "last_coupon_date": "—", "coupon_net": 2021.84},
    ]


@pytest.fixture()
def root():
    ui_display.require_display()
    window = None
    try:
        with ui_display.display_guard("بناء الجدول محتاج Tcl/Tk صالح"):
            window = ctk.CTk()
            window.geometry("1200x600")
            yield window
    finally:
        if window is not None:
            try:
                window.destroy()
            except Exception:
                pass


def make_table(root, width=1200, height=600, **kwargs):
    root.geometry(f"{width}x{height}")
    frame = ctk.CTkFrame(root, fg_color="transparent")
    frame.pack(fill="both", expand=True)
    table = DataTable(frame, columns(), show_totals=False, **kwargs)
    table.pack(fill="both", expand=True)
    table.set_rows(rows())
    root.update_idletasks()
    root.update()
    return table


def header_texts(table):
    return [table.header.itemcget(item, "text") for item in table.header.find_all()
            if table.header.type(item) == "text"]


def layout_report(table):
    """أرقام التوزيع — بتتحط في رسالة الفشل عشان السبب يبان من غير تخمين."""
    return {
        "screen": (table.winfo_screenwidth(), table.winfo_screenheight()),
        "window": table.winfo_toplevel().winfo_width(),
        "table": table._grid.winfo_width(),
        "tree": table.tree.winfo_width(),
        "total": sum(table._widths),
        "minimums": table._minimum_widths(),
        "widths": list(table._widths),
        "hscroll": table.hscroll.winfo_ismapped(),
    }


class TestDefaultTableIsUnchanged:
    def test_plain_table_keeps_the_ttk_headings(self, root):
        table = make_table(root)

        assert table.header is None
        assert [str(part) for part in table.tree.cget("show")] == ["headings"]
        assert [table.tree.heading(col.key, "text") for col in table.columns] == \
               [col.label for col in table.columns]

    def test_plain_table_keeps_the_declared_widths(self, root):
        table = make_table(root)

        assert [table.tree.column(col.key, "width") for col in table.columns] == \
               [col.width for col in table.columns]
        assert not hasattr(table, "hscroll")


class TestWrappedHeaders:
    def test_long_headers_wrap_instead_of_being_clipped(self, root):
        table = make_table(root, wrap_headers=True, fit_width=True,
                           header_bg="#005C34", header_fg="#FFFFFF")

        assert table.header is not None
        assert [str(part) for part in table.tree.cget("show")] == []
        texts = " ".join(header_texts(table))
        assert "\n" in texts, "العنوان الطويل لازم يتلف على أكتر من سطر"

    def test_every_word_of_every_header_is_drawn(self, root):
        table = make_table(root, wrap_headers=True, fit_width=True)

        drawn = " ".join(header_texts(table)).split()
        for col in table.columns:
            for word in col.label.split():
                assert word in drawn

    def test_no_header_line_is_wider_than_its_column(self, root):
        table = make_table(root, wrap_headers=True, fit_width=True)
        font = table._header_font

        for col, width in zip(table.display_columns, table._widths):
            for line in table._header_lines()[table.display_columns.index(col)]:
                # الكلمة الواحدة اللي أوسع من العمود مالهاش حل غير إن العمود يوسع
                if len(line.split()) > 1:
                    assert font.measure(line) <= width

    def test_header_height_fits_all_of_its_lines(self, root):
        table = make_table(root, wrap_headers=True, fit_width=True)
        lines = max(len(item) for item in table._header_lines())

        assert int(table.header.cget("height")) >= lines * table._line_height()

    def test_header_background_uses_the_screen_colour(self, root):
        table = make_table(root, wrap_headers=True, fit_width=True,
                           header_bg="#005C34", header_fg="#FFFFFF")

        assert table.header.cget("background") == "#005C34"


class TestWidthsFitTheWindow:
    def test_widths_fill_the_table_and_leave_no_horizontal_scroll(self, root):
        # مقاس الشاشة مش مضمون: شاشة runner ويندوز 1024x768، وTk بيقصّر أي
        # نافذة أكبر من مقاس الشاشة، فالجدول وقتها بيبقى أضيق من 1400.
        # المعيار الثابت: الأعمدة تملأ عرض الجدول لما تدخل فيه، والسكرول
        # الأفقي ما يظهرش غير لما الأعمدة فعلاً مش داخلة.
        table = make_table(root, width=1400, height=880, wrap_headers=True, fit_width=True)
        report = layout_report(table)
        tree_width = table.tree.winfo_width()
        total = sum(table._widths)

        assert total <= tree_width or table.hscroll.winfo_ismapped() == 1, report
        assert table.hscroll.winfo_ismapped() == (1 if total > tree_width else 0), report
        if total <= tree_width:
            assert tree_width - total <= 20, report

    def test_no_horizontal_scrollbar_when_the_width_is_enough_for_every_column(self, root):
        # العرض اللي بيكفي بالظبط = مجموع أقل عرض لكل عمود (أوسع قيمة فيه).
        # ده المتطلب نفسه من غير أي رقم بكسل ثابت في الاختبار.
        table = make_table(root, width=1400, height=880, wrap_headers=True, fit_width=True)
        enough = sum(table._minimum_widths())

        table._apply_widths(enough)

        assert table.hscroll.winfo_ismapped() == 0, layout_report(table)
        assert sum(table._widths) == enough, layout_report(table)

    def test_the_company_name_column_is_the_widest(self, root):
        table = make_table(root, width=1400, height=880, wrap_headers=True, fit_width=True)

        widths = dict(zip([col.key for col in table.display_columns], table._widths))
        assert widths["company_name"] == max(widths.values())

    def test_a_narrow_window_shows_a_horizontal_scrollbar_instead_of_clipping(self, root):
        table = make_table(root, width=520, height=500, wrap_headers=True, fit_width=True)

        assert table.hscroll.winfo_ismapped() == 1
        assert sum(table._widths) > table.tree.winfo_width()

    def test_a_column_is_never_narrower_than_its_widest_value(self, root):
        table = make_table(root, width=1400, height=880, wrap_headers=True, fit_width=True)
        widest = table._body_font.measure("2,021.84")

        widths = dict(zip([col.key for col in table.display_columns], table._widths))
        assert widths["coupon_net"] >= widest


class TestSortingFromTheDrawnHeader:
    def test_clicking_a_header_sorts_by_that_column(self, root):
        table = make_table(root, wrap_headers=True, fit_width=True)
        index = [col.key for col in table.display_columns].index("company_name")
        x = sum(table._widths[:index]) + table._widths[index] / 2

        table._on_header_click(SimpleNamespace(x=x))

        assert table._sort.key == "company_name"

    def test_the_sorted_header_shows_the_direction_arrow(self, root):
        table = make_table(root, wrap_headers=True, fit_width=True)

        table.sort_by("coupon_net")
        root.update()

        assert "▲" in " ".join(header_texts(table))
        table.sort_by("coupon_net")
        root.update()
        assert "▼" in " ".join(header_texts(table))
