# -*- coding: utf-8 -*-
"""
اسم العميل على شاشة «الاستفسار عن تعليمات عميل».

الباج اللي اتقفل هنا: الشاشة كانت بتجيب الاسم من جدول الفرع لوحده وبـBCLNT
لوحده (من غير الفرع في المفتاح، ومن غير البيانات الأساسية المركزية، ومن غير
الملغاة)، فلما الصف في جدول الفرع مالوش اسم — أو العميل مش متسجل فيه — كانت
الشاشة تقول «غير مسجل» مع إن الاسم موجود في البيانات الأساسية.

الاختبارات دي بتشغّل نفس المسار اللي الشاشة بقت بتستخدمه
(``statement_balance.client_display_name``) بنفس احتمالات الأصفار اللي الشاشة
بتبنيها، وبتتأكد كمان إن الشاشة نفسها مابقاش فيها استعلام اسم محلي.
"""
import ast
import io
import os

import pandas as pd
import pytest

import statement_balance

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = os.path.join(ROOT, "gui", "pages", "instructions.py")

TABLE = "[dbo].[Clients_Cairo]"
BRANCH = "10"

# بيانات أساسية مركزية: رقم العميل متخزن بأصفار بادئة، زي الداتا الحقيقية
CENTRAL_ROWS = [
    {"BBR": "10", "BCLNT": "000010", "BNAME": "جلال سعد حسن شعبان",
     "BADRS3": "شارع النيل", "BADRS4": "القاهرة"},
    {"BBR": "10", "BCLNT": "000011", "BNAME": "محمد عبد الله الشريف",
     "BADRS3": "شارع الهرم", "BADRS4": "الجيزة"},
]

# جدول الفرع: العميل 11 موجود بس من غير اسم — الحالة اللي كانت بتطلع «غير مسجل»
BRANCH_ROWS = [
    {"BCLNT": "000011", "Bname": "", "BADRS3": None, "BADRS4": None},
]

# البيانات الملغاة: عميل مش في الأساسية ولا في جدول الفرع
CANCELLED_ROWS = [
    {"EBBR": "10", "EBCLNT": "000012", "EBNAME": "سوميه عبد الستار السيد",
     "EBADRS1": "٥ شارع الجلاء", "EBADRS2": "وسط البلد", "EBADRS3": "القاهرة",
     "EBADRS4": "مصر"},
]


def _values(params, name):
    """قيم العمود: الشكل المفرد ``name`` أو شكل الاحتمالات ``name_0..``."""
    if name in params:
        return {str(params[name]).strip()}
    return {str(value).strip() for key, value in params.items()
            if key.startswith(name + "_")}


class FakeWorld:
    """
    قاعدة بيانات مصغّرة للاستعلامات التلاتة (المركزي، جدول الفرع، الملغاة).

    بيرفض أي استعلام مركزي مفيهوش الفرع في المفتاح، عشان الاختبار يفشل لو
    حد رجّع البحث بالرقم لوحده.
    """

    def __init__(self, central=None, branch=None, cancelled=None):
        self.central = CENTRAL_ROWS if central is None else central
        self.branch = BRANCH_ROWS if branch is None else branch
        self.cancelled = CANCELLED_ROWS if cancelled is None else cancelled
        self.calls = []

    def __call__(self, sql, params):
        self.calls.append((sql, dict(params)))
        upper = sql.upper()
        if "TBL_CANCELLEDCLIENTS" in upper:
            # الجدول لسه مااتعملش: المسار القديم (جدول الفرع) هو اللي بيشتغل
            return pd.DataFrame(columns=["has_rows"])
        if "TBL_CLIENT_NAME" in upper:
            assert "BBR" in upper, "الاستعلام المركزي من غير الفرع"
            branches = _values(params, "branch_no")
            clients = _values(params, "client_no")
            rows = [row for row in self.central
                    if row["BBR"] in branches and row["BCLNT"] in clients]
            return pd.DataFrame(rows[:1], columns=["BNAME", "BADRS3", "BADRS4"])
        if "WHERE EBBR" in upper:
            assert "EBCLNT" in upper, "الملغاة من غير EBCLNT"
            branches = _values(params, "branch_no")
            clients = _values(params, "client_no")
            rows = [row for row in self.cancelled
                    if row["EBBR"] in branches and row["EBCLNT"] in clients]
            return pd.DataFrame(rows[:1],
                                columns=["EBNAME", "EBADRS1", "EBADRS2", "EBADRS3", "EBADRS4"])
        if "BCLNT" in upper:
            assert "EB" not in upper, "جدول الفرع بأعمدة الملغاة"
            clients = _values(params, "client_no")
            rows = [row for row in self.branch if row["BCLNT"] in clients]
            return pd.DataFrame(rows[:1], columns=["Bname", "BADRS3", "BADRS4"])
        raise AssertionError(f"استعلام غير متوقع: {sql}")

    def sql_for(self, marker):
        return [call for call in self.calls if marker in call[0]]


