# -*- coding: utf-8 -*-
"""
فحص البيئة قبل تشغيل البرنامج.

الهدف: لو الجهاز ناقصه حاجة (نسخة بايثون، مكتبة، درايفر ODBC، Tk)
المستخدم يشوف رسالة واضحة فيها الحل، مش stack trace أو كراش عند أول استعلام.
"""
import os
import platform
import sys

PYTHON_MIN = (3, 10)
PYTHON_MAX_EXCLUSIVE = (3, 13)

REQUIRED_MODULES = [
    ("pandas", "pandas"),
    ("sqlalchemy", "SQLAlchemy"),
    ("pyodbc", "pyodbc"),
    ("openpyxl", "openpyxl"),
    ("customtkinter", "customtkinter"),
    ("tksheet", "tksheet"),
    ("reportlab", "reportlab"),
    ("xlsxwriter", "XlsxWriter"),
    ("PIL", "Pillow"),
    ("bidi", "python-bidi"),
    ("arabic_reshaper", "arabic-reshaper"),
]

OPTIONAL_MODULES = [
    # python-dotenv مش مطلوبة للتشغيل: مستوردة في config.py بس، والملف ده مش
    # على مسار التشغيل. كانت مطلوبة هنا فكانت النسخة المبنية بتقفل وتقول
    # «مكتبات ناقصة» وهي مش محتاجاها.
    ("dotenv", "python-dotenv", "قراءة .env لو حد استخدم config.py"),
    ("xlrd", "xlrd", "قراءة ملفات .xls القديمة"),
    ("python_calamine", "python-calamine", "قراءة الإكسل بسرعة"),
]

SQL_DRIVER_PREFIX = "ODBC Driver"
DEFAULT_SQL_DRIVER = "ODBC Driver 17 for SQL Server"


def check_python_version(version=None):
    """يرجّع رسالة مشكلة لو نسخة بايثون مش مدعومة، وإلا None."""
    info = version or sys.version_info
    current = (info[0], info[1])
    if current < PYTHON_MIN or current >= PYTHON_MAX_EXCLUSIVE:
        return (
            f"نسخة Python غير مدعومة: {platform.python_version()}. "
            f"المطلوب من {PYTHON_MIN[0]}.{PYTHON_MIN[1]} لـ "
            f"{PYTHON_MAX_EXCLUSIVE[0]}.{PYTHON_MAX_EXCLUSIVE[1] - 1}."
        )
    return None


def is_frozen_build():
    """
    البرنامج شغال من نسخة مبنية (Nuitka standalone) مش من السورس؟

    Nuitka بتحط ``__compiled__`` في الجلوبالز، وPyInstaller بتحط ``sys.frozen``.
    """
    return bool(globals().get("__compiled__")) or bool(getattr(sys, "frozen", False))


def missing_modules(importer=None):
    """أسماء المكتبات المطلوبة اللي مش متثبتة."""
    import importlib

    importer = importer or importlib.import_module
    missing = []
    for module_name, package_name in REQUIRED_MODULES:
        try:
            importer(module_name)
        except Exception:
            missing.append(package_name)
    return missing


def optional_missing(importer=None):
    """مكتبات اختيارية ناقصة (مش بتمنع التشغيل)."""
    import importlib

    importer = importer or importlib.import_module
    missing = []
    for module_name, package_name, purpose in OPTIONAL_MODULES:
        try:
            importer(module_name)
        except Exception:
            missing.append(f"{package_name} ({purpose})")
    return missing


def available_sql_drivers(driver_lister=None):
    """أسماء درايفرات ODBC المتاحة على الجهاز."""
    if driver_lister is not None:
        return list(driver_lister())
    try:
        import pyodbc
        return list(pyodbc.drivers())
    except Exception:
        return []


def pick_sql_driver(drivers, preferred=DEFAULT_SQL_DRIVER):
    """
    يختار أفضل درايفر SQL Server متاح.

    بيرجّع (اسم الدرايفر أو None، رسالة تحذير أو None).
    """
    drivers = [d for d in (drivers or []) if d]
    if preferred in drivers:
        return preferred, None
    candidates = sorted(
        (d for d in drivers if SQL_DRIVER_PREFIX in d and "SQL Server" in d),
        reverse=True,
    )
    if candidates:
        return candidates[0], f"الدرايفر [{preferred}] مش موجود، هيتم استخدام [{candidates[0]}]."
    return None, (
        f"مفيش ODBC Driver for SQL Server متثبت على الجهاز. "
        f"لو انت الأدمن ثبّت [{preferred}] من Microsoft، "
        "ولو انت مستخدم على سيتركس ابعت الرسالة دي للـ IT."
    )


