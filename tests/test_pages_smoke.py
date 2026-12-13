# -*- coding: utf-8 -*-
"""
دخان الواجهة: كل صفحة تحت gui/pages بتتعمل وتترسم فعلاً.

ده الاختبار اللي كان ناقص: 500 اختبار ساكن كانوا بيعدّوا وشاشة زي
`returned_cheques` بتقع على طول بـ NameError أول ما ترسم نص ذهبي، لأن ولا
اختبار منهم كان بيستورد صفحة Tk أو يبنيها.

الاختبار بيعمل لكل صفحة:
  1. يستورد الموديول (بيمسك أي ImportError أو اسم ناقص وقت الاستيراد).
  2. يبني الكلاس جوه نافذة حقيقية (بيمسك NameError وأي خطأ في البناء).
  3. ينادي مساعدات العرض المشتركة (show_loading / show_empty / show_error)،
     لأن دي اللي بترسم الليبلات اللي فيها الثوابت.

من غير شاشة (display) الاختبار بيتخطّى، وعشان كده الـCI بيشغّله تحت xvfb-run.
"""
import importlib
import inspect
import os
import sys

import pytest

tk = pytest.importorskip("tkinter", reason="Tk مش متاح على الجهاز ده")
pytest.importorskip("customtkinter", reason="customtkinter مش متاح على الجهاز ده")
ctk = importlib.import_module("customtkinter")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

PAGES_DIR = os.path.join(ROOT, "gui", "pages")


class AnyWidget:
    """
    بديل فضفاض لأي ويدجت أو دالة في النافذة الرئيسية.

    بيعمل أي حاجة: بيتنادى، بيرجّع نفسه لأي خاصية، وبيتعمل عليه iteration فاضي.
    كده الصفحة اللي بتدور على `master.results_scroll` أو أي مساعد مش بتقع،
    وإحنا لسه بنمسك الأخطاء الحقيقية: الاسم الناقص والاستيراد المكسور.
    """

    # النافذة الحقيقية، عشان سلسلة الـmaster توقف عند حاجة حقيقية
    root = None

    @property
    def master(self):
        return AnyWidget.root

    def __call__(self, *args, **kwargs):
        return self

    def __getattr__(self, name):
        if name.startswith("__") and name.endswith("__"):
            raise AttributeError(name)
        return self

    def __iter__(self):
        # بعض الشاشات بتفكّ ناتج مساعد لاتنين: `frame, box = master._create_premium_select(...)`
        return iter((self, self))

    def __len__(self):
        return 0

    def __getitem__(self, key):
        return self

    def __setitem__(self, key, value):
        pass

    def __bool__(self):
        return True

    def __str__(self):
        return ""

    # قيم رقمية محايدة: الشاشات بتحسب أبعاد ومواضع من مساعدات النافذة الرئيسية
    def __int__(self):
        return 0

    def __index__(self):
        return 0

    def __float__(self):
        return 0.0

    def __add__(self, other):
        return other

    def __radd__(self, other):
        return other

    def __sub__(self, other):
        return other

    def __rsub__(self, other):
        return other

    def __mul__(self, other):
        return other

    def __rmul__(self, other):
        return other

    def __truediv__(self, other):
        return other

    def __rtruediv__(self, other):
        return other

    def __mod__(self, other):
        return other

    def __neg__(self):
        return 0

    def __lt__(self, other):
        return False

    def __le__(self, other):
        return True

    def __gt__(self, other):
        return False

    def __ge__(self, other):
        return True

    def __hash__(self):
        return id(self)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class StubApp:
    """بديل بسيط لـ MainWindow: داتا كافية لبناء الصفحات، ومن غير قاعدة بيانات."""

    branch_mapping = {"الفرع الرئيسي": "001", "فرع مدينة نصر": "002"}
    branch_table_mapping = {"001": "TBL_clients", "002": "TBL_clients2"}
    effective = {}
    audit = None
    user = {"name": "مستخدم اختبار", "role": "admin", "branch": "001"}
    current_user = "مستخدم اختبار"

    def _get_db_connection(self):
        return None

    def nuwairy_load_branches(self):
        return None

    def log_gui(self, *args, **kwargs):
        return None

    def __getattr__(self, name):
        # أي حاجة تانية في MainWindow (ويدجت أو دالة) بترجع بديل فضفاض
        if name.startswith("__") and name.endswith("__"):
            raise AttributeError(name)
        return AnyWidget()