@pytest.fixture(autouse=True)
def _clean_cache():
    statement_balance.clear_client_header_cache()
    yield
    statement_balance.clear_client_header_cache()


def _screen_variants(cust_no, branch_no=BRANCH):
    """نفس احتمالات الأصفار اللي شاشة التعليمات بتبنيها بالحرف."""
    clean_cust = str(cust_no).strip()
    clean_branch = str(branch_no).strip()
    return (
        list({clean_cust, clean_cust.lstrip('0'), clean_cust.zfill(6), clean_cust.zfill(7)}),
        list({clean_branch, clean_branch.lstrip('0'), clean_branch.zfill(3)}),
    )


def _lookup(read, cust_no, branch_no=BRANCH, variants=True):
    """نفس النداء اللي الشاشة بقت بتعمله."""
    cust_variants, branch_variants = _screen_variants(cust_no, branch_no)
    if not variants:
        cust_variants = branch_variants = None
    return statement_balance.client_display_name(
        read, TABLE, str(cust_no).strip(), str(branch_no).strip(),
        client_variants=cust_variants, branch_variants=branch_variants,
    )


# =========================================================
# 1) البيانات الأساسية المركزية — الباج الأصلي
# =========================================================
def test_a_client_that_exists_only_in_the_central_master_data_shows_its_name():
    """جدول الفرع مالوش صف خالص، والاسم موجود في الأساسية."""
    read = FakeWorld(branch=[])
    assert _lookup(read, "10") == "جلال سعد حسن شعبان"
    assert not read.sql_for("WHERE EBBR"), "دوّر في الملغاة والاسم موجود في الأساسية"


def test_an_empty_name_in_the_branch_row_does_not_hide_the_central_name():
    """الحالة اللي شافها بنفسه: صف الفرع موجود بس الاسم فاضي."""
    read = FakeWorld()
    assert _lookup(read, "11") == "محمد عبد الله الشريف"


def test_the_central_query_carries_the_branch_with_the_client_number():
    read = FakeWorld()
    _lookup(read, "10")
    sql, params = read.sql_for("TBL_client_name")[0]
    assert "BBR" in sql and "BCLNT" in sql
    assert "10" in _values(params, "branch_no")


# =========================================================
# 2) الملغاة — بعلامتها
# =========================================================
def test_a_client_only_in_the_cancelled_data_shows_the_marker():
    read = FakeWorld(branch=[])
    assert _lookup(read, "12") == "سوميه عبد الستار السيد (حساب ملغي)"


def test_the_cancelled_step_runs_only_after_the_other_two_miss():
    read = FakeWorld()
    assert _lookup(read, "10") == "جلال سعد حسن شعبان"
    assert not read.sql_for("WHERE EBBR")


