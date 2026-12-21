# -*- coding: utf-8 -*-
"""
ربط الشاشة بدالة اسم العميل: النص اللي بيوصل لـ lbl_branch_info فعلاً.

الاختبار ده بيشغّل كود ``NuwairyPage.nuwairy_fetch_accounts`` الحقيقي من غير
نافذة: tkinter وcustomtkinter وtksheet متبدّلين بوحدات وهمية، والـself عبارة
عن كائن بسيط بيسجّل اللي اتكتب على الويدجت. قارئ الداتابيز وهمي بيفرّق بين
الاستعلامات من نص الـSQL.

اللي بيثبته: الشاشة بتشغّل استعلام BCLNT على جدول الفرع، وبتشغّل
استعلام البيانات الملغاة (EBBR + EBCLNT) بس لما الأول فاضي، وبتبعت رقم
الفرع المختار، والنص اللي بيطلع على اللابل هو اللي رجعته الدالة. ولو الشاشة رجعت لاستعلام مكتوب جواها أو لتنسيق خاص بيها،
الاختبار بيفشل. اللي مش بيثبته: رسم الويدجت الحقيقي (RTL والخط).
"""
import importlib
import pathlib
import sys
import types

import pandas as pd
import pytest

import statement_balance

STUBBED = ("tkinter", "tkinter.filedialog", "tkinter.messagebox", "tkinter.ttk",
           "customtkinter", "tksheet")


def _stub_module(name):
    module = types.ModuleType(name)
    classes = {}

    def __getattr__(attr):
        if attr.startswith("__"):
            raise AttributeError(attr)
        if attr not in classes:
            classes[attr] = type(attr, (), {"__init__": lambda self, *a, **k: None})
        return classes[attr]

    module.__getattr__ = __getattr__
    return module


class Messages:
    """messagebox وهمي بيسجّل أي نافذة كانت هتظهر."""

    def __init__(self):
        self.calls = []

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)

        def record(*args, **kwargs):
            self.calls.append((name, args))
            return None

        return record


@pytest.fixture
def page_module(monkeypatch):
    """يستورد gui.pages.nuwairy بـ tkinter مزيّف، ويرجّع الحالة زي ما كانت."""
    before = set(sys.modules)
    for name in STUBBED:
        monkeypatch.setitem(sys.modules, name, _stub_module(name))
    for name in [m for m in sys.modules if m == "gui" or m.startswith("gui.")]:
        monkeypatch.delitem(sys.modules, name)
    module = importlib.import_module("gui.pages.nuwairy")
    yield module
    for name in set(sys.modules) - before:
        if name == "gui" or name.startswith("gui."):
            sys.modules.pop(name, None)


class FakeDbapi:
    """اتصال pyodbc وهمي: المهلة بتتقرا وتتكتب عليه."""

    def __init__(self):
        self.timeout = 8


class FakeConnection:
    """اتصال SQLAlchemy وهمي بيدعم with engine.connect()."""

    def __init__(self):
        self.connection = FakeDbapi()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeEngine:
    def connect(self):
        return FakeConnection()


class FakeWidget:
    def __init__(self, value=""):
        self.value = value
        self.configured = []
        self.master = object()

    def get(self):
        return self.value

    def set(self, value):
        self.value = value

    def configure(self, **kwargs):
        self.configured.append(kwargs)

    def cget(self, key):
        return self.configured[-1].get(key, "") if self.configured else ""


class FakePage:
    def __init__(self):
        self.cmb_branch = FakeWidget("القاهرة")
        self.ent_client_no = FakeWidget("19152")
        self.cmb_acc_type = FakeWidget()
        self.cmb_currency = FakeWidget()
        self.lbl_branch_info = FakeWidget()
        self.sheet = FakeWidget()
        self.branch_mapping = {"القاهرة": "01"}
        self.branch_table_mapping = {"01": "[dbo].[Clients_Cairo]"}
        self.sys_logger = types.SimpleNamespace(log=lambda *a, **k: None)

    def _get_db_connection(self):
        return FakeEngine()


