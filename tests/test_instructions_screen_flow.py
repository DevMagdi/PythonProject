# -*- coding: utf-8 -*-
"""
شاشة «الاستفسار عن تعليمات عميل»: الاسم مش بيمسك الشاشة.

الاختبارات دي بتشغّل كود الشاشة الحقيقي من غير نافذة: tkinter وcustomtkinter
وtksheet متبدّلين بوحدات وهمية، والـself كائن بيسجّل اللي اتكتب على الويدجت،
وقارئ الداتابيز وهمي بيفرّق بين الاستعلامات من نص الـSQL.

اللي بيثبته: تعليمات العميل بتترسم الأول والاسم بيوصل بعدها على اللابل،
واسم الملغاة بيوصل بعلامته، والاسم المتأخر بيتجاهل لو الموظف غيّر البحث،
وعميل بلا تعليمات بيتعرض اسمه وتحته سطر «لا توجد تعليمات»، والمهلة بتتكتب
باسم الخطوة في سجل الخطوات، والميزانية واحدة للخطوات التلاتة. اللي مش بيثبته:
رسم الويدجت الحقيقي (RTL والخط) ووقت الاستعلام على سيرفر البنك.
"""
import importlib
import sys
import threading
import time
import types

import pandas as pd
import pytest

import statement_balance

STUBBED = ("tkinter", "tkinter.filedialog", "tkinter.messagebox", "tkinter.ttk",
           "customtkinter", "tksheet")

TIMEOUT_EXC = Exception(
    "('HY00', '[HY00] [Microsoft][ODBC Driver 17 for SQL Server]Query timeout expired')"
)

INSTRUCTIONS = [{"tmm": 1, "tnm1": "تعليمات", "tnm2": "", "tdat": "20261201", "tmh": 1}]
CENTRAL = [{"BBR": "10", "BCLNT": "000010", "BNAME": "جلال سعد حسن شعبان",
            "BADRS3": "شارع النيل", "BADRS4": "القاهرة"}]
CANCELLED = [{"EBBR": "10", "EBCLNT": "000010", "EBNAME": "سوميه عبد الستار السيد",
              "EBADRS1": "5 شارع الجلاء", "EBADRS2": "", "EBADRS3": "القاهرة",
              "EBADRS4": "مصر"}]


class Widget:
    """ويدجت وهمي: بيسجّل النص، وبيسمح بالـpack/configure/bind زي الأصلي."""

    def __init__(self, *args, **kwargs):
        self.kwargs = dict(kwargs)
        self.text = kwargs.get("text")
        self.value = kwargs.get("placeholder_text", "")
        self.children = []
        parent = args[0] if args else None
        if isinstance(parent, Widget) and "children" in getattr(parent, "__dict__", {}):
            parent.children.append(self)

    def pack(self, *a, **k):
        return self

    def pack_propagate(self, *a, **k):
        return self

    def grid(self, *a, **k):
        return self

    def configure(self, **kwargs):
        self.kwargs.update(kwargs)
        if "text" in kwargs:
            self.text = kwargs["text"]

    def bind(self, *a, **k):
        return self

    def destroy(self):
        pass

    def winfo_children(self):
        return list(self.children)

    def delete(self, *a, **k):
        pass

    def insert(self, *a, **k):
        pass

    def get(self):
        return self.value

    def set(self, value):
        self.value = value

    def focus(self):
        pass


def _stub_module(name, buttons):
    """موديول وهمي: أي اسم جواه بيرجّع كلاس ويدجت، وأي زر بيسجّل أمره."""
    module = types.ModuleType(name)

    def __getattr__(attr):
        if attr.startswith("__"):
            raise AttributeError(attr)
        made = type(attr, (Widget,), {})

        def init(self, *a, **k):
            Widget.__init__(self, *a, **k)
            if "command" in k:
                buttons.append(k["command"])

        made.__init__ = init
        return made

    module.__getattr__ = __getattr__
    return module


class FakeConnection:
    """اتصال وهمي: المهلة بتتسجّل عليه زي ما database.query_timeout بتعمل."""

    def __init__(self):
        self.timeout = 8
        self.connection = None


class FakeEngine:
    def __init__(self):
        self.connections = []

    def connect(self):
        connection = FakeConnection()
        self.connections.append(connection)

        class Context:
            def __enter__(self):
                return connection

            def __exit__(self, *exc):
                return False

        return Context()