# =========================================================
# 3) احتمالات الأصفار البادئة
# =========================================================
def test_a_client_number_without_its_leading_zeros_still_finds_the_row():
    """المستخدم بيكتب 10 والداتا مخزّنة 000010."""
    read = FakeWorld()
    assert _lookup(read, "10") == "جلال سعد حسن شعبان"


def test_the_padded_row_is_missed_without_the_zero_variants():
    """من غير الاحتمالات الرقم 10 مايلاقيش 000010 — عشان كده الشاشة بتبعتهم."""
    read = FakeWorld()
    assert _lookup(read, "10", variants=False) == statement_balance.CLIENT_UNKNOWN


def test_the_variants_are_bound_parameters_not_sql_text():
    read = FakeWorld()
    _lookup(read, "10")
    for sql, _params in read.calls:
        assert "000010" not in sql and "0000010" not in sql


# =========================================================
# 4) عميل مش موجود فعلاً
# =========================================================
def test_a_client_that_exists_nowhere_still_reads_unknown():
    read = FakeWorld(branch=[])
    assert _lookup(read, "999") == statement_balance.CLIENT_UNKNOWN


# =========================================================
# 5) الشاشة نفسها: المسار المشترك، ومفيش استعلام اسم محلي
# =========================================================
def _source(path=PAGE):
    with io.open(path, encoding="utf-8") as handle:
        return handle.read()


def _sql_literals(path=PAGE):
    """كل نص جوه الملف شكله SQL (بعد ما f-string تتركّب بعلامة للمتغيرات)."""
    tree = ast.parse(_source(path))
    found = []
    inside_fstring = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr):
            for piece in node.values:
                inside_fstring.add(id(piece))
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if id(node) not in inside_fstring and "SELECT" in node.value.upper():
                found.append(node.value)
        elif isinstance(node, ast.JoinedStr):
            rebuilt = "".join(
                piece.value if isinstance(piece, ast.Constant) else "X"
                for piece in node.values
            )
            if "SELECT" in rebuilt.upper():
                found.append(rebuilt)
    return found


def test_the_screen_goes_through_the_shared_lookup_with_the_branch():
    source = _source()
    assert "statement_balance.client_display_name(" in source
    assert "client_variants=cust_variants" in source
    assert "branch_variants=branch_variants" in source
    assert "clean_cust" in source and "clean_branch" in source


def test_the_screen_no_longer_has_its_own_name_query():
    for sql in _sql_literals():
        assert "BNAME" not in sql.upper(), f"لسه فيه استعلام اسم محلي: {sql}"


def test_the_fallback_is_the_shared_word_not_a_local_one():
    """«غير مسجل» ومهلة الاستعلام و«جاري الجلب» كلهم من statement_balance."""
    source = _source()
    assert "statement_balance.CLIENT_UNKNOWN" in source
    assert "statement_balance.CLIENT_FETCHING" in source
    assert '"غير مسجل"' not in source, "نص محلي بدل الكلمة المشتركة"
    assert '"جاري جلب"' not in source, "نص محلي بدل الكلمة المشتركة"


# =========================================================
# 5ب) الاسم مش بيمسك الشاشة: الجدول بيرسم الأول، والاسم في الخلفية
# =========================================================
def test_the_table_is_rendered_before_the_client_name_is_fetched():
    """
    ترتيب النداءات في fetch_data: تعليمات العميل ← رسم الشاشة ← قراءة الاسم.

    قبل كده الاسم كان بيتقرا الأول، فخطوة الملغاة البطيئة كانت بتمسك الشاشة
    كلها (تلات استعلامات × مهلة) قبل ما أي تعليمات تظهر.
    """
    source = _source()
    render_at = source.index("lambda: on_data_loaded(")
    fetch_at = source.index("= fetch_client_name(")
    assert render_at < fetch_at, "الاسم بيتقرا قبل ما الجدول يرسم"


