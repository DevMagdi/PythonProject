# -*- coding: utf-8 -*-
"""
كل شاشة بتسقّف لازم تقول للمستخدم إن فيه صفوف اتقصّت.

السقف الصامت هو نفس عيب `TOP 5000` اللي بدأنا بيه: العميل بياخد أرقام ناقصة
وهو فاكرها كلها. القاعدة: يا إما الشاشة تقول، يا إما ماتسقّفش خالص.
"""
import ast
import glob
import io
import os
import re

import gui.query_cap as cap

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TABLE_SCREENS = {
    "returned_cheques", "stopped_cheques", "rejected_cheques",
    "cancelled_certs", "mandates", "instructions",
}


def _pages():
    return sorted(glob.glob(os.path.join(ROOT, "gui", "pages", "*.py")))


def _source(name):
    with io.open(os.path.join(ROOT, "gui", "pages", name + ".py"), encoding="utf-8") as handle:
        return handle.read()


def test_every_screen_that_uses_the_cap_announces_it():
    silent = []
    for path in _pages():
        name = os.path.basename(path)[:-3]
        with io.open(path, encoding="utf-8") as handle:
            source = handle.read()
        if "query_cap.read_sql(" not in source:
            continue
        if "query_cap.LAST_RESULT_MORE" in source:
            continue
        silent.append(name)
    assert not silent, "شاشات بتسقّف من غير ما تقول: " + ", ".join(silent)


def test_screens_without_the_shared_table_are_not_capped_at_all():
    """الشاشة اللي ماعندهاش سطر تقول فيه، مابتتسقّفش — أحسن من سقف صامت."""
    capped_without_table = []
    for path in _pages():
        name = os.path.basename(path)[:-3]
        with io.open(path, encoding="utf-8") as handle:
            source = handle.read()
        if "query_cap.read_sql(" in source and name not in TABLE_SCREENS:
            capped_without_table.append(name)
    assert not capped_without_table, "شاشات من غير جدول وبتسقّف: " + ", ".join(capped_without_table)


def test_the_six_table_screens_pass_the_more_flag():
    missing = []
    for name in sorted(TABLE_SCREENS):
        source = _source(name)
        if 'query_cap.LAST_RESULT_MORE["more"]' not in source and "_rows_more" not in source:
            missing.append(name)
    assert not missing, "شاشات جدول مابتبعتش علامة «فيه أكتر»: " + ", ".join(missing)


def test_the_count_line_says_it_out_loud():
    assert "أكتر" in cap.count_line(5000, more=True)
    assert cap.count_line(5000, more=True) != cap.count_line(5000)
