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
import decimal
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
def test_the_screen_uses_the_shared_query_builders():
    source = _source()
    assert "screen_queries.brokerage_company_records(" in source
    assert "screen_queries.brokerage_company_insert(" in source
    assert "screen_queries.brokerage_company_update(" in source


def test_the_screen_never_builds_sql_itself():
    source = _source()
    assert "[dbo].[tbl_brokerageCompanies]" not in source
    assert "SELECT " not in source
    assert "INSERT INTO" not in source
    assert "UPDATE " not in source


def test_the_form_shows_the_ten_fields_with_his_wording():
    """الحقول العشرة بعنوانها اللي محمد قاله — في الفورم مش في الصفحة."""
    from gui.brokerage_company_form import FIELD_LABELS

    # ترتيب محمد: الاسم، الكود، وبعدين باقي الحقول زي ما هي في القايمة
    expected = LABELS[:1] + ["كود الشركة"] + LABELS[1:]
    assert list(FIELD_LABELS.values()) == expected


def test_the_screen_has_no_branch_field():
    """الجدول مفيهوش عمود فرع، والطلب بكود الشركة بس — فمفيش قائمة فروع."""
    source = _source()
    assert "SHOW_BRANCH = False" in source
    assert "require_branch" not in source


def test_the_screen_runs_the_save_in_the_background():
    """الحفظ والقراءة في خيط، زي باقي الشاشات — الواجهة مايتعلّقش."""
    source = _source()
    assert "self.run_async(work" in source
    assert "connection.begin()" in source
    assert "transaction.rollback()" in source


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


# ---------------------------------------------------------------------------
# الحقول العشرة ↔ أعمدة الجدول
# ---------------------------------------------------------------------------
def test_every_field_he_listed_maps_to_a_column_the_screen_already_reads():
    """
    كل حقل في الفورم ليه عمود في الجدول — ومفيش عمود مخترع.

    الأعمدة دي هي نفسها اللي شاشة العرض بتقراها، فالحفظ والقراءة على نفس
    الأعمدة، ومفيش حقل «مالوش مكان» في الجدول.
    """
    assert screen_queries.BROKERAGE_FORM_FIELDS == (
        ("company_name", "cname"),
        ("company_code", "ccom"),
        ("nominal_usd", "CAMT1D"),
        ("nominal_egp", "CAMT1P"),
        ("market_usd", "CAMT2D"),
        ("market_egp", "CAMT2P"),
        ("price_date", "CDAT"),
        ("coupon_no", "CNO"),
        ("last_coupon_date", "CDATL"),
        ("coupon_net", "CAMT"),
    )


def test_the_write_columns_are_all_columns_the_screen_reads():
    written = {column for _field, column in screen_queries.BROKERAGE_FORM_FIELDS}
    displayed = set(screen_queries.BROKERAGE_COMPANY_COLUMNS) | {"ccom"}
    assert written == displayed


# ---------------------------------------------------------------------------
# تحقق المبالغ والتواريخ
# ---------------------------------------------------------------------------
def test_a_plain_and_a_decimal_amount_both_parse():
    assert screen_queries.brokerage_parse_amount("12") == decimal.Decimal("12")
    assert screen_queries.brokerage_parse_amount("12.75") == decimal.Decimal("12.75")
    assert screen_queries.brokerage_parse_amount(" 10.5000 ") == decimal.Decimal("10.5000")


def test_arabic_digits_and_thousand_separators_are_accepted():
    """الكيبورد العربي بيكتب ١٢.٥٠ وفاصلة الآلاف بتتكتب في المبالغ."""
    assert screen_queries.brokerage_parse_amount("١٢.٥٠") == decimal.Decimal("12.50")
    assert screen_queries.brokerage_parse_amount("1,000.25") == decimal.Decimal("1000.25")


def test_letters_negatives_and_long_decimals_are_rejected():
    for bad in ("abc", "12a", "-5", "1.23456", "", "  ", "١٢٣٤٥٦.٧٨٩٠١"):
        assert screen_queries.brokerage_parse_amount(bad) is None, bad