def test_the_name_read_uses_the_header_timeout_budget():
    """قراءة الاسم على مهلة الاسم (DB_HEADER_QUERY_TIMEOUT) مش مهلة التطبيق."""
    source = _source()
    assert "database.query_timeout(" in source
    assert "database.HEADER_QUERY_TIMEOUT_SECONDS" in source
    assert "statement_balance.remaining_budget(" in source
    assert "engine.connect()" in source


def test_a_late_name_is_dropped_when_the_search_changed():
    """الاسم اللي بيرجع بعد ما الموظف غيّر البحث مايتعرضش على نتيجة تانية."""
    source = _source()
    assert "def on_name_loaded(" in source
    assert "self._search_key != (cust_no, branch_name)" in source
    assert "self._search_key = (cust_no, branch_name)" in source
    assert "self._client_name_label" in source


def test_a_client_without_instructions_still_gets_a_name_read():
    """مفيش تعليمات ≠ مفيش اسم: مفيش تخطي لقراءة الاسم لما نتيجة التعليمات تطلع فاضية."""
    source = _source()
    render_at = source.index("lambda: on_data_loaded(")
    fetch_at = source.index("= fetch_client_name(")
    assert render_at < fetch_at, "الاسم بيتقرا قبل ما الجدول يرسم"
    assert "if df.empty:" not in source[render_at:fetch_at], \
        "قراءة الاسم بتتخطى لما مفيش تعليمات"


# =========================================================
# 6) الكنس: الشاشات اللي كانت بتجيب الاسم من جدول الفرع لوحده
# =========================================================
SHARED_PATH_SCREENS = [
    "instructions.py",
    "stopped_cheques.py",
    "rejected_cheques.py",
    "guarantees.py",
    "sponsors_inquiry.py",
    "local_recruitment.py",
    "total_liabilities_inquiry.py",
    "customer_collaterals_inquiry.py",
]


@pytest.mark.parametrize("name", SHARED_PATH_SCREENS)
def test_every_screen_with_a_client_name_lookup_uses_the_shared_path(name):
    path = os.path.join(ROOT, "gui", "pages", name)
    source = _source(path)
    assert "statement_balance.client_display_name(" in source, name


@pytest.mark.parametrize("name", SHARED_PATH_SCREENS)
def test_no_screen_builds_its_own_bname_lookup(name):
    path = os.path.join(ROOT, "gui", "pages", name)
    for sql in _sql_literals(path):
        assert "BNAME" not in sql.upper(), f"{name}: استعلام اسم محلي: {sql}"


@pytest.mark.parametrize("name", SHARED_PATH_SCREENS)
def test_no_screen_still_uses_the_old_branch_only_builders(name):
    """البناء القديم (جدول الفرع لوحده) مابقاش مستخدم في أي شاشة."""
    source = _source(os.path.join(ROOT, "gui", "pages", name))
    assert "screen_queries.client_name(" not in source, name
    assert "collaterals_client_name(" not in source, name


def test_the_returned_cheques_screen_goes_through_the_shared_lookup():
    """شاشتها بتستدعي screen_queries، والمسار المشترك جوه الدالة دي."""
    import screen_queries

    read = FakeWorld(branch=[])
    name, _frame = screen_queries.load_returned_cheques(
        lambda sql, params: read(sql, params) if "BNAME" in sql or "TBL_client_name" in sql
        else pd.DataFrame({"ccur": ["USD"]}),
        BRANCH, "10",
    )
    assert name == "جلال سعد حسن شعبان"


def test_the_screen_writes_a_name_timeout_to_the_step_log():
    """مهلة الاسم بتتسجل في سجل الخطوات بتاع البرنامج، مش في سجل بايثون لوحده."""
    source = _source()
    assert "on_timeout=note_timeout" in source
    assert "def note_timeout(step)" in source
    assert "sys_logger" in source
    assert "statement_balance.HEADER_STEP_NAMES" in source
