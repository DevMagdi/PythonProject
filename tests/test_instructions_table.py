# -*- coding: utf-8 -*-
"""
شاشة تعليمات العميل بقت على الجدول المشترك.

قبل: كارت لكل تعليمات (11 عنصر واجهة للصف) وصفحات بـ30 تعليمات.
"""
import ast
import io
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(ROOT, "gui", "pages", "instructions.py")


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
    assert "change_page" not in source
    assert "_current_page" not in source


def test_the_table_columns_are_the_screen_columns():
    tree = ast.parse(_source())
    keys = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "column":
            if node.args and isinstance(node.args[0], ast.Constant):
                keys.append(node.args[0].value)
    assert keys == ["serial", "status", "text", "date"]


def test_both_instruction_lines_are_still_shown():
    """الكارت كان بيعرض tnm1 وtnm2 — لازم يفضلوا ظاهرين في خلية التعليمات."""
    source = _source()
    assert "text1 = str(row['tnm1']).strip()" in source
    assert "text2 = str(row['tnm2']).strip()" in source
    assert '" ".join(part for part in (text1, text2) if part)' in source


def test_the_status_code_stays_visible_and_coloured():
    source = _source()
    assert '"الحالة: 1"' in source
    assert '"الحالة: 0"' in source
    assert "row_style=status_row_style" in source
    assert '"cancelled": {"foreground": "#DC2626"}' in source


def test_the_client_card_comes_before_the_empty_check():
    """كارت الاسم بيتبني قبل فحص «مفيش تعليمات»، فالسطر الفاضي بيجي تحته."""
    source = _source()
    card_at = source.index("client_header_card = ctk.CTkFrame(")
    empty_at = source.index("if self._current_df.empty:")
    assert card_at < empty_at, "الكارت بيتشال قبل السطر الفاضي"
    assert '"🔍 لا توجد تعليمات مسجلة لهذا العميل في هذا الفرع"' in source


def test_the_render_is_a_method_now_so_it_can_be_measured():
    assert "self._render_page = render_page" in _source()
