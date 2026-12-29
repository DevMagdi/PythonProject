# -*- coding: utf-8 -*-
"""
استعلامات شاشة «صكوك المضاربة الشرعية»: النص والمنطق النقي.

الشاشة بتقرا من ``tbl_mudarabasukuk`` بمفتاحين (SBR للفرع، SCLNT للعميل)،
واللي بيتثبت هنا:
- اسم الجدول والأعمدة هم اللي محمد كتبهم بالحرف.
- كل قيمة من الشاشة بتروح parameter، ومفيش قيمة واحدة في نص الاستعلام.
- الفرع كله بيتقري بصفحات من السيرفر (OFFSET/FETCH على SQL Server)، والعميل
  الواحد بسقف واضح — مفيش أي قراءة للفرع كله.
- الإجماليات بتتحسب على السيرفر في صف واحد.
- سكربت الفهرس بيطابق الجدول والمفاتيح اللي الكود بيفلتر بيهم.
"""
from pathlib import Path

import screen_queries

ROOT = Path(__file__).parents[1]


def test_table_and_columns_are_exactly_the_ones_he_named():
    assert screen_queries.MUDARABASUKUK_TABLE == "tbl_mudarabasukuk"
    assert screen_queries.MUDARABASUKUK_COLUMNS == {
        "branch": "SBR",
        "client": "SCLNT",
        "name": "SNAME",
        "account": "SCLNT",
        "address1": "SADRS1",
        "address2": "SADRS2",
        "address3": "SADRS3",
        "address4": "SADRS4",
        "date": "SDATE",
        "count_5k": "SNO1",
        "count_10k": "SNO2",
        "count_100k": "SNO3",
        "amount": "SAMT",
    }


def test_branch_page_filters_on_the_branch_and_pages_on_the_server():
    sql, params = screen_queries.mudarabasukuk_rows("001", None, offset=200, limit=100)

    assert "[SBR] IN (:branch_0, :branch_1, :branch_2)" in sql
    # رقم الحساب بييجي مع الصفوف في الوضعين (عمود في جدول الفرع، وتفصيلة للعميل)
    assert "SELECT [SNAME], [SCLNT]" in sql
    assert "OFFSET :offset ROWS FETCH NEXT :limit ROWS ONLY" in sql
    assert "ORDER BY [SCLNT], [SDATE] DESC" in sql
    assert params["offset"] == 200
    assert params["limit"] == 100
    # الفرع نفسه مش في النص: كله parameter
    assert "001" not in sql


def test_client_rows_bind_the_client_and_cap_the_rows():
    sql, params = screen_queries.mudarabasukuk_rows("001", "000010")

    assert "AND [SCLNT] IN (:client_0, :client_1, :client_2, :client_3)" in sql
    assert "ORDER BY [SDATE] DESC" in sql
    assert "000010" not in sql
    assert params["client_0"] == "000010"
    # نفس الرقم مكتوب 10 و000010 و0000010 في النظام القديم: كله محتمل
    assert "10" in params.values()


def test_sqlite_gets_limit_offset_instead_of_fetch():
    sql, _ = screen_queries.mudarabasukuk_rows("001", None, dialect="sqlite")
    assert "LIMIT :limit OFFSET :offset" in sql
    assert "FETCH NEXT" not in sql


def test_page_size_is_one_hundred_and_the_cap_cannot_be_exceeded():
    assert screen_queries.MUDARABASUKUK_PAGE_SIZE == 100
    sql, params = screen_queries.mudarabasukuk_rows("001", None, limit=999999)
    assert params["limit"] == screen_queries.MUDARABASUKUK_CLIENT_LIMIT
    assert screen_queries.MUDARABASUKUK_CLIENT_LIMIT <= 1000


def test_a_malicious_branch_code_never_lands_in_the_sql_text():
    sql, params = screen_queries.mudarabasukuk_rows("001' OR 1=1 --", None)
    assert "OR 1=1" not in sql
    assert "001' OR 1=1 --" in params.values()


def test_totals_are_one_row_summed_by_the_server():
    sql, params = screen_queries.mudarabasukuk_totals("001", "000010")

    assert "COUNT(*) AS row_count" in sql
    assert "COUNT(DISTINCT [SCLNT]) AS client_count" in sql
    for column in ("SNO1", "SNO2", "SNO3", "SAMT"):
        assert f"SUM(CAST([{column}] AS FLOAT))" in sql
    assert params["branch_0"] == "001"
    assert "SELECT SNAME" not in sql


def test_page_count_and_offset():
    count = screen_queries.mudarabasukuk_page_count
    offset = screen_queries.mudarabasukuk_page_offset
    size = screen_queries.MUDARABASUKUK_PAGE_SIZE

    assert count(0) == 1
    assert count(1) == 1
    assert count(size) == 1
    assert count(size + 1) == 2
    assert count(100000) == 1000
    assert offset(0) == 0
    assert offset(3) == 3 * size
    assert offset(-5) == 0


def test_numbers_and_address_from_a_legacy_row():
    number = screen_queries.mudarabasukuk_number
    assert number("12.0") == 12
    assert number(12.0) == 12
    assert number(" 7 ") == 7
    assert number("1,250") == 1250
    assert number(None, 0) == 0
    assert number("—", 0) == 0
    assert number(1.5) == 1.5

    row = {"SADRS1": "١٢ شارع القصر العيني", "SADRS2": " ", "SADRS3": "القاهرة",
           "SADRS4": None, "SNAME": " محمد أحمد "}
    assert screen_queries.mudarabasukuk_address(row) == "١٢ شارع القصر العيني · القاهرة"
    assert screen_queries.mudarabasukuk_client_name(row) == "محمد أحمد"
    assert screen_queries.mudarabasukuk_address({}) == ""


def test_the_index_script_matches_the_table_and_the_keys():
    script = (ROOT / "deploy/sql/index_mudarabasukuk.sql").read_text(encoding="utf-8")

    assert "tbl_mudarabasukuk" in script
    assert "IX_Mudarabasukuk_SBR_SCLNT_SDATE" in script
    for column in ("SBR", "SCLNT", "SDATE"):
        assert column in script
    for column in ("SNAME", "SADRS1", "SADRS2", "SADRS3", "SADRS4",
                   "SNO1", "SNO2", "SNO3", "SAMT"):
        assert column in script
    assert "@dry_run = 1" in script
