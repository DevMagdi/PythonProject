# -*- coding: utf-8 -*-
"""
حارس بسيط لشاشة سجل الملفات: عمود «المكرر» لازم يكون موجود، وعدد الأعمدة
لازم يطابق عدد القيم اللي بتتحط في الصف.

شاشة Tk مش بتتبني في الاختبارات (مفيش عرض)، فالحارس ده بيمسك الغلطة اللي
بتظهر وقت التشغيل بس: «Wrong number of values».
"""
import ast
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _source(relative_path):
    with open(os.path.join(ROOT, relative_path), encoding="utf-8") as handle:
        return handle.read()


def _tree_columns():
    """tuple أعمدة جدول سجل الملفات في dashboard.py."""
    tree = ast.parse(_source("gui/pages/dashboard.py"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if isinstance(target, ast.Name) and target.id == "cols":
                value = node.value
                if isinstance(value, ast.Tuple):
                    return [element.value for element in value.elts]
    raise AssertionError("مفيش تعريف لأعمدة سجل الملفات في dashboard.py")


def _insert_values():
    """tuple القيم اللي بتتحط في صف الجدول في main_window._fill_tree."""
    tree = ast.parse(_source("gui/main_window.py"))
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        function = node.func
        if not (isinstance(function, ast.Attribute) and function.attr == "insert"):
            continue
        for keyword in node.keywords:
            if keyword.arg == "values" and isinstance(keyword.value, ast.Tuple):
                found.append(keyword.value.elts)
    assert found, "مفيش tree.insert بقيم في main_window.py"
    return max(found, key=len)


def test_files_log_screen_has_a_duplicate_column():
    assert "المكرر" in _tree_columns()


def test_the_row_values_match_the_column_count():
    columns = _tree_columns()
    values = _insert_values()
    assert len(values) == len(columns), (
        f"{len(columns)} عمود مقابل {len(values)} قيمة — Tk هيرفض الصف"
    )


def test_the_history_query_reads_the_message_column():
    """عدد الصفوف المتطابقة مقروء من MESSAGE — من غير أي عمود جديد."""
    source = _source("gui/main_window.py")
    assert "ROW_COUNT, STATUS, PROCESSED_AT, MESSAGE" in source
    assert "FROM SYS_FILES_LOG ORDER BY ID DESC" in source
