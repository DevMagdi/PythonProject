import datetime
import getpass

import identity
import os
import re
import sys
import threading

import app_paths
import config_store


# 1⃣ مسارات البرنامج — كلها من app_paths (مجلد التثبيت للقراءة فقط)
def get_real_path():
    """مجلد البرنامج (سكريبت أو EXE) — للقراءة فقط، مفيش كتابة فيه."""
    return app_paths.install_dir()


def get_user_data_dir():
    """مجلد خاص بالمستخدم الحالي لحفظ الإعدادات واللوجات (Citrix Ready)"""
    return app_paths.user_data_dir()


def get_config_path(filename="config.json"):
    """
    مسار ملف الإعدادات الفعلي للقراءة.

    على سيتركس: الكونفج المشترك على الـ share، ولو مش متاح بنستخدم النسخة
    البديلة جنب البرنامج. مسار الكتابة وقت التشغيل هو إعدادات المستخدم.
    """
    if filename == config_store.CONFIG_FILENAME:
        return config_store.resolve_config_source().path or os.path.join(app_paths.install_dir(), filename)
    return os.path.join(app_paths.install_dir(), filename)


# 2️⃣ إزالة التكرار والاحتفاظ بنسخة واحدة ذكية ونظيفة
def get_log_path():
    """مسار ذكي لسيتركس: يحفظ اللوج في فولدر خاص بكل مستخدم"""
    return app_paths.user_log_file("FIB_ETL_logs")


class EnterpriseLogger:
    def __init__(self, callback=None):
        self.callback = callback
        self.log_file = get_log_path()

        # 🔥 اسم المستخدم من النظام نفسه مش من متغيرات البيئة (اللي بتتغيّر)
        try:
            self.identity = identity.current_identity()
        except Exception:
            self.identity = {"user": os.environ.get("USERNAME", "Unknown_User"),
                             "source": "env", "session": "", "client": ""}
        self.current_user = self.identity["user"]

    def log(self, message, type="INFO", indent=0):
        timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        prefix = " " * (indent * 4)

        # 🔥 إضافة اسم المستخدم في كل سطر لوج أوتوماتيكياً
        full_msg = f"[{timestamp}] [{type}] [User: {self.current_user}] {prefix}{message}"

        # 1. طباعة في الكونسول (للمبرمج)
        print(full_msg)

        # 2. إرسال للواجهة (للمستخدم)
        if self.callback:
            try:
                self.callback(full_msg + "\n", type)
            except Exception:
                pass

        # 3. 📝 تسجيل في الملف الخاص بالمستخدم في LOCALAPPDATA (بحجم محدود ودوران)
        try:
            from log_rotation import append_line
            append_line(self.log_file, full_msg)
        except Exception:
            pass

        # 4. 🗄️ السجل المركزي (داتابيز + ملف بديل) — كل خطوة بتتسجل في مكان واحد
        try:
            from audit_log import get_step_logger, LEVEL_ERROR, LEVEL_WARN
            level = LEVEL_ERROR if str(type).upper() in ("ERROR", "CRITICAL") else (
                LEVEL_WARN if str(type).upper() == "WARNING" else "STEP")
            get_step_logger().step(
                screen=None,
                step="log",
                description=f"{prefix}{message}",
                status="ERROR" if level == LEVEL_ERROR else "OK",
                level=level,
            )
        except Exception:
            pass


class DataProcessor:
    @staticmethod
    def clean_column_name(col_name):
        if not col_name:
            return "EMPTY_COL"
        col_name = str(col_name).strip().upper()
        # تنظيف الاسم والسماح بالحروف والأرقام فقط
        clean = re.sub(r'[^\w\u0600-\u06FF]+', '_', col_name)
        return clean.strip('_')

    @staticmethod
    def generate_row_hash(df, destination=""):
        """
        ⚠️ للتوافق فقط — استخدم etl_logic.compute_row_hashes.

        الهاش القديم كان يدمج القيم ملزوقة جنب بعض، فصفين مختلفين كان ممكن
        ياخدوا نفس الهاش. النسخة دي بتمرر للدالة المصلّحة.
        """
        from etl_logic import compute_row_hashes
        return compute_row_hashes(df, destination, list(df.columns))


# ========================================================
# 🧱 معرّفات SQL — السماح بالعربي والمسافات مع منع الحقن
# ========================================================
_IDENTIFIER_FORBIDDEN = set("[];'\"`\\\x00\n\r\t")


