# -*- coding: utf-8 -*-
"""
اختبارات سلوك شاشة الشيكات المرتدة.

ده اختبار انحدار لباج حقيقي: استعلام الشيكات كان متزحزح جوه بلوك الـ except،
فماكانش بيتنفذ غير لما البحث عن اسم العميل يفشل، وفي الحالة الطبيعية كان
بيرمي NameError. الاختبارات دي بتشتغل على السلوك (الاستعلام اتنفذ ولا لأ،
وإيه اللي رجع)، مش على شكل الكود.
"""
import pandas as pd
import pytest

import screen_queries
import statement_balance

CHEQUE_TABLE = "tbl_refferedcheques"
PAYLOAD = "' OR 1=1; DROP TABLE TBL_clients --"


class FakeReader:
    """بديل pd.read_sql: بيرجع نتائج مزيفة وبيسجل كل استعلام اتنفذ."""

    def __init__(self, branch_rows=None, name_rows=None, cheque_rows=None,
                 branch_raises=False, name_raises=False):
        self.branch_rows = branch_rows if branch_rows is not None else pd.DataFrame()
        self.name_rows = name_rows if name_rows is not None else pd.DataFrame()
        self.cheque_rows = cheque_rows if cheque_rows is not None else pd.DataFrame({"ccur": ["USD"]})
        self.branch_raises = branch_raises
        self.name_raises = name_raises
        self.calls = []

    def __call__(self, sql, params):
        self.calls.append((sql, params))
        if "TBL_Branches" in sql:
            if self.branch_raises:
                raise RuntimeError("branch lookup failed")
            return self.branch_rows
        if "BNAME" in sql:
            if self.name_raises:
                raise RuntimeError("client name lookup failed")
            return self.name_rows
        if CHEQUE_TABLE in sql:
            return self.cheque_rows
        raise AssertionError(f"استعلام غير متوقع: {sql}")

    @property
    def cheque_calls(self):
        return [(sql, params) for sql, params in self.calls if CHEQUE_TABLE in sql]


@pytest.fixture(autouse=True)
def _clean_name_cache():
    """
    كاش الأسماء المشترك بيتفضّى بين الاختبارات.

    load_returned_cheques بقى بياخد الاسم من statement_balance، والكاش هناك
    مفتاحه (الجدول، الفرع، رقم العميل) — وكل الاختبارات هنا بتستخدم نفس
    المفاتيح بقارئ مختلف، فمن غير التفريغ نتيجة اختبار بتتسرب للي بعده.
    """
    statement_balance.clear_client_header_cache()
    yield
    statement_balance.clear_client_header_cache()


BRANCH_OK = pd.DataFrame({"TableName": ["tbl_clients"]})
NAME_OK = pd.DataFrame({"BNAME": ["محمد مجدي"]})


def test_cheques_are_fetched_and_the_name_is_returned_on_the_normal_path():
    reader = FakeReader(branch_rows=BRANCH_OK, name_rows=NAME_OK)
    client_name, df = screen_queries.load_returned_cheques(reader, "001", "300083")

    assert len(reader.cheque_calls) == 1
    assert client_name == "محمد مجدي"
    assert not df.empty


def test_cheques_are_still_fetched_when_the_branch_lookup_returns_nothing():
    reader = FakeReader(branch_rows=pd.DataFrame())
    client_name, df = screen_queries.load_returned_cheques(reader, "001", "300083")

    assert len(reader.cheque_calls) == 1
    assert client_name == "غير مسجل"
    assert not df.empty


def test_cheques_are_still_fetched_when_the_branch_lookup_raises():
    reader = FakeReader(branch_raises=True)
    client_name, df = screen_queries.load_returned_cheques(reader, "001", "300083")

    assert len(reader.cheque_calls) == 1
    assert client_name == "غير مسجل"
    assert not df.empty


def test_cheques_are_still_fetched_when_the_client_name_lookup_raises():
    reader = FakeReader(branch_rows=BRANCH_OK, name_raises=True)
    client_name, df = screen_queries.load_returned_cheques(reader, "001", "300083")

    assert len(reader.cheque_calls) == 1
    assert client_name == "غير مسجل"
    assert not df.empty


def test_cheques_are_still_fetched_when_the_client_name_lookup_is_empty():
    reader = FakeReader(branch_rows=BRANCH_OK, name_rows=pd.DataFrame())
    client_name, df = screen_queries.load_returned_cheques(reader, "001", "300083")

    assert len(reader.cheque_calls) == 1
    assert client_name == "غير مسجل"


def test_cheques_are_still_fetched_when_the_branch_table_name_is_unsafe():
    """اسم جدول فيه محاولة حقن: يترفض، والشيكات بتتسحب برضه."""
    reader = FakeReader(branch_rows=pd.DataFrame({"TableName": ["tbl]; DROP TABLE x --"]}))
    client_name, df = screen_queries.load_returned_cheques(reader, "001", "300083")

    assert len(reader.cheque_calls) == 1
    assert client_name == "غير مسجل"
    assert all("DROP" not in sql for sql, _ in reader.calls)


def test_the_cheque_query_binds_its_values_and_never_returns_a_foreign_frame():
    reader = FakeReader(branch_rows=BRANCH_OK, name_rows=NAME_OK)
    _, df = screen_queries.load_returned_cheques(reader, "001", "300083")

    sql, params = reader.cheque_calls[0]
    assert "300083" not in sql
    assert params["cust"] == "300083"
    assert params["branch"] == "001"
    assert df is reader.cheque_rows  # نفس النتيجة اللي رجعت من الاستعلام


def test_the_client_name_is_cleaned_by_the_given_function():
    reader = FakeReader(branch_rows=BRANCH_OK, name_rows=pd.DataFrame({"BNAME": ["  محمد  "]}))
    client_name, _ = screen_queries.load_returned_cheques(
        reader, "001", "300083", clean_name=lambda text: f"<{text}>")
    assert client_name == "<محمد>"


@pytest.mark.parametrize("cust_no", [PAYLOAD, "300083", "  300083  "])
def test_an_injection_payload_in_the_account_number_never_reaches_the_sql(cust_no):
    reader = FakeReader(branch_rows=BRANCH_OK, name_rows=NAME_OK)
    screen_queries.load_returned_cheques(reader, "001", cust_no)

    for sql, _params in reader.calls:
        assert "OR 1=1" not in sql
        assert "DROP" not in sql
