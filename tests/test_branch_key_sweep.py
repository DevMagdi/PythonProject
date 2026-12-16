# -*- coding: utf-8 -*-
"""
الفرع جزء من المفتاح في التلات شاشات اللي كانوا بيسألوا برقم العميل لوحده.

كل اختبار بياخد نص الاستعلام الحقيقي من الكود (مش نسخة مكتوبة هنا)، وبيشغّله
على جدول فيه نفس رقم العميل في فرعين، ويتأكد إن اللي راجع صفوف الفرع المختار
بس. لو حد شال عمود الفرع من الشرط، الاختبار بيفشل (عدد الباراميترز مش هيطابق،
والنتيجة هتبقى صفوف الفرعين).
"""
import ast
import io
import os
import sqlite3

import screen_queries

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STOPPED = os.path.join(ROOT, "gui", "pages", "stopped_cheques.py")
CONTRIB = os.path.join(ROOT, "gui", "pages", "contributing_clients.py")


def _sql_strings(path, *must_contain):
    with io.open(path, encoding="utf-8") as handle:
        tree = ast.parse(handle.read())
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if all(part in node.value for part in must_contain):
                found.append(node.value)
    return found


def _one(path, *must_contain):
    found = _sql_strings(path, *must_contain)
    assert len(found) == 1, f"متوقع استعلام واحد فيه {must_contain} في {path}، لقيت {len(found)}"
    return found[0]


def _clean(sql):
    """نفس الاستعلام على SQLite: نشيل اسم السكيما والأقواس المربعة."""
    return sql.replace("[dbo].", "").replace("[", "").replace("]", "")


def _run(schema, insert, rows, sql, params):
    con = sqlite3.connect(":memory:")
    con.executescript(schema)
    con.executemany(insert, rows)
    return con.execute(_clean(sql), params).fetchall()


# ---------------------------------------------------------------------------
# ١) الشيكات الموقوفة — TBL_cheques مشترك، ورقم العميل بيتكرر
# ---------------------------------------------------------------------------
def test_stopped_cheques_only_returns_the_selected_branch():
    sql = _one(STOPPED, "TBL_cheques", "BCLNT_Idx")
    assert sql.count("?") == 2, "المفروض مفتاحين: رقم العميل ورقم الفرع"
    assert "MBR_Idx" in sql, "عمود الفرع مش في الشرط — نفس اللي الشاشة التوأم بتستخدمه"

    rows = [
        ("CHQ-CAIRO", "2026-01-01", "2026-02-01", "1", "10001", "01"),
        ("CHQ-ASSIUT", "2026-03-03", "2026-04-03", "2", "10001", "02"),
    ]
    got = _run(
        "CREATE TABLE TBL_cheques (BCHNO TEXT, BDAT TEXT, BDAT1 TEXT, BCOD TEXT,"
        " BCLNT_Idx TEXT, MBR_Idx TEXT)",
        "INSERT INTO TBL_cheques VALUES (?,?,?,?,?,?)",
        rows, sql, ("10001", "02"),
    )
    assert [row[0] for row in got] == ["CHQ-ASSIUT"]


# ---------------------------------------------------------------------------
# ٢) عملاء مساهمين — التفاصيل لازم تفضل في نفس الفرع اللي في الكارت
# ---------------------------------------------------------------------------
def test_contributing_client_details_only_return_the_selected_branch():
    sql = _one(CONTRIB, "TBL_contributng_clients", "WHERE HCODL")
    assert sql.count("?") == 2, "المفروض مفتاحين: الكود والفرع"
    assert "HBRD" in sql, "عمود الفرع مش في الشرط"

    rows = [
        ("2026-01-01", "1", "100", "1", "100", "01", "5001"),
        ("2026-02-02", "2", "200", "2", "200", "02", "5001"),
    ]
    got = _run(
        "CREATE TABLE TBL_contributng_clients (Hdat TEXT, Hshrp TEXT, HAMTPR TEXT,"
        " HSHRD TEXT, HAMTDR TEXT, HBRD TEXT, HCODL TEXT)",
        "INSERT INTO TBL_contributng_clients VALUES (?,?,?,?,?,?,?)",
        rows, sql, ("5001", "02"),
    )
    assert [row[5] for row in got] == ["02"]


def test_the_contributing_list_carries_the_branch_to_the_card():
    """الكارت لازم يبقى معاه فرع الصف، وإلا التفاصيل هتسأل بالكود لوحده."""
    sql = _one(CONTRIB, "SELECT DISTINCT HNAME, HCODL")
    assert "HBRD" in sql, "قايمة النتائج مش بترجّع عمود الفرع"


# ---------------------------------------------------------------------------
# ٣) التوظيف المحلي — نفس الجدول بيتسأل في مكانين تانيين بـIBR + ICLNT
# ---------------------------------------------------------------------------
def test_local_recruitment_only_returns_the_selected_branch():
    sql, params = screen_queries.local_recruitment_rows("10001", "10001", "02")
    assert "IBR = :branch" in sql
    assert params["branch"] == "02"

    rows = [
        ("1", "1", "001", "1", "10", "20", "30", "40", "10001", "01"),
        ("2", "2", "001", "2", "11", "21", "31", "41", "10001", "02"),
    ]
    got = _run(
        "CREATE TABLE tbl_localrecruitmentprocesses (IGL TEXT, ISUB TEXT, ICUR TEXT,"
        " ICOD TEXT, IAMT17 TEXT, IAMT19 TEXT, IAMT20 TEXT, IAMT21 TEXT,"
        " iclnt TEXT, IBR TEXT)",
        "INSERT INTO tbl_localrecruitmentprocesses VALUES (?,?,?,?,?,?,?,?,?,?)",
        rows, sql, params,
    )
    assert [row[0] for row in got] == ["2"]