def quote_identifier(name):
    """
    يرجع المعرّف بين أقواس مربعة [name] بعد التحقق منه.

    أسماء الجداول والأعمدة جاية من metadata (TBL_Branches) أو من ملف Access،
    ومينفعش تتمرر كـ parameter، فبنرفض أي حرف يسمح بحقن SQL والباقي بيتعمله quote.
    """
    text = str(name if name is not None else "").strip()
    if text.startswith('[') and text.endswith(']'):
        text = text[1:-1].strip()
    if not text:
        raise ValueError("اسم معرّف SQL فاضي.")
    if len(text) > 128:
        raise ValueError(f"اسم معرّف SQL أطول من المسموح: {text[:40]}...")
    for ch in text:
        if ch in _IDENTIFIER_FORBIDDEN or ord(ch) < 32:
            raise ValueError(f"اسم معرّف SQL فيه حرف غير مسموح: {text!r}")
    return f"[{text}]"


def qualified_table(table, schema="dbo"):
    """[dbo].[TableName] مع التحقق من الاتنين."""
    return f"{quote_identifier(schema)}.{quote_identifier(table)}"


def safe_table(value):
    """
    اسم جدول جاي من الداتابيز (metadata) جاهز للاستخدام في SQL.

    يشيل `dbo.` والأقواس، ويتحقق من الاسم بـ quote_identifier، ويرجّع `[dbo].[Name]`.
    أي اسم فيه `'` أو `]` أو `;` بيترفض بـ ValueError بدل ما يتنفذ.
    """
    return qualified_table(strip_qualified_name(value))


def strip_qualified_name(value):
    """يشيل [dbo]. و dbo. والأقواس من اسم جدول جاي من الداتابيز."""
    text = str(value if value is not None else "").strip()
    if not text:
        return ""
    text = re.sub(r'^\[?dbo\]?\.', '', text, flags=re.IGNORECASE)
    return text.strip().strip('[]').strip()


# ========================================================
# 🔢 تنسيق المبالغ والتواريخ
# ========================================================
def format_money(value, default="0.00"):
    """تنسيق مبلغ بفاصلة آلاف وخانتين عشريتين."""
    try:
        if value is None:
            return default
        return f"{float(value):,.2f}"
    except (TypeError, ValueError):
        return default


def parse_money(value):
    """قراءة مبلغ من نص فيه فواصل أو عملة. بيرجع 0.0 لو مش رقم."""
    if value is None:
        return 0.0
    text = str(value).replace(",", "").replace(" ", "")
    text = re.sub(r"[^0-9\.\-]", "", text)
    if not text or text in ("-", ".", "-."):
        return 0.0
    try:
        return float(text)
    except ValueError:
        return 0.0


def format_date_value(value, default=""):
    """تاريخ بصيغة YYYY-MM-DD من datetime أو نص، مع الاحتفاظ بالنص لو مش تاريخ."""
    if value is None:
        return default
    if isinstance(value, (datetime.datetime, datetime.date)):
        return value.strftime("%Y-%m-%d")
    text = str(value).strip()
    if not text:
        return default
    # بعض الأعمدة بترجع 20240131 أو 2024-01-31 00:00:00
    head = text.split(" ")[0].split("T")[0]
    if re.fullmatch(r"\d{8}", head):
        return f"{head[0:4]}-{head[4:6]}-{head[6:8]}"
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", head):
        return head
    return text


# ========================================================
# 🚦 RequestGate — ربط كل نتيجة بالطلب اللي أنتجها
# ========================================================
class RequestGate:
    """
    عدّاد طلبات آمن بين الثريدات.

    كل بحث جديد بياخد رقم، والنتيجة بتتعرض بس لو رقمها لسه هو الأحدث،
    فمش ممكن نتيجة قديمة تستبدل نتيجة أحدث على الشاشة.
    """

    def __init__(self):
        self._current = 0
        self._lock = threading.Lock()

    def begin(self):
        """يبدأ طلب جديد ويرجع رقمه."""
        with self._lock:
            self._current += 1
            return self._current

    def is_current(self, token):
        with self._lock:
            return token == self._current

    def invalidate(self):
        """يبطل كل الطلبات الشغالة (مثلاً لما الشاشة تتقفل أو تتفضى)."""
        with self._lock:
            self._current += 1
            return self._current
