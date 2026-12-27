# -*- coding: utf-8 -*-
"""
شاشة «تسجيل شركات الأوراق المالية»: بتتبني، وبتشتغل، وبتعرض كل سجلات الكود.

الشاشة الحقيقية على نافذة Tk حقيقية، وقاعدة البيانات مستبدلة بقارئ وهمي بيرد
على الاستعلام وبيفلتر الصفوف بالباراميتر اللي وصله — فالبحث بكود الشركة بيتجرّب
فعلًا مش بيتقرأ كنص.

اللي بيثبته:
- الشاشة بتتبني بعنوانها، ومفيش فيها حقل فرع (الجدول مفيهوش فرع).
- الكود اللي ليه تلات سجلات بأسماء مختلفة بيرجعوا كلهم — مفيش اختيار صف واحد.
- سجلات كود تاني مايجوش في النتيجة.
- الكود بيتحول لباراميتر مربوط، وعلامته (:company) في نص الاستعلام.
- كود فاضي بيوقف البحث قبل أي استعلام، وكود مش مسجل بيظهر كحالة فاضية مش خطأ.

اللي مش بيثبته: شكل الواجهة على ويندوز، ووقت الاستعلام على سيرفر البنك.
"""
import os
import sys

import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ui_display  # noqa: E402

pytest.importorskip("tkinter", reason="tkinter مش متاح على الجهاز ده")
ctk = pytest.importorskip("customtkinter", reason="customtkinter مش متاح على الجهاز ده")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import gui.query_cap as query_cap  # noqa: E402
from gui.pages.brokerage_companies import BrokerageCompaniesPage  # noqa: E402

COLUMNS = ["cname", "CAMT1D", "CAMT1P", "CAMT2D", "CAMT2P", "CDAT", "CNO", "CDATL", "CAMT"]

# النافذة الافتراضية 1440x880: قائمة جانبية 244 وحواف 30 من الناحيتين، والباقي
# للجدول. الأرقام دي متكررة في الـfixture عشان ما تتفرّقش من بعض.
DEFAULT_WINDOW = (1440, 880)
SIDEBAR_WIDTH = 244
PAGE_PADDING = 2 * 30
DEFAULT_TABLE_WIDTH = DEFAULT_WINDOW[0] - SIDEBAR_WIDTH - PAGE_PADDING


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

# كود واحد (1001) بتلات سجلات بأسماء مختلفة — لازم يظهروا كلهم. وسجل بكود تاني
# (2002) لازم يتشال.
RECORDS = pd.DataFrame([
    {"cname": "شركة النيل للأوراق المالية", "CAMT1D": 10.0, "CAMT1P": 480.0,
     "CAMT2D": 12.5, "CAMT2P": 600.0, "CDAT": "20261201", "CNO": "3",
     "CDATL": "20261101", "CAMT": 7.25, "ccom": "1001"},
    {"cname": "النيل للسمسرة", "CAMT1D": 5.0, "CAMT1P": 240.0,
     "CAMT2D": 6.25, "CAMT2P": 300.0, "CDAT": "20261202", "CNO": "1",
     "CDATL": "20261102", "CAMT": 3.5, "ccom": "1001"},
    {"cname": "شركة النيل القابضة", "CAMT1D": 20.0, "CAMT1P": 960.0,
     "CAMT2D": 25.0, "CAMT2P": 1200.0, "CDAT": "20261203", "CNO": "2",
     "CDATL": "20261103", "CAMT": 15.0, "ccom": "1001"},
    # نفس الشركة بكود متخزن بأصفار بادئة — لازم تطلع مع البحث بـ1001
    {"cname": "النيل لتداول الأوراق", "CAMT1D": 7.0, "CAMT1P": 336.0,
     "CAMT2D": 8.0, "CAMT2P": 384.0, "CDAT": "20261205", "CNO": "4",
     "CDATL": "20261105", "CAMT": 4.0, "ccom": "001001"},
    {"cname": "شركة تانية خالص", "CAMT1D": 1.0, "CAMT1P": 48.0,
     "CAMT2D": 1.0, "CAMT2P": 48.0, "CDAT": "20261204", "CNO": "9",
     "CDATL": "20261104", "CAMT": 0.5, "ccom": "2002"},
], columns=COLUMNS + ["ccom"])


