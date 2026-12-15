# -*- coding: utf-8 -*-
"""
كل شاشة بتتعمل فعلاً — بالنافذة الرئيسية الحقيقية وبطبقة قاعدة بيانات حقيقية.

ليه الملف ده موجود: تلات عيوب وصلت للسيد النهارده وسويت خضرا مسابتهمش:
اسم اتشال من `gui/__init__.py` (التطبيق مابقاش يفتح)، صفحة `returned_cheques`
بتقع بـNameError وهي بترسم، واستعلام بيرمي على pyodbc. الاختبارات القديمة
كانت بتبص على نصوص ودوال منفصلة، ومحدش منها كان بيبني شاشة.

الاختبار هنا بيعمل اللي التطبيق بيعمله بالظبط:
  - `MainWindow` الحقيقية (مش بديل)، بترخيص وإعدادات في مجلد مؤقت.
  - `MainWindow._create_page` الحقيقية — نفس الـ factory اللي `show_page`
    بتستخدمه، ونفس `PAGE_REGISTRY`.
  - طبقة قاعدة بيانات حقيقية: SQLAlchemy Engine حقيقي، واتصالات حقيقية.
    على وظيفة SQL Server في الـCI بيبقى SQL Server حقيقي عبر
    `FGS_SQLSERVER_DSN`؛ على باقي الوظايف SQLite بنفس الجداول.

حاجة مهمة: أغلب استعلامات البناء بتشتغل في ثريد ويـ`try/except` بيسكت الخطأ،
فالصفحة بتتفتح والغلط مدفون. عشان كده بنحط مستمع `handle_error` على الـEngine
نفسه: أي جملة تفشل بتتسجل هناك ولو الكود مسك الاستثناء، والاختبار بيفشل بيها.

**SQLite مش بديل عن SQL Server:** SQLite مابيفهمش `TOP`، فبنطفي السقف في وضع
SQLite بس (وظيفة SQL Server بتشغّل نفس الاختبار من غير أي إطفاء). و`[dbo].[X]`
بيتحل في SQLite بـATTACH باسم `dbo`، وده اللي بيخلّي نص T-SQL البسيط يشتغل.
"""
import importlib
import inspect
import json
import os
import pathlib
import sys
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ui_display  # noqa: E402

pytest.importorskip("tkinter", reason="tkinter مش متاح على الجهاز ده")
ctk = pytest.importorskip("customtkinter", reason="customtkinter مش متاح على الجهاز ده")

import sqlalchemy as sa  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import gui.query_cap as query_cap  # noqa: E402
from gui.pages import PAGE_REGISTRY  # noqa: E402

SQLSERVER_DSN = os.environ.get("FGS_SQLSERVER_DSN", "").strip()
BACKEND = "sqlserver" if SQLSERVER_DSN else "sqlite"

# الشاشات اللي ليها كلاس تحت gui/pages ومش مربوطة في PAGE_REGISTRY.
# مش في السايد بار ومفيش حد بيفتحها من السجل — بنبنيها برضه، وبنثبت العدد
# عشان لو ظهرت شاشة جديدة مش مسجلة الاختبار يقول.
UNROUTED = {
    "gui.pages.dashboard:DashboardPage",
    "gui.pages.config_page:ConfigPage",
    "gui.pages.reports:ReportsPage",
}

# الجداول اللي الشاشات بتقراها وهي بتبني (وأثناء on_show). مش مخطط البنك كله —
# أقل حاجة تخلّي البناء يعدّي من غير ما يلمس خطأ SQL. مفيش SQL نصي هنا:
# SQLAlchemy هي اللي بتولّد الـDDL، فمفيش f-string جوه استعلام.
SCHEMA = {
    "TBL_Branches": ["BranchCode", "BranchName", "TableName"],
    "TBL_Currency": ["fcur", "cnm"],
    "TBL_GL_Codes": ["snmsubb"],
}

SEED = {
    "TBL_Branches": [("001", "الفرع الرئيسي", "TBL_clients")],
    "TBL_Currency": [("0", "جنيه مصري"), ("1", "دولار")],
    "TBL_GL_Codes": [("الأصول",)],
}


def _tables(metadata, schema=None):
    return {
        name: sa.Table(
            name, metadata,
            *[sa.Column(column, sa.String(200)) for column in columns],
            schema=schema,
        )
        for name, columns in SCHEMA.items()
    }


