# -*- coding: utf-8 -*-
"""
اسم العميل على شاشة «الاستفسار عن التوكيلات برقم العميل».

الشاشة بتاخد رقم العميل، وتروح البيانات الأساسية بتاعة الفرع اللي جاي مع الصف،
وتجيب الاسم، وتظهره فوق الجدول. القواعد اللي بيحرسها الملف:

- البيانات الأساسية بأعمدتها: BCLNT لرقم العميل وBNAME للاسم.
- البيانات الملغاة بأعمدتها: EBCLNT وEBNAME، والاسم بيتعرض ومعه «(حساب ملغي)».
  مفيش خلط بين المجموعتين.
- الفرع جزء من المفتاح (8c3efce): نفس رقم العميل في فرعين بيرجّع اسم فرعه هو،
  ومفيش بحث بالرقم لوحده في الجدول المركزي.
- الاسم مش متأكد منه (مهلة) مش بيتقال عليه «غير مسجل».
"""
import ast
import io
import os

import pandas as pd
import pytest

import statement_balance

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = os.path.join(ROOT, "gui", "pages", "mandates.py")

TABLE = "[dbo].[Clients_Cairo]"
BASIC_COLS = ["Bname", "BADRS3", "BADRS4"]
CANCELLED_COLS = ["EBNAME", "EBADRS1", "EBADRS2", "EBADRS3", "EBADRS4"]

# نفس رقم العميل في فرعين، بأسماء مختلفة (زي ما حصل فعلاً مع موظف اختار فرع)
CENTRAL_ROWS = [
    {"BBR": "01", "BCLNT": "10001", "BNAME": "أحمد علي - فرع 01",
     "BADRS3": "شارع النيل", "BADRS4": "القاهرة"},
    {"BBR": "02", "BCLNT": "10001", "BNAME": "سمير فؤاد - فرع 02",
     "BADRS3": "شارع الهرم", "BADRS4": "الجيزة"},
]

# عميل موجود في البيانات الملغاة بس، بأعمدتها هي (EBCLNT / EBNAME)
CANCELLED_ROWS = [
    {"EBBR": "01", "EBCLNT": "10001", "EBNAME": "سوميه عبد الستار السيد",
     "EBADRS1": "٥ شارع الجلاء", "EBADRS2": "وسط البلد", "EBADRS3": "القاهرة",
     "EBADRS4": "مصر"},
]


class FakeRead:
    """
    قارئ وهمي بيمثّل الاستعلامات التلاتة، وبيسجّل كل نداء بمعاملاته.

    بيرفض أي استعلام أساسي بأعمدة الملغاة أو العكس، وأي استعلام مركزي مفيهوش
    شرط الفرع — عشان الاختبار يفشل لو حد خلط الأسماء أو شال الفرع من المفتاح.
    """

    def __init__(self, central=None, primary=None, cancelled=None, timeout_on=None):
        self.central = pd.DataFrame(CENTRAL_ROWS) if central is None else central
        self.primary = (pd.DataFrame(columns=BASIC_COLS)
                        if primary is None else primary)
        self.cancelled = (pd.DataFrame(columns=CANCELLED_COLS)
                          if cancelled is None else cancelled)
        self.timeout_on = timeout_on or ()
        self.calls = []

    def __call__(self, sql, params):
        self.calls.append((sql, dict(params)))
        upper = sql.upper()
        if "TBL_CLIENT_NAME" in upper:
            assert "BBR = :BRANCH_NO" in upper, "المركزي مش بياخد الفرع في المفتاح"
            assert "BCLNT = :CLIENT_NO" in upper
            assert "BNAME" in upper and "EBNAME" not in upper, "المركزي بأعمدة الملغاة"
            if "central" in self.timeout_on:
                raise RuntimeError("[HY00] Query timeout expired")
            branch = str(params.get("branch_no") or "").strip()
            client = str(params.get("client_no") or "").strip()
            rows = [r for r in self.central.to_dict("records")
                    if r["BBR"] == branch and r["BCLNT"] == client]
            return pd.DataFrame(rows[:1], columns=self.central.columns)
        if "WHERE BCLNT" in upper:
            assert "EBCLNT" not in upper, "الأساسية بأعمدة الملغاة"
            assert "BNAME" in upper
            if "primary" in self.timeout_on:
                raise RuntimeError("[HY00] Query timeout expired")
            return self.primary
        if "TBL_CANCELLEDCLIENTS" in upper:
            # الجدول لسه مااتعملش على سيرفر البنك: المسار القديم هو اللي بيشتغل
            return pd.DataFrame(columns=["has_rows"])
        if "WHERE EBBR" in upper:
            assert "EBCLNT = :CLIENT_NO" in upper
            assert "EBNAME" in upper, "الملغاة من غير EBNAME"
            assert " WHERE BCLNT" not in upper, "الملغاة بأعمدة الأساسية"
            if "cancelled" in self.timeout_on:
                raise RuntimeError("[HY00] Query timeout expired")
            return self.cancelled
        raise AssertionError(f"استعلام غير متوقع: {sql}")

    def sql_for(self, marker):
        return [c for c in self.calls if marker in c[0]]


@pytest.fixture(autouse=True)
def _clean_cache():
    statement_balance.clear_client_header_cache()
    yield
    statement_balance.clear_client_header_cache()


