# -*- coding: utf-8 -*-
"""
إشارة أحمر كاذبة: runner ناقصه Tcl مكانش المفروض يبقى «البرنامج فيه عيب».

الحالة اللي حصلت فعلاً على Windows في الـ CI:

    TclError: Can't find a usable init.tcl
    FAILED tests/test_pages_smoke.py::test_every_page_imports_and_builds

الاختبار ده بيثبت إن الحالة دي بقت **skip** برسالة واضحة، مش فشل.
"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ui_display  # noqa: E402


def test_a_missing_init_tcl_is_treated_as_a_display_problem():
    assert ui_display.is_display_error(
        Exception("Can't find a usable init.tcl in the following directories")
    )
    assert ui_display.is_display_error(Exception("no display name and no $DISPLAY environment variable"))
    assert not ui_display.is_display_error(NameError("FIB_GOLD_TEXT"))


def test_the_smoke_test_skips_when_the_first_window_cannot_be_built(monkeypatch):
    smoke = pytest.importorskip("test_pages_smoke", reason="اختبار الدخان مش متاح")

    class Broken:
        def __init__(self, *args, **kwargs):
            raise Exception("Can't find a usable init.tcl")

    monkeypatch.setattr(smoke, "FakeMainWindow", Broken)
    monkeypatch.setattr(smoke.ui_display, "require_display", lambda *a, **k: True)

    with pytest.raises(pytest.skip.Exception):
        smoke.test_every_page_imports_and_builds(monkeypatch)


def test_any_window_that_fails_on_tcl_skips_instead_of_failing():
    """
    أول CTk() بينجح و``init.tcl`` بيضيع بعدها (حصل على windows في
    hostedtoolcache): أي فشل Tcl/Tk جوه display_guard = skip، مش أحمر.
    """
    class TclError(Exception):
        """نفس اسم وشكل خطأ Tcl، من غير ما نحتاج tkinter متثبت."""

    with pytest.raises(pytest.skip.Exception):
        with ui_display.display_guard():
            raise TclError("Can't find a usable init.tcl in the following directories")


def test_display_guard_does_not_hide_a_real_bug():
    """خطأ مش بتاع الشاشة لازم يطلع زي ما هو."""
    with pytest.raises(ZeroDivisionError):
        with ui_display.display_guard():
            raise ZeroDivisionError("عيب حقيقي")
