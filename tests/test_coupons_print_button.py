# -*- coding: utf-8 -*-
"""
زرار «طباعة» في شاشة الكوبونات — على نافذة Tk حقيقية.

اللي بيثبته:
- الزرار موجود في صف البحث، نصه «🖨 طباعة»، ومقفول قبل ما تبقى فيه بيانات.
- بعد بحث بيرجع نتيجة الزرار بيتفتح، وبعد نتيجة فاضية بيتقفل تاني.
- الدوس بينادي مولّد الـ PDF بالويدجت الصح (منطقة المحتوى من غير السايدبار)
  وبعنوان الشاشة واسمها، ومفيش تغيير في الاستعلام.

اللي مش بيثبت هنا: التصوير الفعلي من سطح مكتب ويندوز، وشكل الملف النهائي
(الاتنين في tests/test_print_screen.py وبالعيّنة المرئية).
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
from gui import print_screen as print_screen_module  # noqa: E402
from gui.pages import coupons_profit  # noqa: E402
from gui.pages.coupons_profit import CouponsProfitPage  # noqa: E402

ROWS = pd.DataFrame([
    {"HNAME": "محمد مجدي", "HADRS": "شارع النيل - القاهرة", "HNAT": "مصري",
     "HSHRP": "1000", "HSHRD": "20", "HAMTPR": "1750.00", "HAMTDR": "30.00",
     "HDATD": "20251231", "HAMTD": "330.25", "HAMTP": "13750.00", "HCODL": "000010"},
], columns=["HNAME", "HADRS", "HNAT", "HSHRP", "HSHRD",
            "HAMTPR", "HAMTDR", "HDATD", "HAMTD", "HAMTP", "HCODL"])


class FakeReader:
    """بديل query_cap.read_sql — بيرجّع صف العميل أو نتيجة فاضية."""

    def __init__(self, rows=None):
        self.calls = []
        self.rows = ROWS if rows is None else rows

    def __call__(self, sql, con=None, *args, params=None, notice=None, **kwargs):
        self.calls.append((str(sql), dict(params or {})))
        return self.rows.copy()


class FakeApp:
    def __init__(self):
        self.engine = object()

    def _get_db_connection(self):
        return self.engine


def _run_now(self, work, on_success):
    try:
        result = work()
    except Exception as exc:  # noqa: BLE001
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


def test_print_button_exists_in_the_toolbar_and_is_disabled_at_start(page):
    assert page.btn_print.cget("text") == "🖨 طباعة"
    assert str(page.btn_print.cget("state")) == "disabled"


def test_print_button_opens_after_a_search_with_data(page):
    _search(page)
    assert page._rows
    assert str(page.btn_print.cget("state")) == "normal"


def test_print_button_closes_again_when_the_result_is_empty(page, monkeypatch):
    monkeypatch.setattr(query_cap, "read_sql", FakeReader(rows=ROWS.iloc[0:0]))
    _search(page)
    assert page._rows == []
    assert str(page.btn_print.cget("state")) == "disabled"


def test_printing_captures_the_content_area_not_the_whole_window(page, monkeypatch):
    calls = {}

    def fake_print(widget, title, **kwargs):
        calls["widget"] = widget
        calls["title"] = title
        calls["kwargs"] = kwargs
        return "/tmp/شاشة.pdf"

    monkeypatch.setattr(print_screen_module, "print_screen", fake_print)
    _search(page)
    page._do_print()

    assert calls["widget"] is page.main_container
    assert calls["title"] == coupons_profit.HEADER_TITLE
    assert calls["kwargs"]["file_stem"] == coupons_profit.SIDEBAR_LABEL


def test_the_print_button_is_invisible_inside_the_printed_image(page, monkeypatch):
    """المستند مايعرضش زرار طباعة جوّه نفسه — بيتخبى وقت التصوير بس."""
    seen = {}

    def fake_print(widget, title, **kwargs):
        seen["text"] = page.btn_print.cget("text")
        seen["fg"] = page.btn_print.cget("fg_color")
        return "/tmp/x.pdf"

    monkeypatch.setattr(print_screen_module, "print_screen", fake_print)
    _search(page)
    page._do_print()

    assert seen["text"] == ""
    assert seen["fg"] == coupons_profit.CARD_BG
    # وبعد التصوير بيرجع شكله الطبيعي
    assert page.btn_print.cget("text") == coupons_profit.PRINT_BUTTON_TEXT
    assert page.btn_print.cget("fg_color") == coupons_profit.FIB_GREEN


def test_printing_does_not_touch_the_query(page, monkeypatch):
    monkeypatch.setattr(print_screen_module, "print_screen",
                        lambda widget, title, **kwargs: "/tmp/x.pdf")
    _search(page)
    before = list(page.reader.calls)
    page._do_print()
    assert page.reader.calls == before


def test_printing_without_data_shows_a_message_and_opens_no_dialog(page, monkeypatch):
    monkeypatch.setattr(print_screen_module, "print_screen",
                        lambda *args, **kwargs: pytest.fail("مينفعش يطبع من غير بيانات"))
    shown = []
    monkeypatch.setattr(coupons_profit.messagebox, "showinfo",
                        lambda title, message, **kwargs: shown.append(message))
    page.on_print()
    assert shown and "بحث" in shown[0]


def test_a_broken_print_does_not_crash_the_screen(page, monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("reportlab وقع")

    monkeypatch.setattr(print_screen_module, "print_screen", boom)
    errors = []
    monkeypatch.setattr(coupons_profit.messagebox, "showerror",
                        lambda title, message, **kwargs: errors.append(message))
    _search(page)
    page._do_print()
    assert errors and "مش قادر" in errors[0]
    assert page.btn_print.cget("text") == coupons_profit.PRINT_BUTTON_TEXT
