# -*- coding: utf-8 -*-
"""
شاشة «الشيكات والكمبيالات»: بتتبني، وبتشتغل، وبتفلتر فعلًا.

الشاشة الحقيقية على نافذة Tk حقيقية، وقاعدة البيانات مستبدلة بقارئ وهمي بيرد
على كل استعلام بنتيجة معروفة — وبيفلتر صفوف الشيكات بالباراميترات اللي وصلته،
فالفلترة على الفرع والعميل والعملة بتتجرّب فعلًا مش بتتقرأ كنص.

اللي بيثبته:
- الشاشة بتتبني وقائمة العملات بتتحمل مرة واحدة، وكود العملة الرقمي (0.0)
  بيتطبّع لـ«0» قبل ما يتخزن.
- العميل اللي بيتكتب «10» بيلاقي شيكاته المتخزنة تحت 000010.
- شيكات فرع تاني أو عملة تانية مايجوش في النتيجة، والإجمالي بيجمع اللي ظهر بس.
- اسم العميل يتجاب من المسار المشترك المقيّد بالفرع، ويظهر «—» لو المسار ما لقاش اسم.
- حساب فاضي أو عملة مش متحمّلة بيوقفوا البحث قبل أي استعلام، وفشل تحميل
  العملات بيظهر كخطأ في الشاشة مش كقائمة فاضية.

اللي مش بيثبته: شكل الواجهة على ويندوز، ووقت الاستعلام على سيرفر البنك.
"""
import os
import sys

import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ui_display  # noqa: E402

pytest.importorskip("tkinter", reason="tkinter مش متاح على الجهاز ده")
ctk = pytest.importorskip("customtkinter", reason="customtkinter مش متاح على الجهاز ده")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import gui.query_cap as query_cap  # noqa: E402
import statement_balance  # noqa: E402
from gui.pages.cheques_and_promissory import ChequesAndPromissoryPage  # noqa: E402

CHEQUE_COLUMNS = ["CCHNO", "CCOD1", "CCLIENT", "CGL", "CSUB", "CDAT1", "CDAT4",
                  "CAMT1", "CCOD5", "CSEQ", "CYYY", "BNAME"]

# العميل متخزن بأصفار بادئة، وفيه شيك بعملة تانية وشيك لفرع تاني — لازم يتشالوا
CHEQUES = pd.DataFrame([
    {"CCHNO": "5512", "CCOD1": "1", "CCLIENT": "77", "CGL": "1201", "CSUB": "3",
     "CDAT1": "20261101", "CDAT4": "20261115", "CAMT1": 1500.0, "CCOD5": "2",
     "CSEQ": "4", "CYYY": "2026", "BNAME": "اسم من أشر",
     "CBR": "001", "CCLNT": "000010", "CCUR": "0"},
    {"CCHNO": "5513", "CCOD1": "2", "CCLIENT": "78", "CGL": "1202", "CSUB": "5",
     "CDAT1": "20261201", "CDAT4": "20261220", "CAMT1": 2500.0, "CCOD5": "1",
     "CSEQ": "6", "CYYY": "2026", "BNAME": "اسم من أشر",
     "CBR": "001", "CCLNT": "000010", "CCUR": "0"},
    {"CCHNO": "9999", "CCOD1": "1", "CCLIENT": "77", "CGL": "1201", "CSUB": "3",
     "CDAT1": "20261101", "CDAT4": "20261115", "CAMT1": 7000.0, "CCOD5": "2",
     "CSEQ": "7", "CYYY": "2026", "BNAME": "اسم من أشر",
     "CBR": "001", "CCLNT": "000010", "CCUR": "1"},
    {"CCHNO": "8888", "CCOD1": "1", "CCLIENT": "77", "CGL": "1201", "CSUB": "3",
     "CDAT1": "20261101", "CDAT4": "20261115", "CAMT1": 9000.0, "CCOD5": "2",
     "CSEQ": "8", "CYYY": "2026", "BNAME": "اسم من أشر",
     "CBR": "002", "CCLNT": "000010", "CCUR": "0"},
], columns=CHEQUE_COLUMNS + ["CBR", "CCLNT", "CCUR"])

