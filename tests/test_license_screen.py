# -*- coding: utf-8 -*-
"""
شاشة الترخيص: نافذة واحدة، بكلام صادق لكل سبب، ومن غير أي شاشة تانية.
"""
import datetime

import pytest

pytest.importorskip("tkinter", reason="شاشة الترخيص بترسم نافذة، محتاج Tk")
import tkinter as tk  # noqa: E402

import license_screen  # noqa: E402
import license_verify  # noqa: E402
import ui_display  # noqa: E402  (المساعد في نفس مجلد الاختبارات)


def _display_is_available():
    try:
        probe = tk.Tk()
    except Exception:
        return False
    probe.destroy()
    return True


def _texts(widget, found=None):
    found = [] if found is None else found
    try:
        text = widget.cget("text")
    except Exception:
        text = ""
    if text:
        found.append(str(text))
    for child in widget.winfo_children():
        _texts(child, found)
    return found


def _status(reason, **kwargs):
    return license_verify.LicenseStatus(
        False, reason, client="بنك اختبار", expires=datetime.date(2026, 12, 1),
        path="/share/fgs_license.json", license_id="FGS-1", **kwargs
    )


@pytest.fixture
def window():
    if not _display_is_available():
        pytest.skip("مفيش شاشة متاحة، شغّل الاختبار تحت xvfb-run على لينكس")
    roots = []

    def build(status):
        try:
            root = license_screen.build_window(status)
        except Exception as exc:            # noqa: BLE001
            # Tk على الـrunner ناقصه ملفات (tk.tcl/ttk) مش عيب في شاشة الترخيص
            if ui_display.is_display_error(exc):
                pytest.skip(f"Tk على الـrunner ناقصه ملفات: {exc}")
            raise
        roots.append(root)
        root.update_idletasks()
        return root

    yield build
    for root in roots:
        try:
            root.destroy()
        except Exception:
            pass


def test_the_expired_screen_says_the_licence_expired(window):
    root = window(_status("expired"))
    joined = " ".join(_texts(root))
    assert "انتهت صلاحيته" in joined
    assert "2026-12-01" in joined
    assert "بنك اختبار" in joined


def test_an_unreachable_share_is_not_reported_as_an_expired_licence(window):
    root = window(_status("unreachable"))
    joined = " ".join(_texts(root))
    assert "انتهت" not in joined
    assert "أوصل" in joined or "الشبكة" in joined


def test_a_missing_file_is_not_reported_as_an_expired_licence(window):
    root = window(_status("missing"))
    joined = " ".join(_texts(root))
    assert "انتهت" not in joined
    assert "مش موجود" in joined


def test_the_screen_is_one_window_with_a_close_button(window):
    root = window(_status("bad_signature"))
    assert [child for child in root.winfo_children() if isinstance(child, tk.Toplevel)] == []
    buttons = [
        widget for widget in root.winfo_children()[0].winfo_children()
        if isinstance(widget, tk.Button)
    ]
    assert buttons and buttons[0].cget("text") == "إغلاق"


def test_a_clock_rollback_gets_its_own_headline(window):
    root = window(_status("clock_rollback"))
    joined = " ".join(_texts(root))
    assert "تاريخ الجهاز" in joined
    assert "انتهت صلاحيتها" not in joined