def _provision(engine, metadata, tables):
    metadata.create_all(engine)
    with engine.begin() as connection:
        for name, rows in SEED.items():
            table = tables[name]
            count = connection.execute(sa.select(sa.func.count()).select_from(table)).scalar()
            if not count:
                connection.execute(
                    table.insert(),
                    [dict(zip(SCHEMA[name], row)) for row in rows],
                )


def _sqlite_engine(main_path, dbo_path):
    """
    SQLite مع schema اسمه `dbo`.

    الشاشات بتكتب `[dbo].[TBL_x]`، وده في SQLite معناه schema مش موجود. بنعمل
    ATTACH لملف تاني باسم dbo على **كل اتصال** (مش مرة واحدة)، لأن الشاشات
    بتفتح اتصالات من الـpool ومن ثريدات مختلفة؛ والجداول نفسها بتتعمل جوه الملف
    ده فبتفضل موجودة.
    """
    engine = sa.create_engine(f"sqlite:///{main_path}")

    @sa.event.listens_for(engine, "connect")
    def _attach_dbo(dbapi_connection, connection_record):
        # مسار ملف مؤقت جوه مجلد الاختبار، مش مدخل مستخدم
        dbapi_connection.execute(f"ATTACH DATABASE '{dbo_path}' AS dbo")

    return engine


