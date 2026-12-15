import contextlib
import logging
import os
import re
import time
import urllib

from sqlalchemy import create_engine, text


DEFAULT_DRIVER = os.getenv("DB_DRIVER", "ODBC Driver 17 for SQL Server")
# مهلة الاتصال/تسجيل الدخول بالثواني — سيرفر ميّت أو معلّق ما يعلّقش الخيط للأبد
CONNECT_TIMEOUT_SECONDS = max(1, int(os.getenv("DB_CONNECT_TIMEOUT", "5")))
# حجم البركة: جلسة سيتركس واحدة مش محتاجة 15 اتصال بالسيرفر
POOL_SIZE = max(1, int(os.getenv("DB_POOL_SIZE", "2")))
POOL_MAX_OVERFLOW = max(0, int(os.getenv("DB_POOL_MAX_OVERFLOW", "3")))
# مهلة الجملة نفسها: من غيرها استعلام واحد على جدول كبير بيمسك خيط السيتركس للأبد
QUERY_TIMEOUT_SECONDS = max(1, int(os.getenv("DB_QUERY_TIMEOUT", "8")))
# مهلة القفل: بدل ما الاستعلام يستنى قفل حد تاني بلا نهاية
LOCK_TIMEOUT_MS = max(0, int(os.getenv("DB_LOCK_TIMEOUT_MS", "5000")))
# مهلة قراءة اسم العميل على شاشة الاستعلام: أطول من مهلة التطبيق عن قصد.
# الاستعلام ده لو طلع مسح بطيء، الأفضل إنه يرجع بالاسم بعد 15 ثانية بدل ما يقول
# للمستخدم «مفيش» أو «مهلة» على طول. باقي التطبيق فاضل على 8.
HEADER_QUERY_TIMEOUT_SECONDS = max(1, int(os.getenv("DB_HEADER_QUERY_TIMEOUT", "20")))


def dbapi_connection(connection):
    """يوصل لاتصال pyodbc الحقيقي من اتصال SQLAlchemy (أو يرجّع None)."""
    for candidate in (getattr(connection, "connection", None), connection):
        if candidate is None:
            continue
        for inner in (getattr(candidate, "dbapi_connection", None),
                      getattr(candidate, "connection", None),
                      candidate):
            if inner is not None and hasattr(inner, "timeout"):
                return inner
    return None


@contextlib.contextmanager
def query_timeout(connection, seconds):
    """
    مهلة جملة مخصّصة لاتصال واحد، وبعدها بترجع لمهلة التطبيق زي ما كانت.

    الاتصال بيرجع للبركة بعد الاستخدام، فمن غير الرجوع ده مهلة الشاشة دي كانت
    هتسرّب لكل استعلام تالي على نفس الاتصال.
    """
    dbapi = dbapi_connection(connection)
    previous = getattr(dbapi, "timeout", None) if dbapi is not None else None
    if dbapi is not None:
        try:
            dbapi.timeout = int(seconds)
        except Exception:
            dbapi = None
    try:
        yield connection
    finally:
        if dbapi is not None and previous is not None:
            try:
                dbapi.timeout = previous
            except Exception:
                pass


class FailureCache:
    """
    بيحتفظ بفشل الاتصال لفترة قصيرة.

    من غير كاش، كل شاشة وكل محاولة كانت بتعمل `DatabaseEngine` جديد وتدفع مهلة
    الاتصال كاملة تاني (5 ثواني على الأقل) رغم إن الفشل معروف من ثانية. الكاش
    بيرجّع نفس السبب على طول، وبيتصفّر أول ما الاتصال ينجح أو بعد `ttl_seconds`.
    """

    def __init__(self, ttl_seconds=20, clock=None):
        self.ttl_seconds = ttl_seconds
        self._clock = clock or time.monotonic
        self._failure = None      # (key, message, recorded_at)

    def failure(self, key):
        """سبب الفشل لو لسه ساري لنفس الإعدادات، وإلا None."""
        if self._failure is None:
            return None
        cached_key, message, recorded_at = self._failure
        if cached_key != key:
            return None
        if self._clock() - recorded_at >= self.ttl_seconds:
            self._failure = None
            return None
        return message

    def remember(self, key, message):
        self._failure = (key, message or "", self._clock())

    def clear(self):
        self._failure = None


def lock_timeout_statement(lock_timeout_ms=LOCK_TIMEOUT_MS):
    """جملة SQL بتحدد مهلة القفل على الاتصال (بالمللي ثانية)."""
    return f"SET LOCK_TIMEOUT {int(lock_timeout_ms)}"


def apply_statement_timeouts(dbapi_connection, lock_timeout_ms=LOCK_TIMEOUT_MS,
                             query_timeout_seconds=QUERY_TIMEOUT_SECONDS):
    """
    يحط مهلتين على الاتصال الفعلي: مهلة القفل، ومهلة الجملة.

    بيتنادى مع كل اتصال جديد (event "connect" على المحرك). أي جزء مش مدعوم
    في الدرايفر بيتخطى من غير ما يوقف الاتصال.
    """
    applied = {}
    try:
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute(lock_timeout_statement(lock_timeout_ms))
            applied["lock_timeout_ms"] = int(lock_timeout_ms)
        finally:
            try:
                cursor.close()
            except Exception:
                pass
    except Exception as exc:
        applied["lock_timeout_error"] = str(exc)

    try:
        dbapi_connection.timeout = int(query_timeout_seconds)
        applied["query_timeout_seconds"] = int(query_timeout_seconds)
    except Exception as exc:
        applied["query_timeout_error"] = str(exc)

    return applied