class FakeStepLogger:
    def __init__(self):
        self.calls = []

    def log(self, message, type="INFO", indent=0):
        self.calls.append((message, type))


class FakeApp:
    def __init__(self):
        self.branch_table_mapping = {"10": "[dbo].[Clients_Cairo]"}
        self.sys_logger = FakeStepLogger()


class FakeReader:
    """بيرد على قراءة التعليمات والخطوات التلاتة حسب نص الـSQL."""

    def __init__(self, instructions=None, central=None, primary=None,
                 cancelled=None, cancelled_timeout=False, central_sleep=0.0):
        self.instructions = instructions if instructions is not None else INSTRUCTIONS
        self.central = central or []
        self.primary = primary or []
        self.cancelled = cancelled or []
        self.cancelled_timeout = cancelled_timeout
        self.central_sleep = central_sleep
        self.calls = []

    def __call__(self, sql, con, *args, **kwargs):
        text = " ".join(str(sql).split())
        upper = text.upper()
        self.calls.append((text, getattr(con, "timeout", None)))
        if "TBL_INSTRUCTIONSBANKACCOUNTS" in upper:
            return pd.DataFrame(self.instructions)
        if "TBL_CANCELLEDCLIENTS" in upper:
            # الجدول لسه مااتعملش على السيرفر: الشاشة بترجع للمسار القديم
            return pd.DataFrame(columns=["has_rows"])
        if "TBL_CLIENT_NAME" in upper:
            time.sleep(self.central_sleep)
            return pd.DataFrame(self.central)
        if "EBCLNT" in upper:
            if self.cancelled_timeout:
                raise TIMEOUT_EXC
            return pd.DataFrame(self.cancelled)
        if "BCLNT" in upper:
            return pd.DataFrame(self.primary)
        raise AssertionError("استعلام غير متوقع: " + text[:80])


class RecordingThread(threading.Thread):
    """خيط بيتسجّل عشان الاختبار يستناه بدل ما ينام ويتمنى."""

    created = []

    def __init__(self, *args, **kwargs):
        threading.Thread.__init__(self, *args, **kwargs)
        RecordingThread.created.append(self)


class Screen:
    """شاشة مبنية بكودها الحقيقي: بندوس «بحث» وبنلفّ طابور الواجهة بإيدينا."""

    def __init__(self, module, reader, client="10", branch="القاهرة"):
        self.module = module
        self.reader = reader
        self.buttons = []
        self.pending = []
        self.lock = threading.Lock()

        module.query_cap.read_sql = reader
        module.threading = types.SimpleNamespace(Thread=RecordingThread)
        page = module.InstructionsPage.__new__(module.InstructionsPage)
        page.app = FakeApp()
        page.branch_mapping = {branch: ("10", branch)}
        page.branch_table_mapping = {"10": "[dbo].[Clients_Cairo]"}
        page.fix_arabic_name = lambda name: name
        page._get_db_connection = lambda: FakeEngine()
        page.after = self._after
        page.build()
        page.ent_instructions_cust_no.value = client
        page.cmb_instructions_branch.value = branch
        self.page = page

    def _after(self, _ms, callback):
        with self.lock:
            self.pending.append(callback)

    def search(self):
        """بيدوس «بحث» (زر المسح هو الأول، البحث هو التاني)."""
        self.module.statement_balance.clear_client_header_cache()
        before = len(RecordingThread.created)
        self.buttons[1]()
        for thread in RecordingThread.created[before:]:
            thread.join(timeout=60)

    def drain_one(self, timeout=0.5):
        deadline = time.time() + timeout
        while time.time() < deadline:
            with self.lock:
                if self.pending:
                    callback = self.pending.pop(0)
                    break
            time.sleep(0.01)
        else:
            return False
        callback()
        return True

    def drain_all(self, timeout=0.3, limit=200):
        """
        بيفرّغ طابور الواجهة، بس بعدد محدود.

        من غير الحد ده، أي callback بيعيد جدولة نفسه (زي retry_later لما مفيش
        فروع) بيخلي الاختبار يلف للأبد بدل ما يفشل ويقول السبب.
        """
        for _ in range(limit):
            if not self.drain_one(timeout=timeout):
                return
        raise AssertionError(
            "طابور الواجهة مش بيفضى: فيه callback بيعيد جدولة نفسه"
        )

    @property
    def label(self):
        widget = getattr(self.page, "_client_name_label", None)
        return None if widget is None else widget.text