def test_dates_are_accepted_in_the_shapes_people_type_and_stored_as_eight_digits():
    assert screen_queries.brokerage_parse_date("20261231") == "20261231"
    assert screen_queries.brokerage_parse_date("2026-12-31") == "20261231"
    assert screen_queries.brokerage_parse_date("2026/01/05") == "20260105"
    # اليوم الأول كمان: العرف المصري في الكتابة
    assert screen_queries.brokerage_parse_date("31/12/2026") == "20261231"
    assert screen_queries.brokerage_parse_date("31-12-2026") == "20261231"
    assert screen_queries.brokerage_parse_date("5/1/2027") == "20270105"
    assert screen_queries.brokerage_parse_date("٢٠٢٦١٢٣١") == "20261231"


def test_impossible_dates_are_rejected_before_they_reach_the_server():
    for bad in ("20260231", "20261301", "2026-02-30", "2026", "", "2026-31-12"):
        assert screen_queries.brokerage_parse_date(bad) is None, bad


def test_a_leap_day_is_a_real_date():
    assert screen_queries.brokerage_parse_date("20240229") == "20240229"
    assert screen_queries.brokerage_parse_date("20250229") is None


# ---------------------------------------------------------------------------
# تنضيف الفورم
# ---------------------------------------------------------------------------
def test_name_and_code_are_required_and_the_rest_is_optional():
    clean, errors = screen_queries.brokerage_company_clean(
        {"company_name": "", "company_code": "", "nominal_usd": ""})

    assert errors["company_name"]
    assert errors["company_code"]
    assert clean["nominal_usd"] is None
    assert "price_date" not in errors


def test_an_empty_optional_field_is_stored_as_null_not_as_zero():
    clean, errors = screen_queries.brokerage_company_clean(
        {"company_name": "شركة", "company_code": "1"})

    assert errors == {}
    assert clean["coupon_net"] is None
    assert clean["price_date"] is None
    assert clean["coupon_no"] is None


def test_a_wrong_amount_is_reported_on_its_own_field():
    clean, errors = screen_queries.brokerage_company_clean({
        "company_name": "شركة", "company_code": "1", "nominal_usd": "abc"})

    assert list(errors) == ["nominal_usd"]
    assert clean["nominal_usd"] is None


# ---------------------------------------------------------------------------
# الإضافة: إدخال واحد والتكرار محسوم في نفس الجملة
# ---------------------------------------------------------------------------
def _clean(**overrides):
    values = {"company_name": "شركة النيل", "company_code": "1001"}
    values.update(overrides)
    return screen_queries.brokerage_company_clean(values)[0]


def test_the_insert_writes_the_ten_columns_by_name():
    sql, params = screen_queries.brokerage_company_insert(_clean())

    assert "INSERT INTO [dbo].[tbl_brokerageCompanies]" in sql
    assert "(cname, ccom, CAMT1D, CAMT1P, CAMT2D, CAMT2P, CDAT, CNO, CDATL, CAMT)" in sql
    assert "SELECT :company_name, :company_code" in sql
    assert params["company_name"] == "شركة النيل"


def test_the_insert_refuses_a_duplicate_inside_the_same_statement():
    """
    الفحص جوه جملة الإدخال نفسها — مستخدمين الاتنين بيحفظوا في نفس اللحظة
    مايقدروش يكتبوا نفس السجل مرتين، من غير أي مفتاح فريد في الجدول.
    """
    sql, _params = screen_queries.brokerage_company_insert(_clean())

    assert "WHERE NOT EXISTS" in sql
    assert sql.count("tbl_brokerageCompanies") == 2
    assert "cname = :company_name" in sql
    # الشرط بيربط الكوبون: من غيره السجلين مش ممكن يتفرّقوا فمفيش منع
    assert ":coupon_no IS NOT NULL" in sql
    assert "CNO = :coupon_no" in sql
    assert "(:price_date IS NULL OR CDAT = :price_date)" in sql


def test_the_duplicate_check_matches_every_stored_shape_of_the_code():
    _sql, params = screen_queries.brokerage_company_insert(_clean(company_code="1001"))

    assert [params["code_0"], params["code_1"], params["code_2"]] == ["1001", "001001", "0001001"]


def test_the_insert_binds_every_value_and_never_pastes_it():
    payload = "' OR 1=1; DROP TABLE tbl_brokerageCompanies --"
    sql, params = screen_queries.brokerage_company_insert(_clean(company_name=payload))

    assert payload not in sql
    assert params["company_name"] == payload


