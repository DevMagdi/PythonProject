import datetime
import getpass
import hashlib
import os
import re
import sys
import threading


# 1️⃣ إضافة الدالة الناقصة لجلب المسار الحقيقي للبرنامج
def get_real_path():
    """دالة لمعرفة المسار الحقيقي للبرنامج سواء كان سكريبت أو EXE"""
    if getattr(sys, 'frozen', False) or '__compiled__' in globals():
        return os.path.dirname(os.path.abspath(sys.argv[0]))
    else:
        return os.path.dirname(os.path.abspath(__file__))


def get_user_data_dir():
    """إرجاع مجلد خاص بالمستخدم الحالي لحفظ الإعدادات واللوجات (Citrix Ready)"""
    app_data_dir = os.environ.get('LOCALAPPDATA', os.path.expanduser('~'))
    fgs_dir = os.path.join(app_data_dir, "FGS_Smart_ETL")
    os.makedirs(fgs_dir, exist_ok=True)
    return fgs_dir


def get_config_path(filename="config.json"):
    """قراءة الإعدادات من نفس مجلد البرنامج الرئيسي (Shared on Citrix)"""
    return os.path.join(get_real_path(), filename)


# 2️⃣ إزالة التكرار والاحتفاظ بنسخة واحدة ذكية ونظيفة
def get_log_path():
    """مسار ذكي لسيتركس: يحفظ اللوج في فولدر خاص بكل مستخدم"""
    try:
        username = getpass.getuser()
    except Exception:
        username = os.environ.get('USERNAME', 'Unknown_User')

    # تنظيف اسم المستخدم من أي علامات زي \ بتاعت الدومين
    username = re.sub(r'[\\/*?:"<>|]', "_", username)

    return os.path.join(get_user_data_dir(), f"FIB_ETL_logs_{username}.log")


class EnterpriseLogger:
    def __init__(self, callback=None):
        self.callback = callback
        self.log_file = get_log_path()

        # 🔥 جلب اسم المستخدم الفعلي اللي فاتح الـ Session على Citrix
        try:
            self.current_user = getpass.getuser()
        except Exception:
            self.current_user = os.environ.get('USERNAME', 'Unknown_User')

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

        # 3. 📝 تسجيل في الملف الخاص بالمستخدم في LOCALAPPDATA
        try:
            with open(self.log_file, "a", encoding="utf-8") as f:
                f.write(full_msg + "\n")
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
