# -*- coding: utf-8 -*-
"""
شاشة «أرباح كوبونات الأسهم»: الاستعلام والتحويل والخلاصة — من غير شاشة.

اللي بيثبته الملف ده:
- الجدول اللي محمد سمّاه بالحرف، والأعمدة العشرة اللي طلبهم، بنفس ترتيبهم.
- الفلتر على ``HCODL`` بقيم مربوطة، والرقم اللي بيتكتب «10» بيلاقي صفوفه
  المتخزنة تحت «000010».
- إدخال المستخدم مايدخلش نص الاستعلام أبدًا (حقن SQL).
- القيم بتتحول صح: أرقام، تواريخ 20250630، وفاضي «—».
- الترتيب بالأحدث صرفًا، والخلاصة **مش مجاميع** — رصيد أحدث صف بس.
- الشاشة مسجّلة في السجل، واسمها في السايدبار قصير ومختلف عن عنوان الهيدر.
"""
import os
import sys

import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import screen_queries  # noqa: E402
from gui.pages import coupons_profit  # noqa: E402

PAYLOAD = "'; DROP TABLE tbl_coponesprofitBrokerage; --"

RESULT = pd.DataFrame([
    {"HNAME": "محمد مجدي", "HADRS": "شارع النيل - القاهرة", "HNAT": "مصري",
     "HSHRP": "1000", "HSHRD": "20", "HAMTPR": "1500.50", "HAMTDR": "25.75",
     "HDATD": "20250630", "HAMTD": "300.25", "HAMTP": "12000.00"},
    {"HNAME": "محمد مجدي", "HADRS": "شارع النيل - القاهرة", "HNAT": "مصري",
     "HSHRP": "1000", "HSHRD": "20", "HAMTPR": "1,750.00", "HAMTDR": "30.00",
     "HDATD": "2025-12-31", "HAMTD": "330.25", "HAMTP": "13750.00"},
    {"HNAME": "محمد مجدي", "HADRS": None, "HNAT": None,
     "HSHRP": None, "HSHRD": None, "HAMTPR": None, "HAMTDR": None,
     "HDATD": None, "HAMTD": None, "HAMTP": None},
])


def _selected_columns(sql):
    """أسماء الأعمدة في جملة SELECT — بين SELECT و FROM."""
    body = sql.split("SELECT", 1)[1].split("FROM", 1)[0]
    return [part.strip().strip("[]") for part in body.split(",")]


# ---------------------------------------------------------------------------
# الاستعلام
# ---------------------------------------------------------------------------
def test_the_table_is_the_one_mohamed_named():
    assert screen_queries.COUPONS_PROFIT_TABLE == "tbl_coponesprofitBrokerage"


def test_the_ten_columns_are_the_ones_he_listed_in_his_order():
    assert screen_queries.COUPONS_PROFIT_COLUMNS == {
        "client_code": "HCODL",
        "name": "HNAME",
        "address": "HADRS",
        "nationality": "HNAT",
        "shares_egp": "HSHRP",
        "shares_usd": "HSHRD",
        "profit_egp": "HAMTPR",
        "profit_usd": "HAMTDR",
        "payout_date": "HDATD",
        "balance_usd": "HAMTD",
        "balance_egp": "HAMTP",
    }

    sql, _params = screen_queries.coupons_profit_rows("10")
    assert "[dbo].[tbl_coponesprofitBrokerage]" in sql
    assert _selected_columns(sql) == [
        "HNAME", "HADRS", "HNAT", "HSHRP", "HSHRD",
        "HAMTPR", "HAMTDR", "HDATD", "HAMTD", "HAMTP",
    ]
    assert "*" not in sql.split("FROM", 1)[0]


def test_the_filter_is_on_the_client_code_with_bound_parameters():
    sql, params = screen_queries.coupons_profit_rows("10")

    assert "[HCODL] IN (:client_0, :client_1, :client_2, :client_3)" in sql
    assert params["client_0"] == "10"
    assert "000010" in params.values()
    # الجدول مافيهوش عمود فرع، فمفيش فلتر فرع في الشاشة دي
    assert "branch" not in sql.lower()


def test_what_the_user_types_never_lands_inside_the_sql():
    sql, params = screen_queries.coupons_profit_rows(PAYLOAD)

    assert PAYLOAD not in sql
    assert PAYLOAD in params.values()


def test_an_empty_code_still_produces_valid_parameters():
    """الحماية في الشاشة (تنبيه قبل أي استعلام)، والاستعلام نفسه مايكسرش."""
    sql, params = screen_queries.coupons_profit_rows("")

    assert set(params) == {"client_0", "client_1", "client_2", "client_3"}


