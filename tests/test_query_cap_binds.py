# -*- coding: utf-8 -*-
"""
السقف مايضيّعش الـnamed binds.

الباج اللي الملف ده بيمنعه: `query_cap.read_sql` كان بيعمل `str(sql)` عشان يحط
`TOP`، فبيحوّل الـ`TextClause` لنص عادي. pandas بتنفّذ النص العادي بـ
`exec_driver_sql`، وpyodbc مابيعرفش غير `?`، فالأسماء اللي زي `:client_no`
بتضيع والـdict بيتحول لـparameter واحد:

    pyodbc.ProgrammingError: The SQL contains 0 parameter markers,
    but 1 parameters were supplied

**ليه تشغيل SQLite لوحده مايمسكش الباج:** sqlite3 بيقبل `:name` زي ما هي، فنفس
الكود الغلط بينجح عليه ويرجّع صفوف صح. يعني اختبار SQLite خالص بيعدّي على الكود
المكسور. عشان كده الحاجز هنا (`_guard_exec_driver_sql`) بيرفض أي SQL نصي جاي
مع parameters، بنفس رسالة pyodbc، ومتثبت على كونكشن SQLAlchemy حقيقي — ودي
نفس النقطة اللي pandas بتقرر عندها (نص ⇒ `exec_driver_sql`، clause ⇒ `execute`).
"""
import ast
import collections.abc
import pathlib
import re
import subprocess

import pandas as pd
import pytest
import sqlalchemy as sa
from sqlalchemy import text

import gui.query_cap as cap

MARKER_ERROR = "The SQL contains 0 parameter markers, but 1 parameters were supplied"


class PyodbcProgrammingError(Exception):
    """نفس شكل خطأ pyodbc، عشان الرسالة تفضل مفهومة لو الاختبار وقع."""


def _guard_exec_driver_sql(real, monkeypatch):
    """
    يخلي `exec_driver_sql` ترفض النص + parameters، زي pyodbc بالظبط.

    بنلف الدالة على نفس الكونكشن الحقيقي مش على غلاف، لأن pandas بتتحقق من نوع
    الكونكشن (Engine/Connection) وبتتعامل مع أي حاجة تانية كـDBAPI عادي.
    """
    original = real.exec_driver_sql   # قبل اللف، وإلا النداء بيرجع لنفسه

    def guarded(statement, *args, **kwargs):
        # pyodbc بيعدّ العلامات `?` بس. لو اللي جاي dict فمعناها أسماء،
        # وبيشوف صفر علامات ⇒ بيرمي الخطأ ده. الـtuple بيفضل شغال عادي.
        for value in list(args) + list(kwargs.values()):
            if isinstance(value, collections.abc.Mapping):
                raise PyodbcProgrammingError(MARKER_ERROR)
        return original(statement, *args, **kwargs)

    monkeypatch.setattr(real, "exec_driver_sql", guarded)
    return real


@pytest.fixture()
def con(monkeypatch):
    engine = sa.create_engine("sqlite://")
    with engine.begin() as setup:
        setup.execute(text("CREATE TABLE TBL_ACC (client_no TEXT, curr_code TEXT, namt INTEGER)"))
        setup.execute(text("INSERT INTO TBL_ACC VALUES ('3', '0', 100), ('3', '1', 250), ('4', '0', 999)"))
    with engine.connect() as real:
        yield _guard_exec_driver_sql(real, monkeypatch)


# ---------------------------------------------------------------- الحاجز نفسه

def test_the_guard_really_rejects_a_plain_string_with_parameters(con):
    """لو الحاجز مابيرفضش، الاختبارات اللي بعده مابتثبتش حاجة."""
    with pytest.raises(PyodbcProgrammingError) as error:
        con.exec_driver_sql("SELECT * FROM TBL_ACC WHERE client_no = :client_no", {"client_no": "3"})
    assert MARKER_ERROR in str(error.value)
    # والـqmark بالtuple بيفضل مسموح، زي pyodbc
    assert con.exec_driver_sql("SELECT namt FROM TBL_ACC WHERE client_no = ?", ("3",)).fetchall()


