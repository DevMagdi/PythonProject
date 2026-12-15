# -*- coding: utf-8 -*-
"""
دخان الواجهة مع قاعدة بيانات غير متاحة.

الاختبار اللي بعده: ``test_pages_smoke`` بيفتح كل صفحة، لكن بقاعدة بيانات
شغالة أو بمستبدل فضفاض. الفشل اللي البنك شافه فعلاً كان حاجة تانية خالص:
السيرفر مش متاح، أو الباسورد غلط، أو الشبكة قطعت — ووقتها:

* الشاشات القديمة بتعيد تحميل الفروع كل 500 مللي ثانية، وكل محاولة بتفتح
  رسالة خطأ مودال، فالرسايل بتتراكم بلا نهاية (12 رسالة في 6 ثواني).
* تحميل الفروع بيعمل اتصال متزامن على خيط الواجهة، فالشاشة بتتجمّد لمدة
  مهلة الاتصال كاملة (5 ثواني افتراضياً) في كل مرة.
* رسالة الخطأ اللي بتوصل للمستخدم فيها نص بايثون خام:
  ``'NoneType' object has no attribute 'cursor'`` بدل
  ``DB_UNAVAILABLE_MESSAGE``.

الاختبار ده بيثبّت التلاتة كعقد واضح، وبيفشل على الكود الحالي لحد ما يتصلحوا:

1. مفيش رسالة للمستخدم فيها اسم استثناء بايثون أو تفاصيل اتصال.
2. صفحة واحدة مابتفتحش أكتر من رسالة خطأ واحدة عند فتحها.
3. فتح الصفحة مابيوقفش خيط الواجهة أكتر من ثانية ونصف.
4. لو البحث فشل، الشاشة بتقول ``DB_UNAVAILABLE_MESSAGE`` بالعربي في مكانها.

من غير شاشة (display) الاختبار بيتخطّى، والـCI بيشغّله تحت ``xvfb-run``.
"""
import importlib
import os
import sys
import time

import pytest

tk = pytest.importorskip("tkinter", reason="Tk مش متاح على الجهاز ده")

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ui_display  # noqa: E402  (المساعد في نفس مجلد الاختبارات)
pytest.importorskip("customtkinter", reason="customtkinter مش متاح على الجهاز ده")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import database  # noqa: E402

# نص بايثون خام ممنوع يظهر للمستخدم: أسماء استثناءات، تفاصيل ODBC، أو stack trace
FORBIDDEN_IN_USER_TEXT = (
    "NameError",
    "AttributeError",
    "TypeError",
    "KeyError",
    "Traceback",
    "NoneType",
    "is not defined",
    "object has no attribute",
    "pyodbc",
    "ODBC Driver",
    "sqlalche.me",
    "mssql+pyodbc",
    "PWD=",
    "UID=",
)

MAX_DIALOGS_PER_PAGE = 1          # رسالة واحدة مفهومة، مش سيل رسايل
MAX_UI_BLOCK_SECONDS = 1.5        # فتح الشاشة مش معلّق على اتصال الداتابيز


def _pump(root, seconds):
    """
    بيشغّل حلقة أحداث حقيقية لمدة ``seconds``.

    مهم يكون ``mainloop`` مش ``update``: الشاشات بترجع نتيجة الخيط بـ
    ``self.after(0, ...)``، وTk بيرفض ``after`` من خيط تاني لو مفيش mainloop
    شغال ("main thread is not in main loop"). الاختبار لازم يشبه التشغيل
    الحقيقي، وإلا بيرمي عيب في الاختبار مش في البرنامج.
    """
    try:
        root.after(int(seconds * 1000), root.quit)
        root.mainloop()
    except Exception:          # النافذة اتقفلت أثناء الاختبار
        return


@pytest.fixture(scope="module")
def app():
    """نافذة حقيقية بقاعدة بيانات بتفشل بسرعة (زي سيرفر مقفول أو باسورد غلط)."""
    # runner ناقصه Tcl/Tk = skip، مش فشل في البرنامج
    ui_display.require_display()
    import gui.main_window as main_window

    real_create_engine = database.DatabaseEngine._create_engine

    def failing_create_engine(self):
        # نفس المسار الحقيقي: المحرك بيبقى None والسبب في last_error
        self.last_error = "فشل الاتصال بقاعدة البيانات."
        return None

    database.DatabaseEngine._create_engine = failing_create_engine
    try:
        with ui_display.display_guard():
            window = main_window.MainWindow(
                license_data={"active": False, "expiry": "N/A", "key_str": ""}
            )
        _pump(window, 0.3)
        yield window
        try:
            window.destroy()
        except Exception:
            pass
    finally:
        database.DatabaseEngine._create_engine = real_create_engine


