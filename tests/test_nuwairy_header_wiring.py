# -*- coding: utf-8 -*-
"""
ربط الشاشة بدالة اسم العميل: النص اللي بيوصل لـ lbl_branch_info فعلاً.

الاختبار ده بيشغّل كود ``NuwairyPage.nuwairy_fetch_accounts`` الحقيقي من غير
نافذة: tkinter وcustomtkinter وtksheet متبدّلين بوحدات وهمية، والـself عبارة
عن كائن بسيط بيسجّل اللي اتكتب على الويدجت. قارئ الداتابيز وهمي بيفرّق بين
الاستعلامات من نص الـSQL.

اللي بيثبته: الشاشة بتشغّل استعلام BCLNT على جدول الفرع، وبتشغّل
استعلام EBCLNT بس لما الأول فاضي، والنص اللي بيطلع على اللابل هو اللي
رجعته الدالة. ولو الشاشة رجعت لاستعلام مكتوب جواها أو لتنسيق خاص بيها،
الاختبار بيفشل. اللي مش بيثبته: رسم الويدجت الحقيقي (RTL والخط).
"""
import importlib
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
        return object()


PRIMARY_COLS = ["Bname", "BADRS3", "BADRS4"]
FALLBACK_COLS = ["EBname", "EBADRS3", "EBADRS4"]


def _run(page_module, monkeypatch, primary, fallback, fallback_exc=None):
    sql_log = []

    def read_sql(query, engine=None, params=None, notice=None, **kwargs):
        sql = str(query)
        sql_log.append((sql, dict(params or {})))
        if "TBL_RESTRICTED" in sql or "Allowed_User" in sql:
            return pd.DataFrame({"Status": ["ALLOWED"]})
        if "WHERE BCLNT" in sql:
            return primary
        if "WHERE EBCLNT" in sql:
            if fallback_exc is not None:
                raise fallback_exc
            return fallback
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
    page, sql_log, messages = _run(page_module, monkeypatch, primary, _frame(FALLBACK_COLS))

    assert _label_text(page) == statement_balance.client_header_text(primary)
    assert "أحمد علي" in _label_text(page)
    header_sql = [s for s, _p in sql_log if "BCLNT" in s]
    assert len(header_sql) == 1 and "WHERE BCLNT" in header_sql[0]
    assert "[dbo].[Clients_Cairo]" in header_sql[0]
    assert not [c for c in messages.calls if c[0] == "showerror"]


def test_empty_primary_label_comes_from_the_fallback_query(page_module, monkeypatch):
    """حالة العميل اللي مالوش BCLNT واسمه موجود بـ EBCLNT."""
    fallback = _frame(FALLBACK_COLS, ["Mohamed Ali", "El Nil St", "Giza"])
    page, sql_log, messages = _run(page_module, monkeypatch, _frame(PRIMARY_COLS), fallback)

    text = _label_text(page)
    assert text == statement_balance.client_header_text(_frame(PRIMARY_COLS), fallback)
    assert "Mohamed Ali" in text and statement_balance.NO_CLIENT_HEADER not in text
    header_sql = [(s, p) for s, p in sql_log if "BCLNT" in s]
    assert [("WHERE BCLNT" in s, "WHERE EBCLNT" in s) for s, _p in header_sql] == [
        (True, False), (False, True)], "لازم استعلامين مختلفين: BCLNT وبعده EBCLNT"
    assert all(p == {"client_no": "19152"} for _s, p in header_sql)
    assert not [c for c in messages.calls if c[0] == "showerror"], "ظهرت نافذة خطأ"


def test_both_empty_shows_the_message_and_no_error_dialog(page_module, monkeypatch):
    page, _sql, messages = _run(page_module, monkeypatch,
                                _frame(PRIMARY_COLS), _frame(FALLBACK_COLS))

    assert _label_text(page) == statement_balance.NO_CLIENT_HEADER
    assert not [c for c in messages.calls if c[0] == "showerror"], "ظهرت نافذة خطأ"


def test_null_name_never_reaches_the_label_as_nan(page_module, monkeypatch):
    primary = _frame(PRIMARY_COLS, [float("nan"), None, "القاهرة"])
    page, _sql, _messages = _run(page_module, monkeypatch, primary, _frame(FALLBACK_COLS))

    text = _label_text(page).lower()
    assert "nan" not in text and "none" not in text


def test_the_screen_gives_the_label_exactly_what_the_function_returns(page_module, monkeypatch):
    """لو الشاشة نسّقت النص بنفسها، النص المرجّع من الدالة هيتغيّر وده يفشل."""
    sentinel = "نص-تجريبي-من-الدالة"
    monkeypatch.setattr(statement_balance, "load_client_header",
                        lambda read, table, client_no: sentinel)
    page, _sql, _messages = _run(page_module, monkeypatch,
                                 _frame(PRIMARY_COLS, ["x", "y", "z"]), _frame(FALLBACK_COLS))

    assert _label_text(page) == sentinel


def test_the_screen_passes_its_own_table_and_client_to_the_function(page_module, monkeypatch):
    seen = {}

    def spy(read, table, client_no):
        seen.update(table=table, client_no=client_no)
        return "ok"

    monkeypatch.setattr(statement_balance, "load_client_header", spy)
    _run(page_module, monkeypatch, _frame(PRIMARY_COLS), _frame(FALLBACK_COLS))

    assert seen == {"table": "[dbo].[Clients_Cairo]", "client_no": "19152"}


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
        page_module, monkeypatch, _frame(PRIMARY_COLS), None, fallback_exc=timeout
    )

    assert _label_text(page) == statement_balance.HEADER_TIMEOUT
    assert not [c for c in messages.calls if c[0] == "showerror"], "ظهرت نافذة خطأ"
