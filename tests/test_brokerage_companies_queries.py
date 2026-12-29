# -*- coding: utf-8 -*-
"""
استعلامات شاشة «تسجيل شركات الأوراق المالية» — منطق نقي، من غير شاشة ولا قاعدة بيانات.

اللي بيتحرس هنا:
- الفلترة على كود الشركة (ccom) لوحده، والكود باراميتر مربوط مش محطوط في نص الـSQL.
- الكود مش فريد: الشركة ليها أكتر من سجل، فالاستعلام مابيقصّش ومابيختارش صف واحد
  (مفيش TOP ومفيش DISTINCT).
- الأعمدة التسعة اللي الشاشة بتعرضها بس هي اللي بترجع — مفيش SELECT *.
- ترتيب ثابت، والفهرس المطلوب (deploy/sql/index_brokerage_companies.sql) بيتغطى.
"""
import os
import re

import pytest

import screen_queries

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = os.path.join(ROOT, "gui", "pages", "brokerage_companies.py")
PAYLOAD = "' OR 1=1; DROP TABLE tbl_brokerageCompanies --"

# نفس أعمدة الشاشة بترتيب عرضها
DISPLAYED = ["cname", "CAMT1D", "CAMT1P", "CAMT2D", "CAMT2P", "CDAT", "CNO", "CDATL", "CAMT"]

LABELS = [
    "اسم الشركة",
    "القيمة الاسمية للسهم بالدولار الأمريكي",
    "القيمة الاسمية للسهم بالجنيه المصري",
    "القيمة السوقية للسهم بالدولار الأمريكي",
    "القيمة السوقية للسهم بالجنيه المصري",
    "تاريخ السعر",
    "رقم الكوبون المرفق",
    "تاريخ صرف آخر كوبون",
    "صافي قيمة الكوبون",
]


def _source():
    with open(PAGE, encoding="utf-8") as handle:
        return handle.read()


def _build(code="1001"):
    return screen_queries.brokerage_company_rows(code)


def _selected_columns(sql):
    select_part = sql.split("FROM", 1)[0]
    body = select_part.split("SELECT", 1)[1]
    return [part.strip() for part in body.split(",")]


# ---------------------------------------------------------------------------
# المفتاح الوحيد
# ---------------------------------------------------------------------------
def test_the_query_filters_on_the_company_code_alone():
    sql, params = _build()

    assert "WHERE ccom IN (:company_0, :company_1, :company_2, :company_3)" in sql
    assert sql.count("WHERE") == 1
    # مفيش شرط فرع ولا عملة ولا أي مفتاح تاني — الجدول مفيهوش غير الكود
    assert " AND " not in sql.split("WHERE", 1)[1]
    assert params["company_0"] == "1001"


def test_a_code_typed_without_zeros_still_finds_the_padded_rows():
    """
    نفس الداتابيز بتخزن الأرقام بأطوال مختلفة: 1001 و001001 و0001001 نفس الشركة.
    الربط بالشكل اللي اتكتب بس كان هيرجع فاضي وصفوف الشركة موجودة.
    """
    _sql, params = _build("1001")

    bound = set(params.values())
    assert "1001" in bound
    assert "001001" in bound
    assert "0001001" in bound


def test_every_slot_is_bound_so_the_statement_stays_constant():
    sql, params = _build("1001")

    placeholders = set(re.findall(r":(company_[0-9])", sql))
    assert placeholders == set(params)
    assert all(params[key] for key in placeholders)


def test_the_code_is_bound_and_never_pasted_into_the_sql():
    sql, params = _build(PAYLOAD)

    assert PAYLOAD not in sql
    assert "OR 1=1" not in sql
    assert "N'" not in sql
    assert "{" not in sql and "}" not in sql
    assert PAYLOAD in params.values()


def test_the_code_is_trimmed_before_it_is_bound():
    _sql, params = _build("  1001  ")
    assert params["company_0"] == "1001"


