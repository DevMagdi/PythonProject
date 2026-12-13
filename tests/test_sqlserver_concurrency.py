# -*- coding: utf-8 -*-
"""
تزامن حقيقي على SQL Server — اتصالات فعلية، مش محاكاة.

بيتشغّل بس لما ``FGS_SQLSERVER_DSN`` يكون متظبط. الـ CI بيظبطه على service
container (وظيفة ``sqlserver`` في ``.github/workflows/tests.yml``)، ومن غيره
الاختبار بيتخطى بسببه المكتوب بدل ما يفشل فشل كاذب على جهاز مفيهوش سيرفر.

اللي بيتثبت هنا (H5 في تقرير المراجعة):
1. مستخدمين اتنين بينشروا **نفس** بيانات الـ staging في نفس اللحظة → مجموعة
   صفوف واحدة بالظبط، ومفيش صف مكرر ومفيش تشغيل فشل.
2. جدول السجل (``FGS_APP_LOG``) لما بيتعمل من كذا مستخدم في نفس اللحظة →
   جدول واحد، ومحاولة CREATE اللي بتخسر السباق بتتعامل كنجاح مش كفشل.

أسماء الجداول ثابتة ومكتوبة بنصها (مفيش f-string في SQL) عشان حارس حقن SQL في
``tests/test_sql_injection_sweep.py`` يفضل شغال على الكود كله.
"""
import os
import threading

import pytest

DSN = os.environ.get("FGS_SQLSERVER_DSN", "").strip()

pytestmark = pytest.mark.skipif(
    not DSN,
    reason=(
        "محتاج SQL Server حقيقي: اضبط FGS_SQLSERVER_DSN. "
        "الـ CI بيشغّله على service container في وظيفة sqlserver."
    ),
)

ROWS = 200
# أعمدة العمل اللي بتتبني في الجدول، وأعمدة النشر اللي بتتضاف لها أعمدة النظام
BUSINESS_COLUMNS = ["CNO", "CAMT"]
PUBLISH_COLUMNS = ["CNO", "CAMT", "SYS_FOLDER", "SYS_FILE", "SYS_CREATED", "SYS_HASH"]

# أسماء غير مقترنة بالـ schema: quote_identifier بيقتبس الاسم كله كمعرّف واحد،
# فتمرير "dbo.X" بيطلب جدول اسمه حرفياً "dbo.X". الـ schema بتتكتب في الـ SQL
# اللي في الاختبار بس، وده اللي البرنامج بيعمله (self.table_name من غير schema).
DESTINATION = "TBL_CONC_PUBLISH"
STAGING_A = "STG_CONC_A"
STAGING_B = "STG_CONC_B"
AUDIT_TABLE = "FGS_APP_LOG_CONC"

AUDIT_TABLE = "FGS_APP_LOG_CONC"

# كل جملة مكتوبة بنصها بالكامل: مفيش تنسيق ولا تجميع في نص SQL (شوف حارس الحقن).
STAGING_DDL = (
    " (CNO NVARCHAR(50) NULL, CAMT NVARCHAR(50) NULL, SYS_FOLDER NVARCHAR(255) NULL, "
    "SYS_FILE NVARCHAR(255) NULL, SYS_CREATED NVARCHAR(30) NULL, SYS_HASH NVARCHAR(64) NULL)"
)
CREATE_STAGING_A = "CREATE TABLE dbo.STG_CONC_A" + STAGING_DDL
CREATE_STAGING_B = "CREATE TABLE dbo.STG_CONC_B" + STAGING_DDL
INSERT_STAGING_A = (
    "INSERT INTO dbo.STG_CONC_A (CNO, CAMT, SYS_FOLDER, SYS_FILE, SYS_CREATED, SYS_HASH) "
    "VALUES (:cno, :camt, :folder, :file, :created, :hash)"
)
INSERT_STAGING_B = (
    "INSERT INTO dbo.STG_CONC_B (CNO, CAMT, SYS_FOLDER, SYS_FILE, SYS_CREATED, SYS_HASH) "
    "VALUES (:cno, :camt, :folder, :file, :created, :hash)"
)


@pytest.fixture(scope="module")
def engine():
    from sqlalchemy import create_engine, text

    eng = create_engine(DSN, future=True)
    with eng.connect() as conn:
        conn.execute(text("SELECT 1"))
    yield eng
    eng.dispose()