@pytest.fixture(scope="session")
def db_engine(tmp_path_factory):
    """Engine حقيقي: SQL Server لو الـDSN متظبط، وإلا SQLite بنفس الجداول."""
    errors = []
    if BACKEND == "sqlserver":
        engine = sa.create_engine(SQLSERVER_DSN, pool_pre_ping=True)
        metadata = sa.MetaData()
        _provision(engine, metadata, _tables(metadata))
    else:
        directory = tmp_path_factory.mktemp("screens-db")
        engine = _sqlite_engine(directory / "main.db", directory / "dbo.db")
        metadata = sa.MetaData()
        _provision(engine, metadata, _tables(metadata))
        dbo_metadata = sa.MetaData()
        _provision(engine, dbo_metadata, _tables(dbo_metadata, schema="dbo"))

    statements = []

    @sa.event.listens_for(engine, "before_cursor_execute")
    def _count(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    @sa.event.listens_for(engine, "handle_error")
    def _remember(exception_context):
        # أي جملة بتفشل بتتسجل هنا، حتى لو كود الشاشة مسك الاستثناء وسكت.
        errors.append(exception_context.original_exception)

    engine.smoke_errors = errors
    engine.smoke_statements = statements
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture(autouse=True)
def _sqlite_has_no_top(monkeypatch):
    """
    SQLite مابيعرفش `TOP`، فالسقف بيتطفي في وضع SQLite بس.

    ده مش تعديل على الكود: هو سطر واحد في الاختبار، ومكتوب صريح في التقرير.
    وظيفة SQL Server بتشغّل نفس الملف من غير الإطفاء ده، فالسقف بيتجرّب هناك
    على قاعدة حقيقية بنص T-SQL حقيقي.
    """
    if BACKEND != "sqlite":
        yield
        return
    original = query_cap.capped
    monkeypatch.setattr(query_cap, "capped", lambda sql, cap=query_cap.CAP_ROWS: (sql, False))
    try:
        yield
    finally:
        query_cap.capped = original


# ------------------------------------------------------------------ النافذة الحقيقية

@pytest.fixture()
def window(monkeypatch, tmp_path, db_engine):
    """MainWindow حقيقية: إعدادات معزولة، محرك قاعدة البيانات الحقيقي، بدون مودالات."""
    import tkinter as tk

    import gui.main_window as main_window

    ui_display.require_display()
    monkeypatch.setenv("FGS_USER_DATA_DIR", str(tmp_path / "userdata"))
    monkeypatch.setenv("FGS_CONFIG_PATH", str(tmp_path / "shared_config.json"))
    monkeypatch.setattr(main_window.MainWindow, "_get_db_connection", lambda self: db_engine)
    monkeypatch.setattr(main_window.MainWindow, "start_security_monitor", lambda self: None)

    dialogs = []
    for name in ("showerror", "showwarning", "showinfo"):
        monkeypatch.setattr(tk.messagebox, name,
                            lambda *args, _name=name, **kwargs: dialogs.append((_name, args)), raising=False)

    with ui_display.display_guard("بناء النافذة الحقيقية محتاج Tcl/Tk صالح"):
        app = main_window.MainWindow(license_data={"active": False, "expiry": "N/A"})
    app.withdraw()
    app.dialogs = dialogs

    # Tk بيطبع استثناءات الـcallbacks على stderr وبيكمّل — يعني NameError جوه
    # `after(0, lambda: ...)` كان بيعدّي من غير ما أي اختبار يشوفه.
    callback_errors = []
    app.report_callback_exception = lambda exc, value, tb: callback_errors.append((exc, value))
    app.callback_errors = callback_errors
    try:
        yield app
    finally:
        try:
            app.destroy()
        except Exception:
            pass


def _settle(window, seconds=0.6):
    """يدّي ثريدات البناء الخلفية فرصة تخلص قبل ما نحكم على الاستعلامات."""
    deadline = time.time() + seconds
    while time.time() < deadline:
        window.update()
        time.sleep(0.02)


def _describe(error):
    return f"{type(error).__name__}: {error}"


# ------------------------------------------------------------------ الاختبارات

def test_the_registry_matches_the_page_files():
    """
    حارس الانحراف: كل كلاس صفحة تحت gui/pages لازم يكون مسجّل أو في UNROUTED.

    شاشة جديدة من غير سطر في PAGE_REGISTRY = الشاشة مش هتتفتح أبداً،
    والاختبار ده هو اللي بيقولها.
    """
    registry_targets = set(PAGE_REGISTRY.values())
    found = set()
    for path in sorted(pathlib.Path(ROOT, "gui", "pages").glob("*.py")):
        if path.name == "__init__.py":
            continue
        module_name = f"gui.pages.{path.stem}"
        module = importlib.import_module(module_name)
        for name, obj in vars(module).items():
            if inspect.isclass(obj) and obj.__module__ == module_name:
                found.add(f"{module_name}:{name}")

    missing = sorted(found - registry_targets - UNROUTED)
    stale = sorted(registry_targets - found)
    assert not missing, "صفحات موجودة في الملفات ومش مربوطة في PAGE_REGISTRY: " + ", ".join(missing)
    assert not stale, "PAGE_REGISTRY بيشاور على كلاسات مش موجودة: " + ", ".join(stale)
    assert len(PAGE_REGISTRY) == 25, f"عدد الشاشات المسجلة اتغير: {len(PAGE_REGISTRY)}"
    assert len(UNROUTED) == 3, f"عدد الشاشات غير المسجلة اتغير: {sorted(UNROUTED)}"


def test_every_registered_screen_is_created_by_the_real_factory(window, db_engine):
    """
    كل شاشة في السجل بتتعمل بـ`_create_page` الحقيقية، والاستعلامات اللي بتشتغل
    وهي بتبني لازم تنجح — وإلا الخطأ بيظهر هنا ولو الصفحة مسكته وسكتت.
    """
    db_engine.smoke_errors.clear()
    db_engine.smoke_statements.clear()
    failures = []
    built = []

    for key, target in sorted(PAGE_REGISTRY.items()):
        page = window._create_page(key)
        if page is None:
            detail = window.dialogs[-1] if window.dialogs else "مفيش رسالة"
            failures.append(f"{key} ({target}): الصفحة مااتعملتش — {detail}")
            continue
        if not isinstance(page, ctk.CTkFrame):
            failures.append(f"{key}: اللي رجع مش ويدجت ({type(page)!r})")
            continue
        built.append(key)
        window.update_idletasks()

    _settle(window)

    if db_engine.smoke_errors:
        failures.append(
            "استعلامات فشلت أثناء بناء الشاشات: "
            + "; ".join(sorted({_describe(error) for error in db_engine.smoke_errors}))
        )
    if window.callback_errors:
        failures.append(
            "استثناءات جوه callbacks أثناء البناء: "
            + "; ".join(sorted({f"{exc.__name__}: {value}" for exc, value in window.callback_errors}))
        )
    if window.dialogs:
        failures.append("مودالات ظهرت أثناء البناء: " + repr(window.dialogs[:5]))

    assert not failures, "\n".join(failures)
    assert len(built) == len(PAGE_REGISTRY), f"اتبنى {len(built)} من {len(PAGE_REGISTRY)}"
    # حماية من اختبار بيعمل صفحات ومابيلمسش قاعدة البيانات خالص:
    # الشاشات بتقرا الفروع والعملات وأكواد الأستاذ العام وهي بتبني.
    assert len(db_engine.smoke_statements) >= 3, (
        "الشاشات اتبنت من غير ولا استعلام واحد — يعني طبقة قاعدة البيانات مش موصولة"
    )


def test_every_registered_screen_opens_through_navigation(window):
    """نفس المسار اللي المستخدم بيمشيه: `show_page` (إنشاء + pack + on_show)."""
    failures = []
    for key in sorted(PAGE_REGISTRY):
        try:
            window.show_page(key)
            window.update_idletasks()
        except Exception as exc:  # noqa: BLE001 - عايزين نحصي كل فشل
            failures.append(f"{key}: {_describe(exc)}")
            continue
        if key not in window.pages:
            failures.append(f"{key}: show_page خلّص من غير ما الصفحة تتسجل")
        if window.dialogs:
            failures.append(f"{key}: مودال — {window.dialogs[-1]}")
    if window.callback_errors:
        failures.append(
            "استثناءات جوه callbacks أثناء التنقل: "
            + "; ".join(sorted({f"{exc.__name__}: {value}" for exc, value in window.callback_errors}))
        )
    assert not failures, "\n".join(failures)
    assert set(window.pages) >= set(PAGE_REGISTRY)


def test_the_unrouted_screens_still_build(window):
    """
    الشاشات التلاتة اللي مش في السجل (dashboard / config_page / reports).

    مفيش مسار في التطبيق بيفتحها، فبنبنيها مباشرة — لو اتكسرت هنعرف،
    ولو اتقرر إنها ميتة ده قرار منفصل.
    """
    failures = []
    for target in sorted(UNROUTED):
        module_name, class_name = target.split(":")
        page_class = getattr(importlib.import_module(module_name), class_name)
        try:
            page = page_class(window.content_area, app=window)
            window.update_idletasks()
            page.destroy()
        except Exception as exc:  # noqa: BLE001
            failures.append(f"{target}: {_describe(exc)}")
    assert not failures, "\n".join(failures)


def test_the_real_startup_path_opens_the_window(monkeypatch, tmp_path, db_engine):
    """
    `startup.main` الحقيقي بترخيص سليم: بيبني MainWindow الحقيقية وبيفتح أول شاشة.

    ده المسار اللي السيد بيدوس عليه — اللي كان بيقع بـImportError ولسه مفيش
    اختبار بيعدّي عليه من غير بدائل.
    """
    import license_public_key
    import license_verify
    import startup
    import gui.main_window as main_window

    ui_display.require_display()
    fixture = json.loads((pathlib.Path(ROOT, "tests", "fixtures", "license_test_key.json"))
                         .read_text(encoding="utf-8"))
    monkeypatch.setattr(license_public_key, "PUBLIC_KEY_HEX", fixture["public_key_hex"], raising=False)

    licence_path = tmp_path / "fgs_license.json"
    licence_path.write_text(json.dumps({
        "format": license_verify.FORMAT,
        "payload": fixture["licences"]["good"]["payload"],
        "signature": fixture["licences"]["good"]["signature"],
    }, ensure_ascii=False), encoding="utf-8")

    monkeypatch.setenv("FGS_USER_DATA_DIR", str(tmp_path / "userdata"))
    monkeypatch.setenv("FGS_CONFIG_PATH", str(tmp_path / "shared_config.json"))
    monkeypatch.setattr(main_window.MainWindow, "_get_db_connection", lambda self: db_engine)
    monkeypatch.setattr(main_window.MainWindow, "start_security_monitor", lambda self: None)

    opened = {}

    def fake_mainloop(self):
        opened["pages"] = sorted(self.pages)
        opened["licence_active"] = bool(self.lic_data.get("active"))

    monkeypatch.setattr(main_window.MainWindow, "mainloop", fake_mainloop)

    with ui_display.display_guard("مسار بدء التشغيل الحقيقي محتاج Tcl/Tk صالح"):
        code = startup.main(license_path=str(licence_path))

    assert code == 0, f"startup رجّع {code} — الترخيص منع الفتح"
    assert opened.get("licence_active") is True, "النافذة اتبنت من غير ترخيص فعّال"
    assert "nuwairy" in opened.get("pages", []), f"الشاشة الافتتاحية ماتفتحتش: {opened}"


def test_the_backend_is_reported():
    """تثبيت الواقع: على أي قاعدة بيانات اتشغّل الاختبار ده."""
    assert BACKEND in ("sqlite", "sqlserver")
    if BACKEND == "sqlite":
        assert not SQLSERVER_DSN
