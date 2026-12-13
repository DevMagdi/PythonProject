# -*- coding: utf-8 -*-
"""
شاشة التوكيلات بقت على الجدول المشترك.

قبل: كارت لكل توكيل (9 عناصر واجهة للصف) وصفحات بـ30 توكيل.
"""
import ast
import io
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(ROOT, "gui", "pages", "mandates.py")


def _source():
    with io.open(PATH, encoding="utf-8") as handle:
        return handle.read()


def test_the_screen_uses_the_shared_table():
    source = _source()
    assert "from gui.components import DataTable" in source
    assert "DataTable(" in source


def test_no_page_cap_left_behind():
    source = _source()
    assert "PAGE_SIZE" not in source
    assert "_change_page" not in source
    assert "_current_page" not in source


def test_the_table_columns_are_the_screen_columns():
    tree = ast.parse(_source())
    keys = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "column":
            if node.args and isinstance(node.args[0], ast.Constant):
                keys.append(node.args[0].value)
    assert keys == ["mandate", "agent", "date", "status"]


def test_the_status_words_did_not_change():
    """نفس كلمات الحالة اللي كانت على الكارت — 1 ملغي و0 ساري زي ما الكود بيقول."""
    source = _source()
    assert '"ملغي 🛑"' in source
    assert '"ساري ✅"' in source
    assert "see_val == '1'" in source
    assert "see_val == '0'" in source
