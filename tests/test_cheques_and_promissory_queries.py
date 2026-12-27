# -*- coding: utf-8 -*-
"""
استعلامات شاشة «الشيكات والكمبيالات» — منطق نقي، من غير شاشة ولا قاعدة بيانات.

اللي بيتحرس هنا:
- التلات مفاتيح (الفرع، العميل، العملة) كلهم في WHERE، وكل احتمال لأرقام الفرع
  والعميل باراميتر مربوط: العميل اللي بيتكتب «10» لازم يدوّر على 000010
  و0000010 كمان، وإلا صفوفه تفضل مستخبية والاسم يطلع لوحده.
- مفيش قيمة مستخدم بتتحط في نص الـSQL (القديم كان بيحطها بـN'{value}').
- الأعمدة اللي بترجع هي اللي الشاشة بتعرضها بس — مفيش SELECT * ولا كود عملة
  ولا اسم عملة (الشاشة بتعرض اسم العملة اللي المستخدم اختارها).
- اسم العميل الاحتياطي من tbl_asher بـOUTER APPLY TOP 1: رقم متكرر في الجدول
  مايضاعفش الصفوف، فالإجمالي اللي فوق مايطلعش مضاعف.
"""
import os
import re

import pytest

import screen_queries

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = os.path.join(ROOT, "gui", "pages", "cheques_and_promissory.py")
PAYLOAD = "' OR 1=1; DROP TABLE TBL_clients --"

# نفس أعمدة الشاشة القديمة + BNAME الاحتياطي
DISPLAYED = {
    "CCHNO", "CCOD1", "CCLIENT", "CGl", "CSUB",
    "CDAT1", "CDAT4", "CAMT1", "CCOD5", "CSEQ", "CYYY", "BNAME",
}


def _source():
    with open(PAGE, encoding="utf-8") as handle:
        return handle.read()


def _select_part(sql):
    return sql.split("FROM", 1)[0]


def _build(branch="001", client="10001", currency="0"):
    return screen_queries.cheques_and_promissory_rows(branch, client, currency)


# ---------------------------------------------------------------------------
# المفاتيح
# ---------------------------------------------------------------------------
def test_the_query_filters_on_the_branch_the_client_and_the_currency():
    sql, params = _build()

    assert "cp.CBR IN (:branch_0, :branch_1, :branch_2)" in sql
    assert "cp.CCLNT IN (:client_0, :client_1, :client_2, :client_3)" in sql
    assert "cp.CCUR = :currency" in sql
    assert params["currency"] == "0"


def test_the_three_keys_are_in_the_same_order_as_the_index():
    """ترتيب الشرط هو ترتيب مفاتيح الفهرس — وإلا الـseek بيستخدم أول عمود بس."""
    sql, _ = _build()
    # آخر WHERE هو شرط الشيكات؛ اللي قبله جوه OUTER APPLY للاسم
    where = sql[sql.index("WHERE cp.CBR"):]
    assert where.index("cp.CBR") < where.index("cp.CCLNT") < where.index("cp.CCUR")


def test_a_client_typed_without_leading_zeros_still_matches_the_padded_rows():
    """
    أرقام العملاء متخزنة بأطوال مختلفة (10 و000010 و0000010 نفس العميل).
    القديم كان بيربط «10» بس، فالعميل يطلع فاضي وصفوفه موجودة.
    """
    _sql, params = _build(client="10")

    bound = set(params.values())
    assert "10" in bound
    assert "000010" in bound
    assert "0000010" in bound


def test_a_branch_code_is_bound_in_its_stored_shapes_too():
    _sql, params = _build(branch="1")
    assert params["branch_0"] == "1"
    assert "001" in set(params.values())


