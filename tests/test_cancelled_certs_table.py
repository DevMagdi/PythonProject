# -*- coding: utf-8 -*-
"""
شاشة الشهادات الملغاة بقت على الجدول المشترك.

قبل: كارت لكل شهادة (17 عنصر واجهة للصف: فريمات وليبلات ومربعين معلومات)
وصفحات بـ30 شهادة.
"""
import ast
import io
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(ROOT, "gui", "pages", "cancelled_certs.py")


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
    assert keys == ["cert", "client_no", "customer", "amount", "buy_date", "cancel_date"]


def test_the_amount_stays_a_number_and_the_name_is_still_cleaned():
    source = _source()
    assert '"amount": camt_val' in source
    assert "float(row['CAMT'])" in source
    assert "fix_arabic_name(row['CNAME'])" in source
