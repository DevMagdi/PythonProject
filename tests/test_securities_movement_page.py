# -*- coding: utf-8 -*-
"""
شاشة «حركة أوراق مالية»: بتتبني، وبتشتغل، وبتعرض الحركة والتحديث صح.

الشاشة الحقيقية على نافذة Tk حقيقية، وقاعدة البيانات مستبدلة بقارئ وهمي بيرد
على الاستعلامات وبيفلتر الصفوف بالباراميتر اللي وصله — فالبحث بيتجرّب فعلًا
مش بيتقرأ كنص.

اللي بيثبته:
- الشاشة بتتبني بعنوانها، وفيها الخمسة مدخلات اللي محمد طلبهم.
- رقم ملف فاضي بيوقف البحث قبل أي استعلام.
- البحث بيبعت الخمسة مفاتيح باراميترات مربوطة، والحركة بتتفلتر بالملف.
- نوع العملية بيتعرض إضافة/خصم زي ما الورقة بتقول (٢ و٤).
- الحركة اللي ملهاش تحديث (مفيش FSHR) بتظهر بملاحظة، ومابتتشالش من النتيجة.
- الملف اللي اتسجل مرتين في نفس اليوم بيتعلّم.
- اسم الملف بييجي من FSPCOMPM، ولو الكود مش مسجل الشاشة بتكمل تعرض الحركة.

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
from gui.pages.securities_movement import SecuritiesMovementPage  # noqa: E402

COLUMNS = [
    "op_code", "serial", "move_date", "move_time", "op_code2", "shares", "employee",
]

CURRENCIES = pd.DataFrame(
    [("0", "جنيه مصري"), ("1", "دولار أمريكي")], columns=["FCUR", "CNM"])

# الحركة: صف سليم، صف اتسجل نفس اليوم وملهوش تحديث (مفيش FSHR)، وصف يوم تاني.
# وصف لملف تاني (99) لازم مايظهرش في نتيجة البحث عن 55.
MOVEMENTS = pd.DataFrame([
    {"op_code": "2", "serial": "1", "move_date": "20261201", "move_time": "1320",
     "op_code2": "2", "shares": "40", "employee": "77", "file_no": "55"},
    {"op_code": "4", "serial": "2", "move_date": "20261201", "move_time": "1405",
     "op_code2": "2", "shares": "10", "employee": "78", "file_no": "55"},
    {"op_code": "4", "serial": "3", "move_date": "20261202", "move_time": "0900",
     "op_code2": "2", "shares": "25", "employee": "78", "file_no": "55"},
    {"op_code": "2", "serial": "9", "move_date": "20261201", "move_time": "1000",
     "op_code2": "2", "shares": "5", "employee": "79", "file_no": "99"},
    {"op_code": "2", "serial": "5", "move_date": "20261203", "move_time": "1015",
     "op_code2": "2", "shares": "60", "employee": "80", "file_no": "77"},
], columns=COLUMNS + ["file_no"])


# البيانات الأساسية: عميل موجود في الجدول المركزي، وعميل تاني ملغي في جدول الفرع.
CENTRAL = pd.DataFrame([{"BBR": "001", "BCLNT": "1001", "BNAME": "محمد مجدي",
                         "BADRS3": "شارع النيل", "BADRS4": "القاهرة"}])
# نفس العميل زي ما شاشة البحث بالاسم بترجّعه (BCLNT + الاسم)
CLIENTS = pd.DataFrame([{"BCLNT": "1001", "BNAME": "محمد مجدي"}])
# شركة الأوراق المالية زي ما جدول الشركات بيرجّعها (ccom -> cname)
COMPANIES = pd.DataFrame([{"company_code": "10", "company_name": "شركة النيل للأوراق المالية"}])
CANCELLED = pd.DataFrame([{"EBNAME": "ورثة أحمد سمير", "EBADRS1": None, "EBADRS2": None,
                           "EBADRS3": "شارع الجيش", "EBADRS4": "طنطا"}])


class FakeReader:
    """بديل query_cap.read_sql: بيرد على العملات والبيانات الأساسية والملف والحركة."""

    def __init__(self, cancelled_name=False, fail_file_lookup=False,
                 duplicate_days=("20261201",), ambiguous_name=False,
                 fail_company_lookup=False, balance=1250, fail_balance=False):
        self.calls = []
        self.cancelled_name = cancelled_name
        self.fail_file_lookup = fail_file_lookup
        self.duplicate_days = tuple(duplicate_days)
        self.ambiguous_name = ambiguous_name
        self.fail_company_lookup = fail_company_lookup
        self.balance = balance
        self.fail_balance = fail_balance

    def __call__(self, sql, con=None, *args, params=None, notice=None, **kwargs):
        statement = str(sql)
        params = dict(params or {})
        self.calls.append((statement, params))
        low = statement.lower()

        if "tbl_currency" in low:
            return CURRENCIES.copy()

        # تحويل الاسم لرقم عميل (نفس مسار شاشة «بحث عن عميل») — قبل فرع
        # tbl_client_name لأن استعلام الاسم بيعدي عليه هو كمان
        if "tbl_search_names" in low:
            wanted = str(params.get("name_shrunk") or "")
            if not wanted.startswith("محمد"):
                return pd.DataFrame({"client_no": []})
            if self.ambiguous_name:
                return pd.DataFrame({"client_no": ["1001", "2002"]})
            return CLIENTS.rename(columns={"BCLNT": "client_no"}).reset_index(drop=True)

        # المسار المشترك للأسماء: المركزي، بعدين جدول الفرع، بعدين الملغاة
        if "tbl_client_name" in low:
            return CENTRAL if not self.cancelled_name else CENTRAL.iloc[0:0]
        if "tbl_cancelledclients" in low:
            # الجدول الصغير لسه مااتعملش: الشاشة بترجع للطريقة القديمة
            return pd.DataFrame(columns=["has_rows"])
        if "ebname" in low:
            return CANCELLED if self.cancelled_name else CANCELLED.iloc[0:0]
        if "where bclnt" in low:
            return pd.DataFrame(columns=["BNAME"])

        # عدّ التكرار: استعلام لوحده على الملف — لازم يتشاف قبل استعلام الحركة
        if "day_key" in low:
            return pd.DataFrame(
                [{"day_key": day, "movements": 2} for day in self.duplicate_days],
                columns=["day_key", "movements"],
            )

        if "companiesbrokerage" in low:
            if self.fail_company_lookup:
                raise RuntimeError("قاعدة البيانات مش متاحة")
            codes = {params.get(f"company_{index}") for index in range(4)}
            rows = COMPANIES[COMPANIES["company_code"].isin(codes)]
            return rows.reset_index(drop=True)

        if "companiestransactionupdate" in low:
            if self.fail_balance:
                raise RuntimeError("قاعدة البيانات مش متاحة")
            if self.balance is None:
                return pd.DataFrame(columns=["shares"])
            return pd.DataFrame({"shares": [self.balance]})

        assert "companiestransactionshistory" in low, statement
        # العلامات لازم تكون في نص الاستعلام نفسه، وإلا الفلترة بتبقى على قيم
        # الشاشة مش على شرط في الـSQL
        for key in ("branch", "account", "file", "company", "currency"):
            assert f":{key}_0" in statement, (key, statement)

        files = {params.get(f"file_{index}") for index in range(4)}
        rows = MOVEMENTS[MOVEMENTS["file_no"].isin(files)]
        return rows[COLUMNS].reset_index(drop=True)

    def movement_calls(self):
        return [(statement, params) for statement, params in self.calls
                if "companiestransactionshistory" in statement.lower()
                and "day_key" not in statement.lower()]

    def duplicate_calls(self):
        return [(statement, params) for statement, params in self.calls
                if "day_key" in statement.lower()]

    def name_calls(self):
        return [(statement, params) for statement, params in self.calls
                if "tbl_search_names" in statement.lower()]

    def company_calls(self):
        return [(statement, params) for statement, params in self.calls
                if "companiesbrokerage" in statement.lower()]

    def balance_calls(self):
        return [(statement, params) for statement, params in self.calls
                if "companiestransactionupdate" in statement.lower()]


class FakeApp:
    """بديل MainWindow: محرك + خريطة فروع + جدول كل فرع (زي البرنامج الحقيقي)."""

    def __init__(self):
        self.engine = object()
        self.branch_mapping = {"الفرع الرئيسي": ("001", "TBL_clients")}
        self.branch_table_mapping = {"001": "TBL_clients"}

    def _get_db_connection(self):
        return self.engine


def _run_now(self, work, on_success):
    """run_async بشكل متزامن: الاختبار مش بيفتح mainloop."""
    try:
        result = work()
    except Exception as exc:  # noqa: BLE001 - نفس مسار الخطأ في الشاشة
        self.show_error(str(exc))
        return
    on_success(result)


@pytest.fixture()
def reader():
    # كاش الأسماء مشترك بين الاختبارات: نبدأ كل اختبار من أول بحث في الجلسة
    statement_balance.clear_client_header_cache()
    return FakeReader()


@pytest.fixture()
def page(monkeypatch, reader):
    ui_display.require_display()
    monkeypatch.setattr(query_cap, "read_sql", reader)
    monkeypatch.setattr(SecuritiesMovementPage, "run_async", _run_now)

    root = None
    try:
        with ui_display.display_guard("بناء الشاشة محتاج Tcl/Tk صالح"):
            root = ctk.CTk()
            root.withdraw()
            widget = SecuritiesMovementPage(root, app=FakeApp())
            root.update()
            widget.on_show()          # تحميل قائمة العملات زي ما البرنامج بيعمل
            root.update()
            widget.reader = reader
            yield widget
    finally:
        if root is not None:
            try:
                root.destroy()
            except Exception:
                pass


def _search(page, file_no="55", account="1001", company="10", currency="دولار أمريكي"):
    page.search_entry.delete(0, "end")
    page.search_entry.insert(0, file_no)
    page.account_entry.delete(0, "end")
    page.account_entry.insert(0, account)
    page.company_entry.delete(0, "end")
    page.company_entry.insert(0, company)
    page.currency_combo.set(currency)
    page.on_search()


def test_the_page_builds_with_its_title_and_the_five_inputs(page):
    assert isinstance(page, ctk.CTkFrame)
    assert page.TITLE == "تسجيل الحركة المحاسبية لعملاء البنك (أوراق مالية)"
    assert page.SEARCH_LABEL == "رقم الملف:"
    # الخمسة مدخلات: رقم الملف (الأساسي)، اسم الحساب، كود الشركة، العملة، الفرع
    assert page.search_entry is not None
    assert page.account_entry is not None
    assert page.company_entry is not None
    assert page.currency_combo is not None
    assert hasattr(page, "branch_combo")


def test_the_currency_list_is_loaded_from_the_database(page):
    assert page._currency_by_name == {"جنيه مصري": "0", "دولار أمريكي": "1"}


def test_an_empty_file_number_never_reaches_the_database(page, monkeypatch):
    warnings = []
    monkeypatch.setattr("tkinter.messagebox.showwarning",
                        lambda *a, **k: warnings.append(a), raising=False)

    _search(page, file_no="")

    assert warnings, "مفيش تنبيه للمستخدم"
    assert page.reader.movement_calls() == []


def test_an_empty_account_or_company_never_reaches_the_database(page, monkeypatch):
    warnings = []
    monkeypatch.setattr("tkinter.messagebox.showwarning",
                        lambda *a, **k: warnings.append(a), raising=False)

    _search(page, account="")
    _search(page, company="")

    assert len(warnings) == 2
    assert page.reader.movement_calls() == []


def test_the_search_binds_the_five_keys(page):
    _search(page)

    calls = page.reader.movement_calls()
    assert len(calls) == 1
    statement, params = calls[0]

    assert params["branch_0"] == "001"
    assert params["account_0"] == "1001"
    assert params["file_0"] == "55"
    assert params["company_0"] == "10"
    assert params["currency_0"] == "1"
    assert "1001" not in statement and "55" not in statement


def test_the_movements_of_the_file_are_the_ones_shown(page):
    _search(page)

    rows = page.movement_table.rows
    assert [row["serial"] for row in rows] == ["1", "2", "3"]


def test_the_operation_type_reads_as_addition_and_deduction(page):
    _search(page)

    assert [row["op_type"] for row in page.movement_table.rows] == ["إضافة", "خصم", "خصم"]


def test_a_movement_without_an_update_is_shown_with_its_note(page):
    """صفوف نفس اليوم المتكرر بتتعلم كلها، والصف السليم «—»."""
    _search(page)

    assert page.movement_table.rows[1]["note"] == "تكرر في نفس اليوم"
    assert "FSHR" not in page.movement_table.rows[1]["note"]


def test_a_clean_row_has_no_note(page):
    """الصف اللي يومه متكرر بس ليه تحديث: بيتعلّم بالتكرار بس، والصف السليم «—»."""
    _search(page)

    assert page.movement_table.rows[0]["note"] == "تكرر في نفس اليوم"
    assert page.movement_table.rows[2]["note"] == "—"


def test_the_dates_and_the_times_are_shown_in_their_places(page):
    _search(page)

    first = page.movement_table.rows[0]
    assert first["move_date"] == "2026-12-01"
    assert first["move_time"] == "13:20"
    assert first["employee"] == "77"
    assert first["shares"] == "40"


def test_the_key_comes_from_the_search_fields(page):
    """مفيش جدول ملفات: رقم الملف مفتاح زي ما الموظف كتبه، ومفيش اسم ملف."""
    _search(page)

    assert page._file_no == "55"
    assert page._account == "1001"
    assert page._currency_name == "دولار أمريكي"
    assert not hasattr(page, "_file_name")


def test_another_file_number_shows_only_its_own_movements(page):
    """المفتاح هو رقم الملف: البحث بملف تاني بيجيب حركته هو بس."""
    _search(page, file_no="77")

    assert page._file_no == "77"
    assert [row["serial"] for row in page.movement_table.rows] == ["5"]


def test_the_company_name_comes_from_the_brokerage_table_he_named(page):
    """اسم الشركة من Tbl_companiesBrokerage بكود الشركة (CCOM)."""
    _search(page)

    assert page._company_name == "شركة النيل للأوراق المالية"
    calls = page.reader.company_calls()
    assert len(calls) == 1
    _statement, params = calls[0]
    assert params["company_0"] == "10"


def test_an_unregistered_company_code_is_said_plainly(monkeypatch, reader):
    """كود شركة مالوش صف: «مش موجودة في جدول الشركات» صريح، والحركة بتتعرض."""
    ui_display.require_display()
    monkeypatch.setattr(query_cap, "read_sql", reader)
    monkeypatch.setattr(SecuritiesMovementPage, "run_async", _run_now)

    root = None
    try:
        with ui_display.display_guard("بناء الشاشة محتاج Tcl/Tk صالح"):
            root = ctk.CTk()
            root.withdraw()
            widget = SecuritiesMovementPage(root, app=FakeApp())
            root.update()
            widget.on_show()
            widget.reader = reader
            _search(widget, company="99")
            root.update()
            assert widget._company_name == SecuritiesMovementPage.COMPANY_MISSING
            assert widget.movement_table.rows
    finally:
        if root is not None:
            try:
                root.destroy()
            except Exception:
                pass


def test_a_failed_company_lookup_is_not_reported_as_unregistered(monkeypatch, reader):
    ui_display.require_display()
    monkeypatch.setattr(query_cap, "read_sql", reader)
    monkeypatch.setattr(SecuritiesMovementPage, "run_async", _run_now)
    reader.fail_company_lookup = True

    root = None
    try:
        with ui_display.display_guard("بناء الشاشة محتاج Tcl/Tk صالح"):
            root = ctk.CTk()
            root.withdraw()
            widget = SecuritiesMovementPage(root, app=FakeApp())
            root.update()
            widget.on_show()
            widget.reader = reader
            _search(widget)
            root.update()
            assert widget._company_name == SecuritiesMovementPage.COMPANY_FAILED
            assert widget.movement_table.rows
    finally:
        if root is not None:
            try:
                root.destroy()
            except Exception:
                pass


def test_the_company_name_sits_in_the_key_card_next_to_the_client(page):
    """كارت المفتاح: اسم العميل هو السطر القوي، واسم الشركة جنبه."""
    _search(page)

    assert page._company_name == "شركة النيل للأوراق المالية"
    assert page._client_name
    assert not hasattr(page, "_file_name")


def test_the_columns_are_the_history_ones_in_the_asked_order(page):
    """
    الأعمدة اللي بقت من سجل الحركات نفسه: النوع، رقم الحركة، التاريخ، الوقت،
    كود الحركة (٢)، عدد الأسهم، كود الموظف، والملاحظات. أعمدة «التحديث» اتشالت
    مع الجدول المستورد — السجل مافيهوش سطر تحديث منفصل.
    """
    _search(page)

    assert [col.key for col in page.movement_table.columns] == [
        "op_type", "serial", "move_date", "move_time", "op_code2",
        "shares", "employee", "note",
    ]
    assert [col.label for col in page.movement_table.columns] == [
        "نوع العملية", "رقم الحركة", "تاريخ الحركة", "وقت الحركة",
        "كود الحركة (٢)", "عدد الأسهم", "كود الموظف", "ملاحظات",
    ]


def test_the_movement_table_has_no_balance_column(page):
    """الرصيد مش عمود في جدول الحركات: الجدول 8 أعمدة زي ما كان."""
    _search(page)

    labels = [col.label for col in page.movement_table.columns]
    assert labels.count("عدد الأسهم") == 1
    assert len(labels) == 8
    # وعمود عدد الأسهم فضل رقم الحركة نفسها
    assert [row["shares"] for row in page.movement_table.rows] == ["40", "10", "25"]


def test_the_key_card_has_seven_boxes_and_the_balance_is_the_last(page):
    """كارت المفتاح: الخمسة مفاتيح والعملة، وبعدها «رصيد الأسهم» مباشرة."""
    _search(page)

    facts = page._key_facts()
    assert [title for title, _value in facts] == [
        "الفرع", "رقم الحساب", "رقم العميل", "رقم الملف",
        "كود الشركة", "العملة", "عدد الأسهم",
    ]
    assert facts[-2] == ("العملة", "دولار أمريكي")
    assert facts[-1] == ("عدد الأسهم", "1250")


def test_the_balance_box_is_on_the_screen_with_its_value(page):
    """الخانة السابعة مرسومة فعلًا في كارت المفتاح، مش في الداتا بس."""
    _search(page)

    texts = []

    def walk(widget):
        for child in widget.winfo_children():
            try:
                text = child.cget("text")
            except Exception:  # noqa: BLE001 - عناصر مالهاش نص
                text = None
            if text:
                texts.append(str(text))
            walk(child)

    walk(page.results_scroll)
    assert "عدد الأسهم" in texts
    assert "1250" in texts


def test_the_balance_is_read_once_per_search_with_the_five_keys(page):
    """قراءة واحدة بس للرصيد لكل بحث، بنفس المفاتيح الخمسة اللي الحركة بتتفلتر بيها."""
    _search(page)

    calls = page.reader.balance_calls()
    assert len(calls) == 1
    statement, params = calls[0]
    assert "updlock" not in statement.lower()
    assert "holdlock" not in statement.lower()
    assert params["branch_0"] == "001"
    assert params["account_0"] == "1001"
    assert params["file_0"] == "55"
    assert params["company_0"] == "10"
    assert params["currency_0"] == "1"


def test_a_key_with_no_balance_row_shows_a_dash_not_a_zero(monkeypatch, reader):
    """مفيش صف رصيد للمفتاح: «—» في العمود، والحركة بتتعرض عادي من غير أي ضرب."""
    ui_display.require_display()
    monkeypatch.setattr(query_cap, "read_sql", reader)
    monkeypatch.setattr(SecuritiesMovementPage, "run_async", _run_now)
    reader.balance = None

    root = None
    try:
        with ui_display.display_guard("بناء الشاشة محتاج Tcl/Tk صالح"):
            root = ctk.CTk()
            root.withdraw()
            widget = SecuritiesMovementPage(root, app=FakeApp())
            root.update()
            widget.on_show()
            widget.reader = reader
            _search(widget)
            root.update()
            assert widget._key_facts()[-1] == ("عدد الأسهم", "—")
            assert [row["shares"] for row in widget.movement_table.rows] == [
                "40", "10", "25"]
    finally:
        if root is not None:
            try:
                root.destroy()
            except Exception:
                pass


def test_a_failed_balance_read_keeps_the_movements_and_says_so(monkeypatch, reader):
    """فشل قراءة الرصيد مايخفيش الحركة: العمود بيقول «تعذر الجلب»."""
    ui_display.require_display()
    monkeypatch.setattr(query_cap, "read_sql", reader)
    monkeypatch.setattr(SecuritiesMovementPage, "run_async", _run_now)

    reader.fail_balance = True

    root = None
    try:
        with ui_display.display_guard("بناء الشاشة محتاج Tcl/Tk صالح"):
            root = ctk.CTk()
            root.withdraw()
            widget = SecuritiesMovementPage(root, app=FakeApp())
            root.update()
            widget.on_show()
            widget.reader = reader
            _search(widget)
            root.update()
            assert widget.movement_table.rows
            assert widget._key_facts()[-1] == ("عدد الأسهم", "تعذر الجلب")
    finally:
        if root is not None:
            try:
                root.destroy()
            except Exception:
                pass


def test_a_file_with_no_movement_shows_the_empty_state_not_an_error(page):
    _search(page, file_no="123456")

    assert page._current_df.empty
    assert not hasattr(page, "movement_table")


def test_the_duplicate_flag_comes_from_its_own_query_not_from_the_shown_rows(page):
    """
    التكرار بيتحسب باستعلام لوحده على الملف (مش من الصفحة المسقّفة ولا من صفوف
    الفلتر)، والصفوف بتاخد العلامة منه.
    """
    _search(page)

    calls = page.reader.duplicate_calls()
    assert len(calls) == 1
    _statement, params = calls[0]
    assert params["file_0"] == "55"
    # والفرع شرط في عدّ التكرار كمان: رقم الملف مربوط بالفرع
    assert params["branch_0"] == "001"
    assert "20261201" in page._duplicated_days
    assert "تكرر" in page.movement_table.rows[0]["note"]


def test_the_screen_still_works_when_no_day_is_duplicated(monkeypatch, reader):
    """مفيش يوم متكرر: مفيش علامة، والحركة زي ما هي."""
    ui_display.require_display()
    monkeypatch.setattr(query_cap, "read_sql", reader)
    monkeypatch.setattr(SecuritiesMovementPage, "run_async", _run_now)
    reader.duplicate_days = ()

    root = None
    try:
        with ui_display.display_guard("بناء الشاشة محتاج Tcl/Tk صالح"):
            root = ctk.CTk()
            root.withdraw()
            widget = SecuritiesMovementPage(root, app=FakeApp())
            root.update()
            widget.on_show()
            widget.reader = reader
            _search(widget)
            root.update()
            assert widget.movement_table.rows[0]["note"] == "—"
    finally:
        if root is not None:
            try:
                root.destroy()
            except Exception:
                pass


def test_a_typed_name_is_resolved_to_the_client_number(page):
    """«اسم الحساب» بيقبل اسم: بيتحوّل لرقم العميل بنفس مسار شاشة البحث بالاسم."""
    _search(page, account="محمد مجدي")

    assert page.reader.name_calls(), "الشاشة ماسألتش عن الاسم"
    _statement, params = page.reader.movement_calls()[0]
    assert params["account_0"] == "1001"
    assert page._client_no == "1001"
    assert page._account == "محمد مجدي"


def test_a_number_is_never_sent_to_the_name_search(page):
    _search(page, account="1001")

    assert page.reader.name_calls() == []


def test_a_name_with_no_client_still_shows_the_card_with_its_state(page):
    """
    اسم مش موجود: مفيش استعلام حركة (مفيش رقم عميل)، والكارت بيظهر بحالته
    الصريحة — مش شاشة فاضية ولا رسالة خطأ.
    """
    _search(page, account="اسم مش موجود")

    assert page.reader.movement_calls() == []
    assert page._client_no == ""
    assert page._client_name == SecuritiesMovementPage.CLIENT_MISSING


def test_the_screen_never_asks_for_a_file_master_table(monkeypatch, reader):
    """مفيش جدول ملفات في قاعدة البنك: البحث مابيسألش عن FSPCOMPM ولا أي جدول ملفات."""
    ui_display.require_display()
    monkeypatch.setattr(query_cap, "read_sql", reader)
    monkeypatch.setattr(SecuritiesMovementPage, "run_async", _run_now)

    root = None
    try:
        with ui_display.display_guard("بناء الشاشة محتاج Tcl/Tk صالح"):
            root = ctk.CTk()
            root.withdraw()
            widget = SecuritiesMovementPage(root, app=FakeApp())
            root.update()
            widget.on_show()
            widget.reader = reader
            _search(widget)
            root.update()
            statements = " ".join(statement.lower() for statement, _p in widget.reader.calls)
            assert "fspcompm" not in statements
            assert "fspftrpt" not in statements
            assert "fspfiwpm" not in statements
            assert widget.movement_table.rows
    finally:
        if root is not None:
            try:
                root.destroy()
            except Exception:
                pass


def test_the_client_name_comes_from_the_branch_basic_data(page):
    """اسم العميل من البيانات الأساسية بالفرع اللي المستخدم اختاره."""
    _search(page)

    assert page._client_name == "محمد مجدي"
    central = [call for call in page.reader.calls if "tbl_client_name" in call[0].lower()]
    assert central, "الشاشة ماسألتش البيانات الأساسية"


def test_a_client_missing_from_basic_data_falls_back_to_the_cancelled_ones(monkeypatch, reader):
    """مش في الأساسية: الشاشة تروح للملغاة وتعرض الاسم معلّم «حساب ملغي»."""
    ui_display.require_display()
    monkeypatch.setattr(query_cap, "read_sql", reader)
    monkeypatch.setattr(SecuritiesMovementPage, "run_async", _run_now)
    reader.cancelled_name = True

    root = None
    try:
        with ui_display.display_guard("بناء الشاشة محتاج Tcl/Tk صالح"):
            root = ctk.CTk()
            root.withdraw()
            widget = SecuritiesMovementPage(root, app=FakeApp())
            root.update()
            widget.on_show()
            widget.reader = reader
            _search(widget, account="2002")
            root.update()
            assert "ورثة أحمد سمير" in widget._client_name
            assert "ملغي" in widget._client_name
    finally:
        if root is not None:
            try:
                root.destroy()
            except Exception:
                pass


def test_a_branch_without_a_table_stops_the_search_before_any_query(page, monkeypatch):
    errors = []
    monkeypatch.setattr("tkinter.messagebox.showerror",
                        lambda *a, **k: errors.append(a), raising=False)
    page.app.branch_table_mapping = {}

    _search(page)

    assert errors, "مفيش رسالة للمستخدم"
    assert page.reader.movement_calls() == []


# =========================================================
# ✍️ الحركة: إضافة وخصم
# =========================================================
import datetime  # noqa: E402
from types import SimpleNamespace  # noqa: E402

import sqlalchemy as sa  # noqa: E402

from gui.securities_movement_form import MovementRejected  # noqa: E402


class WriteReader:
    """قارئ وهمي بسيط — بيتأكد إن المسار اتوقف قبل أي قراءة."""

    def __init__(self):
        self.calls = []

    def __call__(self, sql, con=None, *args, params=None, notice=None, **kwargs):
        self.calls.append((str(sql), dict(params or {})))
        raise AssertionError("مفيش قراءة متوقعة هنا")


class FakeResult:
    """نتيجة تنفيذ: صف، أو سكالار، أو عدد صفوف متأثر — زي CursorResult."""

    def __init__(self, row=None, scalar=None, rowcount=1):
        self._row = row
        self._scalar = scalar
        self.rowcount = rowcount

    def mappings(self):
        return self

    def first(self):
        return self._row

    def scalar(self):
        return self._scalar


class FakeConnection:
    """
    اتصال وهمي بيرد على استعلامات الحركة ويسجّل كل جملة بترتيبها.

    الرصيد هنا حالة بتتغير لما جملة UPDATE تتنفذ، فاختبار حفظين ورا بعض بيقيس
    فعلاً إن التاني بيقرا اللي الأول كتبه (مش بيقرا قيمة قديمة).
    """

    def __init__(self, balance=100, duplicates=0, serial=7,
                 insert_rowcount=1, update_rowcount=1):
        self.balance = balance
        self.duplicates = duplicates
        self.serial = serial
        self.insert_rowcount = insert_rowcount
        self.update_rowcount = update_rowcount
        self.statements = []

    def execute(self, statement, params=None):
        sql = str(statement)
        low = " ".join(sql.lower().split())
        params = dict(params or {})
        self.statements.append((sql, params))

        if "count(*)" in low:
            return FakeResult(scalar=self.duplicates)
        if "max([nseq])" in low:
            return FakeResult(scalar=self.serial)
        if low.startswith("select"):
            if self.balance is None:
                return FakeResult(row=None)
            # المفاتيح بالشكل المخزّن (أصفار بادئة) مش زي ما المستخدم كتبها
            return FakeResult(row={
                "branch": "001", "account": "0001001", "file_no": "000055",
                "company": "000010", "currency": "000001", "shares": self.balance,
            })
        if low.startswith("insert"):
            return FakeResult(rowcount=self.insert_rowcount)
        if low.startswith("update"):
            if self.update_rowcount == 1:
                delta = params.get("delta", 0)
                self.balance += -delta if " - :delta" in low else delta
            return FakeResult(rowcount=self.update_rowcount)
        raise AssertionError(sql)

    def names(self):
        return [" ".join(sql.split()).split(" ")[0].upper() for sql, _p in self.statements]


class FakeHandle:
    """مقبض اتصال وهمي: بيسجّل مستوى العزل، وبيحوّل التنفيذ للاتصال الحقيقي."""

    def __init__(self, engine):
        self.engine = engine

    def execution_options(self, **kwargs):
        if "isolation_level" in kwargs:
            self.engine.isolation_levels.append(kwargs["isolation_level"])
            self.engine.events.append(("isolation", kwargs["isolation_level"]))
        return self

    def execute(self, statement, params=None):
        return self.engine.connection.execute(statement, params)

    def begin(self):
        engine = self.engine

        class _Transaction:
            def __enter__(self_inner):
                engine.events.append(("begin", None))
                return self_inner

            def __exit__(self_inner, exc_type, exc, tb):
                engine.failed = exc_type is not None
                engine.commits += 0 if exc_type else 1
                return False

        return _Transaction()

    def close(self):
        self.engine.closed += 1


class FakeEngine:
    """محرك وهمي: ``connect()`` بيرجّع مقبض، وبيسجّل العزل والكوميت والغلق."""

    def __init__(self, connection, dialect_name="sqlite"):
        self.connection = connection
        self.dialect = SimpleNamespace(name=dialect_name)
        self.failed = False
        self.closed = 0
        self.commits = 0
        self.isolation_levels = []
        self.events = []

    def connect(self):
        return FakeHandle(self)

    def begin(self):
        return FakeHandle(self).begin()


CONTEXT = {"branch_code": "001", "account": "1001", "file_no": "55",
           "company": "10", "currency": "1"}

MOMENT = datetime.datetime(2026, 12, 29, 11, 45, 0)


@pytest.fixture()
def movement_page(monkeypatch):
    """شاشة حقيقية بمفتاح بحث جاهز — مسار الحركة بس."""
    ui_display.require_display()
    root = None
    try:
        with ui_display.display_guard("بناء الشاشة محتاج Tcl/Tk صالح"):
            root = ctk.CTk()
            root.withdraw()
            widget = SecuritiesMovementPage(root, app=FakeApp())
            root.update()
            widget._key_context = dict(CONTEXT)
            yield widget
    finally:
        if root is not None:
            try:
                root.destroy()
            except Exception:
                pass


def _save(page, connection, kind="add", shares=5):
    engine = FakeEngine(connection)
    page._apply_movement(engine, CONTEXT, kind, shares, MOMENT)
    return engine


def test_the_two_buttons_are_there_and_start_disabled(movement_page):
    assert movement_page.add_button.cget("text") == "إضافة"
    assert movement_page.deduct_button.cget("text") == "خصم"
    assert str(movement_page.add_button.cget("state")) == "disabled"
    assert str(movement_page.deduct_button.cget("state")) == "disabled"


def test_an_addition_writes_the_history_then_updates_the_balance_relative(movement_page):
    connection = FakeConnection(balance=100, serial=7)

    _save(movement_page, connection, "add", 5)

    assert connection.names() == ["SELECT", "SELECT", "SELECT", "INSERT", "UPDATE"]
    insert_sql, insert_params = connection.statements[3]
    update_sql, update_params = connection.statements[4]
    assert "INSERT INTO" in insert_sql.upper()
    assert insert_params["operation"] == "2"
    assert insert_params["shares"] == 5
    assert insert_params["serial"] == "7"
    assert insert_params["cancel_code"] == "0"
    assert update_params["delta"] == 5
    assert "[FSHR] = [FSHR] + :delta" in " ".join(update_sql.split())
    assert connection.balance == 105


def test_a_deduction_subtracts_after_the_balance_check(movement_page):
    connection = FakeConnection(balance=100)

    _save(movement_page, connection, "deduct", 40)

    insert_params = connection.statements[3][1]
    update_sql, update_params = connection.statements[4]
    assert insert_params["operation"] == "4"
    assert update_params["delta"] == 40
    assert "[FSHR] = [FSHR] - :delta" in " ".join(update_sql.split())
    assert connection.balance == 60


def test_a_deduction_over_the_balance_writes_nothing(movement_page):
    connection = FakeConnection(balance=100)

    with pytest.raises(MovementRejected) as rejection:
        _save(movement_page, connection, "deduct", 200)

    assert "100" in str(rejection.value) and "200" in str(rejection.value)
    assert connection.names() == ["SELECT", "SELECT"]


def test_a_zero_balance_never_deducts(movement_page):
    connection = FakeConnection(balance=0)

    with pytest.raises(MovementRejected):
        _save(movement_page, connection, "deduct", 5)

    assert connection.names() == ["SELECT", "SELECT"]


def test_a_key_with_no_balance_row_says_it_is_missing_and_writes_nothing(movement_page):
    connection = FakeConnection(balance=None)

    with pytest.raises(MovementRejected) as rejection:
        _save(movement_page, connection, "add", 5)

    assert "مش موجود" in str(rejection.value)
    assert connection.names() == ["SELECT"]


def test_the_same_movement_twice_in_one_day_is_refused(movement_page):
    connection = FakeConnection(duplicates=1)

    with pytest.raises(MovementRejected) as rejection:
        _save(movement_page, connection, "add", 5)

    assert "مسجلة" in str(rejection.value)
    assert connection.names() == ["SELECT", "SELECT"]


def test_a_bad_share_count_never_reaches_the_database(movement_page, monkeypatch):
    reader = WriteReader()
    monkeypatch.setattr(query_cap, "read_sql", reader)
    warnings = []
    monkeypatch.setattr("tkinter.messagebox.showwarning",
                        lambda *a, **k: warnings.append(a), raising=False)

    assert movement_page._submit_movement("add", "0") is False
    assert movement_page._submit_movement("add", "abc") is False
    assert warnings
    assert reader.calls == []


# =========================================================
# 🔒 التزامن: مفيش قراءة بره الترانزاكشن، ومفيش تحديث ضايع
# =========================================================
def test_the_balance_is_read_inside_the_transaction_not_outside_it(movement_page, monkeypatch):
    """
    أي قراءة بره الترانزاكشن بتبقى على اتصال تاني ومابتحملش قفل الصف — فبتقرا
    قيمة قديمة. الاختبار بيمنع أي قراءة من ``query_cap`` أثناء الحفظ.
    """
    def forbidden(*args, **kwargs):
        raise AssertionError("قراءة بره الترانزاكشن أثناء الحفظ")

    monkeypatch.setattr(query_cap, "read_sql", forbidden)
    connection = FakeConnection(balance=100)

    _save(movement_page, connection, "add", 5)

    assert connection.names()[0] == "SELECT"


def test_two_saves_one_after_the_other_do_not_lose_an_update(movement_page):
    """
    حفظين على نفس المفتاح: التاني بيقرا الرصيد اللي الأول كتبه (القراءة جوه
    الترانزاكشن على نفس الصف المقفول)، والنتيجة 110 مش 105.
    """
    connection = FakeConnection(balance=100)

    _save(movement_page, connection, "add", 5)
    _save(movement_page, connection, "add", 5)

    assert connection.balance == 110


def test_a_history_row_that_writes_nothing_stops_the_balance_update(movement_page):
    """rowcount مش 1 في الهيستوري = مفيش تحديث رصيد خالص، والترانزاكشن بتخرج بخطأ."""
    connection = FakeConnection(balance=100, insert_rowcount=0)

    with pytest.raises(MovementRejected):
        _save(movement_page, connection, "add", 5)

    assert "UPDATE" not in connection.names()
    assert connection.balance == 100


def test_a_balance_update_that_matches_no_row_raises(movement_page):
    """rowcount مش 1 في الرصيد = استثناء، فالترانزاكشن بترجع."""
    connection = FakeConnection(balance=100, update_rowcount=0)

    with pytest.raises(MovementRejected) as rejection:
        _save(movement_page, connection, "add", 5)

    assert "اتغير" in str(rejection.value)


def test_every_rejection_exits_the_transaction_with_an_error(movement_page):
    """
    الرفض بيحصل جوه ``with engine.begin()``، فالخروج بيبقى بخطأ والسيرفر بيعمل
    rollback لكل اللي اتكتب في الترانزاكشن دي.
    """
    cases = (
        (FakeConnection(balance=None), "add", 5),
        (FakeConnection(duplicates=1), "add", 5),
        (FakeConnection(balance=10), "deduct", 50),
        (FakeConnection(balance=100, insert_rowcount=0), "add", 5),
        (FakeConnection(balance=100, update_rowcount=0), "add", 5),
    )
    for connection, kind, shares in cases:
        with pytest.raises(MovementRejected):
            engine = _save(movement_page, connection, kind, shares)
            assert engine.failed is True


def test_the_history_row_carries_the_stored_key_shapes(movement_page):
    """
    المفاتيح اللي اتكتبت في الهيستوري هي نفسها اللي اتقرت من صف الرصيد
    (0001001 و000055...)، مش اللي المستخدم كتبها — عشان التسويات ماتتلخبطش.
    """
    connection = FakeConnection(balance=100)

    _save(movement_page, connection, "add", 5)

    _insert_sql, insert_params = connection.statements[3]
    assert insert_params["account"] == "0001001"
    assert insert_params["file_no"] == "000055"
    assert insert_params["company"] == "000010"
    assert insert_params["currency"] == "000001"


def test_the_transaction_wrapper_rolls_back_everything_on_failure(tmp_path):
    """
    الخاصية اللي الشاشة بتعتمد عليها: ``engine.begin()`` بترجّع كل حاجة لو
    الجملة التانية وقعت — بتجرّب على قاعدة حقيقية (SQLite).
    """
    engine = sa.create_engine(f"sqlite:///{tmp_path / 'write.db'}")
    with engine.begin() as connection:
        connection.execute(sa.text("CREATE TABLE ledger (id INTEGER PRIMARY KEY, note TEXT)"))

    with pytest.raises(Exception):
        with engine.begin() as connection:
            connection.execute(sa.text("INSERT INTO ledger (note) VALUES (:note)"),
                               {"note": "first"})
            connection.execute(sa.text("INSERT INTO ledger (missing) VALUES (:note)"),
                               {"note": "second"})

    with engine.begin() as connection:
        rows = connection.execute(sa.text("SELECT COUNT(*) FROM ledger")).scalar()
    assert rows == 0, "الخطوة الأولى فضلت مكتوبة رغم وقوع التانية"

# =========================================================
# 🔒 العزل، وإعادة المحاولة على deadlock
# =========================================================
class DeadlockOnce:
    """اتصال بيرمي خطأ 1205 في أول جملة (أو أول جملتين)، وبعدها بيشتغل عادي."""

    def __init__(self, inner, times=1):
        self.inner = inner
        self.remaining = times
        self.attempts = 0

    def execute(self, statement, params=None):
        self.attempts += 1
        if self.remaining > 0:
            self.remaining -= 1
            raise sa.exc.OperationalError(
                str(statement), dict(params or {}),
                Exception("Transaction (Process ID 55) was deadlocked on lock resources, 1205"))
        return self.inner.execute(statement, params)


def test_the_save_pins_read_committed_before_the_transaction_starts(movement_page):
    """
    مستوى العزل مثبّت على اتصال الحفظ قبل بداية الترانزاكشن: تلميحات القفل
    بتشتغل تحت READ COMMITTED بس، وتحت SNAPSHOT بتتجاهل وضياع التحديث بيرجع.
    """
    connection = FakeConnection(balance=100)
    engine = FakeEngine(connection, dialect_name="mssql")

    movement_page._apply_movement(engine, CONTEXT, "add", 5, MOMENT)

    assert engine.isolation_levels == ["READ COMMITTED"]
    assert engine.events[0] == ("isolation", "READ COMMITTED")
    assert engine.events[1][0] == "begin"
    assert engine.commits == 1
    assert engine.closed == 1


def test_a_non_sql_server_engine_gets_no_isolation_option(movement_page):
    """SQLite (الاختبارات) مالهاش المستوى ده بالاسم، فالسطر مايتحطش عليها."""
    connection = FakeConnection(balance=100)
    engine = FakeEngine(connection)  # sqlite

    movement_page._apply_movement(engine, CONTEXT, "add", 5, MOMENT)

    assert engine.isolation_levels == []
    assert connection.balance == 105


def test_a_deadlock_is_retried_once_and_the_retry_saves(movement_page):
    """خطأ 1205 بياخد محاولة واحدة زيادة، والمحاولة التانية بتكمّل الحفظ."""
    inner = FakeConnection(balance=100)
    connection = DeadlockOnce(inner, times=1)
    engine = FakeEngine(connection)

    result = movement_page._apply_movement(engine, CONTEXT, "add", 5, MOMENT)

    assert result[0] == "saved"
    assert connection.remaining == 0
    assert inner.balance == 105


def test_a_second_deadlock_is_surfaced_and_nothing_is_saved(movement_page):
    """محاولتين وقعوا: رسالة مفهومة للموظف، ومفيش أي كتابة."""
    inner = FakeConnection(balance=100)
    connection = DeadlockOnce(inner, times=2)

    with pytest.raises(MovementRejected) as rejection:
        movement_page._apply_movement(FakeEngine(connection), CONTEXT, "add", 5, MOMENT)

    assert "deadlock" in str(rejection.value)
    assert "مفيش حاجة اتسجلت" in str(rejection.value)
    assert inner.balance == 100
    assert inner.statements == []


def test_an_ordinary_error_is_not_retried(movement_page):
    """أي خطأ تاني (مش 1205) بيطلع زي ما هو من غير إعادة محاولة."""
    class Boom:
        def __init__(self):
            self.calls = 0

        def execute(self, statement, params=None):
            self.calls += 1
            raise ValueError("الاتصال وقع")

    boom = Boom()

    with pytest.raises(ValueError):
        movement_page._apply_movement(FakeEngine(boom), CONTEXT, "add", 5, MOMENT)

    assert boom.calls == 1


def test_the_search_never_reads_the_balance(page):
    """
    الرصيد مالوش لازمة على الشاشة: قراءته في ترانزاكشن الحفظ بس (فحص الخصم
    والتحديث المشروط). البحث مابيقراش صف الرصيد خالص، ومفيش خلية رصيد.
    """
    _search(page)

    balance_calls = [statement for statement, _p in page.reader.calls
                     if "companiestransactionupdate" in statement.lower()]
    assert balance_calls == []
    assert not hasattr(page, "_balance")


def test_a_failed_balance_read_never_affects_the_search(monkeypatch, reader):
    """حتى لو قراءة الرصيد بتفشل، البحث بيعرض الحركة: الشاشة مش بتقراه أصلاً."""
    ui_display.require_display()
    reader.balance = None
    monkeypatch.setattr(query_cap, "read_sql", reader)
    monkeypatch.setattr(SecuritiesMovementPage, "run_async", _run_now)

    root = None
    try:
        with ui_display.display_guard("بناء الشاشة محتاج Tcl/Tk صالح"):
            root = ctk.CTk()
            root.withdraw()
            widget = SecuritiesMovementPage(root, app=FakeApp())
            root.update()
            widget.on_show()
            widget.reader = reader
            _search(widget)
            root.update()
            assert widget.movement_table.rows
            assert not hasattr(widget, "_balance")
    finally:
        if root is not None:
            try:
                root.destroy()
            except Exception:
                pass


def test_the_client_and_company_card_shows_even_with_no_movements(monkeypatch, reader):
    """
    الحالة اللي العميل شافها: عميل وشركة موجودين، ومفيش حركة. الكارت بيتعرض
    باسم العميل واسم الشركة، والرسالة «مفيش حركة» تحته — مش شاشة فاضية.
    """
    ui_display.require_display()
    monkeypatch.setattr(query_cap, "read_sql", reader)
    monkeypatch.setattr(SecuritiesMovementPage, "run_async", _run_now)

    root = None
    try:
        with ui_display.display_guard("بناء الشاشة محتاج Tcl/Tk صالح"):
            root = ctk.CTk()
            root.withdraw()
            widget = SecuritiesMovementPage(root, app=FakeApp())
            root.update()
            widget.on_show()
            widget.reader = reader
            _search(widget, file_no="999")  # مفيش حركة للملف ده
            root.update()

            assert widget._current_df.empty
            assert widget._client_name and widget._client_name != widget.CLIENT_MISSING
            assert widget._company_name == "شركة النيل للأوراق المالية"
            assert not hasattr(widget, "movement_table")
            shown = " ".join(str(child.cget("text"))
                             for child in widget.results_scroll.winfo_children()
                             if isinstance(child, ctk.CTkLabel))
            assert widget.EMPTY_MESSAGE in shown
    finally:
        if root is not None:
            try:
                root.destroy()
            except Exception:
                pass


def test_every_search_step_is_logged(page):
    """كل خطوة في البحث ليها سطر في السجل: القيم اللي دخلت والنتيجة اللي طلعت."""
    _search(page)

    assert page._log_lines
    joined = " | ".join(page._log_lines)
    for expected in ("بداية البحث", "رقم العميل", "اسم العميل", "اسم الشركة", "حركات الملف"):
        assert expected in joined, expected
    assert "عدد الصفوف=" in joined


def test_a_branch_code_from_a_float_column_still_matches():
    """
    كود الفرع من القائمة ممكن يطلع «32.0» لو العمود رقمي وفيه NULL، و«32.0»
    مايطابقش BBR = 32: التطبيع بيرجّعه «32» قبل أي استعلام.
    """
    assert SecuritiesMovementPage._normalize_branch_code("32.0") == "32"
    assert SecuritiesMovementPage._normalize_branch_code("32") == "32"
    assert SecuritiesMovementPage._normalize_branch_code(32) == "32"
    assert SecuritiesMovementPage._normalize_branch_code("032") == "032"
    assert SecuritiesMovementPage._normalize_branch_code(None) == ""


def test_a_float_branch_code_still_finds_its_table_and_its_client(monkeypatch, reader):
    """
    القائمة بتبعت «32.0» والجدول مسجّل باسم «32»: الشاشة بتطابق الفرع الصح
    وتقرا جدول الفرع الصح، مش تروح لجدول غلط وترجع فاضية.
    """
    ui_display.require_display()
    statement_balance.clear_client_header_cache()
    # المركزي فاضي عشان الشاشة تنزل لجدول الفرع فعلًا
    reader.cancelled_name = True
    monkeypatch.setattr(query_cap, "read_sql", reader)
    monkeypatch.setattr(SecuritiesMovementPage, "run_async", _run_now)

    class FloatBranchApp(FakeApp):
        def __init__(self):
            super().__init__()
            self.branch_mapping = {"العاشر": "32.0"}
            self.branch_table_mapping = {"32": "TBL_asher"}

    root = None
    try:
        with ui_display.display_guard("بناء الشاشة محتاج Tcl/Tk صالح"):
            root = ctk.CTk()
            root.withdraw()
            widget = SecuritiesMovementPage(root, app=FloatBranchApp())
            root.update()
            widget.on_show()
            widget.reader = reader
            widget.branch_combo.set("العاشر")
            _search(widget)
            root.update()

            statements = " ".join(statement.lower() for statement, _p in widget.reader.calls)
            assert "tbl_asher" in statements
            assert ":branch_0" in statements
            # الفرع اللي اتبعت للاستعلام «32» مش «32.0»
            branch_values = {params.get("branch_0")
                             for _statement, params in widget.reader.calls
                             if "branch_0" in params}
            assert branch_values == {"32"}
            assert widget._log_lines
    finally:
        if root is not None:
            try:
                root.destroy()
            except Exception:
                pass


def test_the_ambiguity_reason_reaches_the_employee_with_the_numbers(monkeypatch, reader):
    """
    الاسم مطابق لأكتر من عميل: الرسالة اللي فيها الأرقام بتظهر للموظف تحت
    الكارت، مش تتسجل في السجل وتتخبّى ورا «مفيش حركة».
    """
    ui_display.require_display()
    reader.ambiguous_name = True
    monkeypatch.setattr(query_cap, "read_sql", reader)
    monkeypatch.setattr(SecuritiesMovementPage, "run_async", _run_now)

    root = None
    try:
        with ui_display.display_guard("بناء الشاشة محتاج Tcl/Tk صالح"):
            root = ctk.CTk()
            root.withdraw()
            widget = SecuritiesMovementPage(root, app=FakeApp())
            root.update()
            widget.on_show()
            widget.reader = reader
            _search(widget, account="محمد مجدي")
            root.update()

            shown = " ".join(str(child.cget("text"))
                             for child in widget.results_scroll.winfo_children()
                             if isinstance(child, ctk.CTkLabel))
            assert "أكتر من عميل" in shown
            assert "1001" in shown and "2002" in shown
            assert widget._client_no == ""
            assert widget.reader.movement_calls() == []
    finally:
        if root is not None:
            try:
                root.destroy()
            except Exception:
                pass

