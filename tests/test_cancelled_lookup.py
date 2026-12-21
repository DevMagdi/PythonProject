# -*- coding: utf-8 -*-
"""
جدول الأسماء الملغاة الصغير: المسار الجديد، والرجوع للقديم.

ليه: أعمدة الملغاة في جدول الفرع (EBBR, EBCLNT, EBNAME) نوعها nvarchar(max)،
وSQL Server مابيرفضش أي فهرس عليها (Msg 1919)، فكل بحث فيهم مسح على جدول
الحركات كله — ٥٦ مليون صف في TBL_cairo. المهلة مش بتحل المشكلة دي.

الحل: جدول صغير مفهرس بيتحدث ليلاً. الاختبارات دي بتغطي الحالات اللي الشاشة
بتقابلها فعلاً:
- الجدول موجود وفيه صف للعميل ← الاسم بعلامة الملغاة، ومن غير أي لمس لجدول الفرع.
- الجدول موجود والعميل مش فيه ← «مش ملغي» وخلاص، من غير مسح.
- الجدول لسه مااتعملش (208) أو الحساب مالوش صلاحية (229) أو فاضي ← السلوك القديم
  بالحرف، عشان الشاشة ماتبوظش قبل ما الأدمن يشغّل السكربت.
- مهلة في الجدول الصغير ← مهلة، مش رجوع لمسح ٥٦ مليون صف.
"""
import pandas as pd
import pytest

import statement_balance

TABLE = "[dbo].[Clients_Cairo]"
BRANCH = "1"
CLIENT = "19152"

PRIMARY_COLS = ["Bname", "BADRS3", "BADRS4"]
CANCELLED_COLS = ["EBNAME", "EBADRS1", "EBADRS2", "EBADRS3", "EBADRS4"]

TIMEOUT_TEXT = ("('HY00', '[HY00][Microsoft][ODBC Driver 17 for SQL Server]"
                "Query timeout expired (0) (SQLExecDirectW)')")
MISSING_TABLE_TEXT = ("('42S02', \"[42S02] [Microsoft][ODBC Driver 17 for SQL Server]"
                      "[SQL Server]Invalid object name 'dbo.TBL_CancelledClients'.\")")
NO_PERMISSION_TEXT = ("('42000', \"[42000] [Microsoft][ODBC Driver 17 for SQL Server]"
                      "[SQL Server]The SELECT permission was denied on the object "
                      "'TBL_CancelledClients', database 'FIB', schema 'dbo'.\")")


@pytest.fixture(autouse=True)
def _clean_cache():
    statement_balance.clear_client_header_cache()
    yield
    statement_balance.clear_client_header_cache()


def _empty(columns):
    return pd.DataFrame(columns=columns)


def _values(params, name):
    """قيم عمود المفتاح: الشكل المفرد ``name`` أو شكل الاحتمالات ``name_0..``."""
    if name in params:
        return {str(params[name]).strip()}
    return {str(value).strip() for key, value in params.items()
            if key.startswith(name + "_")}


class World:
    """
    قاعدة بيانات مصغّرة: المركزي، جدول الفرع، جدول الأسماء الملغاة، والقديم.

    ``lookup``: صفوف جدول الأسماء الملغاة. ``lookup_state``: ready / missing /
    denied / timeout / empty (الجدول موجود من غير صفوف). ``old_cancelled``:
    نتيجة استعلام جدول الفرع القديم.
    """

    def __init__(self, central=None, primary=None, lookup=None, lookup_state="ready",
                 old_cancelled=None):
        self.central = _empty(PRIMARY_COLS) if central is None else central
        self.primary = _empty(PRIMARY_COLS) if primary is None else primary
        self.lookup = _empty(CANCELLED_COLS) if lookup is None else lookup
        self.lookup_state = lookup_state
        self.old_cancelled = (_empty(CANCELLED_COLS) if old_cancelled is None
                              else old_cancelled)
        self.calls = []

    def __call__(self, sql, params):
        self.calls.append((sql, dict(params or {})))
        if "TBL_CancelledClients" in sql:
            if self.lookup_state == "missing":
                raise RuntimeError(MISSING_TABLE_TEXT)
            if self.lookup_state == "denied":
                raise RuntimeError(NO_PERMISSION_TEXT)
            if self.lookup_state == "timeout":
                raise RuntimeError(TIMEOUT_TEXT)
            if "has_rows" in sql:
                ready = self.lookup_state != "empty" and len(self.lookup) > 0
                return pd.DataFrame([[1]] if ready else [], columns=["has_rows"])
            return self._filtered(params)
        if "TBL_client_name" in sql:
            return self.central
        if "WHERE BCLNT" in sql:
            return self.primary
        if "WHERE EBBR" in sql:
            return self.old_cancelled
        raise AssertionError(f"استعلام غير متوقع: {sql}")

    def _filtered(self, params):
        """نفس شرط الـWHERE: الفرع ورقم العميل، بأي شكل من أشكال الاحتمالات."""
        if "EBBR" not in getattr(self.lookup, "columns", []):
            return self.lookup
        branches = _values(params, "branch_no")
        clients = _values(params, "client_no")
        rows = [row for _, row in self.lookup.iterrows()
                if str(row.get("EBBR", "")).strip() in branches
                and str(row.get("EBCLNT", "")).strip() in clients]
        return pd.DataFrame(rows, columns=CANCELLED_COLS)

    def sql_for(self, marker):
        return [call[0] for call in self.calls if marker in call[0]]

    def old_cancelled_calls(self):
        """نداءات استعلام جدول الفرع القديم (اللي بيعمل مسح)."""
        return [call[0] for call in self.calls
                if "Clients_Cairo" in call[0] and "EBCLNT" in call[0]]


