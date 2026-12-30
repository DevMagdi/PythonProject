# -*- coding: utf-8 -*-
"""
استعلامات شاشة «تسجيل شركات الأوراق المالية» — منطق نقي، من غير شاشة ولا قاعدة بيانات.

اللي بيتحرس هنا:
- الحقول العشرة ليها أعمدة في الجدولين بنفس الأسماء اللي محمد كتبها.
- الإضافة **إدخال** في جدول السجلات، والتعديل **إدخال** في جدول الشركات —
  مفيش أي جملة UPDATE ولا DELETE في الملف.
- تاريخ ووقت الحركة بنفس صيغة شاشة الحركة (YYYYMMDD و HHMMSS).
- كل قيمة بتتكتب كـparameter مربوط، ومفيش نص مستخدم جوه SQL.
- «أحدث سجل» = الأكبر في (CDATE, CTIM).
- التحقق بعد الحفظ من عدد صفوف الـINSERT نفسه، ومفيش تشيك على CTIM.
- الأعمدة بتتحقق من metadata الداتابيز قبل أي كتابة.
"""
import datetime
import decimal
import os

import pytest

import screen_queries

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = os.path.join(ROOT, "gui", "pages", "brokerage_companies.py")
FORM = os.path.join(ROOT, "gui", "brokerage_company_form.py")
PAYLOAD = "' OR 1=1; DROP TABLE tbl_Savedcompaniesbrokerage --"

MOMENT = datetime.datetime(2026, 12, 29, 16, 5, 9)


def _source(path=PAGE):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _clean(**overrides):
    values = {"company_name": "شركة النيل", "company_code": "1001"}
    values.update(overrides)
    return screen_queries.brokerage_company_clean(values)[0]


# ---------------------------------------------------------------------------
# الجداول والأعمدة
# ---------------------------------------------------------------------------
def test_the_two_tables_are_the_names_he_wrote():
    assert screen_queries.COMPANIES_BROKERAGE_TABLE == "Tbl_companiesBrokerage"
    assert screen_queries.SAVED_COMPANIES_TABLE == "tbl_Savedcompaniesbrokerage"


def test_the_saved_table_columns_are_exactly_the_thirteen_he_listed():
    assert screen_queries.SAVED_COMPANY_COLUMNS == (
        "CCOM", "CDATE", "CTIM", "CNAME", "CAMT1D", "CAMT1P", "CAMT2D", "CAMT2P",
        "CDAT", "CNO", "CDATL", "CAMT", "CMCOD",
    )


def test_the_ten_form_fields_map_to_columns_in_both_tables():
    assert screen_queries.BROKERAGE_FORM_FIELDS == (
        ("company_name", "CNAME"),
        ("company_code", "CCOM"),
        ("nominal_usd", "CAMT1D"),
        ("nominal_egp", "CAMT1P"),
        ("market_usd", "CAMT2D"),
        ("market_egp", "CAMT2P"),
        ("price_date", "CDAT"),
        ("coupon_no", "CNO"),
        ("last_coupon_date", "CDATL"),
        ("coupon_net", "CAMT"),
    )
    written = {column for _field, column in screen_queries.BROKERAGE_FORM_FIELDS}
    assert written <= set(screen_queries.SAVED_COMPANY_COLUMNS)


def test_the_old_table_is_gone_from_the_code():
    for path in (PAGE, FORM, os.path.join(ROOT, "screen_queries.py")):
        assert "tbl_brokerageCompanies" not in _source(path), path


def test_the_missing_columns_are_found_by_name():
    present = list(screen_queries.SAVED_COMPANY_COLUMNS)
    assert screen_queries.saved_company_missing_columns(present) == []

    without_cmcod = [column for column in present if column != "CMCOD"]
    assert screen_queries.saved_company_missing_columns(without_cmcod) == ["CMCOD"]

    # حالة الأحرف من السيرفر مش بتفرق
    lowered = [column.lower() for column in present]
    assert screen_queries.saved_company_missing_columns(lowered) == []