# ---------------------------------------------------------------------------
# التعديل: مطابقة السجل الأصلي بكل أعمده
# ---------------------------------------------------------------------------
ORIGINAL = {
    "cname": "شركة النيل", "ccom": "001001", "CAMT1D": 10, "CAMT1P": 480,
    "CAMT2D": 12.5, "CAMT2P": 600, "CDAT": "20261101", "CNO": "1",
    "CDATL": "20261001", "CAMT": 7.25,
}


def test_the_update_sets_the_ten_columns():
    sql, params = screen_queries.brokerage_company_update(_clean(market_usd="13"), ORIGINAL)

    assert "UPDATE [dbo].[tbl_brokerageCompanies]" in sql
    for column in ("cname", "ccom", "CAMT1D", "CAMT1P", "CAMT2D", "CAMT2P", "CDAT", "CNO",
                   "CDATL", "CAMT"):
        assert f"{column} = :" in sql, column
    assert params["market_usd"] == decimal.Decimal("13")


def test_the_update_matches_the_original_row_on_every_column_and_treats_null_as_null():
    """
    الجدول مفيهوش مفتاح أساسي معروف والكود مش فريد، فالمطابقة بكل الأعمدة
    العشرة — وأي NULL بيتطابق مع NULL، وإلا السجل اللي فيه خانة فاضية
    مايتعدلش أبداً.
    """
    sql, params = screen_queries.brokerage_company_update(_clean(), ORIGINAL)

    for field, _column in screen_queries.BROKERAGE_FORM_FIELDS:
        assert f":orig_{field}" in sql, field
        assert f":orig_{field} IS NULL" in sql, field
    assert params["orig_company_code"] == "001001"
    assert params["orig_price_date"] == "20261101"


def test_the_update_carries_the_duplicate_check_inside_the_same_statement():
    """
    فحص التكرار جوه جملة التعديل نفسها: مفيش فجوة بين فحص وكتابة، والتعديل
    اللي هيعمل تكرار بيرجع صفر صفوف ومابيتنفذش.
    """
    sql, params = screen_queries.brokerage_company_update(_clean(), ORIGINAL)

    assert "AND NOT EXISTS" in sql
    assert "AND NOT (" in sql
    assert params["orig_company_name"] == "شركة النيل"
    assert sql.count("tbl_brokerageCompanies") == 2


# ---------------------------------------------------------------------------
# آخر سجل للشركة
# ---------------------------------------------------------------------------
def test_the_latest_row_is_the_newest_price_date():
    rows = [
        {"CDAT": "20261101", "CDATL": "20261001", "CNO": "1", "cname": "أ"},
        {"CDAT": "20261215", "CDATL": "20261201", "CNO": "3", "cname": "ب"},
        {"CDAT": "20261202", "CDATL": "20261102", "CNO": "1", "cname": "ج"},
    ]
    assert screen_queries.brokerage_latest_row(rows)["CDAT"] == "20261215"


def test_a_row_with_a_date_beats_a_row_without_one():
    rows = [
        {"CDAT": None, "CDATL": None, "CNO": "9", "cname": "بدون تاريخ"},
        {"CDAT": "20260101", "CDATL": None, "CNO": "1", "cname": "بتاريخ"},
    ]
    assert screen_queries.brokerage_latest_row(rows)["cname"] == "بتاريخ"


def test_the_coupon_breaks_a_tie_on_the_same_date():
    rows = [
        {"CDAT": "20261215", "CDATL": "20261201", "CNO": "3", "cname": "أ"},
        {"CDAT": "20261215", "CDATL": "20261201", "CNO": "10", "cname": "ب"},
    ]
    assert screen_queries.brokerage_latest_row(rows)["CNO"] == "10"


def test_no_rows_means_no_record():
    assert screen_queries.brokerage_latest_row([]) is None


def test_the_column_lookup_survives_a_server_that_returns_other_case():
    """SQL Server بيرجّع CAMT1D، وقواعد تانية بترجّع camt1d — نفس القيمة."""
    row = {"camt1d": 5, "CNAME": "شركة"}
    assert screen_queries.brokerage_row_value(row, "CAMT1D") == 5
    assert screen_queries.brokerage_row_value(row, "cname") == "شركة"
    assert screen_queries.brokerage_row_value(row, "missing") is None