@pytest.fixture(scope="module")
def recorder(app):
    """يسجّل كل رسالة بتوصل للمستخدم وكل استثناء في كولباك Tk."""
    from tkinter import messagebox

    dialogs = []
    tk_errors = []
    originals = {}

    for name in ("showinfo", "showwarning", "showerror"):
        originals[name] = getattr(messagebox, name)

        def make(fn_name):
            def fake(title=None, message=None, **kwargs):
                dialogs.append({"fn": fn_name, "title": str(title), "message": str(message)})
                return True
            return fake

        setattr(messagebox, name, make(name))

    previous_hook = app.report_callback_exception

    def hook(exc_type, exc_value, exc_tb):
        tk_errors.append(f"{exc_type.__name__}: {exc_value}")

    app.report_callback_exception = hook
    try:
        yield {"dialogs": dialogs, "tk_errors": tk_errors}
    finally:
        for name, fn in originals.items():
            setattr(messagebox, name, fn)
        app.report_callback_exception = previous_hook


def _walk(widget):
    yield widget
    try:
        children = widget.winfo_children()
    except Exception:
        return
    for child in children:
        yield from _walk(child)


def _texts_on_page(page):
    """كل نص ظاهر على الصفحة، من أي حاوية نتائج (القديمة والجديدة)."""
    texts = []
    for widget in _walk(page):
        try:
            value = widget.cget("text")
        except Exception:
            continue
        if value:
            texts.append(str(value))
    return texts


def _search_buttons(page):
    found = []
    for widget in _walk(page):
        if type(widget).__name__ != "CTkButton":
            continue
        try:
            label = str(widget.cget("text"))
        except Exception:
            continue
        if "بحث" in label or "استعلام" in label:
            found.append(widget)
    return found


def _select_branch(app, page):
    """فرع صالح، عشان البحث يوصل لمرحلة الداتابيز بدل ما يقف على التحقق."""
    app.branch_mapping = {"فرع تجريبي": "001"}
    app.branch_table_mapping = {"001": "TBL_DEMO"}
    for attribute in ("branch_combo", "cmb_bal_branch", "cmb_rej_branch", "cmb_stop_branch"):
        try:
            getattr(page, attribute).set("فرع تجريبي")
        except Exception:
            continue


def _fill_entries(page, value="1"):
    for widget in _walk(page):
        if type(widget).__name__ != "CTkEntry":
            continue
        try:
            widget.delete(0, "end")
            widget.insert(0, value)
        except Exception:
            continue


def _page_keys():
    from gui.pages import PAGE_REGISTRY
    return sorted(PAGE_REGISTRY)


