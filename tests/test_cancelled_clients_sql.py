# -*- coding: utf-8 -*-
"""
جدول الأسماء الملغاة على SQL Server حقيقي — السكربت نفسه، مش محاكاة له.

بيتشغّل بس لما ``FGS_SQLSERVER_DSN`` يكون متظبط (زي tests/test_sqlserver_concurrency.py).
الـ CI بيظبطه على service container (وظيفة ``sqlserver`` في
``.github/workflows/tests.yml``)، ومن غيره الاختبار بيتخطى بسببه المكتوب.

اللي بيتثبت هنا، بالسكربت اللي هيتبعت للبنك بالحرف:
1. السكربت بيتنفذ على قاعدة فيها جداول فروع بأعمدة nvarchar(max) — يعني على
   الحالة اللي كسرت الشاشة أصلًا (Msg 1919).
2. الاسم الأحدث لكل عميل (أكبر SYS_ID) هو اللي بيفوز.
3. المفتاح بيتخزن مقصوص من المسافات، والبحث برقم فيه مسافات بيلاقيه.
4. الصفوف اللي EBCLNT أو EBNAME فيها فاضي/فاضي-مسافات مش بتدخل.
5. كل جداول الفروع بتتقرا: عميل ملغي في فرع تاني بيوصل للجدول (وده اللي كان
   بيضيع لما السكربت كان بيقرا TBL_cairo لوحده).
6. التحديث التاني بيدّي نفس النتيجة (idempotent).
7. مسح رجع صفر صف بيفشل والجدول القديم بيفضل زي ما هو.
8. القراءة من الكود نفسه (``statement_balance``) بترجّع الاسم بالعلامة.

كل الأسماء في السكربتات هنا ثابتة ومكتوبة بنصها (مفيش f-string في SQL) عشان
حارس الحقن في tests/test_sql_injection_sweep.py يفضل شغال على الملف ده كمان.
الجداول اللي بينشئها الاختبار كلها TBL_cancel_test_* وبتتشال في الآخر.
"""
import os
import pathlib

import pytest

DSN = os.environ.get("FGS_SQLSERVER_DSN", "").strip()

pytestmark = pytest.mark.skipif(
    not DSN,
    reason=(
        "محتاج SQL Server حقيقي: اضبط FGS_SQLSERVER_DSN. "
        "الـ CI بيشغّله على service container في وظيفة sqlserver."
    ),
)

ROOT = pathlib.Path(__file__).parents[1]
SCRIPT = ROOT / "deploy" / "sql" / "create_cancelled_clients_lookup.sql"

TABLE_A = "TBL_cancel_test_a"      # فرع 01
TABLE_B = "TBL_cancel_test_b"      # فرع 02

# نفس شكل جدول الحركة على السيرفر: أعمدة الملغاة nvarchar(max) وSYS_ID اللي
# بيزيد مع كل صف. أعمدة الأساسية (BCLNT/Bname) موجودة عشان مسار البحث العادي
# يشتغل، ومسيبينها فاضية عشان البحث يوصل لخطوة الملغاة.
CREATE_TABLE_A = (
    "CREATE TABLE dbo.TBL_cancel_test_a ("
    "NCLNT NVARCHAR(50) NULL, "
    "BCLNT NVARCHAR(50) NULL, Bname NVARCHAR(200) NULL, "
    "BADRS3 NVARCHAR(200) NULL, BADRS4 NVARCHAR(200) NULL, "
    "EBBR NVARCHAR(MAX) NULL, EBCLNT NVARCHAR(MAX) NULL, EBNAME NVARCHAR(MAX) NULL, "
    "EBADRS1 NVARCHAR(MAX) NULL, EBADRS2 NVARCHAR(MAX) NULL, "
    "EBADRS3 NVARCHAR(MAX) NULL, EBADRS4 NVARCHAR(MAX) NULL, "
    "SYS_ID INT IDENTITY(1,1) NOT NULL)"
)
CREATE_TABLE_B = CREATE_TABLE_A.replace("TBL_cancel_test_a", "TBL_cancel_test_b")