def _page_classes():
    for filename in sorted(os.listdir(PAGES_DIR)):
        if not filename.endswith(".py") or filename == "__init__.py":
            continue
        module_name = f"gui.pages.{filename[:-3]}"
        module = importlib.import_module(module_name)
        for name, obj in vars(module).items():
            if not inspect.isclass(obj) or obj.__module__ != module_name:
                continue
            if issubclass(obj, (tk.Tk, tk.Toplevel, tk.Frame)):
                yield module_name, name, obj


def _silence_dialogs(monkeypatch):
    for func in ("showinfo", "showerror", "showwarning"):
        monkeypatch.setattr(tk.messagebox, func, lambda *a, **k: "ok", raising=False)
    monkeypatch.setattr(tk.messagebox, "askyesno", lambda *a, **k: False, raising=False)
    monkeypatch.setattr(tk.messagebox, "askyesnocancel", lambda *a, **k: False, raising=False)


class FakeMainWindow(ctk.CTk):
    """نافذة رئيسية بديلة: الصفحات القديمة بتدور على خصائص MainWindow في الـmaster."""

    def __init__(self):
        super().__init__()
        AnyWidget.root = self
        self.withdraw()
        self.results_scroll = ctk.CTkScrollableFrame(self)
        self.branch_mapping = dict(StubApp.branch_mapping)
        self.branch_table_mapping = dict(StubApp.branch_table_mapping)
        self.effective = {}
        self.audit = None

    def __getattr__(self, name):
        if name.startswith("__") and name.endswith("__"):
            raise AttributeError(name)
        return AnyWidget()


def _build(cls):
    """يبني الصفحة بأي شكل من الأشكال اللي الكلاس بيقبله."""
    app = StubApp()
    root = FakeMainWindow()
    try:
        try:
            page = cls(root, app=app)
        except TypeError:
            page = cls(root)
        root.update_idletasks()
        return root, page
    except BaseException:
        root.destroy()
        raise


def _exercise(page):
    """ينادي مساعدات العرض المشتركة — دي اللي بترسم الليبلات اللي فيها الثوابت."""
    for helper, args in (("show_loading", ()), ("show_empty", ()), ("show_error", ("نص خطأ",))):
        method = getattr(page, helper, None)
        if callable(method):
            method(*args)


def _tcl_data_missing(exc):
    """
    Tk على الـrunner ناقصه ملفات Tcl (init.tcl) — عيب بيئة، مش عيب في الشاشة.

    حصلت 4 مرات في ليلة واحدة على windows-latest: بايثون بيتثبت من غير مجلد
    `tcl/tcl8.6`، فأول ما Tk يحاول يقرا init.tcl بيرمي TclError. الفرق مهم:
    الصفحة نفسها سليمة، والـrunner هو المكسور.
    """
    return "init.tcl" in str(exc)


def _display_is_available():
    """لو مفيش شاشة (Windows من غير desktop، أو لينكس من غير Xvfb) الاختبار بيتخطّى."""
    try:
        probe = ctk.CTk()
    except tk.TclError as exc:
        if _tcl_data_missing(exc):
            pytest.skip(f"Tk على الـrunner ناقصه ملفات Tcl (init.tcl): {exc}")
        return False
    probe.destroy()
    return True


def test_every_page_imports_and_builds(monkeypatch):
    if not _display_is_available():
        pytest.skip("مفيش شاشة متاحة، شغّل الاختبار تحت xvfb-run على لينكس")

    _silence_dialogs(monkeypatch)

    classes = list(_page_classes())
    assert classes, "مفيش صفحات اتلقت تحت gui/pages"

    failures = []
    for module_name, class_name, cls in classes:
        root = None
        try:
            root, page = _build(cls)
            _exercise(page)
            root.update_idletasks()
        except tk.TclError as exc:
            if _tcl_data_missing(exc):
                # بيئة مكسورة مش صفحة مكسورة: التخطي بسبب واضح، مش فشل
                pytest.skip(f"Tk على الـrunner ناقصه ملفات Tcl (init.tcl): {exc}")
            failures.append(f"{module_name}.{class_name}: {type(exc).__name__}: {exc}")
        except BaseException as exc:  # noqa: BLE001 - عايزين نحصي كل فشل
            failures.append(f"{module_name}.{class_name}: {type(exc).__name__}: {exc}")
        finally:
            if root is not None:
                try:
                    root.destroy()
                except BaseException:
                    pass

    assert not failures, "صفحات وقعت وهي بتتبني:\n" + "\n".join(failures)


def test_the_smoke_test_really_builds_something():
    """حماية من إن الاختبار يبقى بيدور على ولا حاجة ويعدّي."""
    names = [name for _module, name, _cls in _page_classes()]
    assert len(names) >= 20, f"عدد الصفحات قليل: {names}"