def _drop(engine, statements):
    from sqlalchemy import text

    with engine.begin() as conn:
        for statement in statements:
            conn.execute(text(statement))


def _stage_rows(target, staging_table):
    """
    بينشئ جدول الـ staging بنفس الكود اللي البرنامج بيستخدمه (SqlTarget.stage).

    مش بنعمل الجدول بإيدينا: الشكل الحقيقي (أعمدة نصية + أعمدة النظام) بيتولد من
    نفس الدالة، فالاختبار بيثبت المسار الحقيقي مش مسار موازي.
    """
    import pandas as pd

    frame = pd.DataFrame([
        {
            "CNO": f"{index:06d}", "CAMT": f"{index}.50", "SYS_FOLDER": "Data",
            "SYS_FILE": "a.csv", "SYS_CREATED": "2026-12-13 20:00:00",
            "SYS_HASH": f"H{index:04d}",
        }
        for index in range(ROWS)
    ])
    target.stage(frame, staging_table)


def _run_together(workers):
    """يشغّل الدوال مع بعض في نفس اللحظة ويرجّع (النتايج، الاستثناءات)."""
    results, errors = [], []
    barrier = threading.Barrier(len(workers))

    def wrap(worker):
        try:
            barrier.wait(timeout=30)
            results.append(worker())
        except Exception as exc:  # noqa: BLE001 — بنفحص الاستثناء بنفسنا
            errors.append(exc)

    threads = [threading.Thread(target=wrap, args=(worker,)) for worker in workers]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=120)
    return results, errors


def test_two_concurrent_publishes_insert_exactly_one_set(engine):
    """نفس الـ staging مرتين في نفس اللحظة → مجموعة صفوف واحدة."""
    from sqlalchemy import text

    from etl_db import SqlTarget

    target = SqlTarget(engine)
    target.init_system_tables()
    _stage_rows(target, STAGING_A)
    _stage_rows(target, STAGING_B)

    # تشخيص واضح لو الـ staging مش موجود وقت النشر: نفشل هنا بالسبب بدل
    # ما نفشل جوه publish برسالة "Invalid object name" مش مفهومة
    with engine.connect() as conn:
        for table in (STAGING_A, STAGING_B):
            exists = conn.execute(
                text("SELECT COUNT(*) FROM sys.tables WHERE name = :name"), {"name": table}
            ).scalar()
            assert int(exists) == 1, f"جدول الـ staging مش موجود بعد الإنشاء: {table}"

    try:
        target.ensure_table(DESTINATION, list(BUSINESS_COLUMNS))
        results, errors = _run_together([
            lambda: target.publish_with_expected(
                DESTINATION, STAGING_A, DESTINATION, list(PUBLISH_COLUMNS)),
            lambda: target.publish_with_expected(
                DESTINATION, STAGING_B, DESTINATION, list(PUBLISH_COLUMNS)),
        ])

        assert errors == [], f"تشغيل فشل أثناء التزامن: {errors}"
        inserted = [result.written for result in results]
        assert sum(inserted) == ROWS, f"اتكتب {sum(inserted)} صف بدل {ROWS}"
        assert all(result.expected == result.written for result in results), (
            f"العدّ المتوقع مش مطابق للمكتوب: {results}"
        )
        # مفيش صفوف اتشالت كتكرار جوه الدفعة: الهاشات جوه كل دفعة مختلفة
        assert all(result.collapsed == 0 for result in results), (
            f"فيه صفوف اتعدت كتكرار وهي مش كده: {results}"
        )
        # الاتنين بينشروا **نفس** الـ200 صف: واحد بيكتبهم، والتاني بيلاقيهم
        # اتسجلوا خلاص فبيسجلهم already_stored. مجموع الاتنين لازم يطلع 200
        # بالظبط — لو الصفر كان هو الصح يبقى التاني كتبهم مرتين.
        assert sum(result.already_stored for result in results) == ROWS, (
            f"صفوف ناقصة أو مكررة في العدّ: {results}"
        )

        with engine.connect() as conn:
            total = conn.execute(text("SELECT COUNT(*) FROM dbo.TBL_CONC_PUBLISH")).scalar()
        assert int(total) == ROWS
    finally:
        _drop(engine, [
            "DROP TABLE IF EXISTS dbo.TBL_CONC_PUBLISH",
            "DROP TABLE IF EXISTS dbo.STG_CONC_A",
            "DROP TABLE IF EXISTS dbo.STG_CONC_B",
        ])


