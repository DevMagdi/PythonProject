# -*- coding: utf-8 -*-
"""
سطرين الترخيص في السايد بار — على نافذة حقيقية.

من غير شاشة (display) أو Tk الاختبار بيتخطّى، والـCI بيشغّله تحت ``xvfb-run``.
منطق الأيام نفسه متغطّي في ``test_license_footer`` من غير واجهة.
"""
import datetime
import os
import sys

import pytest

tk = pytest.importorskip("tkinter", reason="Tk مش متاح على الجهاز ده")
pytest.importorskip("customtkinter", reason="customtkinter مش متاح على الجهاز ده")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ui_display  # noqa: E402

import database  # noqa: E402
import license_footer  # noqa: E402
from gui.constants import COLOR_WARNING, TEXT_SIDEBAR_BODY  # noqa: E402


def _pump(window, seconds=0.2):
    end = datetime.datetime.now() + datetime.timedelta(seconds=seconds)
    while datetime.datetime.now() < end:
        window.update_idletasks()
        window.update()


@pytest.fixture
def build(monkeypatch):
    """نافذة حقيقية بقاعدة بيانات بتفشل بسرعة (زي سيرفر مقفول)."""
    ui_display.require_display()
    import gui.main_window as main_window

    real_create_engine = database.DatabaseEngine._create_engine

    def failing_create_engine(self):
        self.last_error = "فشل الاتصال بقاعدة البيانات."
        return None

    monkeypatch.setattr(database.DatabaseEngine, "_create_engine", failing_create_engine)
    built = []

    def make(license_data):
        with ui_display.display_guard():
            window = main_window.MainWindow(license_data=license_data)
        _pump(window)
        built.append(window)
        return window

    yield make
    for window in built:
        try:
            window.destroy()
        except Exception:
            pass
    monkeypatch.setattr(database.DatabaseEngine, "_create_engine", real_create_engine)


def _licence_data(days_left):
    expiry = (datetime.date.today() + datetime.timedelta(days=days_left)).isoformat()
    return {"active": True, "expiry": expiry, "client": "بنك اختبار", "license_id": "X"}


def test_the_sidebar_shows_the_date_and_the_days_left(build):
    data = _licence_data(120)
    window = build(data)
    assert window.lbl_lic_expiry.cget("text") == f"ينتهي في {data['expiry']}"
    assert window.lbl_lic_days.cget("text").startswith("باقي ")
    assert window.lbl_lic_days.cget("text_color") == TEXT_SIDEBAR_BODY


def test_under_thirty_days_is_rendered_in_the_warning_colour(build):
    window = build(_licence_data(10))
    assert window.lbl_lic_days.cget("text") == "باقي 10 أيام"
    assert window.lbl_lic_days.cget("text_color") == COLOR_WARNING


def test_exactly_thirty_days_is_still_normal(build):
    window = build(_licence_data(30))
    assert window.lbl_lic_days.cget("text_color") == TEXT_SIDEBAR_BODY


def test_the_footer_updates_after_a_recheck(build):
    window = build(_licence_data(120))
    assert window.lbl_lic_days.cget("text_color") == TEXT_SIDEBAR_BODY
    window.lic_data = _licence_data(5)
    window._refresh_license_footer()
    assert window.lbl_lic_days.cget("text") == "باقي 5 أيام"
    assert window.lbl_lic_days.cget("text_color") == COLOR_WARNING


def test_the_footer_does_not_touch_the_database_or_the_licence_file(build, monkeypatch):
    """التحديث بيقرا من الذاكرة بس — مفيش استعلام ولا قراءة ملف."""
    window = build(_licence_data(120))

    def boom(*args, **kwargs):
        raise AssertionError("تحديث الفوتر لمس حاجة برّه الذاكرة")

    monkeypatch.setattr(database, "engine_or_raise", boom, raising=False)
    monkeypatch.setattr(window, "_get_db_connection", boom, raising=False)
    window._refresh_license_footer()
    assert window.lbl_lic_days.cget("text").startswith("باقي ")