@pytest.fixture(autouse=True)
def _clean_header_cache():
    """الكاش في statement_balance عام على الموديول: كل اختبار يبدأ نضيف."""
    statement_balance.clear_client_header_cache()
    yield
    statement_balance.clear_client_header_cache()


CENTRAL_COLS = ["BNAME", "BADRS3", "BADRS4"]
PRIMARY_COLS = ["Bname", "BADRS3", "BADRS4"]
CANCELLED_COLS = ["EBNAME", "EBADRS1", "EBADRS2", "EBADRS3", "EBADRS4"]


def _run(page_module, monkeypatch, primary, cancelled, cancelled_exc=None, central=None):
    sql_log = []

    def read_sql(query, engine=None, params=None, notice=None, **kwargs):
        sql = str(query)
        sql_log.append((sql, dict(params or {})))
        if "TBL_RESTRICTED" in sql or "Allowed_User" in sql:
            return pd.DataFrame({"Status": ["ALLOWED"]})
        if "TBL_client_name" in sql:
            return central if central is not None else _frame(CENTRAL_COLS)
        if "WHERE BCLNT" in sql:
            return primary
        if "TBL_CancelledClients" in sql:
            # الجدول لسه مااتعملش: الشاشة بترجع للمسار القديم
            return pd.DataFrame(columns=["has_rows"])
        if "WHERE EBBR" in sql:
            if cancelled_exc is not None:
                raise cancelled_exc
            return cancelled
        if "SELECT DISTINCT ngl" in sql:
            return pd.DataFrame({"ngl": ["101"], "ncur": ["001"]})
        if "TBL_Currency" in sql:
            return pd.DataFrame({"FCUR": ["001"], "CNM": ["جنيه"]})
        if "TBL_AccTypes" in sql:
            return pd.DataFrame({"CCOD": ["101"], "CNM": ["جاري"]})
        if "TBL_trx_code" in sql:
            return pd.DataFrame({"ncod1": ["1"], "ntnm": ["إيداع"]})
        raise AssertionError(f"استعلام غير متوقع: {sql}")

    messages = Messages()
    monkeypatch.setattr(page_module.query_cap, "read_sql", read_sql)
    monkeypatch.setattr(page_module, "messagebox", messages)
    page = FakePage()
    page_module.NuwairyPage.nuwairy_fetch_accounts(page)
    return page, sql_log, messages


def _label_text(page):
    texts = [item["text"] for item in page.lbl_branch_info.configured if "text" in item]
    assert texts, "الشاشة محطتش أي نص على lbl_branch_info"
    return texts[-1]


def _frame(columns, *rows):
    return pd.DataFrame(list(rows), columns=columns)


def test_normal_account_label_comes_from_the_primary_query(page_module, monkeypatch):
    primary = _frame(PRIMARY_COLS, ["أحمد علي", "شارع النيل", "الجيزة"])
    page, sql_log, messages = _run(page_module, monkeypatch, primary, _frame(CANCELLED_COLS))

    assert _label_text(page) == statement_balance.client_header_text(primary)
    assert "أحمد علي" in _label_text(page)
    header_sql = [s for s, _p in sql_log if "WHERE BCLNT" in s and "TBL_client_name" not in s]
    assert len(header_sql) == 1 and "WHERE BCLNT" in header_sql[0]
    assert "[dbo].[Clients_Cairo]" in header_sql[0]
    assert not [c for c in messages.calls if c[0] == "showerror"]