def _name(world):
    return statement_balance.client_display_name(
        world, TABLE, CLIENT, BRANCH,
        client_variants=statement_balance.client_number_variants(CLIENT),
        branch_variants=statement_balance.branch_number_variants(BRANCH),
    )


def _row(name="سوميه عبد الستار السيد", branch=BRANCH, client=CLIENT):
    return pd.DataFrame([{"EBBR": branch, "EBCLNT": client,
                          "EBNAME": name, "EBADRS1": "٥ شارع الجلاء", "EBADRS2": "",
                          "EBADRS3": "القاهرة", "EBADRS4": "مصر"}],
                        columns=["EBBR", "EBCLNT"] + CANCELLED_COLS)


# ---------------------------------------------------------------------------
# 1) الجدول جاهز
# ---------------------------------------------------------------------------
def test_a_cancelled_client_comes_from_the_lookup_table_with_its_marker():
    world = World(lookup=_row())
    assert _name(world) == "سوميه عبد الستار السيد (حساب ملغي)"
    assert not world.old_cancelled_calls(), "لسه بيسأل جدول الفرع والجدول جاهز"


def test_a_client_that_is_not_in_the_lookup_is_not_cancelled_and_is_not_scanned():
    """
    الجدول جاهز ومفيهوش العميل: الرد نهائي، ومفيش مسح على جدول الفرع.

    ده الفرق اللي بيخلي الشاشة سريعة: الصف اللي مش موجود في الجدول الصغير
    معناه «مش ملغي»، مش «دور في ٥٦ مليون صف».
    """
    world = World(lookup=_row("اسم تاني", client="777"), lookup_state="ready")
    assert _name(world) == statement_balance.CLIENT_UNKNOWN
    assert not world.old_cancelled_calls(), "رجع لمسح جدول الفرع من غير داعي"


def test_the_lookup_query_uses_the_indexed_keys_and_bound_parameters():
    world = World(lookup=_row())
    _name(world)
    sql = world.sql_for("TBL_CancelledClients")[0]
    assert sql.startswith("SELECT TOP 1"), sql
    assert "EBBR" in sql and "EBCLNT" in sql
    assert "DISTINCT" not in sql.upper()
    assert sql.index("EBBR") < sql.index("EBCLNT"), "ترتيب المفتاح = ترتيب الفهرس"
    assert "19152" not in sql, "الرقم لازم يكون parameter مربوط مش نص في الاستعلام"


def test_the_branch_is_part_of_the_lookup_key():
    """عميل بنفس الرقم في فرع تاني مايتعرضش كملغي في الفرع ده."""
    world = World(lookup=_row("اسم فرع تاني", branch="99"))
    _name(world)
    sql = world.sql_for("TBL_CancelledClients")[0]
    assert "EBBR" in sql
    assert BRANCH in _values(world.calls[0][1], "branch_no")


# ---------------------------------------------------------------------------
# 2) الجدول لسه مااتعملش — السلوك القديم بالحرف
# ---------------------------------------------------------------------------
def test_a_missing_lookup_table_falls_back_to_the_branch_table():
    world = World(lookup_state="missing",
                  old_cancelled=_row("سوميه من الجدول القديم"))
    assert _name(world) == "سوميه من الجدول القديم (حساب ملغي)"
    assert world.old_cancelled_calls(), "مفيش رجوع لجدول الفرع"


def test_a_lookup_without_permission_falls_back_to_the_branch_table():
    world = World(lookup_state="denied",
                  old_cancelled=_row("سوميه من الجدول القديم"))
    assert _name(world) == "سوميه من الجدول القديم (حساب ملغي)"
    assert world.old_cancelled_calls()