@pytest.mark.parametrize("page_key", _page_keys())
def test_page_survives_missing_database(app, recorder, page_key):
    """كل شاشة: بتفتح، بتدوّر، ومابتعرضش نص بايثون خام ولا رسايل متكررة."""
    from gui.constants import DB_UNAVAILABLE_MESSAGE

    recorder["dialogs"].clear()
    recorder["tk_errors"].clear()

    started = time.time()
    app.show_page(page_key)
    open_seconds = time.time() - started
    _pump(app, 0.8)

    page = app.pages.get(page_key)
    assert page is not None, f"الشاشة [{page_key}] ما اتعملتش خالص"

    # 2. مفيش سيل رسايل عند الفتح
    assert len(recorder["dialogs"]) <= MAX_DIALOGS_PER_PAGE, (
        f"شاشة [{page_key}] فتحت {len(recorder['dialogs'])} رسالة في أقل من ثانية: "
        + " | ".join(d["message"][:80] for d in recorder["dialogs"][:3])
    )

    # 1. أي رسالة وصلت للمستخدم لازم تكون نظيفة
    for dialog in recorder["dialogs"]:
        for marker in FORBIDDEN_IN_USER_TEXT:
            assert marker not in dialog["message"], (
                f"رسالة للمستخدم في [{page_key}] فيها تفاصيل بايثون/اتصال ({marker}): "
                f"{dialog['message'][:200]}"
            )

    # البحث: نفس الشاشة، بقاعدة بيانات مش متاحة
    _select_branch(app, page)
    _fill_entries(page)
    buttons = _search_buttons(page)
    if buttons:
        try:
            buttons[0].invoke()
        except Exception as exc:            # noqa: BLE001 - أي خطأ في الزرار فشل
            pytest.fail(f"زر البحث في [{page_key}] رمى: {exc!r}")
        _pump(app, 1.0)

    # 1 + 4. اللي وصل للمستخدم بعد البحث برضه نظيف
    for dialog in recorder["dialogs"]:
        for marker in FORBIDDEN_IN_USER_TEXT:
            assert marker not in dialog["message"], (
                f"رسالة للمستخدم في [{page_key}] فيها ({marker}): {dialog['message'][:200]}"
            )

    for error in recorder["tk_errors"]:
        assert not error, f"كولباك Tk في [{page_key}] رمى: {error}"

    if buttons:
        page_text = " ".join(_texts_on_page(page))
        for marker in FORBIDDEN_IN_USER_TEXT:
            assert marker not in page_text, (
                f"شاشة [{page_key}] بتعرض نص بايثون خام ({marker}) للمستخدم"
            )
        # 4. لو البحث فشل، الرسالة العربية موجودة على الشاشة
        assert DB_UNAVAILABLE_MESSAGE in page_text or recorder["dialogs"], (
            f"شاشة [{page_key}] سابت نتائج فاضية من غير أي رسالة عن قاعدة البيانات"
        )

    # 3. فتح الشاشة مش معلّق على اتصال الداتابيز.
    # تحميل الفروع بقى في خيط منفصل، فالمفروض مافيش تجميد لخيط الواجهة.
    assert open_seconds < MAX_UI_BLOCK_SECONDS, (
        f"فتح شاشة [{page_key}] وقّف خيط الواجهة {open_seconds:.2f} ثانية — "
        "قراءة قاعدة البيانات لازم تبقى بره خيط الواجهة"
    )


def test_no_dialog_flood_over_time(app, recorder):
    """الشاشة اللي بتعيد المحاولة: عشر ثواني على شاشة واحدة = رسايل محدودة."""
    recorder["dialogs"].clear()
    app.show_page("customer_balance")
    _pump(app, 10.0)

    assert len(recorder["dialogs"]) <= MAX_DIALOGS_PER_PAGE, (
        "شاشة customer_balance فتحت "
        f"{len(recorder['dialogs'])} رسالة في 10 ثواني — حلقة after(500, ...) "
        "بلا نهاية، لازم تتشال"
    )


def test_open_page_does_not_block_on_a_slow_connect(recorder):
    """
    اتصال بطيء (سيرفر معلّق) مش لازم يجمّد الواجهة.

    ده نفس اللي بيحصل على سيتركس لما الـVPN يقع: مهلة الاتصال 5 ثواني
    (``database.CONNECT_TIMEOUT_SECONDS``)، وفتح الشاشة بيستنى فيها على خيط
    الواجهة، فالبرنامج كله بيتجمّد في كل محاولة.
    """
    import gui.main_window as main_window

    real_create_engine = database.DatabaseEngine._create_engine
    slow_seconds = 3.0

    def slow_create_engine(self):
        time.sleep(slow_seconds)
        self.last_error = "فشل الاتصال بقاعدة البيانات."
        return None

    database.DatabaseEngine._create_engine = slow_create_engine
    window = None
    try:
        with ui_display.display_guard():
            window = main_window.MainWindow(
                license_data={"active": False, "expiry": "N/A", "key_str": ""}
            )
        recorder["dialogs"].clear()
        started = time.time()
        window.show_page("customer_balance")
        blocked = time.time() - started
        assert blocked < MAX_UI_BLOCK_SECONDS, (
            f"فتح الشاشة وقّف خيط الواجهة {blocked:.2f} ثانية (مهلة الاتصال {slow_seconds:.0f} ثانية). "
            "تحميل الفروع لازم يتنفذ في thread مش على خيط الواجهة."
        )
    finally:
        database.DatabaseEngine._create_engine = real_create_engine
        if window is not None:
            try:
                window.destroy()
            except Exception:
                pass