CENTRAL = pd.DataFrame([{"BBR": "001", "BCLNT": "000010", "BNAME": "محمد مجدي",
                         "BADRS3": "شارع النيل", "BADRS4": "القاهرة"}])


class FakeReader:
    """بديل query_cap.read_sql: بيرد على كل استعلام، وبيفلتر الشيكات بالباراميترات."""

    def __init__(self, fail_currency=False, existing_tables=None, fail_cheques=False):
        self.calls = []
        self.fail_currency = fail_currency
        self.existing_tables = ({"dbo.tbl_asher", "dbo.tbl_clients"}
                                if existing_tables is None else set(existing_tables))
        self.fail_cheques = fail_cheques
        self.table_exists_calls = []

    def __call__(self, sql, con=None, *args, params=None, notice=None, **kwargs):
        statement = str(sql)
        low = statement.lower()
        params = dict(params or {})
        self.calls.append((statement, params))

        if "object_id(" in low:
            object_name = str(params.get("object_name", "")).strip().lower()
            self.table_exists_calls.append(object_name)
            return pd.DataFrame([{"table_exists": int(object_name in self.existing_tables)}])
        if "cheques_and_promissory_notes" in low:
            if self.fail_cheques:
                raise RuntimeError("[Microsoft][ODBC Driver 17] Invalid object name 'dbo.tbl_asher'")
            return self._filter(statement, params)
        if "tbl_currency" in low:
            if self.fail_currency:
                raise RuntimeError("قاعدة البيانات مش متاحة")
            # FCUR رقمي زي الداتابيز: «0.0» مش «0»
            return pd.DataFrame([{"FCUR": "0.0", "CNM": "جنيه مصري"},
                                 {"FCUR": "1.0", "CNM": "دولار"}])
        if "tbl_client_name" in low:
            return CENTRAL
        if "tbl_cancelledclients" in low:
            return pd.DataFrame(columns=["has_rows"])
        if "where bclnt" in low:
            return pd.DataFrame(columns=["BNAME"])
        raise AssertionError(f"استعلام غير متوقع: {statement}")

    @staticmethod
    def _filter(statement, params):
        # كل باراميتر بنفلتر بيه لازم يكون موجود في نص الاستعلام نفسه، وإلا
        # الفلترة بتبقى على قيم الشاشة مش على شرط في الـSQL
        for index in range(3):
            assert f":branch_{index}" in statement
        for index in range(4):
            assert f":client_{index}" in statement
        assert ":currency" in statement

        branch_values = {params.get(f"branch_{index}") for index in range(3)}
        client_values = {params.get(f"client_{index}") for index in range(4)}
        currency = params.get("currency")
        rows = CHEQUES[
            CHEQUES["CBR"].isin(branch_values)
            & CHEQUES["CCLNT"].isin(client_values)
            & (CHEQUES["CCUR"] == currency)
        ]
        return rows.reset_index(drop=True)

    def cheque_calls(self):
        return [call for call in self.calls if "cheques_and_promissory_notes" in call[0].lower()]

    def central_calls(self):
        return [call for call in self.calls if "tbl_client_name" in call[0].lower()]

    def currency_calls(self):
        return [call for call in self.calls if "tbl_currency" in call[0].lower()]


class FakeApp:
    """بديل MainWindow: الفروع والجداول والمحرك — من غير قاعدة بيانات."""

    branch_mapping = {"الفرع الرئيسي": ("001", "TBL_clients")}
    branch_table_mapping = {"001": "TBL_clients"}

    def __init__(self):
        self.engine = object()

    def _get_db_connection(self):
        return self.engine


def _run_now(self, work, on_success):
    """run_async بشكل متزامن: الاختبار مش بيفتح mainloop، فالتحميل في نفس الخيط."""
    try:
        result = work()
    except Exception as exc:  # noqa: BLE001 - نفس مسار الخطأ في الشاشة
        self.show_error(str(exc))
        return
    on_success(result)