def test_every_slot_is_bound_even_when_the_number_has_fewer_shapes():
    """عدد الباراميترات ثابت، فنص الاستعلام ثابت ومفيش علامة من غير قيمة."""
    sql, params = _build(branch="001", client="10001")

    placeholders = set(re.findall(r":([a-z_]+[0-9])", sql))
    assert placeholders == set(params) - {"currency"}
    assert all(params[key] for key in placeholders)


def test_no_user_value_is_pasted_into_the_sql():
    sql, params = _build(PAYLOAD, PAYLOAD, PAYLOAD)

    assert PAYLOAD not in sql
    assert "OR 1=1" not in sql
    assert "N'" not in sql
    assert "{" not in sql and "}" not in sql
    assert PAYLOAD in params.values()


def test_blank_parameters_never_become_the_word_none():
    sql, params = _build(None, None, None)
    assert "None" not in sql
    assert params["currency"] == ""


# ---------------------------------------------------------------------------
# الأعمدة والفهرسة
# ---------------------------------------------------------------------------
def test_only_the_columns_the_screen_shows_are_selected():
    sql, _ = _build()
    select_part = _select_part(sql)

    assert "*" not in select_part
    assert set(re.findall(r"\b(?:cp|a)\.(\w+)", select_part)) == DISPLAYED


def test_the_currency_columns_are_not_selected_any_more():
    """اسم العملة بييجي من القائمة اللي المستخدم اختارها — مش محتاج JOIN."""
    sql, _ = _build()
    assert "tbl_currency" not in sql.lower()
    assert "CNM" not in _select_part(sql)


def test_the_query_reads_no_dirty_data():
    sql, _ = _build()
    assert "nolock" not in sql.lower()


def test_the_query_is_ordered_before_the_cap():
    """TOP بيتحط بعد الترتيب، فالسقف بيقص آخر الشيكات مش أي شيكات."""
    sql, _ = _build()
    assert "ORDER BY cp.CDAT4, cp.CSEQ" in sql


def test_the_client_name_fallback_cannot_multiply_the_rows():
    """
    رقم العميل متكرر في tbl_asher: LEFT JOIN كان هيضاعف الصفوف، والإجمالي فوق
    الجدول بيجمع صفوف النتيجة، فكان هيطلع مضاعف. OUTER APPLY مع TOP 1 آمن.
    """
    sql, _ = _build()
    assert "OUTER APPLY" in sql
    assert "SELECT MAX(n.BNAME) AS BNAME" in sql
    assert "LEFT JOIN" not in sql.upper()
    # TOP جوه الاستعلام بيوقف السقف كله (can_cap بيرفض أي TOP)
    assert "TOP" not in sql.upper()


def test_the_cap_still_applies_and_the_order_survives_it():
    """
    السقف بيتحط بعد الترتيب: TOP (cap+1) على الاستعلام المرتّب، وعلامة «فيه
    أكتر» بترجع تشتغل — بعد ما الـTOP 1 جوه الـAPPLY كان بيقفلها.
    """
    import gui.query_cap as query_cap

    sql, _ = _build()
    assert query_cap.can_cap(sql) is True

    capped_sql, did_cap = query_cap.capped(sql)
    assert did_cap is True
    assert "TOP (" in capped_sql
    assert "ORDER BY cp.CDAT4, cp.CSEQ" in capped_sql


def test_the_table_names_come_from_one_constant_each():
    """
    كل اسم جدول في ثابت واحد، بالحروف الصغيرة وtbl_ في الأول.

    الكود القديم بيكتب الجدول الأول ``TBL_Cheques_and_promissoryNotes``؛
    الاسم المعتمد عند العميل ``tbl_cheques_and_promissory_notes``، فالتغيير
    سطر واحد لو قاعدة البيانات قالت غير كده.
    """
    assert screen_queries.CHEQUES_AND_PROMISSORY_TABLE == "tbl_cheques_and_promissory_notes"
    assert screen_queries.CLIENT_NAMES_TABLE == "tbl_asher"
    assert screen_queries.CURRENCY_TABLE == "tbl_currency"
    for name in (screen_queries.CHEQUES_AND_PROMISSORY_TABLE,
                 screen_queries.CLIENT_NAMES_TABLE,
                 screen_queries.CURRENCY_TABLE):
        assert name.startswith("tbl_"), name
        assert name == name.lower(), name

    sql, _ = _build()
    assert "[dbo].[tbl_cheques_and_promissory_notes] AS cp" in sql
    assert "[dbo].[tbl_asher] AS n" in sql
    assert "TBL_Cheques_and_promissoryNotes" not in sql