def test_empty_primary_label_comes_from_the_cancelled_query(page_module, monkeypatch):
    """حالة العميل اللي مالوش BCLNT واسمه موجود في البيانات الملغاة."""
    cancelled = _frame(CANCELLED_COLS, ["سوميه عبد الستار", "تحفظ المراسلات بالبنك", "", "شبرا", "القاهرة"])
    page, sql_log, messages = _run(page_module, monkeypatch, _frame(PRIMARY_COLS), cancelled)

    text = _label_text(page)
    assert text == statement_balance.client_header_text(_frame(PRIMARY_COLS), cancelled)
    assert "سوميه عبد الستار" in text and statement_balance.NO_CLIENT_HEADER not in text
    header_sql = [(s, p) for s, p in sql_log
                  if "TBL_CancelledClients" not in s
                  and (("WHERE BCLNT" in s and "TBL_client_name" not in s) or "WHERE EBBR" in s)]
    assert [("WHERE BCLNT" in s, "WHERE EBBR" in s) for s, _p in header_sql] == [
        (True, False), (False, True)], "لازم استعلامين مختلفين: BCLNT وبعده EBBR + EBCLNT"
    assert header_sql[0][1] == {"client_no": "19152", "branch_no": "01"}
    assert header_sql[1][1] == {"client_no": "19152", "branch_no": "01"}
    assert not [c for c in messages.calls if c[0] == "showerror"], "ظهرت نافذة خطأ"


def test_both_empty_shows_the_message_and_no_error_dialog(page_module, monkeypatch):
    page, _sql, messages = _run(page_module, monkeypatch,
                                _frame(PRIMARY_COLS), _frame(CANCELLED_COLS))

    assert _label_text(page) == statement_balance.NO_CLIENT_HEADER
    assert not [c for c in messages.calls if c[0] == "showerror"], "ظهرت نافذة خطأ"


def test_null_name_never_reaches_the_label_as_nan(page_module, monkeypatch):
    primary = _frame(PRIMARY_COLS, [float("nan"), None, "القاهرة"])
    page, _sql, _messages = _run(page_module, monkeypatch, primary, _frame(CANCELLED_COLS))

    text = _label_text(page).lower()
    assert "nan" not in text and "none" not in text


def test_the_screen_gives_the_label_exactly_what_the_function_returns(page_module, monkeypatch):
    """لو الشاشة نسّقت النص بنفسها، النص المرجّع من الدالة هيتغيّر وده يفشل."""
    sentinel = "نص-تجريبي-من-الدالة"
    monkeypatch.setattr(statement_balance, "load_client_header",
                        lambda read, table, client_no, branch_no=None, **kw: sentinel)
    page, _sql, _messages = _run(page_module, monkeypatch,
                                 _frame(PRIMARY_COLS, ["x", "y", "z"]), _frame(CANCELLED_COLS))

    assert _label_text(page) == sentinel


def test_the_screen_passes_its_own_table_and_client_to_the_function(page_module, monkeypatch):
    seen = {}

    def spy(read, table, client_no, branch_no=None, **kw):
        seen.update(table=table, client_no=client_no, branch_no=branch_no)
        return "ok"

    monkeypatch.setattr(statement_balance, "load_client_header", spy)
    _run(page_module, monkeypatch, _frame(PRIMARY_COLS), _frame(CANCELLED_COLS))

    assert seen == {"table": "[dbo].[Clients_Cairo]", "client_no": "19152", "branch_no": "01"}


def test_a_query_timeout_shows_a_message_and_no_error_dialog(page_module, monkeypatch):
    """
    اللي حصل على 19152: استعلام EBCLNT طلع بمهلة بعد 30 ثانية. الشاشة لازم
    تقول إن دي مهلة، من غير نافذة خطأ ومن غير ما تقع.
    """
    timeout = RuntimeError(
        "('HY00', '[HY00] [Microsoft][ODBC Driver 17 for SQL Server]"
        "Query timeout expired (0) (SQLExecDirectW)')"
    )
    page, _sql, messages = _run(
        page_module, monkeypatch, _frame(PRIMARY_COLS), None, cancelled_exc=timeout
    )

    assert _label_text(page) == statement_balance.HEADER_TIMEOUT
    assert not [c for c in messages.calls if c[0] == "showerror"], "ظهرت نافذة خطأ"