# ---------------------------------------------------------------------------
# تحقق المبالغ والتواريخ
# ---------------------------------------------------------------------------
def test_a_plain_and_a_decimal_amount_both_parse():
    assert screen_queries.brokerage_parse_amount("12") == decimal.Decimal("12")
    assert screen_queries.brokerage_parse_amount("12.75") == decimal.Decimal("12.75")
    assert screen_queries.brokerage_parse_amount("١٢.٥٠") == decimal.Decimal("12.50")
    assert screen_queries.brokerage_parse_amount("1,000.25") == decimal.Decimal("1000.25")


def test_letters_negatives_and_long_decimals_are_rejected():
    for bad in ("abc", "12a", "-5", "1.23456", "", "  "):
        assert screen_queries.brokerage_parse_amount(bad) is None, bad


def test_dates_are_accepted_in_the_shapes_people_type():
    assert screen_queries.brokerage_parse_date("20261231") == "20261231"
    assert screen_queries.brokerage_parse_date("2026-12-31") == "20261231"
    assert screen_queries.brokerage_parse_date("2026/01/05") == "20260105"
    assert screen_queries.brokerage_parse_date("31/12/2026") == "20261231"
    assert screen_queries.brokerage_parse_date("5-1-2027") == "20270105"


def test_impossible_dates_are_rejected():
    for bad in ("20260231", "20261301", "2026-02-30", "2026", "", "2026-31-12"):
        assert screen_queries.brokerage_parse_date(bad) is None, bad


def test_name_and_code_are_required_and_the_rest_is_optional():
    clean, errors = screen_queries.brokerage_company_clean(
        {"company_name": "", "company_code": "", "nominal_usd": ""})

    assert errors["company_name"]
    assert errors["company_code"]
    assert clean["nominal_usd"] is None
    assert "price_date" not in errors


def test_a_wrong_amount_is_reported_on_its_own_field():
    clean, errors = screen_queries.brokerage_company_clean({
        "company_name": "شركة", "company_code": "1", "nominal_usd": "abc"})

    assert list(errors) == ["nominal_usd"]
    assert clean["nominal_usd"] is None


# ---------------------------------------------------------------------------
# قراءة جدول الشركات (قراءة بس)
# ---------------------------------------------------------------------------
def test_the_company_code_check_reads_only_the_company_table():
    sql, params = screen_queries.company_code_exists("1001")

    assert "SELECT COUNT(*) AS matches" in sql
    assert "[dbo].[Tbl_companiesBrokerage]" in sql
    assert "INSERT" not in sql and "UPDATE" not in sql and "DELETE" not in sql
    assert [params["company_0"], params["company_1"], params["company_2"]] == \
        ["1001", "001001", "0001001"]


def test_the_company_name_query_returns_the_name_for_a_code():
    sql, params = screen_queries.company_name_rows("1001")

    assert "SELECT CCOM, CNAME" in sql
    assert "[dbo].[Tbl_companiesBrokerage]" in sql
    assert params["company_0"] == "1001"


def test_the_code_is_bound_and_never_pasted_into_the_sql():
    sql, params = screen_queries.company_code_exists(PAYLOAD)

    assert PAYLOAD not in sql
    assert params["company_0"] == PAYLOAD


# ---------------------------------------------------------------------------
# قراءة السجلات: من الجدولين
# ---------------------------------------------------------------------------
def test_records_are_read_from_the_table_asked_for_newest_first():
    for table in (screen_queries.COMPANIES_BROKERAGE_TABLE,
                  screen_queries.SAVED_COMPANIES_TABLE):
        sql, _params = screen_queries.company_records(table, "1001")
        assert f"[{table}]" in sql
        assert "ORDER BY CDATE DESC, CTIM DESC" in sql
        for column in screen_queries.SAVED_COMPANY_COLUMNS:
            assert column in sql, column


