# -*- coding: utf-8 -*-
"""
نفس رقم العميل موجود في أكتر من فرع: البيانات الأساسية لازم تيجي من الفرع
اللي اتاختار على الشاشة، مش من أول صف في الجدول المركزي.

الباج اللي اتقفل هنا: ``client_header_central_query`` كان بيدور بـBCLNT لوحده،
فعميل رقمه متكرر بين فرعين كان بيرجّع اسم وعنوان شخص من فرع تاني — حصل فعلاً
مع موظف حط رقم عميل واختار فرع، فطلعله شخص مختلف.

القاعدة اللي الاختبارات دي بتحرسها: الفرع جزء من مفتاح الاستعلام، مش شرط
اختياري في WHERE، ومن غير فرع الاستعلام المركزي مابيتنفّذش خالص.
"""
import pandas as pd
import pytest

import statement_balance

TABLE = "[dbo].[Clients_Cairo]"
CENTRAL_COLS = ["BNAME", "BADRS3", "BADRS4"]
PRIMARY_COLS = ["Bname", "BADRS3", "BADRS4"]
CANCELLED_COLS = ["EBNAME", "EBADRS1", "EBADRS2", "EBADRS3", "EBADRS4"]

# نفس رقم العميل في فرعين، بأسماء وعناوين مختلفة
CENTRAL_ROWS = [
    {"BBR": "01", "BCLNT": "10001", "BNAME": "أحمد علي - فرع 01",
     "BADRS3": "شارع النيل", "BADRS4": "القاهرة"},
    {"BBR": "02", "BCLNT": "10001", "BNAME": "سمير فؤاد - فرع 02",
     "BADRS3": "شارع الهرم", "BADRS4": "الجيزة"},
]


class TwoBranchRead:
    """
    قارئ وهمي بيمثّل الجدول المركزي اللي فيه الرقم في فرعين.

    بيرفض أي استعلام مركزي مفيهوش شرط الفرع، عشان الاختبار يفشل لو حد شال
    الفرع من المفتاح تاني.
    """

    def __init__(self, primary=None, cancelled=None):
        self.primary = primary if primary is not None else pd.DataFrame(columns=PRIMARY_COLS)
        self.cancelled = cancelled if cancelled is not None else pd.DataFrame(columns=CANCELLED_COLS)
        self.calls = []

    def __call__(self, sql, params):
        self.calls.append((sql, dict(params)))
        if "TBL_CancelledClients" in sql:
            # الجدول لسه مااتعملش على سيرفر البنك: المسار القديم هو اللي بيشتغل
            return pd.DataFrame(columns=["has_rows"])
        if "TBL_client_name" in sql:
            assert "BBR = :branch_no" in sql, (
                "الاستعلام المركزي مش بياخد الفرع في المفتاح: " + sql
            )
            branch = str(params.get("branch_no") or "").strip()
            client = str(params.get("client_no") or "").strip()
            rows = [r for r in CENTRAL_ROWS
                    if r["BBR"] == branch and r["BCLNT"] == client]
            return pd.DataFrame(rows[:1], columns=CENTRAL_COLS)
        if "WHERE BCLNT" in sql:
            return self.primary
        if "WHERE EBBR" in sql:
            return self.cancelled
        raise AssertionError(f"استعلام غير متوقع: {sql}")

    def central_calls(self):
        return [c for c in self.calls if "TBL_client_name" in c[0]]


@pytest.fixture(autouse=True)
def _clean_cache():
    statement_balance.clear_client_header_cache()
    yield
    statement_balance.clear_client_header_cache()


