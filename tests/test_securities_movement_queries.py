# -*- coding: utf-8 -*-
"""
استعلامات شاشة «حركة أوراق مالية» — منطق نقي، من غير شاشة ولا قاعدة بيانات.

اللي بيتحرس هنا:
- الخمسة مفاتيح (الفرع، الحساب، رقم الملف، كود الشركة، العملة) كلهم في الـWHERE،
  وكلهم باراميترات مربوطة — ولا قيمة واحدة محطوطة في نص الاستعلام.
- الحركة من سجل الحركات نفسه: مفيش جدول تحديث مستورد ولا JOIN عليه.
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

# نفس القايمة اللي في الموديول — مش نسخة تانية منها
DISPLAYED = list(screen_queries.SECURITIES_MOVEMENT_DISPLAY)

LABELS = [
    "نوع العملية",
    "رقم الحركة",
    "تاريخ الحركة",
    "وقت الحركة",
    "كود الحركة (٢)",
    "عدد الأسهم",
    "رصيد الأسهم",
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
    # استعلام واحد على السجل، مفيش APPLY ولا استعلام جوه استعلام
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
def test_the_rows_are_ordered_newest_first():
    """الترتيب من الأحدث للأقدم، وبعدين برقم الحركة — نفس الترتيب كل بحث."""
    sql, _params = _movements()
    assert "ORDER BY [NDATE] DESC" in sql
    assert "[NSEQ] DESC" in sql


def test_only_the_displayed_columns_are_selected_in_their_order():
    sql, _params = _movements()
    assert _selected_columns(sql) == list(screen_queries.SECURITIES_MOVEMENT_DISPLAY)


def test_there_is_no_select_star_and_no_nolock():
    sql, _params = _movements()
    select_part = sql.split("FROM", 1)[0]
    assert "*" not in select_part
    assert "nolock" not in sql.lower()


def test_the_table_names_are_exactly_the_ones_in_the_bank_database():
    """
    التلات جداول اللي في قاعدة البنك، بأسمائهم بالحرف: السجل، الرصيد، الشركات.
    مفيش جدول حركة مستورد ولا جدول ملفات.
    """
    assert screen_queries.SECURITIES_HISTORY_TABLE == "tbl_companiestransactionsHistory"
    assert screen_queries.SECURITIES_BALANCE_TABLE == "tbl_companiestransactionUpdate"
    assert screen_queries.SECURITIES_COMPANY_TABLE == "Tbl_companiesBrokerage"

    sql, _params = _movements()
    assert "[dbo].[tbl_companiestransactionsHistory]" in sql

    company_sql, _company_params = screen_queries.securities_company_row("10")
    assert "[dbo].[Tbl_companiesBrokerage]" in company_sql

    for gone in ("FSPFTRPT", "FSPFIWPM", "FSPCOMPM"):
        assert gone not in sql.upper()
        assert gone not in company_sql.upper()


def test_no_imported_movement_or_file_table_is_left_in_the_module():
    """مفيش أي ثابت لجدول حركة مستورد أو جدول ملفات بعد ما اتشالوا."""
    for gone in ("SECURITIES_MOVEMENT_TABLE", "SECURITIES_UPDATE_TABLE",
                 "SECURITIES_FILE_TABLE", "SECURITIES_MOVEMENT_COLUMNS",
                 "SECURITIES_UPDATE_COLUMNS", "SECURITIES_FILE_COLUMNS"):
        assert not hasattr(screen_queries, gone), gone
    assert not hasattr(screen_queries, "securities_file_row")


def test_every_physical_column_name_is_a_plain_identifier():
    """الخريطتين (السجل والرصيد) أسماء أعمدة، مش نص SQL."""
    for mapping in (screen_queries.SECURITIES_HISTORY_COLUMNS,
                    screen_queries.SECURITIES_BALANCE_COLUMNS):
        for key, name in mapping.items():
            assert IDENTIFIER.match(name), (key, name)


def test_a_bad_column_name_in_the_map_is_refused_before_the_query_is_built(monkeypatch):
    broken = dict(screen_queries.SECURITIES_HISTORY_COLUMNS)
    broken["serial"] = "NSEQ; DROP TABLE tbl_companiestransactionsHistory --"
    monkeypatch.setitem(screen_queries.SECURITIES_HISTORY_COLUMNS, "serial", broken["serial"])

    with pytest.raises(ValueError):
        _movements()


def test_the_query_can_be_capped_and_the_order_survives():
    import gui.query_cap as query_cap

    sql, _params = _movements()
    assert query_cap.can_cap(sql) is True

    capped_sql, did_cap = query_cap.capped(sql)
    assert did_cap is True
    assert "TOP (" in capped_sql
    assert "ORDER BY [NDATE] DESC" in capped_sql


@pytest.mark.parametrize("code, expected", [
    ("2", "إضافة"),
    ("4", "خصم"),
    (2, "إضافة"),
    (4.0, "خصم"),
    (None, "—"),
    ("", "—"),
])
def test_the_operation_type_reads_as_the_user_wrote_it(code, expected):
    assert screen_queries.securities_operation_label(code) == expected


def test_the_duplicate_day_query_counts_the_file_alone_and_outside_the_cap():
    """
    التكرار بيتحسب باستعلام لوحده على الملف، مش من صفوف الشاشة المسقّفة ولا من
    الفلتر الحالي على الحساب والشركة والعملة.
    """
    sql, params = screen_queries.securities_duplicate_day_query("55", "001")
    upper = sql.upper()

    assert "GROUP BY" in upper and "HAVING COUNT(*) > 1" in upper
    assert "[NDOC] IN (:FILE_0, :FILE_1, :FILE_2, :FILE_3)" in upper
    assert "TOP (" not in upper and " TOP " not in upper
    # الفرع شرط أساسي: رقم الملف مربوط بالفرع، والفهرس بيبدأ بـNBR
    assert "[NBR] IN (:BRANCH_0, :BRANCH_1, :BRANCH_2)" in upper
    # مفيش فلتر حساب/شركة/عملة جوه عدّ التكرار
    for column in ("NCLNT", "NCOMP", "NCUR"):
        assert column not in upper, column
    assert params["file_0"] == "55"
    assert params["branch_0"] == "001"


def test_the_duplicate_day_query_binds_the_file_code():
    sql, params = screen_queries.securities_duplicate_day_query(PAYLOAD, PAYLOAD)
    assert PAYLOAD not in sql
    assert PAYLOAD in params.values()


def test_the_duplicate_day_query_degrades_instead_of_failing_on_a_bad_date():
    """TRY_CAST مش CAST: تاريخ مش قابل للتحويل مايوقّعش البحث كله."""
    sql, _params = screen_queries.securities_duplicate_day_query("55", "001")
    assert "TRY_CAST" in sql.upper()
    assert " CAST(" not in sql.upper().replace("TRY_CAST(", "")


def test_the_duplicate_day_key_reads_the_day_not_the_whole_value():
    """تاريخ فيه وقت (20261201 13:20) أو بصيغة 2026-12-01 نفس اليوم."""
    assert screen_queries.securities_day_key("20261201 13:20") == "20261201"
    assert screen_queries.securities_day_key("2026-12-01") == "20261201"
    assert screen_queries.securities_day_key("20261201") == "20261201"
    assert screen_queries.securities_day_key(None) == ""


def test_the_note_says_what_is_wrong_with_the_row():
    assert screen_queries.securities_row_note(duplicated=False) == "—"
    assert "تكرر" in screen_queries.securities_row_note(duplicated=True)


def test_the_screen_uses_the_shared_query_builder():
    source = _source()
    assert "screen_queries.securities_movement_rows(" in source
    assert "screen_queries.securities_company_row(" in source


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


def test_the_company_name_query_uses_the_brokerage_table_he_named():
    """
    اسم الشركة من جدول الشركات — الاسم اللي محمد كتبه بنفسه
    للشاشة دي، مش جدول شاشة «تسجيل شركات الأوراق المالية» (tbl_brokerageCompanies).
    """
    sql, params = screen_queries.securities_company_row("10")

    assert screen_queries.SECURITIES_COMPANY_TABLE == "Tbl_companiesBrokerage"
    assert "[dbo].[Tbl_companiesBrokerage]" in sql
    assert _selected_columns(sql) == ["company_code", "company_name"]
    assert "*" not in sql.split("FROM", 1)[0]
    assert "[ccom] IN (:company_0, :company_1, :company_2, :company_3)" in sql
    assert params["company_0"] == "10"
    assert "000010" in params.values()


def test_the_company_code_is_bound_and_never_pasted_into_the_sql():
    sql, params = screen_queries.securities_company_row(PAYLOAD)
    assert PAYLOAD not in sql
    assert PAYLOAD in params.values()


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


# ---------------------------------------------------------------------------
# «اسم الحساب»: رقم أو اسم
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("typed, expected", [
    ("1001", "1001"),
    (" 1001 ", "1001"),
    ("١٠٠١", "1001"),
    ("1001.0", "1001"),
    ("محمد مجدي", ""),
    ("1001A", ""),
    ("", ""),
    (None, ""),
])
def test_a_typed_value_counts_as_a_number_only_when_it_is_one(typed, expected):
    assert screen_queries.normalize_number_text(typed) == expected


def test_a_typed_name_is_resolved_through_the_customer_search_path():
    """
    الاسم بيتحوّل لأرقام من TBL_Search_Names زي شاشة «بحث عن عميل»، ومقيّد
    بالفرع، وبيرجّع كل المطابقين (مش أول واحد) عشان الشاشة توقف لو أكتر من واحد.
    """
    sql, params = screen_queries.securities_client_numbers_by_name("محمد مجدي", "001")
    upper = sql.upper()

    assert "TBL_SEARCH_NAMES" in upper and "TBL_CLIENT_NAME" in upper
    assert "BNAME_SHRINK LIKE :NAME_SHRUNK" in upper
    assert "ORIG.BBR IN (:BRANCH_0, :BRANCH_1, :BRANCH_2)" in upper
    assert "SELECT DISTINCT" in upper
    assert "TOP 1 " not in upper
    assert params["name_shrunk"].startswith("محمد")
    assert params["name_spaced"].startswith("%")
    assert params["branch_0"] == "001"


def test_the_like_wildcards_in_the_typed_name_are_escaped():
    """اللي بيكتب % أو _ في الاسم مش بيوسّع البحث ولا بيلغيه."""
    _sql, params = screen_queries.securities_client_numbers_by_name("محمد % _", "001")

    assert "\\%" in params["name_shrunk"]
    assert "\\_" in params["name_shrunk"]
    assert "ESCAPE" in screen_queries.securities_client_numbers_by_name("x", "001")[0].upper()


def test_the_name_patterns_normalize_the_letters_like_the_customer_screen():
    shrunk, spaced = screen_queries.name_search_patterns("أحمد  علي")
    assert "%" not in shrunk and " " not in shrunk
    assert "%" in spaced
    assert "[اأإآ]" in shrunk and "[يى]" in shrunk


def test_the_name_is_bound_and_never_pasted_into_the_sql():
    sql, params = screen_queries.securities_client_numbers_by_name(PAYLOAD, "001")
    assert PAYLOAD not in sql
    assert "OR 1=1" not in sql
    # الاسم بيتقص منه المسافات قبل ما يتحوّل لصيغة البحث، فبنقارن بالشكل الملزوق
    assert PAYLOAD.replace(" ", "") in params["name_shrunk"]


# ---------------------------------------------------------------------------
# الكتابة: الرصيد وسجل الحركات
# ---------------------------------------------------------------------------
def _keys():
    return ("001", "1001", "55", "10", "1")


def test_the_balance_read_is_locked_and_returns_the_stored_keys():
    """
    القراءة مقفولة بـUPDLOCK, HOLDLOCK وبتشيل المفاتيح المخزّنة زي ما هي —
    الهيستوري بيتكتب بنفس الشكل المخزّن، والتعديل بيمسك الصف نفسه.
    """
    sql, params = screen_queries.securities_balance_row(*_keys())
    upper = sql.upper()

    assert screen_queries.SECURITIES_BALANCE_TABLE in sql
    assert "WITH (UPDLOCK, HOLDLOCK)" in upper
    for alias in ("AS BRANCH", "AS ACCOUNT", "AS FILE_NO", "AS COMPANY",
                  "AS CURRENCY", "AS SHARES"):
        assert alias in upper, alias
    for key in ("FBR", "FCLNT", "FDOC", "FCOM", "FCUR"):
        assert f"[{key}] IN (:" in upper, key
    assert params["branch_0"] == "001" and params["file_0"] == "55"


def _flat(sql):
    return " ".join(sql.split())


def test_the_display_balance_read_is_the_same_query_without_the_lock():
    """
    قراءة العرض: نفس الجدول ونفس المفاتيح الخمسة ونفس الأعمدة، بس من غير
    ``UPDLOCK``/``HOLDLOCK`` — القفل بتاع الحفظ مش بتاع العرض.
    """
    locked_sql, locked_params = screen_queries.securities_balance_row(*_keys())
    read_sql, read_params = screen_queries.securities_balance_read(*_keys())

    assert "UPDLOCK" not in read_sql.upper()
    assert "HOLDLOCK" not in read_sql.upper()
    assert "NOLOCK" not in read_sql.upper()
    assert screen_queries.SECURITIES_BALANCE_TABLE in read_sql
    # نفس الجملة بالظبط بعد شيل تلميح القفل
    assert _flat(read_sql) == _flat(locked_sql).replace("WITH (UPDLOCK, HOLDLOCK) ", "")
    # نفس المفاتيح الخمسة بنفس الأشكال المخزّنة
    assert read_params == locked_params
    for key in ("branch_0", "account_0", "file_0", "company_0", "currency_0"):
        assert key in read_params, key


def test_the_display_balance_read_binds_the_five_keys_and_pastes_nothing():
    sql, params = screen_queries.securities_balance_read(*_keys())
    upper = sql.upper()

    assert "[FSHR] AS SHARES" in upper
    for key in ("FBR", "FCLNT", "FDOC", "FCOM", "FCUR"):
        assert f"[{key}] IN (:" in upper, key
    assert params["branch_0"] == "001" and params["account_0"] == "1001"
    assert params["file_0"] == "55" and params["company_0"] == "10"
    assert params["currency_0"] == "1"
    assert "*" not in sql.split("FROM", 1)[0]


@pytest.mark.parametrize("value, expected", [
    (1250, "1250"),
    (1250.0, "1250"),
    ("1250.00", "1250"),
    (" 1250 ", "1250"),
    (0, "0"),
    (0.0, "0"),
    (None, "0"),
    ("", "0"),
    (12.5, "12.5"),
])
def test_the_balance_column_reads_the_update_row_as_a_whole_number(value, expected):
    import pandas as pd

    frame = pd.DataFrame({"shares": [value]})
    assert screen_queries.securities_balance_text(frame) == expected


def test_no_balance_row_reads_as_a_dash_not_a_zero():
    """مفيش صف رصيد ≠ رصيد صفر: «—» عشان الموظف يفرّق بين الحالتين."""
    import pandas as pd

    assert screen_queries.securities_balance_text(
        pd.DataFrame(columns=["shares"])) == "—"
    assert screen_queries.securities_balance_text(None) == "—"
    # نتيجة جايه بشكل تاني (مفيش عمود shares) برضه «—»، مش استثناء
    assert screen_queries.securities_balance_text(pd.DataFrame({"x": [1]})) == "—"


def test_the_screen_reads_the_balance_once_with_the_unlocked_query():
    """
    الشاشة بتقرا الرصيد للعرض من الاستعلام اللي من غير قفل، مرة واحدة لكل بحث
    (بره لوب الصفوف)، والقراءة المقفولة تفضل للحفظ بس.
    """
    source = _source()
    assert source.count("securities_balance_read(") == 1
    assert source.count("securities_balance_row(") == 1   # جوه الحفظ


def test_the_balance_is_a_box_in_the_key_card_not_a_table_column():
    """
    الرقم في كارت المفتاح بعد «العملة» مباشرة، والجدول مافيهوش عمود رصيد:
    عمود «عدد الأسهم» في الجدول فضل رقم الحركة (NSHR).
    """
    source = _source()

    # مفيش عمود جدول للرصيد
    assert 'column("balance_shares"' not in source
    columns = source.split("MOVEMENT_COLUMNS = (", 1)[1].split("\n    )", 1)[0]
    assert "balance" not in columns

    # والخانة السابعة في كارت المفتاح، بعد العملة
    facts = source.split("def _key_facts(self):", 1)[1].split("def ", 1)[0]
    assert '("العملة", self._currency_name)' in facts
    assert '("عدد الأسهم", self._balance_shares)' in facts
    assert facts.index('("العملة"') < facts.index('("عدد الأسهم"')


def test_the_balance_update_is_relative_and_guarded_not_absolute():
    """
    مفيش قيمة مطلقة: إضافة = FSHR + delta، خصم = FSHR - delta بشرط FSHR >= delta.
    القيمة المطلقة هي اللي كانت بتضيّع تحديث موظف تاني (lost update).
    """
    add_sql, add_params = screen_queries.securities_balance_delta_update(
        5, screen_queries.SECURITIES_ADD, *_keys(), "MOHAMED", "2026-12-29 11:45:00")
    flat_add = _flat(add_sql)

    assert flat_add.startswith("UPDATE")
    assert "[FSHR] = [FSHR] + :delta" in flat_add
    assert ":new_shares" not in flat_add
    assert "[FSHR] >= :delta" not in flat_add
    assert "[FDATE] = :move_date" in flat_add
    assert "[FMCOD] = :employee" in flat_add
    assert "[FBR] = :branch" in flat_add
    assert "[FDOC] = :file_no" in flat_add
    assert "[FCOM] = :company" in flat_add
    assert add_params["delta"] == 5

    deduct_sql, deduct_params = screen_queries.securities_balance_delta_update(
        5, screen_queries.SECURITIES_DEDUCT, *_keys(), "MOHAMED", "2026-12-29 11:45:00")
    flat_deduct = _flat(deduct_sql)

    assert "[FSHR] = [FSHR] - :delta" in flat_deduct
    assert "[FSHR] >= :delta" in flat_deduct
    assert deduct_params["delta"] == 5


def test_the_history_insert_uses_exactly_the_columns_the_user_named():
    sql, params = screen_queries.securities_history_insert(
        *_keys(), 50, "2", "20261229", "114500", "7", "MOHAMED")

    for _key, column in screen_queries.SECURITIES_HISTORY_COLUMNS.items():
        assert f"[{column}]" in sql, column
    assert params["operation"] == "2"
    assert params["shares"] == 50
    assert params["serial"] == "7"
    assert params["cancel_code"] == screen_queries.SECURITIES_HISTORY_CANCEL_CODE


def test_the_duplicate_guard_counts_the_same_movement_on_the_same_day():
    sql, params = screen_queries.securities_history_duplicate_count(
        *_keys(), "20261229", "4", 25)
    upper = sql.upper()

    assert "COUNT(*)" in upper
    assert "TRY_CAST([NDATE] AS DATE) = TRY_CAST(:MOVE_DATE AS DATE)" in upper
    assert "[NCODD] = :OPERATION" in upper
    assert "[NSHR] = :SHARES" in upper
    assert params["shares"] == 25 and params["operation"] == "4"


def test_the_next_serial_is_the_highest_for_the_same_key_and_day():
    sql, params = screen_queries.securities_next_serial_query(*_keys(), "20261229")

    assert "ISNULL(MAX([NSEQ]), 0) + 1" in sql
    assert "TRY_CAST([NDATE] AS date)" in sql
    assert params["move_date"] == "20261229"


@pytest.mark.parametrize("value, expected", [
    ("5", 5), (" 12 ", 12), ("١٢٣", 123), ("1,000", 1000),
    ("0", None), ("-3", None), ("", None), (None, None), ("abc", None), ("3.5", None),
])
def test_the_share_count_is_a_positive_whole_number(value, expected):
    assert screen_queries.securities_parse_shares(value) == expected


@pytest.mark.parametrize("kind, code", [
    (screen_queries.SECURITIES_ADD, "2"),
    (screen_queries.SECURITIES_DEDUCT, "4"),
])
def test_the_history_operation_code_is_two_or_four(kind, code):
    assert screen_queries.securities_operation_code(kind) == code


def test_a_deduction_needs_a_balance_and_never_goes_below_it():
    allowed, message = screen_queries.securities_deduction_check(None, 5)
    assert allowed is False and "رصيد" in message

    allowed, message = screen_queries.securities_deduction_check(0, 5)
    assert allowed is False and "صفر" in message

    allowed, message = screen_queries.securities_deduction_check(10, 20)
    assert allowed is False and "10" in message and "20" in message

    assert screen_queries.securities_deduction_check(10, 10)[0] is True
    assert screen_queries.securities_deduction_check(10, 1)[0] is True


def test_the_new_balance_adds_or_subtracts():
    assert screen_queries.securities_new_balance(10, 5, screen_queries.SECURITIES_ADD) == 15
    assert screen_queries.securities_new_balance(10, 5, screen_queries.SECURITIES_DEDUCT) == 5
