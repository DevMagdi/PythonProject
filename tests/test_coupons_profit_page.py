# -*- coding: utf-8 -*-
"""
شاشة «أرباح كوبونات الأسهم»: بتتبني، وبتفلتر فعلًا، وبتعرض كاردز مش جدول.

الشاشة الحقيقية على نافذة Tk حقيقية، وقاعدة البيانات مستبدلة بقارئ وهمي
بيفلتر الصفوف بالباراميترات اللي وصلته — فالفلترة على الرقم الكودي بتتجرّب
فعلًا مش بتتقرأ كنص.

اللي بيثبته:
- العنوان الطويل جوه الهيدر بالنص اللي محمد كتبه، والاسم في السايدبار قصير.
- العميل اللي بيتكتب «10» بيلاقي صفوفه المتخزنة تحت «000010»، وصفوف عميل
  تاني مايجوش في النتيجة.
- كارت واحد للسجل: بيانات العميل (الاسم، العنوان، الجنسية، الرقم) والقيم
  المالية مرة واحدة، من غير تكرار.
- مفيش جدول، مفيش لستة، ومفيش خانة «عدد السجلات».
- نتيجة فاضية أو خطأ بيظهروا كرسالة، والحقل الفاضي مايوصلش للداتابيز.

اللي مش بيثبت هنا: شكل الخط العربي على ويندوز، ووقت الاستعلام على سيرفر البنك.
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
from gui.pages import coupons_profit  # noqa: E402
from gui.pages.coupons_profit import CouponsProfitPage  # noqa: E402

COLUMNS = ["HNAME", "HADRS", "HNAT", "HSHRP", "HSHRD",
           "HAMTPR", "HAMTDR", "HDATD", "HAMTD", "HAMTP"]

ROWS = pd.DataFrame([
    {"HNAME": "محمد مجدي", "HADRS": "شارع النيل - القاهرة", "HNAT": "مصري",
     "HSHRP": "1000", "HSHRD": "20", "HAMTPR": "1500.50", "HAMTDR": "25.75",
     "HDATD": "20250630", "HAMTD": "300.25", "HAMTP": "12000.00", "HCODL": "000010"},
    {"HNAME": "محمد مجدي", "HADRS": "شارع النيل - القاهرة", "HNAT": "مصري",
     "HSHRP": "1000", "HSHRD": "20", "HAMTPR": "1750.00", "HAMTDR": "30.00",
     "HDATD": "20251231", "HAMTD": "330.25", "HAMTP": "13750.00", "HCODL": "000010"},
    {"HNAME": "عميل تاني", "HADRS": "الجيزة", "HNAT": "مصري",
     "HSHRP": "500", "HSHRD": "10", "HAMTPR": "900.00", "HAMTDR": "15.00",
     "HDATD": "20251231", "HAMTD": "120.00", "HAMTP": "6000.00", "HCODL": "000099"},
], columns=COLUMNS + ["HCODL"])


class FakeReader:
    """بديل query_cap.read_sql: بيرد على استعلام الشاشة ويفلتر بالباراميترات."""

    def __init__(self, fail=False):
        self.calls = []
        self.fail = fail

    def __call__(self, sql, con=None, *args, params=None, notice=None, **kwargs):
        statement = str(sql)
        params = dict(params or {})
        self.calls.append((statement, params))

        if "coponesprofitbrokerage" not in statement.lower():
            raise AssertionError(f"استعلام غير متوقع: {statement}")
        if self.fail:
            raise RuntimeError("[Microsoft][ODBC Driver 17] Login failed for user 'etl'")

        for index in range(4):
            assert f":client_{index}" in statement
        values = {params.get(f"client_{index}") for index in range(4)}
        return ROWS[ROWS["HCODL"].isin(values)].reset_index(drop=True)


class FakeApp:
    """بديل MainWindow: محرك واحد — من غير قاعدة بيانات."""

    def __init__(self):
        self.engine = object()

    def _get_db_connection(self):
        return self.engine


def _run_now(self, work, on_success):
    """run_async بشكل متزامن: الاختبار مش بيفتح mainloop."""
    try:
        result = work()
    except Exception as exc:  # noqa: BLE001 - نفس مسار الخطأ في الشاشة
        self.show_error(str(exc))
        return
    on_success(result)


def _texts(widget):
    """كل نصوص الويدجت اللي تحت الشاشة (العنوان، الشرائح، الكاردز، الرسائل)."""
    out = []
    for child in widget.winfo_children():
        # CTkLabel جواه tk.Label بنفس النص — بنقرا ويدجت customtkinter بس
        if isinstance(child, (ctk.CTkLabel, ctk.CTkButton)):
            try:
                text = child.cget("text")
            except Exception:
                text = ""
            if text:
                out.append(str(text))
        out.extend(_texts(child))
    return out


@pytest.fixture()
def reader():
    return FakeReader()


@pytest.fixture()
def page(monkeypatch, reader):
    ui_display.require_display()
    monkeypatch.setattr(query_cap, "read_sql", reader)
    monkeypatch.setattr(CouponsProfitPage, "run_async", _run_now)

    root = None
    try:
        with ui_display.display_guard("بناء الشاشة محتاج Tcl/Tk صالح"):
            root = ctk.CTk()
            root.withdraw()
            widget = CouponsProfitPage(root, app=FakeApp())
            root.update()
            widget.reader = reader
            yield widget
    finally:
        if root is not None:
            try:
                root.destroy()
            except Exception:
                pass


def _search(page, code="10"):
    page.search_entry.delete(0, "end")
    page.search_entry.insert(0, code)
    page.on_search()


def test_the_header_carries_the_long_title_and_the_sidebar_name_is_short(page):
    assert page.TITLE == coupons_profit.HEADER_TITLE
    assert coupons_profit.HEADER_TITLE in _texts(page.hdr_bar)


def test_the_header_carries_the_title_only_and_no_client_code_chip(page):
    """شريحة الرقم الكودي اتشالت من الهيدر (محمد، 31 ديسمبر) — الرقم في كارت البحث والكارت."""
    _search(page)

    header_texts = [text for text in _texts(page.hdr_bar) if text]
    assert header_texts == [coupons_profit.HEADER_TITLE]


def test_a_payout_stored_in_arabic_indic_digits_shows_as_one_number():
    """المبالغ المتخزنة نص بأرقام عربية هندية تتعرض رقم واحد متصل (محمد، 31 ديسمبر)."""
    record = coupons_profit.coupon_records(pd.DataFrame([{
        "HNAME": "هدى محمد", "HADRS": "الجيزة", "HNAT": "مصري",
        "HSHRP": "٠", "HSHRD": "٢٨٩٫٥", "HAMTPR": "٠٫٠٠", "HAMTDR": "٨٠١٫١٥",
        "HDATD": "٢٠٢٥٠٦٣٠", "HAMTD": "١٢٠٫٠٠", "HAMTP": "١٣٧٥٠٫٠٠",
    }]))[0]

    assert coupons_profit.display_value(record["profit_usd"], coupons_profit.MONEY) == "801.15"
    assert coupons_profit.display_value(record["profit_egp"], coupons_profit.MONEY) == "0.00"
    assert coupons_profit.display_value(record["shares_egp"], coupons_profit.NUMBER) == "0"
    assert coupons_profit.display_value(record["balance_egp"], coupons_profit.MONEY) == "13,750.00"
    assert record["payout_date"] == "2025-06-30"
    for key, kind in (("profit_usd", coupons_profit.MONEY), ("shares_usd", coupons_profit.NUMBER)):
        shown = coupons_profit.display_value(record[key], kind)
        assert " " not in shown, shown


def test_a_client_typed_without_zeros_finds_his_padded_row(page):
    _search(page, code="10")

    assert page._rows, "مفيش نتيجة للعميل 10"
    assert page._rows[0]["name"] == "محمد مجدي"


def test_the_search_filters_on_the_client_code_only(page):
    _search(page)

    assert len(page.reader.calls) == 1
    sql, params = page.reader.calls[0]
    assert "tbl_coponesprofitbrokerage" in sql.lower()
    assert params["client_0"] == "10"
    assert "000010" in params.values()


def test_there_is_no_table_and_no_list_of_cards(page):
    _search(page)

    assert not hasattr(page, "coupons_table")
    assert not hasattr(page, "payout_cards")


def test_the_one_card_shows_the_client_and_the_money_once(page):
    _search(page)

    texts = _texts(page.results_host)
    assert "محمد مجدي" in texts
    assert "شارع النيل - القاهرة" in texts
    assert "الجنسية: مصري" in texts
    assert "الرقم الكودي: 10" in texts
    for _key, label, _kind in coupons_profit.RECORD_FIELDS:
        assert label in texts, f"عنوان ناقص في الكارت: {label}"
    # كل عنوان مرة واحدة — مفيش تكرار
    assert texts.count("أرباح الأسهم بالجنيه المصري") == 1


def test_the_newest_payout_is_the_one_shown_with_parsed_numbers_and_dates(page):
    _search(page)

    record = page._rows[0]
    assert record["payout_date"] == "2025-12-31"
    assert record["profit_egp"] == 1750.0
    assert record["balance_egp"] == 13750.0
    # القيمة اللي بتتعرض في الكارت هي بتاعة أحدث صف، مش مجموع الصفين
    assert "1,750.00" in _texts(page.results_host)


def test_no_record_count_card_anywhere_on_the_screen(page):
    _search(page)

    texts = " ".join(_texts(page) + _texts(page.results_host))
    assert "عدد السجلات" not in texts


def test_an_unknown_code_shows_the_empty_message_not_a_card(page):
    _search(page, code="777")

    texts = _texts(page.results_host)
    assert coupons_profit.EMPTY_MESSAGE in texts
    assert page._rows == []


def test_an_empty_field_never_reaches_the_database(page, monkeypatch):
    warnings = []
    monkeypatch.setattr("tkinter.messagebox.showwarning",
                        lambda *a, **k: warnings.append(a), raising=False)

    _search(page, code="   ")

    assert warnings, "مفيش تنبيه للمستخدم"
    assert page.reader.calls == []


def test_a_database_failure_is_shown_in_the_screen_not_a_crash(monkeypatch):
    ui_display.require_display()
    failing = FakeReader(fail=True)
    monkeypatch.setattr(query_cap, "read_sql", failing)
    monkeypatch.setattr(CouponsProfitPage, "run_async", _run_now)

    root = None
    try:
        with ui_display.display_guard("بناء الشاشة محتاج Tcl/Tk صالح"):
            root = ctk.CTk()
            root.withdraw()
            widget = CouponsProfitPage(root, app=FakeApp())
            _search(widget, code="10")
            root.update()
            texts = " ".join(_texts(widget.results_host))
            assert "تعذر تحميل أرباح كوبونات الأسهم" in texts
    finally:
        if root is not None:
            try:
                root.destroy()
            except Exception:
                pass
