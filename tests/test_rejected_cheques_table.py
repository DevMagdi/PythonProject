# -*- coding: utf-8 -*-
"""
شاشة الشيكات المرفوضة بقت على الجدول المشترك.

قبل: كارت لكل شيك (22 عنصر واجهة للصف) وصفحات بـ30 صف، فالشيكات كلها كانت
بتتقلّب صفحة صفحة (334 صفحة عند 10000 شيك).
"""
import ast
import io
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(ROOT, "gui", "pages", "rejected_cheques.py")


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
    assert keys == ["cheque", "reject_code", "amount", "balance", "reject_date", "due_date"]


def test_the_amounts_stay_numbers_for_the_totals_row():
    """المبلغ والرصيد بيتحسبوا أرقام عشان صف الإجماليات، مش نص منسّق."""
    source = _source()
    assert '"amount": amount' in source
    assert '"balance": balance' in source
    assert "float(row['MAMT1'])" in source
    assert "float(row['MBAL'])" in source


def test_a_negative_balance_colours_the_row():
    """رصيد سالب = صف أحمر. مافيش أي إشارة تانية اتخترعت."""
    source = _source()
    assert '"negative": {"foreground": "#DC2626"}' in source
    assert "row_style=balance_row_style" in source
    assert 'negative_row_style(row, "balance")' in source
    assert "from gui.table_model import DATE, MONEY, TEXT, column, negative_row_style" in source