@pytest.fixture(autouse=True)
def _clean_name_cache():
    statement_balance.clear_client_header_cache()
    yield
    statement_balance.clear_client_header_cache()


@pytest.fixture()
def reader():
    return FakeReader()


@pytest.fixture()
def page(monkeypatch, reader):
    ui_display.require_display()
    monkeypatch.setattr(query_cap, "read_sql", reader)
    monkeypatch.setattr(ChequesAndPromissoryPage, "run_async", _run_now)

    root = None
    try:
        with ui_display.display_guard("بناء الشاشة محتاج Tcl/Tk صالح"):
            root = ctk.CTk()
            root.withdraw()
            widget = ChequesAndPromissoryPage(root, app=FakeApp())
            widget.on_show()          # الشاشة بتحمّل العملات عند أول عرض
            root.update()
            widget.reader = reader
            yield widget
    finally:
        if root is not None:
            try:
                root.destroy()
            except Exception:
                pass


def _search(page, account="10", branch="الفرع الرئيسي", currency="جنيه مصري"):
    page.branch_combo.set(branch)
    page.currency_combo.set(currency)
    page.search_entry.delete(0, "end")
    page.search_entry.insert(0, account)
    page.on_search()


def test_the_page_builds_with_its_own_title_and_currency_field(page):
    assert isinstance(page, ctk.CTkFrame)
    assert page.TITLE == "الاستفسار عن تعاملات العميل من الشيكات والكمبيالات"
    assert page.currency_combo.get() == "جنيه مصري"


def test_the_currencies_are_loaded_once_with_normalized_codes(page):
    """FCUR «0.0» في الداتابيز لازم يتخزن «0»، وإلا البحث مايلاقيش حاجة."""
    assert page._currency_by_name == {"جنيه مصري": "0", "دولار": "1"}
    assert len(page.reader.currency_calls()) == 1


def test_a_client_typed_without_zeros_finds_his_padded_rows(page):
    """العميل بيتكتب «10» وصفوفه تحت 000010: لازم تظهر."""
    _search(page, account="10")

    assert len(page.cheques_table.rows) == 2
    assert page._total_text() == "4,000.00"


def test_the_search_filters_on_the_branch_the_client_and_the_currency(page):
    _search(page)

    calls = page.reader.cheque_calls()
    assert len(calls) == 1
    _sql, params = calls[0]
    assert params["branch_0"] == "001"
    assert params["client_0"] == "10"
    assert params["currency"] == "0"


def test_rows_from_another_branch_or_currency_never_appear(page):
    """فيه شيك عملة تانية وشيك فرع تاني في الداتا — الاتنين بيتشالوا."""
    _search(page)

    numbers = [row["doc_no"] for row in page.cheques_table.rows]
    assert numbers == ["5512", "5513"]
    assert "9999" not in numbers
    assert "8888" not in numbers


def test_the_client_name_is_looked_up_with_the_branch(page):
    _search(page)

    central = page.reader.central_calls()
    assert central, "اسم العميل مااتجابش من المسار المشترك"
    sql, params = central[0]
    assert "BBR IN (:branch_no" in sql
    assert "001" in params.values()
    assert "000010" in params.values()


def test_the_results_are_rendered_on_the_shared_table(page):
    _search(page)

    rows = page.cheques_table.rows
    assert [col.key for col in page.cheques_table.columns] == [
        "cheque_code", "cheque_no", "doc_status", "amount", "due_date", "actual_date",
        "sub_ledger", "gl_no", "correspondent", "doc_type", "doc_no",
    ]
    first = rows[0]
    assert first["cheque_no"] == "4"
    assert first["doc_no"] == "5512"
    assert first["amount"] == 1500.0
    assert first["actual_date"] == "2026-11-01"
    assert first["due_date"] == "2026-11-15"