class FakeReader:
    """بديل query_cap.read_sql: بيرد على استعلام الشركات ويفلتر بالباراميتر."""

    def __init__(self):
        self.calls = []

    def __call__(self, sql, con=None, *args, params=None, notice=None, **kwargs):
        statement = str(sql)
        params = dict(params or {})
        self.calls.append((statement, params))

        assert "tbl_brokeragecompanies" in statement.lower(), statement
        # علامات الكود لازم تكون في نص الاستعلام نفسه، وإلا الفلترة بتبقى على
        # قيم الشاشة مش على شرط في الـSQL
        for index in range(4):
            assert f":company_{index}" in statement, statement

        codes = {params.get(f"company_{index}") for index in range(4)}
        rows = RECORDS[RECORDS["ccom"].isin(codes)]
        return rows[COLUMNS].reset_index(drop=True)

    def search_calls(self):
        return list(self.calls)


class FakeApp:
    """بديل MainWindow: محرك فقط — الشاشة مابتحتاجش فروع."""

    def __init__(self):
        self.engine = object()

    def _get_db_connection(self):
        return self.engine


def _run_now(self, work, on_success):
    """run_async بشكل متزامن: الاختبار مش بيفتح mainloop، فالقراءة في نفس الخيط."""
    try:
        result = work()
    except Exception as exc:  # noqa: BLE001 - نفس مسار الخطأ في الشاشة
        self.show_error(str(exc))
        return
    on_success(result)


@pytest.fixture()
def reader():
    return FakeReader()


@pytest.fixture()
def page(monkeypatch, reader):
    ui_display.require_display()
    monkeypatch.setattr(query_cap, "read_sql", reader)
    monkeypatch.setattr(BrokerageCompaniesPage, "run_async", _run_now)

    root = None
    try:
        with ui_display.display_guard("بناء الشاشة محتاج Tcl/Tk صالح"):
            root = ctk.CTk()
            root.withdraw()
            widget = BrokerageCompaniesPage(root, app=FakeApp())
            root.update()
            widget.reader = reader
            yield widget
    finally:
        if root is not None:
            try:
                root.destroy()
            except Exception:
                pass


def _search(page, code="1001"):
    page.search_entry.delete(0, "end")
    page.search_entry.insert(0, code)
    page.on_search()


def test_the_page_builds_with_its_own_title_and_no_branch_field(page):
    assert isinstance(page, ctk.CTkFrame)
    assert page.TITLE == "تسجيل شركات الأوراق المالية"
    assert page.SEARCH_LABEL == "كود الشركة:"
    # الجدول مفيهوش عمود فرع، فالشاشة مابتنشئش قائمة فروع
    assert not hasattr(page, "branch_combo")


def test_a_code_with_several_records_shows_all_of_them(page):
    """
    الكود مش فريد: أربع سجلات بنفس الشركة (واحد منهم بكود متخزن بأصفار بادئة)
    بتظهر كلها، مش صف واحد.
    """
    _search(page, "1001")

    rows = page.companies_table.rows
    assert len(rows) == 4
    assert [row["company_name"] for row in rows] == [
        "شركة النيل للأوراق المالية", "النيل للسمسرة", "شركة النيل القابضة",
        "النيل لتداول الأوراق",
    ]


def test_the_search_binds_the_code_in_its_stored_shapes(page):
    _search(page, "1001")

    calls = page.reader.search_calls()
    assert len(calls) == 1
    statement, params = calls[0]
    assert params["company_0"] == "1001"
    assert "001001" in params.values()
    assert ":company_0" in statement
    assert "1001" not in statement


def test_rows_of_another_code_never_appear(page):
    _search(page, "1001")

    names = [row["company_name"] for row in page.companies_table.rows]
    assert "شركة تانية خالص" not in names


def test_the_columns_are_the_nine_asked_for_in_the_asked_order(page):
    _search(page)

    assert [col.key for col in page.companies_table.columns] == [
        "company_name", "nominal_usd", "nominal_egp", "market_usd", "market_egp",
        "price_date", "coupon_no", "last_coupon_date", "coupon_net",
    ]
    assert [col.label for col in page.companies_table.columns] == [
        "اسم الشركة",
        "القيمة الاسمية للسهم بالدولار الأمريكي",
        "القيمة الاسمية للسهم بالجنيه المصري",
        "القيمة السوقية للسهم بالدولار الأمريكي",
        "القيمة السوقية للسهم بالجنيه المصري",
        "تاريخ السعر",
        "رقم الكوبون المرفق",
        "تاريخ صرف آخر كوبون",
        "صافي قيمة الكوبون",
    ]


