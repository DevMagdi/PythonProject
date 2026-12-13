# -*- coding: utf-8 -*-
"""
app_paths — كل مسارات الملفات في مكان واحد (Citrix Ready).

قاعدتان أساسيتان:

1. مجلد تثبيت البرنامج **للقراءة فقط** (Program Files على سيتركس). البرنامج
   مبيكتبش فيه أبداً: لا كونفج، ولا لوج، ولا ملف مؤقت.
2. أي حاجة بتتكتب وقت التشغيل بتروح مساحة المستخدم الحالي
   (%LOCALAPPDATA%\\FGS_Smart_ETL)، فكل مستخدم على نفس السيرفر ليه ملفاته.

كل الدوال هنا آمنة: لو المسار مش قابل للإنشاء بترجع بديل بدل ما ترمي استثناء،
والنداء بيقول للمستخدم (وللوج) إنه اشتغل على البديل.
"""
import getpass

import identity
import os
import re
import sys
import tempfile

APP_DIR_NAME = "FGS_Smart_ETL"

# متغيرات بيئة للتثبيت/الدعم — أهمها مسار الكونفج المشترك على الشبكة.
ENV_CONFIG_PATH = "FGS_CONFIG_PATH"
ENV_USER_DATA_DIR = "FGS_USER_DATA_DIR"
ENV_INSTALL_DIR = "FGS_INSTALL_DIR"

_SAFE_CHARS = re.compile(r'[\\/*?:"<>|\s]+')


def install_dir():
    """مجلد البرنامج (للقراءة فقط). مش مثبت على C: بشكل ثابت."""
    override = os.environ.get(ENV_INSTALL_DIR)
    if override and str(override).strip():
        return os.path.abspath(str(override).strip())
    if getattr(sys, "frozen", False) or "__compiled__" in globals():
        return os.path.dirname(os.path.abspath(sys.argv[0]))
    return os.path.dirname(os.path.abspath(__file__))


def current_user_name():
    """اسم المستخدم اللي فاتح الجلسة (على سيتركس: المستخدم الحقيقي مش السيرفر)."""
    try:
        name = identity.current_user_name()
    except Exception:
        try:
            name = getpass.getuser()
        except Exception:
            name = os.environ.get("USERNAME") or os.environ.get("USER") or ""
    name = str(name or "").strip()
    return name or "Unknown_User"


def safe_name(value, default="user"):
    """تنظيف اسم للاستخدام في اسم ملف (مفيش \\ أو : ولا مسافات)."""
    cleaned = _SAFE_CHARS.sub("_", str(value or "")).strip("._")
    return cleaned or default


def ensure_dir(path):
    """ينشئ المجلد لو مش موجود. بيرجع True/False بدل ما يرمي استثناء."""
    try:
        os.makedirs(path, exist_ok=True)
        return os.path.isdir(path)
    except Exception:
        return False


def is_writable(path):
    """هل يمكن الكتابة في المسار ده فعلاً؟ (بيختبر بملف مؤقت صغير)."""
    try:
        if not path:
            return False
        probe = os.path.join(path, ".fgs_write_probe")
        with open(probe, "w", encoding="utf-8") as handle:
            handle.write("1")
        os.remove(probe)
        return True
    except Exception:
        return False


def _candidate_user_dirs():
    """أماكن مساحة المستخدم بالترتيب: تجاوز صريح، LOCALAPPDATA، ثم البيت."""
    override = os.environ.get(ENV_USER_DATA_DIR)
    if override and str(override).strip():
        yield os.path.abspath(str(override).strip())
    appdata = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
    if appdata:
        yield os.path.join(appdata, APP_DIR_NAME)
    home = os.path.expanduser("~")
    if home:
        yield os.path.join(home, "." + APP_DIR_NAME)


def user_data_dir():
    """
    مساحة المستخدم للكتابة (إعدادات شخصية، لوج، تصدير، ملفات مؤقتة).

    لو مفيش مساحة قابلة للكتابة بترجع مجلد مؤقت خاص بالمستخدم بدل ما تفشل.
    """
    for candidate in _candidate_user_dirs():
        if ensure_dir(candidate) and is_writable(candidate):
            return candidate

    fallback = os.path.join(tempfile.gettempdir(), APP_DIR_NAME, safe_name(current_user_name()))
    if ensure_dir(fallback):
        return fallback
    return tempfile.gettempdir()


def user_settings_path():
    """ملف الإعدادات الشخصية للمستخدم (مش الكونفج المشترك)."""
    return os.path.join(user_data_dir(), "user_settings.json")


def user_log_dir():
    """مجلد لوجات المستخدم (لوج الخطوات المحلي + سجل التشغيل)."""
    path = os.path.join(user_data_dir(), "logs")
    ensure_dir(path)
    return path


def user_temp_dir():
    """مجلد مؤقت خاص بالمستخدم — مش مجلد التثبيت ولا %TEMP% المشترك."""
    path = os.path.join(user_data_dir(), "temp")
    ensure_dir(path)
    return path


def user_export_dir():
    """المسار الافتراضي للتصدير (قابل للكتابة لكل مستخدم)."""
    path = os.path.join(user_data_dir(), "exports")
    ensure_dir(path)
    return path


def user_log_file(prefix="FIB_ETL_logs"):
    """مسار لوج نصي خاص بالمستخدم، باسم فيه اسم المستخدم."""
    name = f"{prefix}_{safe_name(current_user_name())}.log"
    return os.path.join(user_log_dir(), name)


def crash_log_path():
    """ملف تسجيل الانهيارات — في مساحة المستخدم، مش جنب الـ exe."""
    return user_log_file("FIB_ETL_crash")


def step_log_dir():
    """مجلد لوج الخطوات (JSON Lines) اللي يُستخدم لو الداتابيز مش متاحة."""
    path = os.path.join(user_log_dir(), "steps")
    ensure_dir(path)
    return path


def describe_locations():
    """وصف مختصر للمسارات — يظهر في شاشة الإعدادات واللوج."""
    return {
        "install_dir": install_dir(),
        "user_data_dir": user_data_dir(),
        "log_dir": user_log_dir(),
        "user": current_user_name(),
    }