DROP_ALL = (
    "IF OBJECT_ID('dbo.usp_RefreshCancelledClients', 'P') IS NOT NULL DROP PROCEDURE dbo.usp_RefreshCancelledClients",
    "IF OBJECT_ID('dbo.TBL_CancelledClients', 'U') IS NOT NULL DROP TABLE dbo.TBL_CancelledClients",
    "IF OBJECT_ID('dbo.TBL_CancelledClients_Stage', 'U') IS NOT NULL DROP TABLE dbo.TBL_CancelledClients_Stage",
    "IF OBJECT_ID('dbo.TBL_cancel_test_a', 'U') IS NOT NULL DROP TABLE dbo.TBL_cancel_test_a",
    "IF OBJECT_ID('dbo.TBL_cancel_test_b', 'U') IS NOT NULL DROP TABLE dbo.TBL_cancel_test_b",
)

CREATE_CLIENT_NAME = (
    "IF OBJECT_ID('dbo.TBL_client_name', 'U') IS NULL "
    "CREATE TABLE dbo.TBL_client_name ("
    "BBR NVARCHAR(20) NULL, BCLNT NVARCHAR(50) NULL, BNAME NVARCHAR(200) NULL, "
    "BADRS3 NVARCHAR(200) NULL, BADRS4 NVARCHAR(200) NULL)"
)
CREATE_BRANCHES = (
    "IF OBJECT_ID('dbo.TBL_Branches', 'U') IS NULL "
    "CREATE TABLE dbo.TBL_Branches (BranchCode NVARCHAR(20) NULL, TableName NVARCHAR(128) NULL)"
)

# الصفوف: (الفرع، رقم العميل، الاسم) — الأحدث هو اللي SYS_ID بتاعه أكبر.
ROWS_A = (
    ("01", "000010", "اسم قديم"),
    ("01", "000010", "اسم جديد"),
    ("01", " 000011 ", "اسم بمسافات"),
    ("01", "", "بدون رقم"),
    ("01", "   ", "رقم مسافات"),
    ("01", "000012", ""),
)
ROWS_B = (("02", "000010", "اسم فرع تاني"),)


def _batches(text):
    """يقسّم السكربت على أسطر GO — زي sqlcmd بالظبط."""
    batches, current = [], []
    for line in text.splitlines():
        if line.strip().upper() == "GO":
            if current:
                batches.append("\n".join(current))
                current = []
        else:
            current.append(line)
    if current:
        batches.append("\n".join(current))
    return [batch for batch in batches if batch.strip()]


@pytest.fixture(scope="module")
def engine():
    from sqlalchemy import create_engine, text

    eng = create_engine(DSN, future=True)
    with eng.connect() as conn:
        conn.execute(text("SELECT 1"))
    yield eng
    eng.dispose()


@pytest.fixture
def world(engine):
    """
    قاعدة مصغّرة: جدولين فروع + TBL_Branches + TBL_client_name فاضي، والسكربت
    اتنفذ على الجداول دي. كل حاجة بتتشال في الآخر.
    """
    from sqlalchemy import text

    created_branches = False
    created_client_name = False

    def run(statement, params=None):
        with engine.begin() as conn:
            if params is None:
                conn.exec_driver_sql(statement)
            else:
                conn.exec_driver_sql(statement, params)

    with engine.begin() as conn:
        for statement in DROP_ALL:
            conn.exec_driver_sql(statement)
        if conn.exec_driver_sql("SELECT OBJECT_ID('dbo.TBL_Branches', 'U')").scalar() is None:
            conn.exec_driver_sql(CREATE_BRANCHES)
            created_branches = True
        if conn.exec_driver_sql("SELECT OBJECT_ID('dbo.TBL_client_name', 'U')").scalar() is None:
            conn.exec_driver_sql(CREATE_CLIENT_NAME)
            created_client_name = True

        conn.exec_driver_sql(CREATE_TABLE_A)
        conn.exec_driver_sql(CREATE_TABLE_B)
        conn.exec_driver_sql(
            "INSERT INTO dbo.TBL_Branches (BranchCode, TableName) VALUES (?, ?), (?, ?)",
            ("01", TABLE_A, "02", TABLE_B))

        insert_a = ("INSERT INTO dbo.TBL_cancel_test_a (EBBR, EBCLNT, EBNAME) "
                    "VALUES (?, ?, ?)")
        for branch, client, name in ROWS_A:
            conn.exec_driver_sql(insert_a, (branch, client, name))
        conn.exec_driver_sql(
            "INSERT INTO dbo.TBL_cancel_test_b (EBBR, EBCLNT, EBNAME) VALUES (?, ?, ?)",
            ROWS_B[0])

    # السكربت نفسه، batch ورا batch زي ما sqlcmd بيشغّله
    for batch in _batches(SCRIPT.read_text(encoding="utf-8")):
        run(batch)

    yield {"run": run, "engine": engine}

    with engine.begin() as conn:
        for statement in DROP_ALL:
            conn.exec_driver_sql(statement)
        conn.exec_driver_sql("DELETE FROM dbo.TBL_Branches WHERE TableName IN (?, ?)",
                             (TABLE_A, TABLE_B))
        if created_branches:
            conn.exec_driver_sql("IF OBJECT_ID('dbo.TBL_Branches', 'U') IS NOT NULL "
                                 "DROP TABLE dbo.TBL_Branches")
        if created_client_name:
            conn.exec_driver_sql("IF OBJECT_ID('dbo.TBL_client_name', 'U') IS NOT NULL "
                                 "DROP TABLE dbo.TBL_client_name")