def test_the_header_shows_the_client_and_the_total_of_the_rows_only(page):
    _search(page)

    assert page._cust_name == "محمد مجدي"
    assert page._client_no == "10"
    assert page._branch_label == "الفرع الرئيسي"
    assert page._currency_name == "جنيه مصري"
    assert page._total_text() == "4,000.00"


def test_an_empty_account_never_reaches_the_database(page, monkeypatch):
    warnings = []
    monkeypatch.setattr("tkinter.messagebox.showwarning",
                        lambda *a, **k: warnings.append(a), raising=False)

    _search(page, account="")

    assert warnings, "مفيش تنبيه للمستخدم"
    assert page.reader.cheque_calls() == []


def test_an_unloaded_currency_never_reaches_the_database(page, monkeypatch):
    errors = []
    monkeypatch.setattr("tkinter.messagebox.showerror",
                        lambda *a, **k: errors.append(a), raising=False)

    _search(page, currency="- لا توجد عملات -")

    assert errors, "مفيش رسالة للمستخدم"
    assert page.reader.cheque_calls() == []


def test_an_empty_result_shows_the_empty_state_not_an_error(page):
    _search(page, account="55555")

    assert page._current_df.empty
    assert not hasattr(page, "cheques_table")


def test_missing_asher_table_does_not_block_cheque_rows(page, reader):
    reader.existing_tables.remove("dbo.tbl_asher")

    _search(page)

    assert len(page.cheques_table.rows) == 2
    sql, _params = reader.cheque_calls()[0]
    assert "tbl_asher" not in sql.lower()
    assert page._cust_name == "محمد مجدي"
    assert reader.table_exists_calls.count("dbo.tbl_asher") == 1


def test_the_asher_table_probe_is_cached_between_searches(page, reader):
    _search(page)
    _search(page)

    assert reader.table_exists_calls.count("dbo.tbl_asher") == 1


def test_a_missing_branch_table_shows_a_short_arabic_error(page, reader):
    errors = []
    reader.existing_tables.remove("dbo.tbl_clients")
    page.show_error = lambda message: errors.append(message)

    _search(page)

    assert errors == ["جدول بيانات فرع «الفرع الرئيسي» غير موجود."]
    assert reader.cheque_calls() == []
    assert "ODBC" not in errors[0]


def test_a_database_error_is_not_shown_as_raw_odbc_text(page, reader):
    errors = []
    reader.fail_cheques = True
    page.show_error = lambda message: errors.append(message)

    _search(page)

    assert errors == ["تعذر تحميل بيانات الشيكات والكمبيالات. حاول مرة أخرى."]
    assert "ODBC" not in errors[0]
    assert "Invalid object name" not in errors[0]


def test_missing_shared_name_displays_an_em_dash_even_if_asher_has_a_name(page, monkeypatch):
    monkeypatch.setattr(
        statement_balance, "client_display_name",
        lambda *args, **kwargs: statement_balance.CLIENT_UNKNOWN,
    )

    _search(page)

    assert page._cust_name == "—"


def test_a_currency_load_failure_is_shown_as_an_error(monkeypatch):
    """فشل قراءة العملات يظهر كخطأ في الشاشة، مش قائمة فاضية."""
    ui_display.require_display()
    monkeypatch.setattr(query_cap, "read_sql", FakeReader(fail_currency=True))
    monkeypatch.setattr(ChequesAndPromissoryPage, "run_async", _run_now)

    root = None
    try:
        with ui_display.display_guard("بناء الشاشة محتاج Tcl/Tk صالح"):
            root = ctk.CTk()
            root.withdraw()
            widget = ChequesAndPromissoryPage(root, app=FakeApp())
            widget.on_show()
            root.update()

            assert widget._currency_by_name == {}
            assert widget.currency_combo.get() == "جاري التحميل..."
            assert widget.results_scroll.winfo_children(), "مفيش رسالة خطأ ظاهرة"
    finally:
        if root is not None:
            try:
                root.destroy()
            except Exception:
                pass
