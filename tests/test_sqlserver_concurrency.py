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
"""
import os
import threading
import uuid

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
COLUMNS = ("CNO", "CAMT", "SYS_HASH")


@pytest.fixture(scope="module")
def engine():
    from sqlalchemy import create_engine, text

    eng = create_engine(DSN, future=True)
    with eng.connect() as conn:
        conn.execute(text("SELECT 1"))
    yield eng
    eng.dispose()


def _drop(engine, *tables):
    from sqlalchemy import text

    with engine.begin() as conn:
        for table in tables:
            conn.execute(text(f"IF OBJECT_ID('{table}', 'U') IS NOT NULL DROP TABLE {table}"))


def _make_staging(engine, name):
    """جدول staging بنفس شكل اللي البرنامج بيعمله (النص كله + SYS_HASH)."""
    from sqlalchemy import text

    with engine.begin() as conn:
        conn.execute(text(
            f"CREATE TABLE {name} (CNO NVARCHAR(50) NULL, CAMT NVARCHAR(50) NULL, SYS_HASH NVARCHAR(64) NULL)"
        ))
        rows = [
            {"cno": f"{index:06d}", "camt": f"{index}.50", "hash": f"H{index:04d}"}
            for index in range(ROWS)
        ]
        conn.execute(
            text(f"INSERT INTO {name} (CNO, CAMT, SYS_HASH) VALUES (:cno, :camt, :hash)"),
            rows,
        )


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

    suffix = uuid.uuid4().hex[:8]
    destination = f"TBL_CONC_{suffix}"
    staging_a = f"STG_CONC_A_{suffix}"
    staging_b = f"STG_CONC_B_{suffix}"

    target = SqlTarget(engine)
    target.init_system_tables()
    _make_staging(engine, staging_a)
    _make_staging(engine, staging_b)

    try:
        target.ensure_table(destination, list(COLUMNS))
        results, errors = _run_together([
            lambda: target.publish_with_expected(destination, staging_a, destination, list(COLUMNS)),
            lambda: target.publish_with_expected(destination, staging_b, destination, list(COLUMNS)),
        ])

        assert errors == [], f"تشغيل فشل أثناء التزامن: {errors}"
        inserted = [written for _expected, written in results]
        assert sum(inserted) == ROWS, f"اتكتب {sum(inserted)} صف بدل {ROWS}"
        assert all(expected == written for expected, written in results), (
            f"العدّ المتوقع مش مطابق للمكتوب: {results}"
        )

        with engine.connect() as conn:
            total = conn.execute(text(f"SELECT COUNT(*) FROM {destination}")).scalar()
        assert int(total) == ROWS
    finally:
        _drop(engine, destination, staging_a, staging_b)


def test_concurrent_audit_table_creation_makes_one_table(engine):
    """٨ مستخدمين بيعملوا جدول السجل في نفس اللحظة → جدول واحد ومفيش فشل."""
    from sqlalchemy import text

    from audit_log import SqlSink

    table = f"FGS_APP_LOG_CONC_{uuid.uuid4().hex[:8]}"

    def worker():
        sink = SqlSink(engine, table)
        return sink.ensure_table()

    try:
        results, errors = _run_together([worker] * 8)

        assert errors == [], f"استثناء أثناء إنشاء الجدول: {errors}"
        assert results and all(results), f"واحد أو أكتر رجّعوا فشل: {results}"

        with engine.connect() as conn:
            count = conn.execute(
                text("SELECT COUNT(*) FROM sys.tables WHERE name = :name"), {"name": table}
            ).scalar()
        assert int(count) == 1
    finally:
        _drop(engine, table)
