# -*- coding: utf-8 -*-
"""
سطر العدد على الشاشات اللي ماعندهاش جدول مشترك.

بيتحط مرة واحدة، وبيتحدّث بدل ما يتكرر مع كل بحث.
"""
import pytest

pytest.importorskip("tkinter", reason="count_notice بيرسم ليبل، محتاج Tk")

import gui.count_notice as count_notice


class FakeLabel:
    def __init__(self, text):
        self._text = text
        self.destroyed = False

    def cget(self, key):
        return self._text

    def destroy(self):
        self.destroyed = True


class FakeFrame:
    def __init__(self):
        self.children = []
        self.packed = []

    def winfo_children(self):
        return list(self.children)

    def pack(self, **kwargs):
        self.packed.append(kwargs)


def test_it_returns_none_without_a_widget():
    assert count_notice.announce(None, 10) is None


def test_clear_removes_the_label():
    frame = FakeFrame()
    frame._count_notice_label = FakeLabel("x")
    count_notice.clear(frame)
    assert frame._count_notice_label is None


def test_clear_on_an_empty_frame_is_safe():
    count_notice.clear(FakeFrame())


def _display_is_available():
    """لو مفيش شاشة (لينكس من غير Xvfb) الاختبار بيتخطّى."""
    try:
        import customtkinter as ctk
        probe = ctk.CTk()
    except Exception:
        return False
    probe.destroy()
    return True


def test_the_line_really_appears_above_the_rows():
    """اختبار على ويدجت حقيقي: السطر بيظهر فعلاً فوق الصفوف، وبيرجع بعد تفريغ الشاشة."""
    pytest.importorskip("customtkinter", reason="customtkinter مش متاح على الجهاز ده")
    if not _display_is_available():
        pytest.skip("مفيش شاشة متاحة، شغّل الاختبار تحت xvfb-run على لينكس")
    import customtkinter as ctk

    root = ctk.CTk()
    try:
        frame = ctk.CTkScrollableFrame(root)
        frame.pack(fill="both", expand=True)
        first = ctk.CTkLabel(frame, text="صف ١")
        first.pack(fill="x")
        label = count_notice.announce(frame, 5000, more=True)
        root.update_idletasks()
        assert label is not None, "السطر مرجعش خالص"
        assert label.winfo_ismapped(), "السطر اتعمل بس مش ظاهر"
        assert label.winfo_y() < first.winfo_y(), "السطر مش فوق الصفوف"

        # الشاشات بتفضّي منطقة النتائج قبل كل بحث: السطر لازم يرجع تاني
        for child in frame.winfo_children():
            child.destroy()
        again = count_notice.announce(frame, 200, total=12480)
        root.update_idletasks()
        assert again is not None and again is not label
        assert again.winfo_ismapped(), "السطر مش راجع بعد تفريغ الشاشة"
        assert "12,480" in again.cget("text")
    finally:
        root.destroy()