# ---------------------------------------------------------------------------
# التحويل والعرض
# ---------------------------------------------------------------------------
def test_every_row_carries_the_ten_display_columns():
    rows = coupons_profit.coupon_records(RESULT)

    assert len(rows) == 3
    expected = {"name", "address", "nationality", "shares_egp", "shares_usd",
                "profit_egp", "profit_usd", "payout_date", "balance_usd", "balance_egp"}
    assert set(rows[0]) == expected


def test_numbers_are_numbers_even_when_the_database_stores_them_as_text():
    rows = coupons_profit.coupon_records(RESULT)
    latest = rows[0]

    assert latest["profit_egp"] == 1750.0      # «1,750.00» بفواصل
    assert latest["shares_egp"] == 1000.0
    assert latest["balance_usd"] == 330.25


def test_the_payout_date_is_shown_as_a_date_in_both_stored_shapes():
    rows = coupons_profit.coupon_records(RESULT)
    dates = {row["payout_date"] for row in rows}

    assert "2025-12-31" in dates          # متخزن 2025-12-31
    assert "2025-06-30" in dates          # متخزن 20250630
    assert "20251231" not in dates


def test_empty_values_are_a_dash_not_a_zero():
    rows = coupons_profit.coupon_records(RESULT)
    blank = [row for row in rows if row["payout_date"] == "—"][0]

    assert blank["address"] == "—"
    assert blank["nationality"] == "—"
    assert blank["profit_egp"] is None      # مش صفر: القيمة مش موجودة


def test_the_newest_payout_is_first_and_the_undated_rows_last():
    rows = coupons_profit.coupon_records(RESULT)

    assert [row["payout_date"] for row in rows] == ["2025-12-31", "2025-06-30", "—"]


def test_the_record_shown_is_the_newest_payout():
    rows = coupons_profit.coupon_records(RESULT)

    record = coupons_profit.newest_record(rows)
    assert record["payout_date"] == "2025-12-31"
    assert record["balance_egp"] == 13750.0


def test_no_record_is_an_empty_dict_not_a_crash():
    assert coupons_profit.newest_record([]) == {}


# ---------------------------------------------------------------------------
# التسجيل في القائمة
# ---------------------------------------------------------------------------
def test_the_screen_is_registered_and_sits_under_profits_and_shareholders():
    pytest.importorskip("tkinter", reason="tkinter مش متاح على الجهاز ده")
    from gui.pages import PAGE_REGISTRY
    import gui.main_window as main_window

    assert PAGE_REGISTRY["coupons_profit"] == "gui.pages.coupons_profit:CouponsProfitPage"

    labels = {key: label for _group, items in main_window.MENU_STRUCTURE
              for label, key in items}
    assert labels["coupons_profit"] == "أرباح كوبونات الأسهم"

    groups = {group: [key for _label, key in items] for group, items in main_window.MENU_STRUCTURE}
    assert "coupons_profit" in groups["📄 الارباح والمساهمين"]


def test_the_sidebar_name_and_the_header_title_are_different_on_purpose():
    assert coupons_profit.SIDEBAR_LABEL == "أرباح كوبونات الأسهم"
    assert coupons_profit.HEADER_TITLE == (
        "الاستفسار عن أرباح كوبونات أسهم بنك فيصل لعميل معين اصحاب ملفات أوراق ماليه")
    assert coupons_profit.SIDEBAR_LABEL != coupons_profit.HEADER_TITLE


def test_the_record_block_carries_his_fields_in_his_order():
    labels = [(label, kind) for _key, label, kind in coupons_profit.RECORD_FIELDS]

    assert labels == [
        ("أرباح الأسهم بالجنيه المصري", coupons_profit.MONEY),
        ("أرباح الأسهم بالدولار الأمريكي", coupons_profit.MONEY),
        ("عدد الأسهم بالجنيه المصري", coupons_profit.NUMBER),
        ("عدد الأسهم بالدولار الأمريكي", coupons_profit.NUMBER),
        ("تاريخ صرف الأرباح", coupons_profit.DATE),
        ("رصيد متراكم بالجنيه المصري", coupons_profit.MONEY),
        ("رصيد متراكم بالدولار الأمريكي", coupons_profit.MONEY),
    ]


def test_the_screen_has_no_table_and_no_record_count_card():
    """محمد طلب كاردز مش جدول، ومقالش على خانة عدد السجلات."""
    import inspect

    source = inspect.getsource(coupons_profit)
    assert "DataTable" not in source
    assert "gui.components" not in source
