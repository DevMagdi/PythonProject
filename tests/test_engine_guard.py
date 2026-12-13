# -*- coding: utf-8 -*-
"""
قاعدة البيانات مش متاحة: رسالة عربية، مش NoneType.cursor.

قبل الإصلاح كان `nuwairy_load_branches` بياخد `None` من `_get_db_connection`
وبيبعته لـ`pd.read_sql`، فاللي بيحصل إن المستخدم يشوف في المودال:
«'NoneType' object has no attribute 'cursor'» بدل سبب المشكلة.
"""
import ast
import io
import os

import pytest

import database

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAIN_WINDOW = os.path.join(ROOT, "gui", "main_window.py")


def test_a_missing_engine_raises_with_the_arabic_message():
    with pytest.raises(database.DatabaseUnavailable) as caught:
        database.engine_or_raise(None, "مش قادر أوصل لبيانات قاعدة البيانات. راجع إعدادات الاتصال أو كلّم الأدمن.")
    assert "مش قادر أوصل لبيانات قاعدة البيانات" in str(caught.value)
    assert "NoneType" not in str(caught.value)


def test_a_real_engine_passes_through_untouched():
    sentinel = object()
    assert database.engine_or_raise(sentinel, "أي رسالة") is sentinel


def test_the_empty_message_still_says_something_useful():
    with pytest.raises(database.DatabaseUnavailable) as caught:
        database.engine_or_raise(None, "")
    assert str(caught.value).strip()


def test_load_branches_checks_the_engine_before_querying():
    """الحرس لازم يبقى قبل pd.read_sql في تحميل الفروع."""
    with io.open(MAIN_WINDOW, encoding="utf-8") as handle:
        tree = ast.parse(handle.read())

    method = None
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "nuwairy_load_branches":
            method = node
            break
    assert method is not None

    guard_line = None
    read_line = None
    for node in ast.walk(method):
        if isinstance(node, ast.Call):
            name = ast.unparse(node.func)
            if name == "engine_or_raise" and guard_line is None:
                guard_line = node.lineno
            if name.endswith("read_sql") and read_line is None:
                read_line = node.lineno

    assert guard_line is not None, "مفيش فحص للمحرك قبل الاستعلام"
    assert read_line is not None
    assert guard_line < read_line, "الفحص لازم يبقى قبل الاستعلام"