def test_the_dates_and_the_amounts_are_shown_in_their_places(page):
    _search(page)

    first = page.companies_table.rows[0]
    assert first["nominal_usd"] == 10.0
    assert first["nominal_egp"] == 480.0
    assert first["market_usd"] == 12.5
    assert first["market_egp"] == 600.0
    assert first["price_date"] == "2026-12-01"
    assert first["coupon_no"] == "3"
    assert first["last_coupon_date"] == "2026-11-01"
    assert first["coupon_net"] == 7.25


def test_the_header_shows_the_code_and_the_number_of_records(page):
    _search(page, "1001")

    assert page._company_code == "1001"
    assert len(page._current_df) == 4


def test_an_empty_code_never_reaches_the_database(page, monkeypatch):
    warnings = []
    monkeypatch.setattr("tkinter.messagebox.showwarning",
                        lambda *a, **k: warnings.append(a), raising=False)

    _search(page, "")

    assert warnings, "مفيش تنبيه للمستخدم"
    assert page.reader.search_calls() == []


def test_an_unknown_code_shows_the_empty_state_not_an_error(page):
    _search(page, "9999")

    assert page._current_df.empty
    assert not hasattr(page, "companies_table")


# =========================================================
# 🖥️ العرض على نافذة حقيقية: الجدول بيدخل في الشاشة من غير قص
# =========================================================
@pytest.fixture()
def shown_page(monkeypatch, reader):
    """
    الشاشة على نافذة ظاهرة بعرض 1400 (افتراضي البرنامج بعد التعديل).

    الاختبارات التانية بتسحب النافذة (withdraw) عشان تجرّب المنطق بس؛ هنا
    محتاجين قياسات حقيقية، فالنافذة لازم تكون ظاهرة ومظبوطة على عرض معروف.
    """
    ui_display.require_display()
    monkeypatch.setattr(query_cap, "read_sql", reader)
    monkeypatch.setattr(BrokerageCompaniesPage, "run_async", _run_now)

    root = None
    try:
        with ui_display.display_guard("بناء الشاشة محتاج Tcl/Tk صالح"):
            root = ctk.CTk()
            root.geometry(f"{DEFAULT_WINDOW[0]}x{DEFAULT_WINDOW[1]}")
            sidebar = ctk.CTkFrame(root, width=SIDEBAR_WIDTH, corner_radius=0, fg_color="#FFFFFF")
            sidebar.grid(row=0, column=1, sticky="nsew")
            sidebar.grid_propagate(False)
            root.grid_columnconfigure(0, weight=1)
            root.grid_rowconfigure(0, weight=1)
            content = ctk.CTkFrame(root, fg_color="transparent")
            content.grid(row=0, column=0, sticky="nsew", padx=30, pady=30)

            widget = BrokerageCompaniesPage(content, app=FakeApp())
            widget.pack(fill="both", expand=True)
            widget.reader = reader
            root.update_idletasks()
            root.update()
            _search(widget, "1001")
            root.update_idletasks()
            root.update()
            yield widget
    finally:
        if root is not None:
            try:
                root.destroy()
            except Exception:
                pass


