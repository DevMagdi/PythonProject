# -*- coding: utf-8 -*-
"""
دورة كاملة لشاشة شركات الأوراق المالية على SQL Server حقيقي.

بيتشغّل بس لما ``FGS_SQLSERVER_DSN`` يكون متظبط. الـ CI بيظبطه على service
container (وظيفة ``sqlserver`` في ``.github/workflows/tests.yml``)، ومن غيره
الاختبار بيتخطى بسببه المكتوب بدل ما يفشل فشلًا كاذب على جهاز مفيهوش سيرفر.

اللي بيتثبت على السيرفر الحقيقي (مش على نص SQL):
1. الإضافة بتكتب صف واحد بأعمدة الجدول العشرة وبالعشريات زي ما اتكتبت.
2. نفس السجل تاني → ``rowcount`` صفر (الفحص جوه جملة الإدخال نفسها).
3. نفس الكود بكوبون وتاريخ مختلف → مسموح (الشركة ليها أكتر من سجل).
4. التعديل بيطابق السجل الأصلي بكل أعمده ويعدّل صف واحد بس.
5. سجل اتشال بعد القراءة → صفر صفوف، ومفيش تعديل بالغلط.
6. NULL بيتطابق مع NULL في شرط التعديل (سجل بخانات فاضية بيتعدل عادي).

الجدول بيتعمل باسمه في الاختبار (``TBL_BROKERAGE_TEST``) ومابيلمسش جدول
البنك، والاسم بيتحط في الثابت اللي الشاشة بتقرا منه قبل أي استعلام.
"""
import decimal
import os

import pytest
import sqlalchemy as sa
from sqlalchemy import text

import screen_queries

DSN = os.environ.get("FGS_SQLSERVER_DSN", "").strip()

pytestmark = pytest.mark.skipif(
    not DSN,
    reason=(
        "محتاج SQL Server حقيقي: اضبط FGS_SQLSERVER_DSN. "
        "الـ CI بيشغّله على service container في وظيفة sqlserver."
    ),
)

TABLE = "TBL_BROKERAGE_TEST"

DROP_TABLE = "IF OBJECT_ID(N'dbo.TBL_BROKERAGE_TEST', N'U') IS NOT NULL DROP TABLE dbo.TBL_BROKERAGE_TEST"
CREATE_TABLE = (
    "CREATE TABLE dbo.TBL_BROKERAGE_TEST ("
    " ccom NVARCHAR(50) NULL, cname NVARCHAR(200) NULL,"
    " CAMT1D DECIMAL(18,4) NULL, CAMT1P DECIMAL(18,4) NULL,"
    " CAMT2D DECIMAL(18,4) NULL, CAMT2P DECIMAL(18,4) NULL,"
    " CDAT NVARCHAR(8) NULL, CNO NVARCHAR(50) NULL, CDATL NVARCHAR(8) NULL,"
    " CAMT DECIMAL(18,4) NULL)"
)
COUNT_ROWS = "SELECT COUNT(*) FROM dbo.TBL_BROKERAGE_TEST"


@pytest.fixture()
def engine(monkeypatch):
    engine = sa.create_engine(DSN, future=True)
    with engine.begin() as connection:
        connection.execute(text(DROP_TABLE))
        connection.execute(text(CREATE_TABLE))
    monkeypatch.setattr(screen_queries, "BROKERAGE_COMPANIES_TABLE", TABLE)
    yield engine
    with engine.begin() as connection:
        connection.execute(text(DROP_TABLE))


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


def insert(engine, values):
    sql, params = screen_queries.brokerage_company_insert(values)
    with engine.begin() as connection:
        return connection.execute(text(sql), params).rowcount


def read_all(engine):
    with engine.connect() as connection:
        return [dict(row) for row in connection.execute(
            text("SELECT * FROM dbo.TBL_BROKERAGE_TEST")).mappings()]


def test_a_new_company_is_written_with_all_ten_columns(engine):
    assert insert(engine, clean()) == 1

    rows = read_all(engine)
    assert len(rows) == 1
    row = {key.lower(): value for key, value in rows[0].items()}
    assert row["cname"] == "شركة الأمل للأوراق المالية"
    assert row["ccom"] == "3003"
    assert row["camt1d"] == decimal.Decimal("10.2500")
    assert row["camt2p"] == decimal.Decimal("552.0000")
    assert row["cdat"] == "20261228"
    assert row["cno"] == "4"
    assert row["cdatl"] == "20261201"
    assert row["camt"] == decimal.Decimal("7.7500")


def test_the_same_record_twice_is_refused_on_the_server(engine):
    assert insert(engine, clean()) == 1
    assert insert(engine, clean()) == 0
    assert len(read_all(engine)) == 1


def test_another_coupon_for_the_same_company_is_allowed(engine):
    assert insert(engine, clean()) == 1
    assert insert(engine, clean(coupon_no="5", price_date="2027-01-10")) == 1
    assert len(read_all(engine)) == 2


def test_the_edit_updates_the_loaded_row_only(engine):
    assert insert(engine, clean()) == 1
    assert insert(engine, clean(coupon_no="5", price_date="2027-01-10")) == 1

    # الصف زي ما رجع من السيرفر (بحالة الأحرف اللي بيستخدمها) — الشرط بيلاقيها
    original = read_all(engine)[0]

    values = clean(coupon_no="4", price_date="20261228", market_usd="14.5")
    conflicts_sql, conflicts_params = screen_queries.brokerage_company_conflicts(values, original)
    update_sql, update_params = screen_queries.brokerage_company_update(values, original)

    with engine.begin() as connection:
        assert connection.execute(text(conflicts_sql), conflicts_params).scalar() == 0
        assert connection.execute(text(update_sql), update_params).rowcount == 1

    rows = {row["CNO"]: row for row in read_all(engine)}
    assert rows["4"]["CAMT2D"] == decimal.Decimal("14.5000")
    assert rows["5"]["CAMT2D"] == decimal.Decimal("11.5000")


def test_a_row_deleted_after_the_read_is_not_updated(engine):
    assert insert(engine, clean()) == 1
    # الصف زي ما رجع من السيرفر (بحالة الأحرف اللي بيستخدمها) — الشرط بيلاقيها
    original = read_all(engine)[0]

    with engine.begin() as connection:
        connection.execute(text("DELETE FROM dbo.TBL_BROKERAGE_TEST"))

    update_sql, update_params = screen_queries.brokerage_company_update(clean(), original)
    with engine.begin() as connection:
        assert connection.execute(text(update_sql), update_params).rowcount == 0


def test_a_row_with_empty_columns_still_matches_itself(engine):
    """NULL = NULL في شرط التعديل: سجل من غير مبالغ ولا تواريخ بيتعدل عادي."""
    assert insert(engine, clean(nominal_usd="", nominal_egp="", market_usd="", market_egp="",
                                price_date="", last_coupon_date="", coupon_net="",
                                coupon_no="")) == 1
    # الصف زي ما رجع من السيرفر (بحالة الأحرف اللي بيستخدمها) — الشرط بيلاقيها
    original = read_all(engine)[0]

    values = clean(coupon_net="9.5")
    update_sql, update_params = screen_queries.brokerage_company_update(values, original)
    with engine.begin() as connection:
        assert connection.execute(text(update_sql), update_params).rowcount == 1

    assert read_all(engine)[0]["CAMT"] == decimal.Decimal("9.5000")
