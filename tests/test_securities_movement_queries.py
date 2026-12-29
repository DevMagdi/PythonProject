# -*- coding: utf-8 -*-
"""
استعلامات شاشة «حركة أوراق مالية» — منطق نقي، من غير شاشة ولا قاعدة بيانات.

اللي بيتحرس هنا:
- الخمسة مفاتيح (الفرع، الحساب، رقم الملف، كود الشركة، العملة) كلهم في الـWHERE،
  وكلهم باراميترات مربوطة — ولا قيمة واحدة محطوطة في نص الاستعلام.
- الحركة بتتوصل بالتحديث عن طريق رقم الحركة (NSHR = FSHR) بـLEFT JOIN: الحركة
  اللي ملهاش تحديث لازم تظهر برضه، ومش تتشال من النتيجة.
- الأعمدة اللي الشاشة بتعرضها بس هي اللي بترجع — مفيش SELECT *.
- أسماء الجداول والأعمدة كلها في مكان واحد، وكلها معرّفات بسيطة (مش نص SQL).
- نوع العملية (٢ إضافة، ٤ خصم)، وتكرار الملف في نفس اليوم — دوال نقية متختبرة.
"""
import os
import re

import pytest

import screen_queries

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = os.path.join(ROOT, "gui", "pages", "securities_movement.py")
PAYLOAD = "' OR 1=1; DROP TABLE FSPFTRPT --"

DISPLAYED = [
    "op_code", "serial", "move_date", "move_time", "op_code2",
    "update_serial", "update_date", "update_code2", "employee",
]

LABELS = [
    "نوع العملية",
    "رقم الحركة",
    "تاريخ الحركة",
    "وقت الحركة",
    "كود الحركة (٢)",
    "رقم التحديث",
    "تاريخ التحديث",
    "كود التحديث (٢)",
    "كود الموظف",
    "ملاحظات",
]

IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _source():
    with open(PAGE, encoding="utf-8") as handle:
        return handle.read()


def _movements(branch="001", account="1001", file_no="55", company="10", currency="1"):
    return screen_queries.securities_movement_rows(
        branch, account, file_no, company, currency)


def _file_row(file_no="55"):
    return screen_queries.securities_file_row(file_no)


def _selected_columns(sql):
    select_part = sql.split("FROM", 1)[0]
    body = select_part.split("SELECT", 1)[1]
    return [part.strip().split(" AS ")[-1].strip() for part in body.split(",")]


# ---------------------------------------------------------------------------
# الخمسة مفاتيح
# ---------------------------------------------------------------------------
def test_the_query_filters_on_the_five_keys_the_user_asked_for():
    sql, params = _movements()

    where = sql.split("WHERE", 1)[1]
    for key in ("branch", "account", "file", "company", "currency"):
        assert f":{key}_0" in where, key
    assert sql.count("WHERE") == 1
    assert params["branch_0"] == "001"
    assert params["account_0"] == "1001"
    assert params["file_0"] == "55"
    assert params["company_0"] == "10"
    assert params["currency_0"] == "1"


def test_every_placeholder_is_bound_and_the_statement_stays_constant():
    sql, params = _movements()

    placeholders = set(re.findall(r":([a-z]+_[0-9])", sql))
    assert placeholders == set(params)
    assert all(params[key] for key in placeholders)


def test_the_values_are_bound_and_never_pasted_into_the_sql():
    sql, params = _movements(PAYLOAD, PAYLOAD, PAYLOAD, PAYLOAD, PAYLOAD)

    assert PAYLOAD not in sql
    assert "OR 1=1" not in sql
    assert "N'" not in sql
    assert "{" not in sql and "}" not in sql
    assert PAYLOAD in params.values()


def test_numbers_are_bound_in_their_stored_shapes_too():
    """نفس الداتابيز بتخزن الأرقام بأطوال مختلفة: 55 و000055 نفس الملف."""
    _sql, params = _movements(account="1001", file_no="55")

    assert "1001" in params.values() and "001001" in params.values()
    assert "55" in params.values() and "000055" in params.values()


def test_the_values_are_trimmed_before_they_are_bound():
    _sql, params = _movements(branch=" 001 ", account=" 1001 ")
    assert params["branch_0"] == "001"
    assert params["account_0"] == "1001"


def test_a_blank_value_never_becomes_the_word_none():
    sql, params = _movements(None, None, None, None, None)
    assert params["file_0"] == ""
    assert "None" not in sql


# ---------------------------------------------------------------------------
# الحركة والتحديث
# ---------------------------------------------------------------------------
def test_the_update_is_joined_on_the_movement_serial_and_never_drops_a_row():
    """الحركة اللي ملهاش تحديث (مفيش FSHR) لازم تفضل في النتيجة — LEFT JOIN."""
    sql, _params = _movements()
    upper = sql.upper()

    assert "LEFT JOIN" in upper
    assert "FSHR" in sql.upper() and "NSHR" in sql.upper()
    assert "ON U.[FSHR] = M.[NSHR]" in upper
    assert "RIGHT JOIN" not in upper and "INNER JOIN" not in upper


def test_the_rows_are_ordered_so_the_same_search_shows_the_same_order():
    sql, _params = _movements()
    assert "ORDER BY m.[NDATE], m.[NTIM], m.[NSHR]" in sql


# ---------------------------------------------------------------------------
# الأعمدة والفهرسة
# ---------------------------------------------------------------------------
def test_only_the_displayed_columns_are_selected_in_their_order():
    sql, _params = _movements()
    assert _selected_columns(sql) == DISPLAYED


def test_there_is_no_select_star_and_no_nolock():
    sql, _params = _movements()
    select_part = sql.split("FROM", 1)[0]
    assert "*" not in select_part
    assert "nolock" not in sql.lower()