def test_the_header_is_fetched_off_the_ui_thread_when_the_page_can(page_module, monkeypatch):
    """
    الشاشة بتبعت الاستعلام على run_async (خيط منفصل) وبتحدّث اللابل من نتيجته،
    فالبحث مابيستناش الاسم.
    """
    calls = []

    class AsyncPage(FakePage):
        def run_async(self, work, on_success):
            calls.append("run_async")
            on_success(work())

    monkeypatch.setattr(page_module.query_cap, "read_sql", _read_sql_for(
        _frame(PRIMARY_COLS, ["أحمد علي", "شارع النيل", "الجيزة"]), _frame(CANCELLED_COLS)))
    monkeypatch.setattr(page_module, "messagebox", Messages())
    page = AsyncPage()
    page_module.NuwairyPage.nuwairy_fetch_accounts(page)

    assert calls == ["run_async"], "الشاشة نادت الاستعلام على خيط الـ UI"
    assert "أحمد علي" in _label_text(page)


def test_a_result_that_arrives_after_the_user_changed_the_client_is_dropped(page_module, monkeypatch):
    """لو المستخدم غيّر رقم العميل قبل ما الاسم يرجع، النتيجة القديمة ماتتكتبش."""
    pending = {}

    class AsyncPage(FakePage):
        def run_async(self, work, on_success):
            pending["apply"] = lambda: on_success(work())

    monkeypatch.setattr(page_module.query_cap, "read_sql", _read_sql_for(
        _frame(PRIMARY_COLS, ["أحمد علي", "شارع النيل", "الجيزة"]), _frame(CANCELLED_COLS)))
    monkeypatch.setattr(page_module, "messagebox", Messages())
    page = AsyncPage()
    page_module.NuwairyPage.nuwairy_fetch_accounts(page)

    page.ent_client_no.set("77777")     # المستخدم غيّر البحث قبل ما النتيجة ترجع
    pending["apply"]()
    texts = [item["text"] for item in page.lbl_branch_info.configured if "text" in item]
    assert texts == [page_module.HEADER_LOADING_TEXT], "نتيجة قديمة اتكتبت على اللابل"


def _read_sql_for(primary, cancelled):
    def read_sql(query, engine=None, params=None, notice=None, **kwargs):
        sql = str(query)
        if "TBL_RESTRICTED" in sql or "Allowed_User" in sql:
            return pd.DataFrame({"Status": ["ALLOWED"]})
        if "TBL_client_name" in sql:
            return _frame(CENTRAL_COLS)
        if "WHERE BCLNT" in sql:
            return primary
        if "TBL_CancelledClients" in sql:
            return pd.DataFrame(columns=["has_rows"])
        if "WHERE EBBR" in sql:
            return cancelled
        if "SELECT DISTINCT ngl" in sql:
            return pd.DataFrame({"ngl": ["101"], "ncur": ["001"]})
        if "TBL_Currency" in sql:
            return pd.DataFrame({"FCUR": ["001"], "CNM": ["جنيه"]})
        if "TBL_AccTypes" in sql:
            return pd.DataFrame({"CCOD": ["101"], "CNM": ["جاري"]})
        if "TBL_trx_code" in sql:
            return pd.DataFrame({"ncod1": ["1"], "ntnm": ["إيداع"]})
        raise AssertionError(f"استعلام غير متوقع: {sql}")
    return read_sql


def test_every_search_starts_from_the_loading_placeholder(page_module, monkeypatch):
    """
    أول حاجة بتتكتب على اللابل في أي بحث هي نص «جاري الجلب»، مش نتيجة البحث
    اللي فات. كده مفيش حالة قديمة بتفضل على الشاشة.
    """
    page, _sql, _messages = _run(
        page_module, monkeypatch,
        _frame(PRIMARY_COLS, ["أحمد علي", "شارع النيل", "الجيزة"]), _frame(CANCELLED_COLS))

    texts = [item["text"] for item in page.lbl_branch_info.configured if "text" in item]
    assert texts[0] == page_module.HEADER_LOADING_TEXT
    assert "أحمد علي" in texts[-1]