def test_a_blank_code_never_becomes_the_word_none():
    sql, params = _build(None)
    assert params["company_0"] == ""
    assert "None" not in sql


# ---------------------------------------------------------------------------
# الكود مش فريد: كل الصفوف ترجع
# ---------------------------------------------------------------------------
def test_the_query_never_picks_one_row():
    """شركة واحدة ليها أكتر من سجل: مفيش TOP ولا DISTINCT ولا اختيار صف."""
    sql, _params = _build()
    upper = sql.upper()

    assert "TOP" not in upper
    assert "DISTINCT" not in upper
    assert "UNION" not in upper


def test_the_rows_are_ordered_so_the_same_search_shows_the_same_order():
    sql, _params = _build()
    assert "ORDER BY cname, CNO, CDAT" in sql


# ---------------------------------------------------------------------------
# الأعمدة والفهرسة
# ---------------------------------------------------------------------------
def test_only_the_nine_displayed_columns_are_selected_in_their_order():
    sql, _params = _build()
    assert _selected_columns(sql) == DISPLAYED
    assert set(screen_queries.BROKERAGE_COMPANY_COLUMNS) == set(DISPLAYED)


def test_there_is_no_select_star_and_no_nolock():
    sql, _params = _build()
    select_part = sql.split("FROM", 1)[0]
    assert "*" not in select_part
    assert "nolock" not in sql.lower()


def test_the_table_name_comes_from_one_constant():
    assert screen_queries.BROKERAGE_COMPANIES_TABLE == "tbl_brokerageCompanies"
    sql, _params = _build()
    assert "[dbo].[tbl_brokerageCompanies]" in sql


def test_the_query_can_be_capped_and_the_order_survives():
    import gui.query_cap as query_cap

    sql, _params = _build()
    assert query_cap.can_cap(sql) is True

    capped_sql, did_cap = query_cap.capped(sql)
    assert did_cap is True
    assert "TOP (" in capped_sql
    assert "ORDER BY cname, CNO, CDAT" in capped_sql


# ---------------------------------------------------------------------------
# الشاشة: بتستخدم المنطق المشترك مش نسخة قديمة
# ---------------------------------------------------------------------------
def test_the_screen_uses_the_shared_query_builder():
    source = _source()
    assert "screen_queries.brokerage_company_rows(" in source


def test_the_screen_never_builds_sql_itself():
    source = _source()
    assert "[dbo].[tbl_brokerageCompanies]" not in source
    assert "SELECT " not in source


def test_the_screen_shows_the_nine_columns_with_their_labels():
    source = _source()
    for label in LABELS:
        assert f'"{label}"' in source, label


def test_the_screen_has_no_branch_field():
    """الجدول مفيهوش عمود فرع، والطلب بكود الشركة بس — فمفيش قائمة فروع."""
    source = _source()
    assert "SHOW_BRANCH = False" in source
    assert "require_branch" not in source


def test_the_screen_uses_the_shared_table_and_the_shared_async_pattern():
    source = _source()
    assert "from gui.components import DataTable" in source
    assert "DataTable(" in source
    assert "self.run_async(work, self._on_data_loaded)" in source


def test_the_screen_is_registered_and_has_its_own_menu_group():
    from gui.pages import PAGE_REGISTRY
    import gui.main_window as main_window

    assert PAGE_REGISTRY["brokerage_companies"] == \
        "gui.pages.brokerage_companies:BrokerageCompaniesPage"

    groups = {group: [key for _label, key in items] for group, items in main_window.MENU_STRUCTURE}
    # المجموعة دي مشتركة بين شاشتين: تسجيل الشركات الأول، وبعده حركة أوراق
    # مالية — الترتيب هو اللي المستخدم بيشوفه في السايد بار.
    assert groups["الأوراق المالية"] == ["brokerage_companies", "securities_movement"]

    labels = {key: label for _group, items in main_window.MENU_STRUCTURE for label, key in items}
    assert labels["brokerage_companies"] == "تسجيل شركات الأوراق المالية"
