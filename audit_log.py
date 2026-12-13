# -*- coding: utf-8 -*-
"""
audit_log — سجل الخطوات المركزي (كل خطوة في كل شاشة + كل جملة SQL بتتبعت).

المطلوب من العميل:

- كل خطوة في كل شاشة تتسجل بوصف واضح، وأي جملة SQL بتتبعت تتسجل زي ما هي.
- السجل مركزي في جدول داتابيز (مش ملف لكل مستخدم) عشان الدعم يجمعوه من مكان واحد.
- لو الداتابيز مش متاحة، فيه ملف محلي بديل لكل مستخدم.
- القيم اللي جوه الـ SQL تتقنّع (أسماء عملاء، أرقام حسابات، أرصدة) قبل الكتابة.
- السجل منظم: مستخدم، شاشة، خطوة، وقت — ومحدود الحجم، ومش بيبطّئ الشاشة.

التنفيذ:

- ``StepLogger`` بيستقبل السجلات في طابور محدود الحجم وبيكتبها من thread لوحده،
  فالشاشة مبتستناش الكتابة، ولو الطابور اتملى بنعدّ اللي اتسقط بدل ما نعلّق البرنامج.
- ``SqlSink`` بيكتب في جدول واحد بكمية INSERT واحدة لكل دفعة.
- ``FileSink`` بيكتب JSON Lines في مساحة المستخدم بدوران ملفات (حجم محدود).
- ``install_sql_logging`` بيربط هوك SQLAlchemy بالمحرك، فأي شاشة بتستعلم
  بتتسجل تلقائياً من غير ما نلمس ٣٠ ملف شاشة.
"""
import datetime
import hashlib
import hmac
import json
import os
import queue
import re
import secrets
import socket
import threading
import time
import uuid

import app_paths

DEFAULT_TABLE = "FGS_APP_LOG"

# مستوي السجل
LEVEL_STEP = "STEP"
LEVEL_SQL = "SQL"
LEVEL_WARN = "WARNING"
LEVEL_ERROR = "ERROR"

# 🔑 مفتاح التقنيع — مفتاح واحد للتثبيت كله، على الشير جنب الكونفج المشترك.
# بصمة القيمة = HMAC-SHA256 بالمفتاح ده، فمفيش سر ثابت في الكود، ونفس رقم الحساب
# بيدي نفس البصمة عند كل المستخدمين (وده اللي الدعم محتاجه للمطابقة).
MASK_KEY_FILENAME = "mask_key.bin"
_MASK_KEY_BYTES = 32
_MASK_KEY_MIN_BYTES = 16
_mask_key_cache = None
_mask_key_unavailable = False   # مفتاح مش موجود/مش مقروء: مانحاولش كل قيمة
_mask_key_path_override = None
_mask_key_warning = ""
_mask_key_warning_logged = False

_SQL_STRING_LITERAL = re.compile(r"(N?'(?:[^']|'')*')")
# كل الأرقام (مش ٥ خانات وأكثر بس) — كود فرع من ٣ أرقام أو سنة أو مبلغ ٤ أرقام
# كان بيفضل ظاهر في SQL_TEXT زي ما هو.
_SQL_NUMBER_LITERAL = re.compile(r"(?<![\w.])\d+(?:\.\d+)?(?![\w.])")
_SQL_WHITESPACE = re.compile(r"\s+")
_SQL_PASSWORD = re.compile(r"(?i)(PWD|PASSWORD|UID)\s*=\s*[^;\s\"']*")


# ========================================================
# 🔒 تقنيع القيم
# ========================================================
CONFIG_ENV_VAR = "FGS_CONFIG_PATH"


def _env_share_problem():
    """
    `FGS_CONFIG_PATH` لو موجود لازم يكون مسار شير مطلق (وعلى ويندوز UNC).

    config_store بيعمل abspath للقيمة قبل ما نوصلها، فمسار نسبي كان بيتحول
    لمجلد التشغيل والمفتاح بيتعمل هناك. بنفحص القيمة الخام بنفسها.
    """
    raw = os.environ.get(CONFIG_ENV_VAR)
    if raw is None or not str(raw).strip():
        return None
    raw = str(raw).strip()
    if not os.path.isabs(raw):
        return f"{CONFIG_ENV_VAR} مسار نسبي ({raw}) — لازم مسار شير مطلق"
    if os.name == "nt" and not raw.startswith("\\\\"):
        return f"{CONFIG_ENV_VAR} مش مسار UNC ({raw}) — لازم \\\\server\\share\\..."
    return None


def shared_config_dir():
    """
    مجلد الكونفج المشترك على الشير — نفس المكان اللي فيه config.json.

    بنسأل config_store عن مصدر الإعدادات الفعلي (مش مسار ثابت في الكود)،
    ومبنغيّرش حاجة في تصميم الكونفج: قراءة المسار بس.

    مهم: **مش** بنستخدم النسخة المحلية البديلة (جنب البرنامج) كمكان للمفتاح —
    الكتابة جنب الـ exe ممنوعة على سيتركس، والمفتاح لازم يكون واحد على الشير.
    لو مفيش شير معروف، بيرجع None والتحذير بيقول للأدمن يعمل المفتاح.
    """
    global _mask_key_warning
    env_problem = _env_share_problem()
    if env_problem:
        _mask_key_warning = (
            f"مسار الكونفج المشترك جاي من متغير بيئة غير صالح: {env_problem}. "
            "مش هنعمل مفتاح تقنيع في مجلد محلي — الأدمن يظبط المسار ويعمل المفتاح على الشير "
            "(شوف INSTALL.md). لحد ساعتها البصمات بتتكتب nokey."
        )
        return None

    try:
        import config_store
        source = config_store.resolve_config_source()
    except Exception:
        return None

    if getattr(source, "kind", None) == "shared" and getattr(source, "path", None):
        # من غير abspath: المسار النسبي يفضل نسبي ويتحسب مش صالح بدل ما يتحول
        # لمجلد التشغيل الحالي (ودي كانت الثغرة).
        return os.path.dirname(source.path) or None

    share_path = getattr(source, "requested_share", None)
    if share_path:
        return os.path.dirname(share_path) or None
    return None