def test_a_failed_lookup_after_a_successful_one_leaves_no_old_name(page_module, monkeypatch):
    """
    عميل ناجح، وبعده عميل استعلامه وقع بخطأ غير المهلة: اسم العميل الأول
    مايفضلش على اللابل (ولا في meta الكشف، اللي بياخد نص اللابل زي ما هو).
    """

    class AsyncPage(FakePage):
        """زي run_async الحقيقي: بياخد الاستثناء وبيعرضه، مابيرميهوش بره."""

        def __init__(self):
            super().__init__()
            self.errors = []

        def run_async(self, work, on_success):
            try:
                result = work()
            except Exception as exc:
                self.errors.append(str(exc))
                return
            on_success(result)

    def read_sql(query, engine=None, params=None, notice=None, **kwargs):
        sql = str(query)
        client = str((params or {}).get("client_no", ""))
        if "TBL_RESTRICTED" in sql or "Allowed_User" in sql:
            return pd.DataFrame({"Status": ["ALLOWED"]})
        if "TBL_client_name" in sql:
            # الجدول المركزي بيتقرأ بـBBR + BCLNT؛ هنا فاضي عشان الرد ييجي من
            # جدول الفرع زي ما الاختبار ده بيقصد.
            return _frame(CENTRAL_COLS)
        if "WHERE BCLNT" in sql:
            if client == "11111":
                return _frame(PRIMARY_COLS, ["أحمد علي", "شارع النيل", "الجيزة"])
            return _frame(PRIMARY_COLS)
        if "WHERE EBBR" in sql:
            raise ValueError("اسم الجدول غلط")
        if "SELECT DISTINCT ngl" in sql:
            return pd.DataFrame({"ngl": ["101"], "ncur": ["001"]})
        if "TBL_Currency" in sql:
            return pd.DataFrame({"FCUR": ["001"], "CNM": ["جنيه"]})
        if "TBL_AccTypes" in sql:
            return pd.DataFrame({"CCOD": ["101"], "CNM": ["جاري"]})
        if "TBL_trx_code" in sql:
            return pd.DataFrame({"ncod1": ["1"], "ntnm": ["إيداع"]})
        raise AssertionError(f"استعلام غير متوقع: {sql}")

    monkeypatch.setattr(page_module.query_cap, "read_sql", read_sql)
    monkeypatch.setattr(page_module, "messagebox", Messages())
    page = AsyncPage()

    page.ent_client_no.set("11111")
    page_module.NuwairyPage.nuwairy_fetch_accounts(page)
    assert "أحمد علي" in _label_text(page)

    page.ent_client_no.set("22222")
    page_module.NuwairyPage.nuwairy_fetch_accounts(page)

    text = _label_text(page)
    assert "أحمد علي" not in text, "اسم العميل القديم فضل على اللابل"
    assert text == statement_balance.HEADER_ERROR
    assert page.errors, "الخطأ نفسه لازم يظهر للمستخدم زي الأول"


def test_the_export_metadata_takes_the_label_verbatim():
    """
    meta الكشف بياخد نص اللابل زي ما هو (client_info)، فتصفير اللابل هو اللي
    بيمنع اسم قديم من إنه يدخل الملف.
    """
    source = (pathlib.Path(__file__).resolve().parents[1] /
              "gui" / "pages" / "nuwairy.py").read_text(encoding="utf-8")
    assert '"client_info": self.lbl_branch_info.cget("text")' in source
    assert "HEADER_LOADING_TEXT" in source, "البحث مش بيبدأ من نص معروف"
