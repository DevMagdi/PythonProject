# -*- coding: utf-8 -*-
"""
SQL Server نفسه بيقبل صيغة الاستعلامات بعد السقف.

الاختبارات الساكنة بتتأكد إن النص لسه بيبدأ بـSELECT. ده مابيثبتش إن SQL Server
بيقبله. هنا بننفّذ كل استعلام بعد `capped()` على قاعدة الاختبار، وبنقبل أي خطأ
غير خطأ صيغة: «invalid object name» أو عمود مش موجود معناه إن الصيغة اتقرت
والاستعلام وصل لمرحلة التحقق من الأسماء — وده اللي بيهمنا.

بيتخطى لو مفيش `FGS_SQLSERVER_DSN` (يعني على أي جهاز من غير SQL Server).
"""
import glob
import os
import re

import pytest

import gui.query_cap as cap

DSN = os.environ.get("FGS_SQLSERVER_DSN", "").strip()

# أخطاء الصيغة/التحليل في SQL Server: الاستعلام نفسه مكسور
PARSE_ERROR_NUMBERS = {
    102,   # Incorrect syntax near ...
    103,   # identifier too long
    105,   # unclosed quotation mark
    156,   # Incorrect syntax near the keyword
    170,   # Incorrect syntax near ...
    319,   # Incorrect syntax near the keyword 'with'
    8120,  # column invalid in select list
    8124,  # multiple columns specified
    8155,  # no column name was specified
}

SQL_START = re.compile(r"^\s*(select|with)\s", re.IGNORECASE)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _sql_strings():
    import ast
    import io

    found = []
    for path in sorted(glob.glob(os.path.join(ROOT, "gui", "pages", "*.py"))):
        with io.open(path, encoding="utf-8") as handle:
            tree = ast.parse(handle.read())
        inside_fstring = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.JoinedStr):
                for piece in node.values:
                    inside_fstring.add(id(piece))
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                if id(node) in inside_fstring:
                    continue      # جزء من f-string: بيتجمع كامل تحت
                if SQL_START.match(node.value or ""):
                    found.append((os.path.basename(path), node.lineno, node.value))
            elif isinstance(node, ast.JoinedStr):
                # f-string: بنركّب الأجزاء الثابتة ونحط بدل القيم المتغيّرة علامة
                # صالحة في SQL. من غير كده بناخد جزء ناقص (زي "SELECT ") ونحاكم
                # صيغة مش موجودة أصلاً.
                parts = []
                for piece in node.values:
                    if isinstance(piece, ast.Constant) and isinstance(piece.value, str):
                        parts.append(piece.value)
                    else:
                        parts.append("X")
                rebuilt = "".join(parts)
                if SQL_START.match(rebuilt):
                    found.append((os.path.basename(path), node.lineno, rebuilt))
    return found


QUERIES = _sql_strings()


def error_number(exc):
    """رقم خطأ SQL Server من رسالة pyodbc، أو None."""
    message = str(getattr(exc, "orig", exc))
    match = re.search(r"\((\d+)\)", message)
    return int(match.group(1)) if match else None


@pytest.fixture(scope="module")
def engine():
    if not DSN:
        pytest.skip("محتاج SQL Server حقيقي: اضبط FGS_SQLSERVER_DSN (بيتظبط في CI)")
    from sqlalchemy import create_engine

    eng = create_engine(DSN, future=True)
    try:
        yield eng
    finally:
        eng.dispose()


def test_there_are_queries_to_execute():
    assert len(QUERIES) > 20


@pytest.mark.parametrize("name,line,sql", QUERIES, ids=[f"{n}:{l}" for n, l, _ in QUERIES])
def test_sql_server_accepts_the_capped_syntax(engine, name, line, sql):
    capped_sql, _did_cap = cap.capped(sql)
    from sqlalchemy import text

    try:
        with engine.connect() as conn:
            conn.execute(text(capped_sql))
            conn.rollback()
    except Exception as exc:      # noqa: BLE001 - أي خطأ غير خطأ صيغة مقبول
        number = error_number(exc)
        assert number not in PARSE_ERROR_NUMBERS, (
            f"{name}:{line} SQL Server رفض صيغة الاستعلام بعد السقف "
            f"(خطأ {number}): {exc}"
        )
