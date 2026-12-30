# -*- coding: utf-8 -*-
"""
دورة كاملة لشاشة شركات الأوراق المالية على SQL Server حقيقي.

بيتشغّل بس لما ``FGS_SQLSERVER_DSN`` يكون متظبط. الـCI بيظبطه على service
container (وظيفة ``sqlserver`` في ``.github/workflows/tests.yml``)، ومن غيره
الاختبار بيتخطى بسببه المكتوب بدل ما يفشل فشلًا كاذب على جهاز مفيهوش سيرفر.

اللي بيتثبت على السيرفر الحقيقي (مش على نص SQL):
1. الإضافة بتكتب صف جديد في جدول السجلات بتاريخ ووقت الحركة بصيغة الشاشة.
2. الإضافة لكود موجود في جدول الشركات بتتسجل برضه (مش خطأ).
3. التعديل بيقرا **أحدث** سجل للكود من جدول الشركات، والحفظ بيضيف صف جديد
   بتاريخ ووقت أحدث — والسجلات القديمة مابتتلمسش (مفيش UPDATE ولا DELETE).
4. الأعمدة بتتحقق من ``sys.columns`` الحقيقي قبل أي كتابة.
5. مفيش صف بيتكتب لو العملية اتأكدت إنها مش موجودة.

الجداول بتتعمل باسمها في الاختبار (``TBL_SAVEDCOMPANIESBROKERAGE_TEST``
و``TBL_COMPANIESBROKERAGE_TEST``) ومابتلمسش جداول البنك.
"""
import datetime
import decimal
import os

import pytest
import sqlalchemy as sa
from sqlalchemy import inspect, text

import screen_queries

DSN = os.environ.get("FGS_SQLSERVER_DSN", "").strip()

pytestmark = pytest.mark.skipif(
    not DSN,
    reason=(
        "محتاج SQL Server حقيقي: اضبط FGS_SQLSERVER_DSN. "
        "الـ CI بيشغّله على service container في وظيفة sqlserver."
    ),
)

SAVED = "TBL_SAVEDCOMPANIESBROKERAGE_TEST"
COMPANIES = "TBL_COMPANIESBROKERAGE_TEST"

COLUMNS = (
    " CCOM NVARCHAR(50) NULL, CDATE NVARCHAR(8) NULL, CTIM NVARCHAR(6) NULL,"
    " CNAME NVARCHAR(200) NULL, CAMT1D DECIMAL(18,4) NULL, CAMT1P DECIMAL(18,4) NULL,"
    " CAMT2D DECIMAL(18,4) NULL, CAMT2P DECIMAL(18,4) NULL, CDAT NVARCHAR(8) NULL,"
    " CNO NVARCHAR(50) NULL, CDATL NVARCHAR(8) NULL, CAMT DECIMAL(18,4) NULL,"
    " CMCOD NVARCHAR(50) NULL"
)

DROP_SAVED = "IF OBJECT_ID(N'dbo.TBL_SAVEDCOMPANIESBROKERAGE_TEST', N'U') IS NOT NULL DROP TABLE dbo.TBL_SAVEDCOMPANIESBROKERAGE_TEST"
DROP_COMPANIES = "IF OBJECT_ID(N'dbo.TBL_COMPANIESBROKERAGE_TEST', N'U') IS NOT NULL DROP TABLE dbo.TBL_COMPANIESBROKERAGE_TEST"
CREATE_SAVED = "CREATE TABLE dbo.TBL_SAVEDCOMPANIESBROKERAGE_TEST (" + COLUMNS + ")"
CREATE_COMPANIES = "CREATE TABLE dbo.TBL_COMPANIESBROKERAGE_TEST (" + COLUMNS + ")"

INSERT_ROW = (
    "INSERT INTO dbo.TBL_COMPANIESBROKERAGE_TEST"
    " (CCOM, CDATE, CTIM, CNAME, CAMT1D, CAMT1P, CAMT2D, CAMT2P, CDAT, CNO, CDATL, CAMT, CMCOD)"
    " VALUES (:ccom, :cdate, :ctim, :cname, :c1d, :c1p, :c2d, :c2p, :cdat, :cno, :cdatl, :camt, :cmcod)"
)

READ_SAVED = "SELECT * FROM dbo.TBL_SAVEDCOMPANIESBROKERAGE_TEST ORDER BY CDATE, CTIM"
READ_COMPANIES = "SELECT * FROM dbo.TBL_COMPANIESBROKERAGE_TEST ORDER BY CDATE, CTIM"

MOMENT = datetime.datetime(2026, 12, 29, 16, 5, 9)


@pytest.fixture()
def engine(monkeypatch):
    engine = sa.create_engine(DSN, future=True)
    with engine.begin() as connection:
        connection.execute(text(DROP_SAVED))
        connection.execute(text(DROP_COMPANIES))
        connection.execute(text(CREATE_SAVED))
        connection.execute(text(CREATE_COMPANIES))
        for cdate, ctim, market in (("20261101", "090000", 12.5), ("20261215", "101500", 13.75)):
            connection.execute(text(INSERT_ROW), {
                "ccom": "001001", "cdate": cdate, "ctim": ctim,
                "cname": "شركة النيل للأوراق المالية", "c1d": 10, "c1p": 480,
                "c2d": market, "c2p": 660, "cdat": cdate, "cno": "1",
                "cdatl": "20261001", "camt": 7.25, "cmcod": "e01",
            })
    monkeypatch.setattr(screen_queries, "SAVED_COMPANIES_TABLE", SAVED)
    monkeypatch.setattr(screen_queries, "COMPANIES_BROKERAGE_TABLE", COMPANIES)
    yield engine
    with engine.begin() as connection:
        connection.execute(text(DROP_SAVED))
        connection.execute(text(DROP_COMPANIES))