def test_an_unknown_table_name_is_refused():
    with pytest.raises(ValueError):
        screen_queries.company_records("tbl_brokerageCompanies", "1001")


# ---------------------------------------------------------------------------
# الحفظ: إدخال صف جديد دايمًا
# ---------------------------------------------------------------------------
def test_the_insert_writes_all_thirteen_columns():
    sql, params = screen_queries.saved_company_insert(
        _clean(), MOMENT, "e07", screen_queries.SAVED_COMPANIES_TABLE)

    assert "[dbo].[tbl_Savedcompaniesbrokerage]" in sql
    assert "(CCOM, CDATE, CTIM, CNAME, CAMT1D, CAMT1P, CAMT2D, CAMT2P, CDAT, CNO, CDATL, CAMT, CMCOD)" in sql
    assert ":CCOM" in sql and ":CMCOD" in sql
    assert params["CMCOD"] == "e07"


def test_the_movement_date_and_time_use_the_same_format_as_the_movement_screen():
    _sql, params = screen_queries.saved_company_insert(
        _clean(), MOMENT, None, screen_queries.SAVED_COMPANIES_TABLE)

    assert params["CDATE"] == "20261229"
    assert params["CTIM"] == "160509"
    assert params["CMCOD"] is None


def test_the_insert_goes_to_the_table_it_is_given():
    _sql, _params = screen_queries.saved_company_insert(
        _clean(), MOMENT, None, screen_queries.COMPANIES_BROKERAGE_TABLE)
    sql, _params = screen_queries.saved_company_insert(
        _clean(), MOMENT, None, screen_queries.COMPANIES_BROKERAGE_TABLE)
    assert "[dbo].[Tbl_companiesBrokerage]" in sql


def test_the_write_is_verified_from_the_insert_itself():
    """عدد الصفوف من نتيجة الـINSERT نفسها — من غير قراءة تانية من الجدول."""

    class Result:
        def __init__(self, rowcount):
            self.rowcount = rowcount

    assert screen_queries.inserted_row_count(Result(1)) == 1
    assert screen_queries.inserted_row_count(Result(2)) == 2


def test_an_unknown_rowcount_means_the_screen_counts_the_day_rows():
    """السيرفر اللي مابيبلغش بالعدد (NOCOUNT): -1 يعني ارجع للعدّ بالكود والتاريخ."""

    class Result:
        def __init__(self, rowcount):
            self.rowcount = rowcount

    assert screen_queries.inserted_row_count(Result(-1)) == -1
    assert screen_queries.inserted_row_count(Result(None)) == -1
    assert screen_queries.inserted_row_count(Result("غير معروف")) == -1
    assert screen_queries.inserted_row_count(object()) == -1


def test_the_fallback_count_leaves_the_time_out_on_purpose():
    """نفس الشركة مرتين في نفس اليوم: التحقق مابيشترطش صف واحد بالظبط."""
    _sql, params = screen_queries.saved_company_insert(
        _clean(), MOMENT, None, screen_queries.SAVED_COMPANIES_TABLE)
    sql, count_params = screen_queries.saved_company_day_count(
        params, screen_queries.SAVED_COMPANIES_TABLE)

    assert "[dbo].[tbl_Savedcompaniesbrokerage]" in sql
    assert "CDATE = :CDATE" in sql
    assert "CTIM" not in sql, "CTIM ممنوع في التحقق بعد الحفظ"
    assert "CTIM" not in count_params
    assert count_params["CDATE"] == "20261229"
    assert count_params["company_0"] == "1001"


def test_the_screen_never_checks_the_time_after_saving():
    source = _source()
    assert "saved_company_write_count" not in source
    assert "CTIM = :CTIM" not in source
    assert "screen_queries.inserted_row_count(" in source