def _is_share_directory(directory):
    """
    المسار ده مسار شبكة/شير حقيقي (مش مسار نسبي بيتحسب من مجلد التشغيل)؟

    مسار نسبي معناه إن المفتاح هيتعمل في مجلد محلي قابل للكتابة — وده اللي حصل
    فعلًا مرة: `FGS_CONFIG_PATH` بمسار نسبي، فالبرنامج عمل المفتاح جنب الكود.
    """
    if not directory:
        return False
    if not os.path.isabs(directory):
        return False
    if os.name == "nt":
        # UNC \\server\share\... أو حرف قرص X:\ (شير معمول map)
        return directory.startswith("\\\\") or re.match(r"^[A-Za-z]:[\\/]", directory) is not None
    # على لينكس/ماك: لازم يبقى مسار مطلق
    return True


def _install_dir_conflict(directory):
    """المجلد ده هو مجلد البرنامج نفسه؟ (الكتابة جنبه ممنوعة على سيتركس)"""
    try:
        return os.path.realpath(directory) == os.path.realpath(app_paths.install_dir())
    except Exception:
        return False


def _invalid_share_warning(directory):
    return (
        "مسار الكونفج المشترك مش مسار شير صالح، فمش هنعمل مفتاح تقنيع في مجلد محلي "
        f"({directory or 'مفيش مسار'}). الأدمن يظبط مسار الشير في fgs_config_location.json "
        "أو FGS_CONFIG_PATH ويعمل المفتاح عليه (شوف INSTALL.md). لحد ساعتها البصمات بتتكتب nokey."
    )


def mask_key_path():
    """
    مسار مفتاح التقنيع على الشير (أو None لو مفيش شير صالح).

    مفيش مسار نسبي ومفيش مجلد البرنامج: المفتاح لازم يكون على الشير، ولو المسار
    مش صالح بنرجّع None وبنحذّر بدل ما نعمل مفتاح في مكان محلي.
    """
    global _mask_key_warning
    if _mask_key_path_override:
        return _mask_key_path_override

    directory = shared_config_dir()
    if not directory:
        return None
    if not _is_share_directory(directory) or _install_dir_conflict(directory):
        _mask_key_warning = _invalid_share_warning(directory)
        return None
    return os.path.join(directory, MASK_KEY_FILENAME)


def _admin_action(path):
    """رسالة واحدة تقول للمستخدم بالظبط الأدمن لازم يعمل إيه."""
    where = path or "مجلد الكونفج المشترك (مش معروف من الجهاز ده)"
    return (
        "مفتاح تقنيع السجل مش متاح، فالبصمات في FGS_APP_LOG بتتكتب nokey. "
        "الأدمن يعمل المفتاح مرة واحدة على الشير (خطوة «مفتاح التقنيع» في INSTALL.md): "
        "ملف ٣٢ بايت عشوائي اسمه " + MASK_KEY_FILENAME + "، مقروء للمستخدمين اللي "
        "بيشغلوا البرنامج. المسار المتوقع: " + where
    )


def _read_mask_key(path):
    """قراءة المفتاح من مساره — None لو مش موجود أو مش صالح."""
    with open(path, "rb") as handle:
        return handle.read()


def _mask_key():
    """
    مفتاح التقنيع المشترك — **قراءة فقط**.

    بيرجع None لو المفتاح مش موجود أو مش مقروء، وبيسجّل السبب في
    ``mask_key_warning()`` مع الخطوة اللي الأدمن لازم يعملها. مش بنولّد مفتاح
    بديل في مساحة المستخدم: البصمة لازم تبقى واحدة لكل التثبيت.
    """
    global _mask_key_cache, _mask_key_warning, _mask_key_unavailable
    if _mask_key_cache is not None:
        return _mask_key_cache
    if _mask_key_unavailable:
        return None

    path = mask_key_path()
    if not path:
        if not _mask_key_warning:
            _mask_key_warning = _admin_action(None)
        _mask_key_unavailable = True
        return None
    try:
        key = _read_mask_key(path)
    except FileNotFoundError:
        _mask_key_warning = _admin_action(path)
        _mask_key_unavailable = True
        return None
    except OSError as exc:
        _mask_key_warning = _admin_action(path) + f" (خطأ في القراءة: {exc})"
        _mask_key_unavailable = True
        return None

    if len(key) < _MASK_KEY_MIN_BYTES:
        _mask_key_warning = _admin_action(path) + " (الملف الموجود أصغر من المسموح.)"
        _mask_key_unavailable = True
        return None

    _mask_key_cache = key
    return key


