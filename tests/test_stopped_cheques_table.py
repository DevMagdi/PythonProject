# -*- coding: utf-8 -*-
"""
شاشة الشيكات الموقوفة بقت على الجدول المشترك.

قبل: كارت لكل شيك (حوالي 16 عنصر واجهة للصف) وصفحات بـ30 صف، فالمستخدم
بيقلّب 333 صفحة عشان يشوف 10000 شيك. بعد: جدول واحد بكل الصفوف.
"""
import ast
import io
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(ROOT, "gui", "pages", "stopped_cheques.py")


def _source():
    with io.open(PATH, encoding="utf-8") as handle:
        return handle.read()


def test_the_screen_uses_the_shared_table():
    source = _source()
    assert "DataTable(" in source
    assert "from gui.components import DataTable" in source


def test_no_page_cap_left_behind():
    source = _source()
    assert "PAGE_SIZE" not in source, "الشاشة لسه بتقطّع الصفوف صفحات"
    assert "_change_page" not in source, "لسه فيه تنقّل صفحات"
    assert "_current_page" not in source


def test_the_table_columns_are_the_screen_columns():
    tree = ast.parse(_source())
    keys = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "column":
            if node.args and isinstance(node.args[0], ast.Constant):
                keys.append(node.args[0].value)
    assert keys == ["cheque", "code", "stop_date", "cancel_date"]


def test_the_cheque_number_is_still_shown_for_every_row():
    """الصف لازم يفضل فيه رقم الشيك وكود الإيقاف — مش أعمدة فاضية."""
    source = _source()
    assert '"cheque": chq_no' in source
    assert '"code": stop_code' in source