def test_the_central_lookup_returns_the_selected_branch_row():
    """الرقم موجود في 01 و02: كل فرع لازم ياخد صفه هو."""
    read = TwoBranchRead()
    first = statement_balance.load_client_header(read, TABLE, "10001", "01")
    statement_balance.clear_client_header_cache()
    second = statement_balance.load_client_header(read, TABLE, "10001", "02")

    assert "أحمد علي - فرع 01" in first
    assert "شارع النيل" in first
    assert "سمير فؤاد - فرع 02" in second
    assert "شارع الهرم" in second
    assert "سمير" not in first, "فرع 01 رجّع اسم فرع تاني"
    assert "أحمد" not in second, "فرع 02 رجّع اسم فرع تاني"


def test_the_branch_is_part_of_the_central_key():
    sql = statement_balance.client_header_central_query()
    assert "BBR = :branch_no" in sql
    assert "BCLNT = :client_no" in sql
    assert sql.index("BBR") < sql.index("BCLNT"), "الفرع الأول زي ترتيب فهرس البحث"

    read = TwoBranchRead()
    statement_balance.load_client_header(read, TABLE, "10001", "02")
    assert read.central_calls(), "الاستعلام المركزي مااتنفذش"
    _sql, params = read.central_calls()[0]
    assert params["branch_no"] == "02"
    assert params["client_no"] == "10001"


def test_without_a_branch_the_central_table_is_never_queried():
    """من غير فرع مفيش مفتاح يميّز الصف، فالمفروض ما نسألش المركزي خالص."""
    read = TwoBranchRead()
    text = statement_balance.load_client_header(read, TABLE, "10001")

    assert read.central_calls() == []
    assert text == statement_balance.NO_CLIENT_HEADER


def test_the_balance_screen_uses_the_same_branch_key():
    """شاشة رصيد العميل بتستخدم نفس الدالة، فبتاخد نفس الإجابة."""
    empty = pd.DataFrame({"BNAME": [None], "PGL": ["101"]})
    read = TwoBranchRead()
    assert statement_balance.client_name(read, TABLE, "10001", "02", empty) == \
        "سمير فؤاد - فرع 02"
    statement_balance.clear_client_header_cache()
    read = TwoBranchRead()
    assert statement_balance.client_name(read, TABLE, "10001", "01", empty) == \
        "أحمد علي - فرع 01"


def test_the_branch_table_fallback_still_answers_when_the_central_row_is_missing():
    """الرقم مش في المركزي بالفرع ده: جدول الفرع هو اللي بيرد."""
    primary = pd.DataFrame([["اسم من جدول الفرع", "شارع أ", "القاهرة"]], columns=PRIMARY_COLS)
    read = TwoBranchRead(primary=primary)
    text = statement_balance.load_client_header(read, TABLE, "77777", "02")
    assert "اسم من جدول الفرع" in text


# ---------------------------------------------------------------------------
# السلوك اللي المستخدم وصفه: فرع أسيوط مايرجّعش غير عميل أسيوط
# ---------------------------------------------------------------------------
TABLE_CAIRO = "[dbo].[TBL_cairo]"
TABLE_ASSYUT = "[dbo].[TBL_assyut]"
CANCELLED_MARKER = statement_balance.CANCELLED_MARKER


class BranchWorld:
    """
    عالم صغير فيه فرعين: جدول مركزي بعمود BBR، جدول حركة لكل فرع، وبيانات
    ملغاة بمفتاح EBBR + EBCLNT. بيرفض أي استعلام مركزي أو ملغى من غير شرط فرع.
    """

    def __init__(self, central=(), primary=None, cancelled=()):
        self.central = list(central)
        self.primary = dict(primary or {})
        self.cancelled = list(cancelled)
        self.calls = []

    def __call__(self, sql, params):
        params = dict(params or {})
        self.calls.append((sql, params))
        branch = str(params.get("branch_no") or "").strip()
        client = str(params.get("client_no") or "").strip()
        if "TBL_CancelledClients" in sql:
            # الجدول لسه مااتعملش على سيرفر البنك: المسار القديم هو اللي بيشتغل
            return pd.DataFrame(columns=["has_rows"])
        if "TBL_client_name" in sql:
            assert "BBR = :branch_no" in sql, "المركزي من غير فرع في المفتاح"
            rows = [r for r in self.central
                    if r["BBR"] == branch and r["BCLNT"] == client]
            return pd.DataFrame(rows[:1], columns=CENTRAL_COLS)
        if "WHERE BCLNT" in sql:
            table = TABLE_ASSYUT if TABLE_ASSYUT in sql else TABLE_CAIRO
            rows = [r for r in self.primary.get(table, []) if r["BCLNT"] == client]
            return pd.DataFrame(rows[:1], columns=PRIMARY_COLS)
        if "WHERE EBBR" in sql:
            assert "EBBR = :branch_no" in sql, "الملغاة من غير فرع في المفتاح"
            rows = [r for r in self.cancelled
                    if r["EBBR"] == branch and r["EBCLNT"] == client]
            return pd.DataFrame(rows[:1], columns=CANCELLED_COLS)
        raise AssertionError(f"استعلام غير متوقع: {sql}")