def ensure_mask_key(create=False):
    """
    يتأكد من مفتاح التقنيع المشترك. بيرجع (المسار، الحالة).

    الحالة واحدة من: ``ok`` / ``created`` / ``missing`` / ``no_shared_config`` /
    ``unreadable``.

    ``create=True`` بيحاول يعمل المفتاح — وده بيشتغل بس لو الحساب عنده صلاحية
    كتابة على الشير (يعني الأدمن). المستخدم العادي مش هيقدر، وبيرجع ``missing``
    مع تحذير واضح بدل ما يتعمل مفتاح تاني في مساحته.
    """
    global _mask_key_cache, _mask_key_unavailable, _mask_key_warning
    path = mask_key_path()
    if not path:
        _mask_key()  # بيجهّز التحذير
        return None, "no_shared_config"

    try:
        key = _read_mask_key(path)
        if len(key) >= _MASK_KEY_MIN_BYTES:
            _mask_key_cache = key
            _mask_key_unavailable = False
            return path, "ok"
        status = "unreadable"
    except FileNotFoundError:
        status = "missing"
    except OSError:
        status = "unreadable"

    if not create or status == "unreadable":
        _mask_key()
        return path, status

    # الأدمن: المفتاح بيتعمل مرة واحدة، مقروء لكل اللي بيشغلوا البرنامج ومش للعالم كله
    try:
        directory = os.path.dirname(path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        temp_path = f"{path}.{os.getpid()}.tmp"
        with open(temp_path, "wb") as handle:
            handle.write(secrets.token_bytes(_MASK_KEY_BYTES))
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.chmod(temp_path, 0o640)  # المالك يكتب، والمجموعة تقرا
        except OSError:
            pass
        os.replace(temp_path, path)
        stored = _read_mask_key(path)
        if len(stored) >= _MASK_KEY_MIN_BYTES:
            _mask_key_cache = stored
            _mask_key_unavailable = False
            return path, "created"
    except OSError as exc:
        _mask_key_warning = _admin_action(path) + f" (تعذر إنشاء الملف: {exc})"
        return path, "missing"

    _mask_key()
    return path, "missing"


def reset_mask_key_cache(path_override=None):
    """
    يفضّي المفتاح المحفوظ في الذاكرة — للاختبارات، أو لو المفتاح اتغير على الشير.

    ``path_override`` بيخلي التقنيع يستخدم مسار تاني (مجلد مؤقت في الاختبار).
    """
    global _mask_key_cache, _mask_key_path_override, _mask_key_warning, _mask_key_warning_logged
    global _mask_key_unavailable
    _mask_key_cache = None
    _mask_key_unavailable = False
    _mask_key_path_override = path_override
    _mask_key_warning = ""
    _mask_key_warning_logged = False


def mask_key_warning():
    """آخر تحذير عن مفتاح التقنيع (فاضي لو المفتاح موجود ومقروء)."""
    return _mask_key_warning


def report_mask_key_warning(logger=None):
    """
    يبلّغ عن مشكلة مفتاح التقنيع في سجل الخطوات مرة واحدة عند بدء التشغيل.

    التحذير من غير ما يتبعت = تحذير مش موجود: البصمات بتتكتب nokey وحد مش عارف
    ليه. بيرجّع التحذير اللي اتكتب (فاضي لو مفيش مشكلة أو لو اتبلّغ قبل كده).
    """
    global _mask_key_warning_logged
    if _mask_key_warning_logged:
        return ""
    path, status = ensure_mask_key(create=True)
    if status == "created":
        target = logger if logger is not None else get_step_logger()
        try:
            target.step(screen="startup", step="mask_key",
                        description=f"تم إنشاء مفتاح تقنيع السجل المشترك: {path}",
                        status="OK", level=LEVEL_STEP)
        except Exception:
            pass
        return ""
    warning = mask_key_warning()
    if not warning:
        return ""
    _mask_key_warning_logged = True
    target = logger if logger is not None else get_step_logger()
    try:
        target.step(screen="startup", step="mask_key", description=warning,
                    status="WARNING", level=LEVEL_WARN)
    except Exception:
        pass
    return warning


def _token(text):
    key = _mask_key()
    if not key:
        # مفيش مفتاح: البصمة بتبقى nokey (مفيش قيمة صريحة، ومفيش مفتاح بديل مخترع)
        return "nokey"
    return hmac.new(key, text.encode("utf-8"), hashlib.sha256).hexdigest()[:8]


def mask_value(value):
    """
    يستبدل قيمة بمؤشر آمن: النوع والطول وبصمة قصيرة.

    البصمة بتسمح للدعم يطابق قيمتين متساويتين من غير ما يشوف القيمة نفسها.
    """
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return f"bool:{value}"
    if isinstance(value, (bytes, bytearray)):
        return f"bytes:{len(value)}"
    if isinstance(value, datetime.datetime):
        return "datetime"
    if isinstance(value, datetime.date):
        return "date"
    text = str(value)
    if text == "":
        return "empty"
    if isinstance(value, (int, float)):
        return f"num({len(text)}):{_token(text)}"
    return f"text({len(text)}):{_token(text)}"


def mask_params(params):
    """تقنيع بارامترات الاستعلام (dict أو list أو قيمة واحدة) كنص مقروء."""
    if params is None:
        return ""
    try:
        if isinstance(params, dict):
            masked = {str(key): mask_value(value) for key, value in params.items()}
        elif isinstance(params, (list, tuple)):
            masked = [mask_value(value) for value in params]
        else:
            masked = mask_value(params)
        text = json.dumps(masked, ensure_ascii=False)
    except Exception:
        text = "unreadable"
    return text[:2000]


def mask_sql(sql, max_len=4000):
    """
    تقنيع القيم اللي مكتوبة جوه نص الـ SQL نفسه.

    بعض الشاشات بتحط القيم في الـ SQL مباشرة (f-string) مش كـ parameter،
    فلو سجلنا النص زي ما هو هيبقى فيه أسماء عملاء وأرقام حسابات.

    كل الأرقام بتتقنع (١ خانة أو أكثر)، مش ٥ خانات وأكثر بس: كود الفرع من ٣ أرقام
    والسنة والمبالغ الصغيرة كانت بتفضل ظاهرة. أسماء الجداول والأعمدة اللي فيها
    أرقام (TBL_clients2, LGAMT1) مش بتتأثر لأن الرقم جزء من الاسم.
    """
    text = str(sql or "")
    text = _SQL_PASSWORD.sub(lambda match: f"{match.group(1)}=***", text)
    text = _SQL_STRING_LITERAL.sub("'***'", text)
    text = _SQL_NUMBER_LITERAL.sub("***", text)
    text = _SQL_WHITESPACE.sub(" ", text).strip()
    if len(text) > max_len:
        text = text[:max_len] + "…"
    return text


def describe_statement(sql):
    """وصف قصير للجملة: نوعها وأول جدول فيها (SELECT dbo.TBL_X)."""
    text = _SQL_WHITESPACE.sub(" ", str(sql or "")).strip()
    if not text:
        return "SQL"
    verb_match = re.match(r"(?i)\s*(\w+)", text)
    verb = verb_match.group(1).upper() if verb_match else "SQL"
    table_match = re.search(r"(?i)\b(?:FROM|INTO|UPDATE|JOIN|TABLE)\s+((?:\[[^\]]+\]|\w+)(?:\.(?:\[[^\]]+\]|\w+))?)", text)
    table = table_match.group(1) if table_match else ""
    table = table.replace("[", "").replace("]", "")
    return f"{verb} {table}".strip()


# ========================================================
# 📥 الوجهات (Sinks)
# ========================================================
class FileSink:
    """ملف JSON Lines لكل يوم، بحجم أقصى وعدد ملفات محدود (مفيش نمو بلا نهاية)."""

    def __init__(self, directory=None, max_bytes=5 * 1024 * 1024, keep=3, retention_days=14):
        self.directory = directory or app_paths.step_log_dir()
        self.max_bytes = max(64 * 1024, int(max_bytes))
        self.keep = max(1, int(keep))
        self.retention_days = max(1, int(retention_days))
        self.last_error = ""

    def _path_for_today(self):
        stamp = datetime.date.today().strftime("%Y%m%d")
        return os.path.join(self.directory, f"steps-{stamp}.log")

    def _rotate(self, path):
        """يدوّر الملف لو كبر: steps.log -> steps.log.1 -> ... مع حذف الأقدم."""
        try:
            oldest = f"{path}.{self.keep}"
            if os.path.exists(oldest):
                os.remove(oldest)
            for index in range(self.keep - 1, 0, -1):
                source = f"{path}.{index}"
                if os.path.exists(source):
                    os.replace(source, f"{path}.{index + 1}")
            if os.path.exists(path):
                os.replace(path, f"{path}.1")
        except Exception as exc:
            self.last_error = str(exc)

    def _purge_old(self):
        cutoff = datetime.date.today() - datetime.timedelta(days=self.retention_days)
        try:
            for name in os.listdir(self.directory):
                if not name.startswith("steps-"):
                    continue
                stamp = name.split("-", 1)[1][:8]
                try:
                    day = datetime.datetime.strptime(stamp, "%Y%m%d").date()
                except ValueError:
                    continue
                if day < cutoff:
                    try:
                        os.remove(os.path.join(self.directory, name))
                    except Exception:
                        pass
        except Exception as exc:
            self.last_error = str(exc)

    def write_batch(self, records):
        """يكتب دفعة سجلات. يرجّع عدد اللي اتكتب فعلاً."""
        if not records:
            return 0
        app_paths.ensure_dir(self.directory)
        path = self._path_for_today()
        self._purge_old()
        written = 0
        try:
            for record in records:
                line = json.dumps(record, ensure_ascii=False, default=str)
                size = os.path.getsize(path) if os.path.exists(path) else 0
                if size + len(line.encode("utf-8")) > self.max_bytes:
                    self._rotate(path)
                with open(path, "a", encoding="utf-8") as handle:
                    handle.write(line + "\n")
                written += 1
            return written
        except Exception as exc:
            self.last_error = str(exc)
            return written


def _already_exists_error(exc):
    """
    الخطأ ده معناه "الجدول اتعمل من حد تاني في نفس اللحظة"؟

    SQL Server بيرمي 2714 (There is already an object named ...) أو 1913، وأحياناً
    رسالة "already an object named" جوه نص الاستثناء.
    """
    text_exc = str(exc)
    if "already an object named" in text_exc:
        return True
    for marker in ("2714", "1913"):
        if marker in text_exc:
            return True
    return False


class SqlSink:
    """جدول السجل المركزي في SQL Server."""

    COLUMNS = [
        "TS", "USER_NAME", "MACHINE", "SESSION_ID", "CORRELATION_ID", "SCREEN",
        "STEP", "LEVEL", "STATUS", "DESCRIPTION", "SQL_TEXT", "PARAMS_MASKED",
        "ROW_COUNT", "DURATION_MS", "RUN_ID", "DETAIL",
    ]

    # قاطع الدائرة: قاعدة بيانات ميّتة ما تتعادش كل دفعة (الطابور بيمتلي وبيسقط سجلات)
    FAILURE_THRESHOLD = 3
    COOLDOWN_SECONDS = 60

    def __init__(self, engine, table=DEFAULT_TABLE):
        self.engine = engine
        self.table = _safe_table_name(table)
        self.last_error = ""
        self.ready = False
        self.consecutive_failures = 0
        self.open_until = 0.0

    # ---------------- قاطع الدائرة ----------------
    def circuit_is_open(self):
        return time.monotonic() < self.open_until

    def _record_failure(self, error):
        self.last_error = str(error)
        self.consecutive_failures += 1
        if self.consecutive_failures >= self.FAILURE_THRESHOLD:
            self.open_until = time.monotonic() + self.COOLDOWN_SECONDS
            self.last_error = (
                f"{self.last_error} — السجل المركزي مش متاح، هيتوقف عن المحاولة "
                f"{self.COOLDOWN_SECONDS} ثانية والسجلات بتتكتب في الملف المحلي"
            )

    def _record_success(self):
        self.consecutive_failures = 0
        self.open_until = 0.0
        self.last_error = ""

    def _table_exists(self):
        """
        هل الجدول موجود؟ فحص رخيص قبل أي DDL.

        ليه: حساب التشغيل في الإنتاج ممكن يكون بلا صلاحية CREATE TABLE (الجداول
        اتعملت من سكربت الأدمن). الفحص ده بيخلي البرنامج ما يبعتش DDL خالص في
        الحالة دي، بدل ما يعتمد على إن SQL Server مابيصرّحش بجملة جوه IF مش متحققة.
        """
        try:
            from sqlalchemy import text
            with self.engine.connect() as conn:
                result = conn.execute(text("SELECT OBJECT_ID(:t, 'U')"), {"t": f"dbo.{self.table}"})
                return result is not None and result.scalar() is not None
        except Exception:
            return False

    def ensure_table(self):
        """ينشئ الجدول والفهارس لو مش موجودين (آمن لو اتنفذ من أكتر من مستخدم)."""
        if self.engine is None:
            return False
        if self.circuit_is_open():
            return False
        if self._table_exists():
            self.ready = True
            self._record_success()
            return True
        sql = f"""
            IF OBJECT_ID('{self.table}', 'U') IS NULL
            BEGIN
                CREATE TABLE {self.table} (
                    LOG_ID BIGINT IDENTITY(1,1) PRIMARY KEY,
                    TS DATETIME2(3) NOT NULL,
                    USER_NAME NVARCHAR(128) NULL,
                    MACHINE NVARCHAR(128) NULL,
                    SESSION_ID NVARCHAR(64) NULL,
                    CORRELATION_ID NVARCHAR(64) NULL,
                    SCREEN NVARCHAR(128) NULL,
                    STEP NVARCHAR(128) NULL,
                    LEVEL NVARCHAR(16) NULL,
                    STATUS NVARCHAR(16) NULL,
                    DESCRIPTION NVARCHAR(1000) NULL,
                    SQL_TEXT NVARCHAR(4000) NULL,
                    PARAMS_MASKED NVARCHAR(2000) NULL,
                    ROW_COUNT INT NULL,
                    DURATION_MS INT NULL,
                    RUN_ID NVARCHAR(64) NULL,
                    DETAIL NVARCHAR(2000) NULL
                );
                CREATE INDEX IX_{self.table}_TS ON {self.table} (TS DESC);
                CREATE INDEX IX_{self.table}_USER ON {self.table} (USER_NAME, TS DESC);
                CREATE INDEX IX_{self.table}_SCREEN ON {self.table} (SCREEN, STEP, TS DESC);
                CREATE INDEX IX_{self.table}_CORR ON {self.table} (CORRELATION_ID);
            END
        """
        with _audit_write_guard():
            try:
                from sqlalchemy import text
            except Exception as exc:
                self._record_failure(exc)
                return False

            # مستخدمين على نفس السيرفر بيوصلوا هنا في نفس اللحظة على جدول لسه
            # مش موجود: الاتنين بيعدّوا فحص OBJECT_ID، وواحد بس بينجح في
            # CREATE واللي بعده بياخد "already an object named". ده مش فشل —
            # الجدول موجود بالفعل. محاولة تانية واحدة بتحوّل السباق لنجاح.
            for attempt in (1, 2):
                try:
                    with self.engine.begin() as conn:
                        conn.execute(text(sql))
                    self.ready = True
                    self._record_success()
                    return True
                except Exception as exc:
                    if attempt == 1 and _already_exists_error(exc):
                        continue
                    self._record_failure(exc)
                    return False
            return False

    def purge(self, retention_days=30):
        """حذف السجلات الأقدم من المدة المتفق عليها (حد أقصى لحجم الجدول)."""
        if self.engine is None:
            return 0
        days = max(1, int(retention_days))
        sql = f"DELETE FROM {self.table} WHERE TS < DATEADD(day, -:days, GETDATE())"
        with _audit_write_guard():
            try:
                from sqlalchemy import text
                with self.engine.begin() as conn:
                    result = conn.execute(text(sql), {"days": days})
                    return int(getattr(result, "rowcount", 0) or 0)
            except Exception as exc:
                self.last_error = str(exc)
                return 0

    def write_batch(self, records):
        """إدخال دفعة في جملة واحدة. يرجّع عدد السجلات المكتوبة."""
        if self.engine is None or not records:
            return 0
        if self.circuit_is_open():
            # القاطع مفتوح: منحاولش تاني، والطابور بيفضل يكتب في الملف المحلي
            raise RuntimeError(self.last_error or "السجل المركزي مش متاح مؤقتاً")
        if not self.ready and not self.ensure_table():
            raise RuntimeError(self.last_error or "جدول السجل مش جاهز")

        placeholders = ", ".join(f":{column}" for column in self.COLUMNS)
        columns = ", ".join(self.COLUMNS)
        sql = f"INSERT INTO {self.table} ({columns}) VALUES ({placeholders})"
        rows = [{column: record.get(column) for column in self.COLUMNS} for record in records]
        with _audit_write_guard():
            try:
                from sqlalchemy import text
                with self.engine.begin() as conn:
                    conn.execute(text(sql), rows)
            except Exception as exc:
                self._record_failure(exc)
                raise
        self._record_success()
        return len(rows)


def _safe_table_name(name):
    text = re.sub(r"[^\w\.]", "", str(name or DEFAULT_TABLE))
    return text or DEFAULT_TABLE


class _AuditWriteGuard:
    """علامة على الـ thread تمنع تسجيل كتابة السجل نفسه (منع التكرار اللانهائي)."""

    def __enter__(self):
        _LOCAL.in_audit_write = True
        return self

    def __exit__(self, exc_type, exc, tb):
        _LOCAL.in_audit_write = False
        return False


_LOCAL = threading.local()


def _audit_write_guard():
    return _AuditWriteGuard()


def in_audit_write():
    return bool(getattr(_LOCAL, "in_audit_write", False))


# ========================================================
# 🧭 سياق الشاشة/الخطوة
# ========================================================
class StepContext:
    """سياق الخطوة الحالية (شاشة + خطوة) — thread-local."""

    def __init__(self, screen=None, step=None, description=None):
        self.screen = screen
        self.step = step
        self.description = description
        self.previous = None

    def __enter__(self):
        self.previous = getattr(_LOCAL, "context", None)
        _LOCAL.context = self
        return self

    def __exit__(self, exc_type, exc, tb):
        _LOCAL.context = self.previous
        return False


def current_context():
    return getattr(_LOCAL, "context", None)


# ========================================================
# 📝 المسجل
# ========================================================
class StepLogger:
    """سجل خطوات غير معطّل للواجهة (طابور + thread كتابة)."""

    def __init__(self, user=None, machine=None, sink=None, file_sink=None,
                 queue_size=2000, enabled=True):
        self.user = user or app_paths.current_user_name()
        try:
            self.machine = machine or socket.gethostname()
        except Exception:
            self.machine = machine or "unknown"
        self.session_id = uuid.uuid4().hex[:12]
        self.enabled = bool(enabled)
        self.sink = sink
        self.file_sink = file_sink
        self._queue = queue.Queue(maxsize=max(50, int(queue_size)))
        self._stop_event = threading.Event()
        self._worker = None
        self._lock = threading.Lock()
        self._screen = None
        self._correlation = None
        self._dropped = 0
        self._written = 0
        self._statements = 0
        self._last_file_error = ""

    # ---- دورة الحياة ----
    def start(self):
        if self._worker is not None and self._worker.is_alive():
            return self
        self._stop_event.clear()
        self._worker = threading.Thread(target=self._run, name="fgs-step-log", daemon=True)
        self._worker.start()
        return self

    def stop(self, timeout=2.0):
        self._stop_event.set()
        try:
            self._queue.put_nowait(None)
        except queue.Full:
            pass
        worker = self._worker
        if worker is not None:
            worker.join(timeout=timeout)
        self._worker = None

    def flush(self, timeout=2.0):
        """ينتظر لحد ما الطابور يتفضى (بيستخدم عند الإغلاق وفي الاختبارات)."""
        deadline = time.time() + max(0.0, timeout)
        while time.time() < deadline:
            if self._queue.empty():
                return True
            time.sleep(0.01)
        return self._queue.empty()

    # ---- السياق ----
    def set_screen(self, screen):
        self._screen = screen

    def current_screen(self):
        context = current_context()
        if context is not None and context.screen:
            return context.screen
        return self._screen

    def step_scope(self, screen, step, description=None, correlation_id=None):
        if correlation_id:
            _LOCAL.correlation = correlation_id
        return StepContext(screen, step, description)

    def set_correlation(self, correlation_id):
        """يحدد رقم ربط واحد لكل خطوات العملية (بيتنقل مع الـ threads)."""
        self._correlation = correlation_id
        _LOCAL.correlation = correlation_id
        return correlation_id

    def current_correlation(self):
        """رقم الربط الحالي — بيجمع خطوات العملية الواحدة من الكليك لحد الـ SQL."""
        local = getattr(_LOCAL, "correlation", None)
        return local or self._correlation

    def begin_action(self, screen=None, action=None, description=None):
        """
        يبدأ عملية مستخدم واحدة ويرجّع رقم ربط ليها.

        كل الخطوات والاستعلامات اللي بعد كده (حتى في thread تاني) بتاخد نفس الرقم.
        """
        correlation = uuid.uuid4().hex[:12]
        self.set_correlation(correlation)
        if screen:
            self.set_screen(screen)
        if action:
            self.step(screen=screen, step=action, description=description or action,
                      detail=f"correlation={correlation}")
        return correlation

    def action_scope(self, screen, action, description=None):
        """context manager: عملية مستخدم واحدة برقم ربط واحد."""
        return _ActionScope(self, screen, action, description)

    # ---- التسجيل ----
    def step(self, screen, step, description, status="OK", level=LEVEL_STEP,
             sql=None, params=None, row_count=None, duration_ms=None,
             run_id=None, detail=None, enqueue=True, correlation_id=None):
        """
        يسجل خطوة واحدة. بيرجع السجل نفسه (مفيد في الاختبارات).

        مفيش أي احتمال يعلّق الواجهة: لو الطابور اتملى السجل بيتسقط وبيتعد.
        """
        record = {
            "TS": datetime.datetime.now(),
            "USER_NAME": str(self.user)[:128],
            "MACHINE": str(self.machine)[:128],
            "SESSION_ID": self.session_id,
            "CORRELATION_ID": (str(correlation_id)[:64] if correlation_id else self.current_correlation()),
            "SCREEN": str(screen or self.current_screen() or "")[:128] or None,
            "STEP": str(step or "")[:128] or None,
            "LEVEL": str(level or LEVEL_STEP)[:16],
            "STATUS": str(status or "")[:16] or None,
            "DESCRIPTION": str(description or "")[:1000] or None,
            "SQL_TEXT": mask_sql(sql) if sql else None,
            "PARAMS_MASKED": mask_params(params) if params is not None else None,
            "ROW_COUNT": _as_int(row_count),
            "DURATION_MS": _as_int(duration_ms),
            "RUN_ID": str(run_id)[:64] if run_id else None,
            "DETAIL": str(detail)[:2000] if detail else None,
        }
        if sql:
            self._statements += 1
        if not self.enabled or not enqueue:
            return record
        try:
            self._queue.put_nowait(record)
        except queue.Full:
            with self._lock:
                self._dropped += 1
            if self._dropped in (1, 100, 1000):
                self._write_local_only([{
                    **record,
                    "LEVEL": LEVEL_WARN,
                    "DESCRIPTION": f"طابور السجل ممتلئ — اتسقط {self._dropped} سجل.",
                }])
        return record

    def sql_step(self, statement, params=None, duration_ms=None, row_count=None,
                 status="OK", error=None):
        """تسجيل جملة SQL واحدة (بيتنادى من هوك SQLAlchemy)."""
        description = describe_statement(statement)
        if error:
            description = f"{description} — فشلت: {error}"
        return self.step(
            screen=self.current_screen(),
            step="sql",
            description=description,
            status=status,
            level=LEVEL_SQL if status == "OK" else LEVEL_ERROR,
            sql=statement,
            params=params,
            duration_ms=duration_ms,
            row_count=row_count,
            detail=error,
        )

    # ---- الكتابة ----
    def _run(self):
        while True:
            try:
                first = self._queue.get(timeout=0.5)
            except queue.Empty:
                if self._stop_event.is_set():
                    break
                continue
            if first is None:
                break
            batch = [first]
            deadline = time.time() + 0.25
            while len(batch) < 100 and time.time() < deadline:
                try:
                    item = self._queue.get_nowait()
                except queue.Empty:
                    break
                if item is None:
                    self._stop_event.set()
                    break
                batch.append(item)
            self._write_batch(batch)
            if self._stop_event.is_set() and self._queue.empty():
                break

    def _write_batch(self, batch):
        written = 0
        if self.sink is not None:
            try:
                written = int(self.sink.write_batch(batch) or 0)
            except Exception as exc:
                self._last_file_error = f"database sink: {exc}"
                written = 0
        if written < len(batch):
            # الداتابيز مش متاحة (أو متاحة جزئياً) — الملف المحلي بديل
            remaining = batch[written:]
            if self.file_sink is not None:
                self._write_local_only(remaining)
        with self._lock:
            self._written += written

    def _write_local_only(self, records):
        if self.file_sink is None:
            return 0
        try:
            return int(self.file_sink.write_batch(records) or 0)
        except Exception as exc:
            self._last_file_error = str(exc)
            return 0

    # ---- إحصاءات (للتشخيص والاختبار) ----
    def stats(self):
        return {
            "queued": self._queue.qsize(),
            "dropped": self._dropped,
            "written_to_db": self._written,
            "statements": self._statements,
            "file_error": self._last_file_error,
        }


class _ActionScope:
    """عملية مستخدم واحدة: رقم ربط واحد لكل خطواتها."""

    def __init__(self, logger, screen, action, description=None):
        self.logger = logger
        self.screen = screen
        self.action = action
        self.description = description
        self.correlation = None
        self._previous_correlation = None
        self._previous_screen = None
        self._started = None

    def __enter__(self):
        self._previous_correlation = self.logger.current_correlation()
        self._previous_screen = self.logger._screen
        self.correlation = self.logger.begin_action(self.screen, self.action, self.description)
        self._started = time.perf_counter()
        return self.correlation

    def __exit__(self, exc_type, exc, tb):
        duration_ms = int((time.perf_counter() - self._started) * 1000) if self._started else None
        status = "ERROR" if exc_type is not None else "OK"
        self.logger.step(
            screen=self.screen,
            step=f"{self.action}:end",
            description=self.description or self.action,
            status=status,
            level=LEVEL_ERROR if exc_type is not None else LEVEL_STEP,
            duration_ms=duration_ms,
            detail=str(exc) if exc_type is not None else None,
            correlation_id=self.correlation,
        )
        # نرجّع السياق زي ما كان: خطوات برّه العملية مش بتاخد رقمها بالغلط
        _LOCAL.correlation = self._previous_correlation
        self.logger._correlation = self._previous_correlation
        self.logger._screen = self._previous_screen
        return False


def _as_int(value):
    if value is None:
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number >= 0 else None


# ========================================================
# 🔌 ربط المحرك
# ========================================================
_SQL_TIMER = threading.local()


def install_sql_logging(engine, logger=None):
    """
    يسجل كل جملة SQL بتتبعت من المحرك ده (أي شاشة، أي thread).

    الهوك بيتسجل مرة واحدة لكل محرك، ومبيتسجلش جوه كتابة السجل نفسه
    عشان مايحصلش تكرار لا نهائي.
    """
    if engine is None:
        return False
    logger = logger or get_step_logger()
    if getattr(engine, "_fgs_sql_logging", False):
        return True

    try:
        from sqlalchemy import event
    except Exception:
        return False

    @event.listens_for(engine, "before_cursor_execute")
    def _before(conn, cursor, statement, params, context, executemany):  # noqa: ARG001
        if in_audit_write():
            return
        stack = getattr(_SQL_TIMER, "stack", None)
        if stack is None:
            stack = []
            _SQL_TIMER.stack = stack
        stack.append(time.perf_counter())

    @event.listens_for(engine, "after_cursor_execute")
    def _after(conn, cursor, statement, params, context, executemany):  # noqa: ARG001
        if in_audit_write():
            return
        stack = getattr(_SQL_TIMER, "stack", None) or []
        started = stack.pop() if stack else None
        duration_ms = int((time.perf_counter() - started) * 1000) if started else None
        try:
            row_count = cursor.rowcount
        except Exception:
            row_count = None
        logger.sql_step(statement, params, duration_ms=duration_ms, row_count=row_count)

    @event.listens_for(engine, "handle_error")
    def _error(exception_context):
        if in_audit_write():
            return
        try:
            statement = getattr(exception_context, "statement", "")
            params = getattr(exception_context, "parameters", None)
            error = str(getattr(exception_context, "original_exception", "") or "")
            logger.sql_step(statement, params, status="ERROR", error=error[:500])
        except Exception:
            pass

    try:
        engine._fgs_sql_logging = True
    except Exception:
        pass
    return True


# ========================================================
# 🌍 المسجل العام (نسخة واحدة للتطبيق)
# ========================================================
_LOGGER = None
_LOGGER_LOCK = threading.Lock()


def configure(engine=None, audit_settings=None, user=None, background=True):
    """
    يجهّز المسجل العام: ملف محلي دايماً + جدول الداتابيز لو المحرك متاح.

    إنشاء الجدول والتنضيف بيحصلوا في thread منفصل (background=True) عشان
    أول اتصال ما يبطّأش الواجهة؛ لحد ما يجهز، السجلات بتتكتب في الملف المحلي.
    يرجّع المسجل. آمن لو اتنادى أكتر من مرة (بيحدّث الوجهات).
    """
    global _LOGGER
    settings = dict(audit_settings or {})
    with _LOGGER_LOCK:
        if _LOGGER is None:
            _LOGGER = StepLogger(
                user=user,
                file_sink=FileSink() if settings.get("local_file_fallback", True) else None,
                queue_size=settings.get("queue_size", 2000),
                enabled=settings.get("enabled", True),
            )
            _LOGGER.start()
        elif not settings.get("enabled", True):
            _LOGGER.enabled = False

        if engine is not None:
            install_sql_logging(engine, _LOGGER)
            sink = SqlSink(engine, settings.get("table_name", DEFAULT_TABLE))
            retention = settings.get("retention_days", 30)

            def _prepare_sink():
                if sink.ensure_table():
                    sink.purge(retention)
                    _LOGGER.sink = sink

            if background:
                threading.Thread(target=_prepare_sink, name="fgs-audit-sink", daemon=True).start()
            else:
                _prepare_sink()
        report_mask_key_warning(_LOGGER)
        return _LOGGER


def get_step_logger():
    """المسجل العام — بيتعمل لوحده لو محدش جهزه (عشان الكود القديم ما يقعش)."""
    global _LOGGER
    if _LOGGER is None:
        with _LOGGER_LOCK:
            if _LOGGER is None:
                _LOGGER = StepLogger(file_sink=FileSink())
                _LOGGER.start()
    return _LOGGER


def reset_for_tests():
    """تصفير المسجل العام (للاختبارات فقط)."""
    global _LOGGER
    with _LOGGER_LOCK:
        if _LOGGER is not None:
            _LOGGER.stop(timeout=1.0)
        _LOGGER = None