def _refresh(world):
    world["run"]("EXEC dbo.usp_RefreshCancelledClients;")


def _names(world):
    from sqlalchemy import text

    with world["engine"].connect() as conn:
        rows = conn.execute(text(
            "SELECT EBBR, EBCLNT, EBNAME FROM dbo.TBL_CancelledClients "
            "ORDER BY EBBR, EBCLNT")).all()
    return {(row[0], row[1]): row[2] for row in rows}


def _app_name(world, table, client, branch):
    import pandas as pd
    from sqlalchemy import text

    import statement_balance

    statement_balance.clear_client_header_cache()

    def read(sql, params):
        with world["engine"].connect() as conn:
            return pd.read_sql(text(str(sql)), conn, params=params or {})

    return statement_balance.client_display_name(
        read, table, client, branch,
        client_variants=statement_balance.client_number_variants(client),
        branch_variants=statement_balance.branch_number_variants(branch),
    )


def test_the_script_runs_on_max_columns_and_fills_the_table(world):
    """السكربت بيتنفذ على nvarchar(max) — الحالة اللي كسرت الشاشة."""
    _refresh(world)
    assert _names(world), "الجدول فضل فاضي بعد التحديث"


def test_the_newest_row_per_client_wins(world):
    _refresh(world)
    assert _names(world)[("01", "000010")] == "اسم جديد"


def test_the_key_is_stored_trimmed(world):
    _refresh(world)
    assert ("01", "000011") in _names(world)


def test_empty_keys_and_empty_names_are_skipped(world):
    _refresh(world)
    stored = _names(world)
    assert ("01", "") not in stored
    assert ("01", "000012") not in stored, "صف EBNAME فيه فاضي دخل الجدول"
    assert all(client.strip() for _branch, client in stored)


def test_every_branch_table_is_read_not_just_one(world):
    """
    عميل ملغي في فرع 02 لازم يوصل. لو السكربت قرا جدول واحد بس، الصف ده
    بيضيع والشاشة تقول «مش ملغي» من غير أي خطأ.
    """
    _refresh(world)
    assert _names(world)[("02", "000010")] == "اسم فرع تاني"


def test_a_second_run_gives_the_same_result(world):
    _refresh(world)
    first = _names(world)
    _refresh(world)
    assert _names(world) == first


def test_an_empty_source_leaves_the_old_table_alone(world):
    """مسح رجع صفر صف: خطأ واضح، والجدول القديم زي ما هو."""
    from sqlalchemy.exc import DBAPIError

    _refresh(world)
    before = _names(world)

    world["run"]("UPDATE dbo.TBL_cancel_test_a SET EBNAME = NULL")
    world["run"]("UPDATE dbo.TBL_cancel_test_b SET EBNAME = NULL")

    with pytest.raises(DBAPIError):
        _refresh(world)

    assert _names(world) == before, "الجدول اتمسح رغم إن المصدر رجع فاضي"


def test_the_app_reads_the_name_from_the_lookup_table(world):
    """نفس المسار اللي الشاشة بتستخدمه، على الجدول الحقيقي."""
    _refresh(world)
    assert _app_name(world, "dbo.TBL_cancel_test_a", "000010", "01") == \
        "اسم جديد (حساب ملغي)"


def test_the_app_finds_a_trimmed_key_when_the_screen_types_spaces(world):
    """الرقم اللي بيتكتب بمسافات بيلاقي المفتاح المخزون مقصوص."""
    _refresh(world)
    assert _app_name(world, "dbo.TBL_cancel_test_a", " 000011 ", "01") == \
        "اسم بمسافات (حساب ملغي)"


def test_the_app_answers_from_another_branch_table_too(world):
    _refresh(world)
    assert _app_name(world, "dbo.TBL_cancel_test_b", "000010", "02") == \
        "اسم فرع تاني (حساب ملغي)"