def _lookup(read, client="10001", branch="01", fix=None):
    """نفس النداء اللي الشاشة بتعمله بالحرف."""
    return statement_balance.client_display_name(
        read, TABLE, client, branch, fix=fix
    )


# =========================================================
# 1) البيانات الأساسية: BCLNT ← BNAME
# =========================================================
def test_the_basic_master_data_gives_the_name_without_a_marker():
    read = FakeRead()
    assert _lookup(read) == "أحمد علي - فرع 01"


def test_the_name_comes_from_the_branch_table_when_the_central_has_no_row():
    """المركزي فاضي والاسم في جدول الفرع: الاسم يظهر، ومفيش علامة ملغي."""
    read = FakeRead(central=pd.DataFrame(columns=["BBR", "BCLNT", "BNAME"]),
                    primary=pd.DataFrame([{"Bname": "محمد عبد الله"}], columns=BASIC_COLS))
    assert _lookup(read) == "محمد عبد الله"


# =========================================================
# 2) البيانات الملغاة: EBCLNT ← EBNAME ومعاها العلامة
# =========================================================
def test_a_client_only_in_the_cancelled_master_data_shows_the_marker():
    read = FakeRead(central=pd.DataFrame(columns=["BBR", "BCLNT", "BNAME"]),
                    cancelled=pd.DataFrame(CANCELLED_ROWS, columns=CANCELLED_COLS))
    assert _lookup(read) == "سوميه عبد الستار السيد (حساب ملغي)"


def test_the_cancelled_search_happens_only_after_the_basic_one_misses():
    read = FakeRead(cancelled=pd.DataFrame(CANCELLED_ROWS, columns=CANCELLED_COLS))
    assert _lookup(read) == "أحمد علي - فرع 01"
    assert not read.sql_for("WHERE EBBR"), "البحث في الملغاة اتنفّذ والاسم موجود في الأساسية"


# =========================================================
# 3) الفرع جزء من المفتاح
# =========================================================
def test_the_same_client_number_in_two_branches_gets_its_own_name():
    first = _lookup(FakeRead(), branch="01")
    statement_balance.clear_client_header_cache()
    second = _lookup(FakeRead(), branch="02")

    assert first == "أحمد علي - فرع 01"
    assert second == "سمير فؤاد - فرع 02"
    assert "سمير" not in first and "أحمد" not in second


def test_the_branch_goes_into_the_cancelled_query_too():
    read = FakeRead(central=pd.DataFrame(columns=["BBR", "BCLNT", "BNAME"]),
                    cancelled=pd.DataFrame(CANCELLED_ROWS, columns=CANCELLED_COLS))
    _lookup(read, branch="01")
    cancelled_call = read.sql_for("WHERE EBBR")[0]
    assert cancelled_call[1]["branch_no"] == "01"


# =========================================================
# 4) اللي بيتعرض لما الاسم مايجيش
# =========================================================
def test_an_unknown_client_shows_the_screen_word():
    empty = pd.DataFrame(columns=["BBR", "BCLNT", "BNAME"])
    assert _lookup(FakeRead(central=empty)) == statement_balance.CLIENT_UNKNOWN


def test_a_timeout_is_not_reported_as_an_unknown_client():
    """مهلة معناها الاسم ماتجابش — مش معناها إن العميل مش مسجل."""
    read = FakeRead(timeout_on=("central", "primary", "cancelled"))
    assert _lookup(read) == statement_balance.CLIENT_NAME_TIMEOUT


# =========================================================
# 5) تصلّيح الاسم بيمشي على الاسم بس، مش على العلامة
# =========================================================
def test_the_name_fix_is_applied_before_the_marker():
    read = FakeRead(central=pd.DataFrame(columns=["BBR", "BCLNT", "BNAME"]),
                    cancelled=pd.DataFrame(CANCELLED_ROWS, columns=CANCELLED_COLS))
    seen = []

    def fix(name):
        seen.append(name)
        return f"[{name}]"

    assert _lookup(read, fix=fix) == "[سوميه عبد الستار السيد] (حساب ملغي)"
    assert seen == ["سوميه عبد الستار السيد"], "دالة التصليح اشتغلت على العلامة كمان"


# =========================================================
# 6) الشاشة نفسها: العنوان والربط
# =========================================================
def _source():
    with io.open(PAGE, encoding="utf-8") as handle:
        return handle.read()


def _column_labels():
    tree = ast.parse(_source())
    labels = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "column":
            if len(node.args) > 1 and isinstance(node.args[1], ast.Constant):
                labels.append(node.args[1].value)
    return labels


def test_the_column_label_is_exactly_what_he_wrote():
    labels = _column_labels()
    assert "إسم الوكيل" in labels, labels
    assert "اسم صاحب التوكيل" not in labels, "العنوان القديم لسه موجود"


def test_the_screen_uses_the_shared_lookup_with_the_branch():
    source = _source()
    assert "statement_balance.client_display_name(" in source
    assert "clean_cust, clean_branch" in source, "الاسم بيتجاب من غير الفرع"
    assert "safe_table" not in source, "لسه فيه استعلام اسم محلي جنب الدالة المشتركة"


def test_the_name_is_shown_with_the_result():
    source = _source()
    assert "اسم العميل: {self._client_name}" in source
    assert 'text=f"👤 اسم العميل' in source