def test_concurrent_audit_table_creation_makes_one_table(engine):
    """٨ مستخدمين بيعملوا جدول السجل في نفس اللحظة → جدول واحد ومفيش فشل."""
    from sqlalchemy import text

    from audit_log import SqlSink

    def worker():
        sink = SqlSink(engine, AUDIT_TABLE)
        return sink.ensure_table()

    try:
        results, errors = _run_together([worker] * 8)

        assert errors == [], f"استثناء أثناء إنشاء الجدول: {errors}"
        assert results and all(results), f"واحد أو أكتر رجّعوا فشل: {results}"

        with engine.connect() as conn:
            count = conn.execute(
                text("SELECT COUNT(*) FROM sys.tables WHERE name = :name"),
                {"name": AUDIT_TABLE},
            ).scalar()
        assert int(count) == 1
    finally:
        _drop(engine, ["DROP TABLE IF EXISTS dbo.FGS_APP_LOG_CONC"])


def test_publish_counts_the_duplicate_rows_it_collapses(engine):
    """
    إيداعين متطابقين في نفس الكشف: واحد بيتكتب، والتاني بيتعد كـ ``collapsed``.

    إعادة نشر نفس الدفعة بعد كده: مفيش صف جديد، والكل بيتعد ``already_stored``
    (إعادة استيراد آمنة) — مش تكرار جديد.
    """
    import pandas as pd
    from sqlalchemy import text

    from etl_db import SqlTarget

    target = SqlTarget(engine)
    target.init_system_tables()
    # فهرس التكرار مشترك بين الاختبارات في نفس القاعدة: بنبدأ من نضافة عشان
    # الأرقام تبقى محددة مهما كان اللي شغّل الاختبار قبله
    _drop(engine, [
        "DELETE FROM SYS_ROW_INDEX WHERE DESTINATION = 'TBL_CONC_PUBLISH'",
        "DROP TABLE IF EXISTS dbo.TBL_CONC_PUBLISH",
        "DROP TABLE IF EXISTS dbo.STG_CONC_A",
    ])
    target.ensure_table(DESTINATION, list(BUSINESS_COLUMNS))

    def row(index, hash_value):
        return {
            "CNO": f"{index:06d}", "CAMT": f"{index}.50", "SYS_FOLDER": "Data",
            "SYS_FILE": "statement.csv", "SYS_CREATED": "2026-12-13 20:00:00",
            "SYS_HASH": hash_value,
        }

    # صفين متطابقين بالحرف (نفس الهاش) + صف مختلف
    frame = pd.DataFrame([row(1, "HDUP"), row(1, "HDUP"), row(2, "HOTHER")])

    try:
        target.stage(frame, STAGING_A)
        first = target.publish_with_expected(
            DESTINATION, STAGING_A, DESTINATION, list(PUBLISH_COLUMNS))

        assert first.expected == 2
        assert first.written == 2
        assert first.collapsed == 1, "الصف المتطابق كان لازم يتعد"
        assert first.already_stored == 0

        with engine.connect() as conn:
            stored = conn.execute(
                text("SELECT COUNT(*) FROM dbo.TBL_CONC_PUBLISH")).scalar()
        assert int(stored) == 2, "الصف المتطابق مينفعش يتكتب مرتين"

        # نفس الدفعة تاني: مفيش جديد، والكل موجود بالفعل
        second = target.publish_with_expected(
            DESTINATION, STAGING_A, DESTINATION, list(PUBLISH_COLUMNS))
        assert second.written == 0
        assert second.collapsed == 0
        assert second.already_stored == 3
    finally:
        _drop(engine, [
            "DELETE FROM SYS_ROW_INDEX WHERE DESTINATION = 'TBL_CONC_PUBLISH'",
            "DROP TABLE IF EXISTS dbo.TBL_CONC_PUBLISH",
            "DROP TABLE IF EXISTS dbo.STG_CONC_A",
        ])