def test_the_client_name_join_is_the_old_source_but_not_the_displayed_name():
    """
    tbl_asher هو نفس مصدر الكود القديم، لكنه مش الاسم المعروض: ربطه برقم
    العميل لوحده ممكن يجيب اسم عميل فرع تاني (باج كشف الحساب).
    """
    source = _source()
    assert "statement_balance.client_display_name(" in source
    assert "def _display_name(" in source
    assert "statement_balance.CLIENT_UNKNOWN" in source


def test_the_currency_list_carries_the_code_and_the_name():
    sql, params = screen_queries.currencies()

    assert params == {}
    assert "FCUR" in sql and "CNM" in sql
    assert "[dbo].[tbl_currency]" in sql
    assert "ORDER BY FCUR" in sql


# ---------------------------------------------------------------------------
# الشاشة: بتستخدم المنطق المشترك مش نسخة قديمة
# ---------------------------------------------------------------------------
def test_the_screen_uses_the_shared_query_builder():
    source = _source()
    assert "screen_queries.cheques_and_promissory_rows(" in source
    assert "screen_queries.currencies()" in source


def test_the_screen_never_builds_sql_itself():
    source = _source()
    assert "[dbo].[tbl_cheques_and_promissory_notes]" not in source
    assert "SELECT " not in source


def test_the_screen_loads_currencies_through_the_shared_async_helper():
    """التحميل على run_async وعند أول عرض (on_show) مش في build، فبيقع جوه نطاق السجل."""
    source = _source()
    assert "self.run_async(work, apply)" in source
    assert "threading" not in source
    assert "def on_show(self):" in source
    assert "self._load_currencies()" in source.split("def on_show(self):", 1)[1]


def test_the_currency_code_is_normalized_before_it_is_stored():
    """FCUR رقمي: str(0.0) = «0.0» ومايطابقش أي شيك — لازم يتشال الجزء العشري."""
    source = _source()
    assert 'str(row["FCUR"]).replace(".0", "").strip()' in source


def test_the_screen_shows_the_same_columns_as_the_old_one():
    source = _source()
    for label in ("كود النمارة", "رقم النمارة", "كود حالة المستند", "المبلغ",
                  "تاريخ السداد", "التاريخ الفعلي", "رقم الأستاذ الفرعي",
                  "رقم الأستاذ العام", "رقم المراسل", "نوع المستند", "رقم المستند"):
        assert f'"{label}"' in source, label


def test_the_screen_uses_the_shared_table_and_the_shared_async_pattern():
    source = _source()
    assert "from gui.components import DataTable" in source
    assert "DataTable(" in source
    assert "self.run_async(work, self._on_data_loaded)" in source


def test_the_empty_state_has_one_source():
    """نفس النص في الشاشة والجدول — مش نسختين بيتغيروا في وقتين."""
    source = _source()
    assert "empty_text=self.EMPTY_MESSAGE" in source


def test_the_screen_is_registered_and_in_the_menu():
    from gui.pages import PAGE_REGISTRY
    import gui.main_window as main_window

    assert PAGE_REGISTRY["cheques_and_promissory"] == \
        "gui.pages.cheques_and_promissory:ChequesAndPromissoryPage"
    entries = {key: label for _group, pairs in main_window.MENU_STRUCTURE for label, key in pairs}
    assert entries["cheques_and_promissory"] == "الشيكات والكمبيالات"