@pytest.fixture
def page_module(monkeypatch):
    buttons = []
    for name in STUBBED:
        monkeypatch.setitem(sys.modules, name, _stub_module(name, buttons))
    sys.modules["tkinter"].messagebox = sys.modules["tkinter.messagebox"]
    sys.modules["tkinter"].filedialog = sys.modules["tkinter.filedialog"]
    for name in [m for m in list(sys.modules) if m == "gui" or m.startswith("gui.")]:
        monkeypatch.delitem(sys.modules, name)
    module = importlib.import_module("gui.pages.instructions")

    class Table:
        def __init__(self, parent, columns, **kwargs):
            self.columns = columns
            self.rows = None

        def pack(self, *a, **k):
            return self

        def set_rows(self, rows, more=False):
            self.rows = rows

    module.DataTable = Table
    module.BUTTONS = buttons
    yield module

    # الاختبار ده بيستبدل حاجات جوه موديولات gui مباشرة (read_sql، threading،
    # DataTable، BUTTONS) وبيسيب كاش الاسم مليان. بنرمي موديولات gui من
    # sys.modules بعد كل اختبار، فالاختبار اللي بعده يستوردها نضيفة — بدل ما
    # التسريب يوصل لاختبارات الشاشات الحقيقية اللي بتتشغّل في الـ CI بس.
    reset_gui_modules()


def reset_gui_modules():
    """
    يرجّع حالة الموديولات زي ما كانت قبل الاختبار.

    gui.query_cap.read_sql وthreading جوه موديول الشاشة وDataTable وBUTTONS
    كلهم بيتبدلوا على الموديولات نفسها، مش بـmonkeypatch. طالما الموديولات
    نفسها بتتشال من sys.modules، الاختبار اللي بعده بيستورد نسخة نضيفة. وكاش
    اسم العميل في statement_balance مالوش علاقة بالاستيراد، فبيتمسح لوحده.
    """
    for name in [m for m in list(sys.modules) if m == "gui" or m.startswith("gui.")]:
        sys.modules.pop(name, None)
    statement_balance.clear_client_header_cache()


def _screen(page_module, **reader_kwargs):
    page_module.BUTTONS.clear()
    screen = Screen(page_module, FakeReader(**reader_kwargs))
    screen.buttons = list(page_module.BUTTONS)
    return screen


def test_the_table_is_on_screen_before_the_name_arrives(page_module):
    """الاسم مش بيمسك الشاشة: الجدول بيرسم بـ«جاري الجلب» والاسم بيوصل بعده."""
    screen = _screen(page_module, central=CENTRAL)
    screen.search()
    assert screen.drain_one(), "الشاشة ما اترسمتش"
    assert screen.label == "👤 اسم العميل: جاري جلب اسم العميل..."
    assert screen.reader.calls[0][0].upper().startswith("SELECT TMM"), \
        "اسم العميل بيتقرا قبل تعليمات العميل"

    screen.drain_all()
    assert screen.label == "👤 اسم العميل: جلال سعد حسن شعبان"


def test_the_name_read_uses_the_header_timeout(page_module):
    """قراءة الاسم على مهلة الاسم (20) مش مهلة التطبيق (8)."""
    screen = _screen(page_module, central=CENTRAL)
    screen.search()
    screen.drain_all()
    name_calls = [call for call in screen.reader.calls
                  if "TBL_CLIENT_NAME" in call[0].upper()]
    assert name_calls, "مفيش قراءة اسم على المسار المركزي"
    assert name_calls[0][1] >= 19, name_calls[0][1]


def test_the_cancelled_name_keeps_its_marker(page_module):
    """الاسم اللي جاي من الملغاة بيوصل بالعلامة زي باقي الشاشات."""
    screen = _screen(page_module, central=[], primary=[], cancelled=CANCELLED)
    screen.search()
    screen.drain_all()
    assert screen.label == "👤 اسم العميل: سوميه عبد الستار السيد (حساب ملغي)"