def test_no_update_or_delete_statement_exists_for_this_screen():
    """مفيش أي جملة تعديل أو حذف — الشاشة بتضيف سجل جديد بس."""
    source = _source()
    for statement in ("UPDATE [", "UPDATE {", "UPDATE dbo", "DELETE FROM", "DELETE ["):
        assert statement not in source, statement
    queries = _source(os.path.join(ROOT, "screen_queries.py"))
    start = queries.index("COMPANIES_BROKERAGE_TABLE")
    end = queries.index("🧾 شاشة «حركة أوراق مالية»")
    section = queries[start:end]
    for statement in ("UPDATE [", "UPDATE {", "DELETE FROM", "DELETE ["):
        assert statement not in section, statement


def test_the_insert_binds_every_value_and_never_pastes_it():
    sql, params = screen_queries.saved_company_insert(
        _clean(company_name=PAYLOAD), MOMENT, None, screen_queries.SAVED_COMPANIES_TABLE)

    assert PAYLOAD not in sql
    assert params["CNAME"] == PAYLOAD


# ---------------------------------------------------------------------------
# أحدث سجل
# ---------------------------------------------------------------------------
def test_the_newest_record_is_the_biggest_date_then_time():
    rows = [
        {"CCOM": "1001", "CDATE": "20261101", "CTIM": "090000", "CNAME": "أ"},
        {"CCOM": "1001", "CDATE": "20261215", "CTIM": "101500", "CNAME": "ب"},
        {"CCOM": "1001", "CDATE": "20261215", "CTIM": "160509", "CNAME": "ج"},
    ]
    assert screen_queries.saved_company_newest(rows)["CNAME"] == "ج"


def test_a_row_without_a_date_is_the_oldest():
    rows = [
        {"CCOM": "1001", "CDATE": None, "CTIM": None, "CNAME": "بدون تاريخ"},
        {"CCOM": "1001", "CDATE": "20260101", "CTIM": "080000", "CNAME": "بتاريخ"},
    ]
    assert screen_queries.saved_company_newest(rows)["CNAME"] == "بتاريخ"


def test_no_rows_means_no_record():
    assert screen_queries.saved_company_newest([]) is None


def test_the_column_lookup_survives_a_server_that_returns_other_case():
    row = {"camt1d": 5, "cname": "شركة"}
    assert screen_queries.brokerage_row_value(row, "CAMT1D") == 5
    assert screen_queries.brokerage_row_value(row, "CNAME") == "شركة"
    assert screen_queries.brokerage_row_value(row, "missing") is None


# ---------------------------------------------------------------------------
# الشاشة
# ---------------------------------------------------------------------------
def test_the_screen_uses_the_shared_query_builders():
    source = _source()
    for name in ("company_code_exists(", "company_records(", "saved_company_insert(",
                 "saved_company_newest(", "inserted_row_count(",
                 "saved_company_day_count("):
        assert f"screen_queries.{name}" in source, name


def test_the_screen_never_builds_sql_itself():
    source = _source()
    assert "INSERT INTO" not in source
    assert "SELECT [" not in source
    assert "SELECT *" not in source


def test_the_form_shows_the_ten_fields_with_his_wording():
    from gui.brokerage_company_form import FIELD_LABELS

    assert list(FIELD_LABELS.values()) == [
        "اسم الشركة", "كود الشركة",
        "القيمة الاسمية للسهم بالدولار الأمريكي",
        "القيمة الاسمية للسهم بالجنيه المصري",
        "القيمة السوقية للسهم بالدولار الأمريكي",
        "القيمة السوقية للسهم بالجنيه المصري",
        "تاريخ السعر", "رقم الكوبون المرفق", "تاريخ صرف آخر كوبون", "صافي قيمة الكوبون",
    ]


def test_the_screen_is_registered_and_has_its_menu_group():
    from gui.pages import PAGE_REGISTRY
    import gui.main_window as main_window

    assert PAGE_REGISTRY["brokerage_companies"] == \
        "gui.pages.brokerage_companies:BrokerageCompaniesPage"

    groups = {group: [key for _label, key in items] for group, items in main_window.MENU_STRUCTURE}
    assert groups["الأوراق المالية"] == ["brokerage_companies", "securities_movement"]