class DatabaseUnavailable(RuntimeError):
    """قاعدة البيانات مش متاحة — الرسالة جاهزة للعرض للمستخدم زي ما هي."""


def engine_or_raise(engine, message):
    """
    يرجّع المحرك لو موجود، ويرمي `DatabaseUnavailable` بالرسالة العربية لو None.

    من غير ده الشاشات كانت بتبعت None لـpd.read_sql، والمستخدم كان بيشوف
    «NoneType object has no attribute cursor» بدل ما يشوف سبب المشكلة.
    """
    if engine is None:
        raise DatabaseUnavailable(message or "مش قادر أوصل لبيانات قاعدة البيانات.")
    return engine


class DatabaseEngine:
    """
    محرك اتصال SQL Server.

    - لو السيرفر فاضي أو الاتصال فشل، `engine` بتبقى None و`last_error` فيه السبب،
      فالواجهة تقدر تقول للمستخدم إن الاتصال فشل بدل ما تقول Success.
    - `test_connection()` بيرجع (نجح؟، رسالة) ويستخدمها زر Test Connection.
    """

    def __init__(self, server, database, user=None, password=None, logger=None, driver=None):
        self.server = server
        self.database = database
        self.user = user
        self.password = password
        self.logger = logger
        self.driver = driver or DEFAULT_DRIVER
        self.last_error = ""
        self.engine = self._create_engine()

    def _log(self, message, level="INFO"):
        if self.logger is not None:
            try:
                self.logger.log(message, level)
                return
            except Exception:
                pass
        print(message)

    def build_connection_string(self):
        """ODBC connection string — SQL Auth لو فيه يوزر وباسورد، وإلا Windows Auth."""
        if self.user and self.password:
            auth = f"UID={self.user};PWD={self.password};"
        else:
            auth = "Trusted_Connection=yes;"
        params = urllib.parse.quote_plus(
            f"DRIVER={{{self.driver}}};SERVER={self.server};DATABASE={self.database};{auth}"
            f"Connection Timeout={CONNECT_TIMEOUT_SECONDS};"
        )
        return f"mssql+pyodbc:///?odbc_connect={params}"

    def _create_engine(self):
        try:
            # ⛔ منع الاتصال لو البيانات لسه متسجلتش
            if not self.server or str(self.server).strip() == "":
                self.last_error = "اسم السيرفر فاضي — اكتب Server Host Address أولاً."
                return None

            engine = create_engine(
                self.build_connection_string(),
                fast_executemany=True,
                pool_pre_ping=True,
                # مهلة الاتصال: من غيرها login معلّق بيعلّق الخيط (وفي الواجهة: سبينر بلا نهاية)
                connect_args={"timeout": CONNECT_TIMEOUT_SECONDS},
                # بركة صغيرة: الافتراضي 5+10 يعني كل جلسة سيتركس تقدر تحجز 15 اتصال
                pool_size=POOL_SIZE,
                max_overflow=POOL_MAX_OVERFLOW,
            )

            # مهل الجملة والقفل على كل اتصال جديد في البركة
            try:
                from sqlalchemy import event
                event.listen(engine, "connect", lambda dbapi_conn, _rec: apply_statement_timeouts(dbapi_conn))
            except Exception as exc:
                logging.getLogger(__name__).warning("تعذر ضبط مهل الاستعلام: %s", exc)

            # 🗄️ تسجيل كل جملة SQL بتتبعت من المحرك ده في السجل المركزي
            # (شاشة/خطوة/وقت/مدة/قيم مقنّعة) — من غير أي تعديل في الشاشات.
            try:
                from audit_log import install_sql_logging
                install_sql_logging(engine)
            except Exception as exc:
                # السجل المركزي مش متاح: الاتصال يكمل، بس السبب يتكتب
                logging.getLogger(__name__).warning("تعذر تركيب سجل الخطوات على المحرك: %s", exc)

            # اختبار سريع للاتصال
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            self.last_error = ""
            return engine

        except Exception as e:
            self.last_error = self._friendly_error(e)
            self._log(f"❌ Database Connection Error: {self.last_error}", "ERROR")
            return None

    @staticmethod
    def _scrub(message):
        """يشيل الباسورد من أي رسالة خطأ قبل ما تتكتب في اللوج."""
        text = str(message)
        text = re.sub(r"(?i)(PWD=)[^;\s\"']*", r"\1***", text)
        text = re.sub(r"(?i)(PWD%3D)[^;&\s\"']*", r"\1***", text)
        text = re.sub(r"(?i)(UID=)[^;\s\"']*", r"\1***", text)
        return text

    def _friendly_error(self, error):
        message = self._scrub(error).strip()
        if "Data source name not found" in message or "IM002" in message:
            return (
                f"مفيش ODBC Driver بالاسم [{self.driver}]. "
                "ثبّت Microsoft ODBC Driver for SQL Server أو حدد اسم الدرايفر المتاح."
            )
        return message or "فشل الاتصال بقاعدة البيانات."

    def test_connection(self):
        """
        اختبار اتصال حقيقي.

        يرجّع (True, رسالة نجاح) أو (False, رسالة فشل) — مفيش نجاح كاذب.
        """
        if self.engine is None:
            return False, self.last_error or "فشل إنشاء الاتصال بقاعدة البيانات."
        try:
            with self.engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return True, f"Connected to [{self.database}] Successfully! ✅"
        except Exception as e:
            self.last_error = self._friendly_error(e)
            return False, self.last_error

    def dispose(self):
        if self.engine is not None:
            try:
                self.engine.dispose()
            except Exception:
                pass