def test_basic_row_of_the_selected_branch_is_the_one_returned():
    """الحالة ١: العميل موجود في الأساسي في الفرع المختار ← صف الفرع ده."""
    world = BranchWorld(central=[
        {"BBR": "01", "BCLNT": "10001", "BNAME": "عميل القاهرة",
         "BADRS3": "شارع النيل", "BADRS4": "القاهرة"},
        {"BBR": "02", "BCLNT": "10001", "BNAME": "عميل أسيوط",
         "BADRS3": "شارع الجمهورية", "BADRS4": "أسيوط"},
    ])
    text = statement_balance.load_client_header(world, TABLE_ASSYUT, "10001", "02")

    assert "عميل أسيوط" in text and "أسيوط" in text
    assert "عميل القاهرة" not in text and "شارع النيل" not in text


def test_cancelled_row_of_the_selected_branch_is_used_when_basic_is_empty():
    """الحالة ٢: مش في الأساسي، وفيه سجل ملغى لنفس الفرع ← يتعرض معلَّم كملغى."""
    world = BranchWorld(cancelled=[
        {"EBBR": "02", "EBCLNT": "10001", "EBNAME": "عميل أسيوط الملغى",
         "EBADRS1": "", "EBADRS2": "", "EBADRS3": "شارع الجمهورية", "EBADRS4": "أسيوط"},
    ])
    text = statement_balance.load_client_header(world, TABLE_ASSYUT, "10001", "02")

    assert "عميل أسيوط الملغى" in text
    assert CANCELLED_MARKER in text
    assert text != statement_balance.NO_CLIENT_HEADER


def test_a_cancelled_row_from_another_branch_is_never_returned():
    """الحالة ٣: الملغى الوحيد لفرع تاني ← مفيش نتيجة خالص، مش صف الفرع التاني."""
    world = BranchWorld(cancelled=[
        {"EBBR": "01", "EBCLNT": "10001", "EBNAME": "عميل القاهرة الملغى",
         "EBADRS1": "", "EBADRS2": "", "EBADRS3": "شارع النيل", "EBADRS4": "القاهرة"},
    ])
    text = statement_balance.load_client_header(world, TABLE_ASSYUT, "10001", "02")

    assert text == statement_balance.NO_CLIENT_HEADER
    assert "عميل القاهرة الملغى" not in text
    # ولو اتغيّر الفرع لصاحب السجل، بيظهر — يعني الشرط شغال في الاتجاهين
    statement_balance.clear_client_header_cache()
    world2 = BranchWorld(cancelled=[
        {"EBBR": "01", "EBCLNT": "10001", "EBNAME": "عميل القاهرة الملغى",
         "EBADRS1": "", "EBADRS2": "", "EBADRS3": "شارع النيل", "EBADRS4": "القاهرة"},
    ])
    assert "عميل القاهرة الملغى" in statement_balance.load_client_header(
        world2, TABLE_CAIRO, "10001", "01")
