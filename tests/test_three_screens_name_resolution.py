# -*- coding: utf-8 -*-
"""
الاسم في التلات شاشات، من نفس المصدر، في مسحة واحدة.

لكل شاشة الحالتين اللي بيهمّوا العميل:
- عميل موجود في الجدول المركزي بس (TBL_client_name).
- عميل موجود في البيانات الملغاة بس (جدول الفرع بمفاتيح EBBR + EBCLNT).

الشاشات التلاتة:
1. رأس كشف الحساب (statement_balance.load_client_header).
2. رصيد العميل (statement_balance.client_name).
3. البحث عن عميل بالاسم أو الرقم (statement_balance.fill_missing_names).

القارئ هنا وهمي بيحاكي قاعدة البيانات من قاموس عملاء: كل استعلام بيترد عليه من
نفس البيانات، فالاختبار بيثبت إن التلات شاشات بيوصلوا لنفس الاسم من نفس المصدر.
اللي مش بيثبته: رسم الويدجت نفسه.
"""
import pandas as pd
import pytest

import statement_balance

TABLE = "[dbo].[Clients_Cairo]"
CENTRAL_COLS = ["BNAME", "BADRS3", "BADRS4"]
PRIMARY_COLS = ["Bname", "BADRS3", "BADRS4"]
CANCELLED_COLS = ["EBNAME", "EBADRS1", "EBADRS2", "EBADRS3", "EBADRS4"]

# العميل 1001 في المركزي بس، والعميل 2002 في الملغاة بس
CUSTOMERS = {
    1001: {"central": ("أحمد علي", "شارع النيل", "الجيزة")},
    2002: {"cancelled": ("سوميه عبد الستار", "تحفظ المراسلات بالبنك", "", "شبرا", "القاهرة")},
}


@pytest.fixture(autouse=True)
def _clean_cache():
    statement_balance.clear_client_header_cache()
    yield
    statement_balance.clear_client_header_cache()


def fake_database(sql, params):
    """بيرد على الاستعلامات التلاتة من قاموس العملاء، زي قاعدة البيانات."""
    client_no = params.get("client_no")
    try:
        client_no = int(str(client_no).strip())
    except (TypeError, ValueError):
        client_no = None
    record = CUSTOMERS.get(client_no, {})

    if "TBL_client_name" in sql:
        row = record.get("central")
        return pd.DataFrame([row], columns=CENTRAL_COLS) if row else pd.DataFrame(columns=CENTRAL_COLS)
    if "WHERE BCLNT" in sql:
        return pd.DataFrame(columns=PRIMARY_COLS)
    if "WHERE EBBR" in sql:
        row = record.get("cancelled")
        return pd.DataFrame([row], columns=CANCELLED_COLS) if row else pd.DataFrame(columns=CANCELLED_COLS)
    raise AssertionError(f"استعلام غير متوقع: {sql}")


def test_screen_1_statement_header_shows_the_central_name():
    text = statement_balance.load_client_header(fake_database, TABLE, 1001, "1")
    assert "أحمد علي" in text
    assert statement_balance.CANCELLED_MARKER not in text


def test_screen_1_statement_header_shows_the_cancelled_name_with_the_marker():
    text = statement_balance.load_client_header(fake_database, TABLE, 2002, "1")
    assert "سوميه عبد الستار" in text
    assert text.count(statement_balance.CANCELLED_MARKER) == 1


def test_screen_2_balance_shows_the_central_name():
    empty_rows = pd.DataFrame({"BNAME": [None]})
    assert statement_balance.client_name(fake_database, TABLE, 1001, "1", empty_rows) == "أحمد علي"


def test_screen_2_balance_shows_the_cancelled_name_with_the_marker():
    empty_rows = pd.DataFrame({"BNAME": [None]})
    name = statement_balance.client_name(fake_database, TABLE, 2002, "1", empty_rows)
    assert name == f"سوميه عبد الستار {statement_balance.CANCELLED_MARKER}"


def test_screen_3_customer_search_fills_both_names():
    frame = pd.DataFrame({
        "BCLNT": [1001, 2002],
        "BBR": [1, 1],
        "BNAME": ["", None],
        "DISPLAY_NAME": ["", None],
    })
    filled = statement_balance.fill_missing_names(frame, fake_database, lambda code: TABLE)

    assert filled == 2
    assert frame.loc[0, "DISPLAY_NAME"] == "أحمد علي"
    assert frame.loc[1, "DISPLAY_NAME"] == f"سوميه عبد الستار {statement_balance.CANCELLED_MARKER}"


def test_all_three_screens_agree_on_the_same_customer():
    """نفس العميل: نفس الاسم في التلات شاشات (والعلامة في الملغاة بس)."""
    header = statement_balance.load_client_header(fake_database, TABLE, 2002, "1")
    balance = statement_balance.client_name(fake_database, TABLE, 2002, "1", None)
    frame = pd.DataFrame({"BCLNT": [2002], "BBR": [1], "BNAME": [""], "DISPLAY_NAME": [""]})
    statement_balance.fill_missing_names(frame, fake_database, lambda code: TABLE)

    for text in (header, balance, frame.loc[0, "DISPLAY_NAME"]):
        assert "سوميه عبد الستار" in text, text
        assert text.count(statement_balance.CANCELLED_MARKER) == 1, text