def test_an_empty_lookup_table_falls_back_to_the_branch_table():
    """الجدول اتعمل بس التحديث الليلي لسه ماشي: مانقولش «مش ملغي» بالغلط."""
    world = World(lookup_state="empty", old_cancelled=_row("سوميه من الجدول القديم"))
    assert _name(world) == "سوميه من الجدول القديم (حساب ملغي)"
    assert world.old_cancelled_calls()


def test_the_old_query_is_unchanged_so_the_deploy_scripts_still_match_it():
    """استعلام الرجوع هو نفسه اللي سكربت الفهرس وسكربت التشخيص بيوصفوه."""
    query = statement_balance.client_header_cancelled_query("dbo.TBL_cairo")
    assert "EBBR = :branch_no" in query
    assert "EBCLNT = :client_no" in query
    assert "DISTINCT" not in query.upper()


# ---------------------------------------------------------------------------
# 3) مهلة في الجدول الصغير: مهلة، مش مسح
# ---------------------------------------------------------------------------
def test_a_timeout_in_the_lookup_is_reported_and_does_not_start_a_scan():
    world = World(lookup_state="timeout")
    assert _name(world) == statement_balance.CLIENT_NAME_TIMEOUT
    assert not world.old_cancelled_calls(), "بعد المهلة راح يعمل مسح على جدول الفرع"


def test_a_timeout_in_the_lookup_names_the_lookup_step():
    steps = []
    world = World(lookup_state="timeout")
    statement_balance.client_display_name(world, TABLE, CLIENT, BRANCH,
                                          on_timeout=steps.append)
    assert steps == ["cancelled_lookup"]


# ---------------------------------------------------------------------------
# 4) الحالات التانية زي ما هي
# ---------------------------------------------------------------------------
def test_the_central_master_data_still_wins_over_the_lookup():
    central = pd.DataFrame([{"BNAME": "جلال سعد حسن شعبان", "BADRS3": "شارع النيل",
                             "BADRS4": "القاهرة"}], columns=["BNAME", "BADRS3", "BADRS4"])
    world = World(central=central, lookup=_row())
    assert _name(world) == "جلال سعد حسن شعبان"
    assert not world.sql_for("TBL_CancelledClients"), "الجدول الصغير اتقرا من غير داعي"


def test_a_real_error_that_is_not_about_the_lookup_still_raises():
    """خطأ مش من الجدول الصغير (اسم جدول الفرع غلط) مايتغطاش على إنه «مش جاهز»."""
    class Boom(World):
        def __call__(self, sql, params):
            self.calls.append((sql, dict(params or {})))
            if "TBL_CancelledClients" in sql:
                raise ValueError("اسم جدول غلط")
            if "TBL_client_name" in sql or "WHERE BCLNT" in sql:
                return _empty(PRIMARY_COLS)
            raise AssertionError(sql)

    with pytest.raises(ValueError):
        _name(Boom())


# ---------------------------------------------------------------------------
# 5) تفاصيل اتفاق الطرفين
# ---------------------------------------------------------------------------
def test_the_key_is_trimmed_before_it_is_bound():
    """
    الطرفين يتفقوا على شكل المفتاح: الجدول بيخزن المفتاح مقصوص، فالبحث لازم
    يبعت مقصوص — وإلا رقم مكتوب بمسافة مايلاقيش صفه.
    """
    params = statement_balance.client_header_params(" 000010 ", " 01 ")
    assert set(params.values()) == {"000010", "01"}


def test_numbers_keep_their_type_so_old_callers_are_unaffected():
    assert statement_balance.client_header_params(19152, "1")["client_no"] == 19152


def test_a_lock_timeout_counts_as_a_timeout():
    """1222 (مهلة قفل) مش خطأ حقيقي: الشاشة تقول «مهلة» مش «غير مسجل»."""
    assert statement_balance._is_query_timeout(
        RuntimeError("(1222) Lock request time out period exceeded."))
    assert not statement_balance._is_query_timeout(
        RuntimeError("Invalid object name 'dbo.TBL_CancelledClients'."))


def test_a_missing_branch_table_still_asks_the_lookup():
    """
    من غير جدول فرع معروف، خطوة الملغاة بتشتغل على الجدول الصغير — مفتاحها
    الفرع ورقم العميل، مش محتاجة اسم الجدول.
    """
    world = World(lookup=_row())
    assert statement_balance.client_display_name(world, None, CLIENT, BRANCH) == \
        "سوميه عبد الستار السيد (حساب ملغي)"
    assert not world.old_cancelled_calls()
