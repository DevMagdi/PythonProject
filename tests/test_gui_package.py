# -*- coding: utf-8 -*-
"""
اختبارات نقطة الدخول بتاعة الواجهة — اللي `startup.py` و`main.py` بيستخدموها.

الباج اللي الملف ده بيمنعه: الكوميت 9a2f7b3 شال الـalias `FGSApp = MainWindow`
من `gui/main_window.py`، وساب `gui/__init__.py` و`startup.py` لسه بيستوردوا
`FGSApp`. النتيجة إن التطبيق مابقاش يفتح خالص:

    ImportError: cannot import name 'FGSApp' from 'gui.main_window'

والسويت فضلت خضرا، لأن ولا اختبار واحد كان بيستورد نقطة الدخول الحقيقية:
`tests/test_version.py` بيستورد الحزمة بس من غير ما يطلب الاسم، و
`tests/test_license_startup.py` بيحط `FGSApp` على موديول مزيّف بنفسه.
"""
import os
import subprocess
import sys
import types

import pytest

import gui

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_both_names_resolve_to_the_window_class_without_needing_tkinter(monkeypatch):
    """
    الاسمين لازم يرجعوا لنفس الكلاس اللي في `gui.main_window`.

    بنحط موديول مزيّف مكان `gui.main_window` عشان الاختبار يشتغل على أي جهاز
    حتى اللي مفيهوش Tk: اللي بنختبره هو ربط الأسماء، مش رسم النافذة.
    """
    fake = types.ModuleType("gui.main_window")

    class MainWindow:
        pass

    fake.MainWindow = MainWindow
    monkeypatch.setitem(sys.modules, "gui.main_window", fake)

    assert gui.FGSApp is MainWindow
    assert gui.MainWindow is MainWindow


def test_an_unknown_attribute_still_raises_attribute_error():
    """`from gui import query_cap` بيعتمد على إن الاسم الغلط بيرمي AttributeError."""
    with pytest.raises(AttributeError):
        gui.not_a_real_name


def test_the_real_entry_point_imports_the_real_window_class():
    pytest.importorskip("tkinter", reason="Tk مش متاح على الجهاز ده")
    pytest.importorskip("customtkinter", reason="customtkinter مش متاح على الجهاز ده")
    import gui.main_window as main_window

    assert gui.FGSApp is main_window.MainWindow
    assert gui.MainWindow is main_window.MainWindow


def test_the_entry_point_imports_in_a_fresh_interpreter():
    """
    زي `python main.py` بالظبط: عملية بايثون نضيفة تعمل `from gui import FGSApp`.

    pytest نفسه بيستورد حاجات كتير قبلنا، فلو الباج رجع تاني ممكن يختفي جوه
    السويت؛ العملية النضيفة دي هي اللي بتقيس اللي المستخدم بيشوفه.
    """
    pytest.importorskip("tkinter", reason="Tk مش متاح على الجهاز ده")
    pytest.importorskip("customtkinter", reason="customtkinter مش متاح على الجهاز ده")
    result = subprocess.run(
        [sys.executable, "-c", "from gui import FGSApp; print(FGSApp.__name__)"],
        cwd=ROOT, capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "MainWindow"