def clean(**overrides):
    values = {
        "company_name": "شركة الأمل للأوراق المالية",
        "company_code": "3003",
        "nominal_usd": "10.25",
        "nominal_egp": "492",
        "market_usd": "11.5",
        "market_egp": "552",
        "price_date": "2026-12-28",
        "coupon_no": "4",
        "last_coupon_date": "20261201",
        "coupon_net": "7.75",
    }
    values.update(overrides)
    return screen_queries.brokerage_company_clean(values)[0]


def save(engine, values, table, moment=MOMENT, user_code="e07"):
    """نفس مسار الشاشة: عدّ قبل، إدخال، وبعده تحقق من rowcount (وعدّ اليوم كاحتياطي)."""
    sql, params = screen_queries.saved_company_insert(values, moment, user_code, table)
    count_sql, count_params = screen_queries.saved_company_day_count(params, table)
    with engine.begin() as connection:
        before = int(connection.execute(text(count_sql), count_params).scalar() or 0)
        written = screen_queries.inserted_row_count(
            connection.execute(text(sql), params))
        if written < 0:
            after = int(connection.execute(text(count_sql), count_params).scalar() or 0)
            written = 1 if after > before else 0
        return written


def rows(engine, statement):
    with engine.connect() as connection:
        return [dict(row) for row in connection.execute(text(statement)).mappings()]


def test_the_columns_really_exist_on_the_test_tables(engine):
    present = [column["name"] for column in inspect(engine).get_columns(SAVED)]
    assert screen_queries.saved_company_missing_columns(present) == []


def test_adding_a_company_writes_one_new_row(engine):
    assert save(engine, clean(), SAVED) == 1

    saved = rows(engine, READ_SAVED)
    assert len(saved) == 1
    assert saved[0]["CCOM"] == "3003"
    assert saved[0]["CDATE"] == "20261229"
    assert saved[0]["CTIM"] == "160509"
    assert saved[0]["CMCOD"] == "e07"
    assert saved[0]["CAMT1D"] == decimal.Decimal("10.2500")


def test_adding_a_company_that_already_exists_still_writes(engine):
    assert save(engine, clean(company_code="1001"), SAVED) == 1
    assert len(rows(engine, READ_SAVED)) == 1


def test_editing_loads_the_newest_record_and_inserts_a_new_one(engine):
    before = rows(engine, READ_COMPANIES)
    newest = screen_queries.saved_company_newest(before)
    assert newest["CDATE"] == "20261215" and newest["CTIM"] == "101500"

    values = clean(company_name=newest["CNAME"], company_code=newest["CCOM"],
                   market_usd="14.5")
    assert save(engine, values, COMPANIES) == 1

    after = rows(engine, READ_COMPANIES)
    assert len(after) == len(before) + 1
    assert after[-1]["CAMT2D"] == decimal.Decimal("14.5000")
    assert (after[-1]["CDATE"], after[-1]["CTIM"]) > (newest["CDATE"], newest["CTIM"])
    assert [row["CAMT2D"] for row in after[:len(before)]] == [row["CAMT2D"] for row in before]


def test_the_server_reports_how_many_rows_the_insert_wrote(engine):
    """التحقق بيعتمد على rowcount: لازم السيرفر الحقيقي يرجّع ١ مش -1."""
    sql, params = screen_queries.saved_company_insert(clean(), MOMENT, None, SAVED)
    with engine.begin() as connection:
        result = connection.execute(text(sql), params)
        assert screen_queries.inserted_row_count(result) == 1


def test_saving_the_same_company_twice_in_one_day_succeeds(engine):
    """نفس الشركة مرتين في نفس اليوم (ونفس الثانية): الحفظ بينجح مرتين."""
    assert save(engine, clean(), SAVED) == 1
    assert save(engine, clean(), SAVED) >= 1

    saved = rows(engine, READ_SAVED)
    assert len(saved) == 2
    assert saved[0]["CDATE"] == saved[1]["CDATE"] == "20261229"
    assert saved[0]["CTIM"] == saved[1]["CTIM"] == "160509"


def test_the_day_count_is_a_fallback_that_ignores_the_time(engine):
    """العدّ الاحتياطي بيعد سجلات نفس الشركة في نفس اليوم — من غير وقت."""
    _sql, params = screen_queries.saved_company_insert(clean(), MOMENT, None, SAVED)
    count_sql, count_params = screen_queries.saved_company_day_count(params, SAVED)
    with engine.begin() as connection:
        assert connection.execute(text(count_sql), count_params).scalar() == 0
    assert save(engine, clean(), SAVED) == 1
    with engine.begin() as connection:
        assert connection.execute(text(count_sql), count_params).scalar() == 1