class TestTheTableFitsTheWindow:
    def test_the_results_area_is_a_plain_frame_so_the_table_gets_the_real_width(self, shown_page):
        # الصفحة اللي بتسكرول كانت بتاخد عرض الجدول الطبيعي، فالجدول كان بيطلع
        # برّه الشاشة ويتقص منه عمود اسم الشركة.
        assert not isinstance(shown_page.results_scroll, ctk.CTkScrollableFrame)

    def test_the_screen_uses_the_wrapped_header_and_the_fitting_widths(self, shown_page):
        table = shown_page.companies_table

        assert table.wrap_headers is True
        assert table.fit_width is True
        assert table.header is not None

    def test_all_nine_columns_fit_without_a_horizontal_scrollbar(self, shown_page):
        # مقاس الشاشة مش مضمون: شاشة runner ويندوز 1024x768، وTk بيقصّر أي
        # نافذة أكبر من مقاس الشاشة، فالجدول وقتها بيبقى أضيق من الافتراضي.
        # المعيار الثابت: السكرول الأفقي ما يظهرش غير لما الأعمدة فعلاً مش داخلة
        # في عرض الجدول الحالي.
        table = shown_page.companies_table
        tree_width = table.tree.winfo_width()
        total = sum(table._widths)

        assert total <= tree_width or table.hscroll.winfo_ismapped() == 1, layout_report(table)
        assert table.hscroll.winfo_ismapped() == (1 if total > tree_width else 0), \
            layout_report(table)

    def test_the_nine_columns_need_no_more_than_the_default_window_gives(self, shown_page):
        # ده المتطلب نفسه: على النافذة الافتراضية 1440x880 التسعة أعمدة بيدخلوا
        # من غير سكرول أفقي. أقل عرض لكل عمود = أوسع قيمة فيه (مش تقدير)،
        # فالمقارنة بعرض الجدول الافتراضي مش بمقاس شاشة جهاز البناء.
        table = shown_page.companies_table
        needed = sum(table._minimum_widths())

        assert needed <= DEFAULT_TABLE_WIDTH, \
            dict(layout_report(table), needed=needed, default_table=DEFAULT_TABLE_WIDTH)

    def test_the_company_name_is_the_widest_column(self, shown_page):
        table = shown_page.companies_table
        widths = dict(zip([col.key for col in table.display_columns], table._widths))

        assert widths["company_name"] == max(widths.values())

    def test_every_header_word_is_drawn(self, shown_page):
        table = shown_page.companies_table
        drawn = " ".join(
            table.header.itemcget(item, "text")
            for item in table.header.find_all()
            if table.header.type(item) == "text"
        )

        for col in table.columns:
            for word in col.label.split():
                assert word in drawn

    def test_every_company_name_is_shown_in_full(self, shown_page):
        """
        العمود اللي بيعرّف الصف ما يقصّش ولا حرف: عرضه لازم يسع أطول اسم
        بالخط اللي بيترسم بيه فعلاً، مش تقدير على ويندوز.
        """
        table = shown_page.companies_table
        widths = dict(zip([col.key for col in table.display_columns], table._widths))
        name_width = widths["company_name"]

        for row in table.rows:
            needed = table._body_font.measure(row["company_name"])
            assert needed <= name_width, row["company_name"]
            assert name_width - needed >= 8

    def test_the_rows_are_taller_than_the_default_table(self, shown_page):
        import tkinter.ttk as ttk

        height = ttk.Style().lookup(shown_page.companies_table.style_name, "rowheight")

        assert int(height) == 36


@pytest.fixture()
def narrow_page(monkeypatch, reader):
    """نفس الشاشة على أصغر حجم مسموح للنافذة (1024×640)."""
    ui_display.require_display()
    monkeypatch.setattr(query_cap, "read_sql", reader)
    monkeypatch.setattr(BrokerageCompaniesPage, "run_async", _run_now)

    root = None
    try:
        with ui_display.display_guard("بناء الشاشة محتاج Tcl/Tk صالح"):
            root = ctk.CTk()
            root.geometry("1024x640")
            sidebar = ctk.CTkFrame(root, width=244, corner_radius=0, fg_color="#FFFFFF")
            sidebar.grid(row=0, column=1, sticky="nsew")
            sidebar.grid_propagate(False)
            root.grid_columnconfigure(0, weight=1)
            root.grid_rowconfigure(0, weight=1)
            content = ctk.CTkFrame(root, fg_color="transparent")
            content.grid(row=0, column=0, sticky="nsew", padx=30, pady=30)

            widget = BrokerageCompaniesPage(content, app=FakeApp())
            widget.pack(fill="both", expand=True)
            widget.reader = reader
            root.update_idletasks()
            root.update()
            _search(widget, "1001")
            root.update_idletasks()
            root.update()
            yield widget
    finally:
        if root is not None:
            try:
                root.destroy()
            except Exception:
                pass


class TestTheSmallestWindowDegradesGracefully:
    def test_all_columns_stay_reachable_by_scrolling(self, narrow_page):
        table = narrow_page.companies_table

        assert table.hscroll.winfo_ismapped() == 1
        assert sum(table._widths) > table.tree.winfo_width()

    def test_no_column_goes_below_its_content(self, narrow_page):
        table = narrow_page.companies_table
        widths = dict(zip([col.key for col in table.display_columns], table._widths))

        for row in table.rows:
            assert table._body_font.measure(row["company_name"]) <= widths["company_name"]
            assert table._body_font.measure(row["price_date"]) + 8 <= widths["price_date"]

    def test_the_header_tracks_the_columns_when_the_table_scrolls(self, narrow_page):
        table = narrow_page.companies_table
        table.tree.xview_moveto(1.0)
        narrow_page.update_idletasks()

        tree_first = table.tree.xview()[0]
        header_first = table.header.xview()[0]
        assert tree_first > 0
        assert abs(tree_first - header_first) < 0.02