def check_tk():
    """
    Tk مطلوب لفتح الواجهة.

    الرسالة بتفرّق بين حاجتين مختلفتين خالص:

    - tkinter نفسه مش متاح → «ثبّت tkinter».
    - الفحص نفسه وقع (زي `importlib.util` اللي مكانش مستورد في نسخة قديمة،
      فطلع AttributeError بدل ما يفحص tkinter) → الرسالة بتقول إن الفحص هو
      اللي فشل، ومش بتدّعي إن tkinter ناقص.

    قبل كده كان `except Exception` واحد بيحوّل أي غلطة لرسالة «Tk مش متاح»،
    فأي عيب في الفحص كان بيبعت المستخدم يدوّر في جهازه على سبب مش موجود.
    """
    import importlib.util
    try:
        if importlib.util.find_spec("tkinter") is None:
            return "Tk مش متاح في نسخة بايثون دي (tkinter مش موجود). ثبّت tkinter."
        import tkinter  # noqa: F401  (لازم نتأكد إنه بيفتح فعلاً مش بس موجود)
        return None
    except ImportError as exc:
        return f"Tk مش متاح في نسخة بايثون دي ({exc}). ثبّت tkinter."
    except Exception as exc:  # noqa: BLE001 - أي فشل تاني هو عيب في الفحص
        return (
            f"تعذر فحص Tk ({type(exc).__name__}: {exc}). "
            "دي مشكلة في الفحص نفسه، مش دليل إن tkinter ناقص — "
            "للتأكد شغّل: python -c \"import tkinter; print(tkinter.TkVersion)\""
        )


def collect_problems(require_tk=True):
    """كل المشاكل المانعة للتشغيل (قائمة نصوص)."""
    problems = []
    version_problem = check_python_version()
    if version_problem:
        problems.append(version_problem)

    if require_tk:
        tk_problem = check_tk()
        if tk_problem:
            problems.append(tk_problem)

    missing = missing_modules()
    if missing:
        if is_frozen_build():
            # النسخة المبنية (Nuitka) فيها بايثون والمكتبات جواها: مفيش pip
            # يثبت حاجة، والنقص عيب في البناء نفسه مش في جهاز المستخدم.
            problems.append(
                "مكتبات ناقصة في نسخة البرنامج: " + ", ".join(missing)
                + " — النسخة دي مبنية (main.dist) ومفيش pip يثبت فيها حاجة، "
                "فده عيب في البناء نفسه: ابعت الرسالة دي للمطوّر مع اسم الملف ده."
            )
        else:
            problems.append(
                "مكتبات ناقصة: " + ", ".join(missing)
                + " — لو انت الأدمن: pip install -r requirements.txt، "
                "ولو انت مستخدم على سيتركس: ابعت الرسالة دي للـ IT، مش محتاج صلاحيات عندك."
            )
    return problems


def user_space_warnings():
    """
    فحص مساحة المستخدم (Citrix): البرنامج بيكتب فيها الإعدادات واللوج.

    بيرجع قائمة تحذيرات — مش مشاكل مانعة، لأن البرنامج بيدور على بديل لوحده.
    """
    warnings = []
    try:
        import app_paths
        directory = app_paths.user_data_dir()
        if not app_paths.is_writable(directory):
            warnings.append(
                f"مساحة المستخدم [{directory}] مش قابلة للكتابة — الإعدادات واللوج هيتحفظوا في مساحة مؤقتة. "
                "كلم الـ IT لو الملفات مش بتتحفظ."
            )
    except Exception as exc:
        warnings.append(f"تعذر فحص مساحة المستخدم: {exc}")
    return warnings


def config_warnings():
    """تحذير لو البرنامج شغال على النسخة البديلة أو مفيش إعدادات خالص."""
    try:
        import config_store
        source = config_store.resolve_config_source()
        if source.kind == "missing":
            return [source.describe()]
        if source.is_fallback:
            return [source.describe()]
        return list(source.warnings)
    except Exception as exc:
        return [f"تعذر فحص مصدر الإعدادات: {exc}"]


def describe_environment():
    """وصف مختصر للبيئة (يظهر في اللوج وفي رسالة المشاكل)."""
    return (
        f"Python {platform.python_version()} | {platform.system()} {platform.release()} | "
        f"المسار: {sys.executable}"
    )


def startup_report(require_tk=True):
    """
    يرجّع (مشاكل، تحذيرات) للعرض عند بدء البرنامج.

    لو فيه درايفر SQL متاح غير الافتراضي، بيحدده في DB_DRIVER تلقائياً.
    """
    problems = collect_problems(require_tk=require_tk)
    warnings = []

    driver, driver_note = pick_sql_driver(available_sql_drivers())
    if driver is None:
        problems.append(driver_note)
    else:
        if driver_note:
            warnings.append(driver_note)
        if not os.getenv("DB_DRIVER"):
            os.environ["DB_DRIVER"] = driver

    missing_optional = optional_missing()
    if missing_optional:
        warnings.append("مكتبات اختيارية ناقصة: " + ", ".join(missing_optional))

    warnings.extend(user_space_warnings())
    warnings.extend(config_warnings())

    return problems, warnings
