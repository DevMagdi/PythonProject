# -*- coding: utf-8 -*-
"""
شاشة الشيكات المرتدة بتسقّف على السيرفر وبتقول للمستخدم.
"""
import ast
import io
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(ROOT, "gui", "pages", "returned_cheques.py")
TABLE = os.path.join(ROOT, "gui", "components", "data_table.py")


def _source(path):
    with io.open(path, encoding="utf-8") as handle:
        return handle.read()


def test_the_screen_caps_the_query_before_reading():
    source = _source(PATH)
    assert "from gui import query_cap" in source
    assert "query_cap.capped(sql_text)" in source
    assert "query_cap.shown_rows(frame, was_capped=did_cap)" in source


def test_the_screen_tells_the_table_that_rows_were_dropped():
    assert "set_rows(table_rows, more=" in _source(PATH)


def test_the_table_shows_the_count_line():
    source = _source(TABLE)
    assert "count_line(len(rows)" in source
    assert "more=self._more" in source


def test_the_table_does_not_swallow_the_flag():
    tree = ast.parse(_source(TABLE))
    set_rows = next(n for n in ast.walk(tree)
                    if isinstance(n, ast.FunctionDef) and n.name == "set_rows")
    params = [a.arg for a in set_rows.args.args]
    assert "more" in params
    assert "total" in params
