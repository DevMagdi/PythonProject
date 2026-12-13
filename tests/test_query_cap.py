# -*- coding: utf-8 -*-
"""
سقف الصفوف على السيرفر وسطر «معروض أول N من M».

الشاشات كانت بتسحب كل النتائج في الذاكرة من غير TOP، وبتعرضها كلها.
"""
import pandas as pd
import pytest

import gui.query_cap as cap


def test_a_plain_select_gets_a_top():
    sql, did = cap.capped("SELECT A, B FROM TBL_X WHERE C = ?", cap=100)
    assert did is True
    assert sql.strip().lower().startswith("select top (101) a, b from")


def test_the_extra_row_is_asked_for_so_we_know_there_is_more():
    sql, _ = cap.capped("SELECT A FROM T", cap=10)
    assert "TOP (11)" in sql


@pytest.mark.parametrize("sql", [
    "SELECT DISTINCT A FROM T",
    "SELECT TOP 10 A FROM T",
    "SELECT A FROM T UNION SELECT A FROM U",
])
def test_queries_that_already_limit_themselves_are_left_alone(sql):
    unchanged, did = cap.capped(sql, cap=100)
    assert did is False
    assert unchanged == sql


def test_it_only_caps_a_real_select():
    assert cap.capped("") == ("", False)
    assert cap.capped("EXEC sp_who")[1] is False


def test_rows_beyond_the_cap_are_dropped_and_reported():
    df = pd.DataFrame({"A": range(105)})
    shown, more = cap.shown_rows(df, cap=100, was_capped=True)
    assert len(shown) == 100
    assert more is True


def test_exactly_the_cap_is_not_more():
    df = pd.DataFrame({"A": range(100)})
    shown, more = cap.shown_rows(df, cap=100, was_capped=True)
    assert len(shown) == 100
    assert more is False


def test_an_uncapped_query_shows_everything():
    df = pd.DataFrame({"A": range(105)})
    shown, more = cap.shown_rows(df, cap=100, was_capped=False)
    assert len(shown) == 105
    assert more is False


def test_the_count_line_says_what_is_shown():
    assert cap.count_line(5000, total=12000) == "معروض أول 5,000 من 12,000"
    assert "أكتر" in cap.count_line(5000, more=True)
    assert cap.count_line(37) == "37 صف"
    assert cap.count_line(37, total=37) == "37 صف"