def test_the_table_names_come_from_one_constant_each():
    assert screen_queries.SECURITIES_MOVEMENT_TABLE == "FSPFTRPT"
    assert screen_queries.SECURITIES_UPDATE_TABLE == "FSPFIWPM"
    assert screen_queries.SECURITIES_FILE_TABLE == "FSPCOMPM"

    sql, _params = _movements()
    assert "[dbo].[FSPFTRPT]" in sql
    assert "[dbo].[FSPFIWPM]" in sql

    file_sql, _file_params = _file_row()
    assert "[dbo].[FSPCOMPM]" in file_sql


def test_every_physical_column_name_is_a_plain_identifier():
    """الخريطة كلها أسماء أعمدة، مش نص SQL — والفحص ده قبل ما تدخل في الاستعلام."""
    for mapping in (screen_queries.SECURITIES_MOVEMENT_COLUMNS,
                    screen_queries.SECURITIES_UPDATE_COLUMNS,
                    screen_queries.SECURITIES_FILE_COLUMNS):
        for key, name in mapping.items():
            assert IDENTIFIER.match(name), (key, name)


def test_a_bad_column_name_in_the_map_is_refused_before_the_query_is_built(monkeypatch):
    broken = dict(screen_queries.SECURITIES_MOVEMENT_COLUMNS)
    broken["serial"] = "NSHR; DROP TABLE FSPFTRPT --"
    monkeypatch.setitem(screen_queries.SECURITIES_MOVEMENT_COLUMNS, "serial", broken["serial"])

    with pytest.raises(ValueError):
        _movements()


def test_the_query_can_be_capped_and_the_order_survives():
    import gui.query_cap as query_cap

    sql, _params = _movements()
    assert query_cap.can_cap(sql) is True

    capped_sql, did_cap = query_cap.capped(sql)
    assert did_cap is True
    assert "TOP (" in capped_sql
    assert "ORDER BY m.[NDATE], m.[NTIM], m.[NSHR]" in capped_sql


# ---------------------------------------------------------------------------
# ملف: بيتحقق من الكود ويجيب اسمه
# ---------------------------------------------------------------------------
def test_the_file_query_returns_the_code_and_the_name_only():
    sql, params = _file_row("55")

    assert _selected_columns(sql) == ["file_code", "file_name"]
    assert "WHERE [PCODE] IN (:file_0, :file_1, :file_2, :file_3)" in sql
    assert params["file_0"] == "55"


def test_the_file_code_is_bound_in_the_file_query_too():
    sql, params = _file_row(PAYLOAD)
    assert PAYLOAD not in sql
    assert PAYLOAD in params.values()


# ---------------------------------------------------------------------------
# منطق العرض: نوع العملية والتكرار
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("code, expected", [
    ("2", "إضافة"),
    ("4", "خصم"),
    (2, "إضافة"),
    (4, "خصم"),
    ("2.0", "إضافة"),
    (" 4 ", "خصم"),
    ("", "—"),
    (None, "—"),
    ("9", "9"),
])
def test_the_operation_type_reads_as_the_user_wrote_it(code, expected):
    assert screen_queries.securities_operation_label(code) == expected


def test_the_same_file_twice_on_one_day_is_marked():
    dates = ["20261201", "20261201", "20261202"]
    assert screen_queries.securities_duplicate_days(dates) == {"20261201"}


def test_the_duplicate_check_reads_the_day_not_the_whole_value():
    """تاريخ فيه وقت (20261201 13:20) نفس اليوم بتاع 20261201."""
    dates = ["20261201 13:20", "20261201"]
    assert screen_queries.securities_duplicate_days(dates) == {"20261201"}


def test_a_day_that_appears_once_is_not_a_duplicate():
    assert screen_queries.securities_duplicate_days(["20261201", "20261202", ""]) == set()


def test_the_note_says_what_is_wrong_with_the_row():
    assert screen_queries.securities_row_note(has_update=True, duplicated=False) == "—"
    assert "FSHR" in screen_queries.securities_row_note(has_update=False, duplicated=False)
    assert "تكرر" in screen_queries.securities_row_note(has_update=True, duplicated=True)

    both = screen_queries.securities_row_note(has_update=False, duplicated=True)
    assert "FSHR" in both and "تكرر" in both


# ---------------------------------------------------------------------------
# الشاشة: بتستخدم المنطق المشترك مش نسخة قديمة
# ---------------------------------------------------------------------------
def test_the_screen_uses_the_shared_query_builder():
    source = _source()
    assert "screen_queries.securities_movement_rows(" in source
    assert "screen_queries.securities_file_row(" in source


def test_the_screen_never_builds_sql_itself():
    """أسماء الجداول في screen_queries بس: الشاشة مابتعملش جملة SQL بنفسها."""
    source = _source()
    assert "[dbo]." not in source
    assert "SELECT " not in source
    assert "FROM FSP" not in source


def test_the_screen_shows_the_columns_with_their_labels():
    source = _source()
    for label in LABELS:
        assert f'"{label}"' in source, label


def test_the_screen_is_registered_and_sits_in_the_securities_section():
    pytest.importorskip("tkinter", reason="tkinter مش متاح على الجهاز ده")
    from gui.pages import PAGE_REGISTRY
    import gui.main_window as main_window

    assert PAGE_REGISTRY["securities_movement"] == \
        "gui.pages.securities_movement:SecuritiesMovementPage"

    labels = {key: label for _group, items in main_window.MENU_STRUCTURE for label, key in items}
    assert labels["securities_movement"] == "حركة أوراق مالية"

    groups = {group: [key for _label, key in items] for group, items in main_window.MENU_STRUCTURE}
    assert groups["الأوراق المالية"] == ["brokerage_companies", "securities_movement"]