def test_a_late_name_is_dropped_when_the_employee_searched_again(page_module):
    """الاسم المتأخر مايتكتبش على نتيجة بحث تانية."""
    screen = _screen(page_module, central=CENTRAL)
    screen.search()
    assert screen.drain_one()
    screen.page._search_key = ("11", "الإسكندرية")     # الموظف غيّر البحث
    screen.drain_all()
    assert screen.label == "👤 اسم العميل: جاري جلب اسم العميل..."
    assert screen.page._client_name == page_module.statement_balance.CLIENT_FETCHING


def test_a_client_without_instructions_shows_the_name_and_the_empty_line(page_module):
    """مفيش تعليمات: الاسم بيتقرا ويتعرض، وسطر «لا توجد تعليمات» تحته."""
    screen = _screen(page_module, instructions=[], central=CENTRAL)
    screen.search()
    screen.drain_all()
    assert any("TBL_CLIENT_NAME" in call[0].upper() for call in screen.reader.calls), \
        "الاسم مااتقراش رغم إن الشاشة بتعرضه"
    assert screen.label == "👤 اسم العميل: جلال سعد حسن شعبان"
    texts = [getattr(widget, "text", None)
             for widget in screen.page.instructions_results_scroll.children]
    assert "🔍 لا توجد تعليمات مسجلة لهذا العميل في هذا الفرع" in texts, texts


def test_a_timeout_names_the_step_in_the_step_log(page_module):
    """المهلة بتتسجل باسم الخطوة في سجل الخطوات بتاع البرنامج."""
    screen = _screen(page_module, central=[], primary=[], cancelled_timeout=True)
    screen.search()
    screen.drain_all()
    assert screen.label == "👤 اسم العميل: تعذر جلب اسم العميل (مهلة الاستعلام)"
    calls = screen.page.app.sys_logger.calls
    assert calls, "المهلة ما اتسجلتش في سجل الخطوات"
    step = page_module.statement_balance.HEADER_STEP_NAMES["cancelled"]
    assert step in calls[0][0] and calls[0][1] == "WARNING"


def test_the_three_steps_share_one_budget(page_module):
    """خطوة بطيئة بتاكل من ميزانية اللي بعدها بدل ما كل خطوة تاخد 20 لوحدها."""
    screen = _screen(page_module, central=[], primary=[], cancelled=CANCELLED,
                     central_sleep=2.0)
    screen.search()
    screen.drain_all()
    timeouts = [call[1] for call in screen.reader.calls if call[1] is not None]
    assert len(timeouts) >= 2, timeouts
    assert timeouts[0] >= 19 and timeouts[-1] <= 18, timeouts
    assert screen.label == "👤 اسم العميل: سوميه عبد الستار السيد (حساب ملغي)"


def test_the_reset_helper_clears_the_modules_and_the_cache(page_module):
    """
    اختبار للدالة نفسها: بعد بحث حقيقي (الglobals اتبدلت والكاش اتملى)،
    الدالة بترجّع كل حاجة.
    """
    screen = _screen(page_module, central=CENTRAL)
    screen.search()
    screen.drain_all()
    assert statement_balance._HEADER_CACHE, "المفروض البحث يخزّن الاسم في الكاش"

    reset_gui_modules()

    assert not [m for m in sys.modules if m == "gui" or m.startswith("gui.")]
    assert statement_balance._HEADER_CACHE == {}

    fresh = importlib.import_module("gui.pages.instructions")
    assert fresh.threading is threading, "threading اتسرّب من الاختبار"
    assert fresh.DataTable.__module__.startswith("gui.components"), \
        "DataTable فضل الـ stub"
    assert not hasattr(fresh, "BUTTONS"), "BUTTONS فضلت على الموديول"


# الحراسة الحقيقية: آخر اختبار في الملف، من غير فيكستشر ومن غير ما ينادي
# التنضيف بنفسه. لو الـ teardown اتشال، الاختبار ده بيفشل — عشان كده هو
# اللي بيمنع التسريب إنه يرجع تاني بهدوء.
def test_the_next_test_finds_clean_state():
    mod = sys.modules.get("gui.pages.instructions")
    assert mod is None or (mod.threading is threading
                           and not hasattr(mod, "BUTTONS")), "globals leaked"
    assert statement_balance._HEADER_CACHE == {}, "header cache leaked"