def test_the_guard_is_the_pyodbc_boundary_not_the_sqlite_one(con):
    """
    الحاجز بيقيس اللي بيوصل للـdriver، مش SQLite.

    نفس النص بالظبط بيتنفذ عادي لو راح لـSQLite كـDBAPI — عشان كده لازم نمنع
    المسار النصي عند حدود الـdriver، مش نتكل على المحرك.
    """
    raw = sa.create_engine("sqlite://").raw_connection()
    try:
        raw.execute("SELECT 1 WHERE 1 = :one", {"one": 1}).fetchall()
    finally:
        raw.close()


# ------------------------------------------------- المسار المتسقّف (الباج)

def test_a_capped_query_reaches_the_driver_as_a_bound_clause(con):
    """
    ده الاختبار اللي بيمسك الباج.

    الاستعلام بيتسقّف (TOP) فمابيتنفذش على SQLite، بس طريقة الفشل هي الدليل:
    لو راح للـdriver كنص + dict، الحاجز بيرمي خطأ العلامات (اللي pyodbc بيرميه
    على ويندوز). لو راح كـclause، SQLAlchemy بيربط `:client_no` ويحط `'3'` في
    النص، والفشل يبقى خطأ صياغة في TOP — وده اللي بنتأكد منه.
    """
    stmt = text("SELECT namt FROM TBL_ACC WHERE client_no = :client_no")
    with pytest.raises(Exception) as error:
        cap.read_sql(stmt, con, params={"client_no": "3"})
    assert not isinstance(error.value, PyodbcProgrammingError), str(error.value)
    message = str(error.value)
    assert "TOP (5001)" in message.upper()
    assert ":client_no" not in message          # الـbind اتحل، مش اتساب كاسم
    assert "'3'" in message                     # والقيمة وصلت للـSQL


def test_the_statement_handed_to_pandas_is_still_a_clause(con, monkeypatch):
    """نوع اللي بيوصل لـpandas: لازم يفضل TextClause، والـbind يفضل باسمه."""
    seen = {}
    real_read_sql = pd.read_sql

    def spy(statement, connection, *args, **kwargs):
        seen["statement"] = statement
        seen["params"] = kwargs.get("params")
        return real_read_sql(statement, connection, *args, **kwargs)

    monkeypatch.setattr(cap.pd, "read_sql", spy)
    with pytest.raises(Exception):
        cap.read_sql(text("SELECT namt FROM TBL_ACC WHERE client_no = :client_no"), con,
                     params={"client_no": "3"})
    statement = seen["statement"]
    assert isinstance(statement, sa.sql.elements.TextClause), type(statement)
    assert "TOP (5001)" in str(statement).upper()
    assert ":client_no" in str(statement)       # الاسم عاش، مش بقى قيمة مدموجة
    assert seen["params"] == {"client_no": "3"}


def test_the_cap_still_caps_rows_and_still_reports_more(monkeypatch):
    """
    الإصلاح مايعطّلش السقف: TOP بيتحط، والزيادة بتتقص، والشاشة بتعرف إن فيه أكتر.
    """
    big = pd.DataFrame({"namt": range(cap.CAP_ROWS + 2)})
    monkeypatch.setattr(cap.pd, "read_sql", lambda *a, **k: big)
    seen = {}

    def spy(statement, connection, *args, **kwargs):
        seen["statement"] = statement
        return big

    monkeypatch.setattr(cap.pd, "read_sql", spy)
    frame = cap.read_sql(text("SELECT namt FROM TBL_ACC WHERE client_no = :client_no"), object(),
                         params={"client_no": "3"})
    assert "TOP (%d)" % (cap.CAP_ROWS + 1) in str(seen["statement"]).upper()
    assert len(frame) == cap.CAP_ROWS
    assert cap.LAST_RESULT_MORE["did_cap"] is True
    assert cap.LAST_RESULT_MORE["more"] is True


# ------------------------------------- مسارات مابنلمسهاش (TOP / DISTINCT / UNION)

def test_sql_that_already_has_top_is_left_untouched(con, monkeypatch):
    """لو الاستعلام فيه TOP أصلاً، الـclause بيعدّي زي ما هو — بنفس الكائن."""
    stmt = text("SELECT TOP (10) namt FROM TBL_ACC WHERE client_no = :client_no")
    seen = {}

    def spy(statement, connection, *args, **kwargs):
        seen["statement"] = statement
        seen["params"] = kwargs.get("params")
        return pd.DataFrame()

    monkeypatch.setattr(cap.pd, "read_sql", spy)
    cap.read_sql(stmt, con, params={"client_no": "3"})
    assert seen["params"] == {"client_no": "3"}
    assert seen["statement"] is stmt


def test_sql_with_union_runs_for_real_with_named_binds(con):
    """UNION مابيتسقّفش، فبيتنفذ فعلاً على SQLite والـbind لازم يشتغل."""
    stmt = text(
        "SELECT namt FROM TBL_ACC WHERE client_no = :client_no "
        "UNION SELECT namt FROM TBL_ACC WHERE client_no = :other"
    )
    frame = cap.read_sql(stmt, con, params={"client_no": "3", "other": "4"})
    assert sorted(frame["namt"].tolist()) == [100, 250, 999]


def test_a_clause_with_named_binds_still_returns_the_right_rows(con):
    """DISTINCT مابيتسقّفش: تنفيذ حقيقي، صفوف صح، صفوف مكررة متشالة."""
    stmt = text("SELECT DISTINCT namt FROM TBL_ACC WHERE client_no = :client_no")
    frame = cap.read_sql(stmt, con, params={"client_no": "3"})
    assert sorted(frame["namt"].tolist()) == [100, 250]


def test_a_qmark_string_with_params_still_works(con):
    """
    اللي بينادي بنص و`?` (زي total_liabilities_inquiry) مايتغيرش سلوكه:
    الاستعلام مش بيتسقّف هنا (DISTINCT)، والـtuple بيفضل tuple.
    """
    frame = cap.read_sql("SELECT DISTINCT namt FROM TBL_ACC WHERE client_no = ?", con, params=("3",))
    assert sorted(frame["namt"].tolist()) == [100, 250]


# ------------------------------------- حارس على كل الـcall sites (مش شاشة شاشة)

_NAMED_BIND = re.compile(r"(?<![:\w]):[A-Za-z_]\w*")


def _tracked_python_files():
    root = pathlib.Path(__file__).resolve().parents[1]
    try:
        listed = subprocess.run(["git", "ls-files", "*.py"], cwd=root, capture_output=True,
                                text=True, check=True).stdout.split()
    except (OSError, subprocess.CalledProcessError):
        listed = [str(p.relative_to(root)) for p in root.rglob("*.py")]
    return root, listed


def _query_cap_calls(tree):
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Attribute) and func.attr == "read_sql":
            receiver = ast.unparse(func.value)
            if "query_cap" not in receiver:
                continue
        elif isinstance(func, ast.Name) and func.id == "read_sql":
            receiver = "read_sql"
        else:
            continue
        yield node


def test_no_call_site_passes_named_binds_in_a_plain_string():
    """
    حارس: أي شاشة جديدة بتدي `query_cap.read_sql` نص عادي فيه `:name` ومعاه
    params هتقع هنا. الصيغة دي بتضيع على pyodbc، وكانت بتضرب 58 شاشة.

    مسموح: `text(...)` (أي شكل)، ونص فيه `?` مع sequence — دي صيغة qmark صحيحة.
    """
    root, files = _tracked_python_files()
    offenders = []
    checked = 0
    for relative in files:
        path = root / relative
        try:
            source = path.read_text(encoding="utf-8")
            tree = ast.parse(source)
        except (OSError, SyntaxError, UnicodeDecodeError):
            continue
        for node in _query_cap_calls(tree):
            if not node.args:
                continue
            first = node.args[0]
            literal = None
            if isinstance(first, ast.Constant) and isinstance(first.value, str):
                literal = first.value
            elif isinstance(first, ast.JoinedStr):
                literal = "".join(
                    part.value for part in first.values
                    if isinstance(part, ast.Constant) and isinstance(part.value, str)
                )
            if literal is None:
                continue
            checked += 1
            has_params = any(k.arg == "params" for k in node.keywords) or len(node.args) > 2
            if not has_params:
                continue
            if _NAMED_BIND.search(literal) and "?" not in literal:
                offenders.append(f"{relative}:{node.lineno}: {literal.strip()[:70]}")
    assert checked >= 8, f"الحارس مالقاش الاستدعاءات المتوقعة (شاف {checked})"
    assert not offenders, "نص عادي فيه :named binds ومعاه params — استخدم text(...):\n" + "\n".join(offenders)
