# -*- coding: utf-8 -*-
"""
etl_db — كل تعامل مع SQL Server الخاص بالـ ETL في مكان واحد.

الفصل ده بيخلي منطق التشغيل (etl.py) قابل للاختبار بمستهدف وهمي (fake)
من غير SQL Server، وبيخلي كل جملة SQL مكتوبة مرة واحدة ومراجَعة.

قواعد أساسية:
- جدول فهرس التكرار بقى لكل جدول وجهة على حدة (DESTINATION + SYS_HASH)،
  فصف اتسجل في جدول مش بيتمنع في جدول تاني.
- جدول الـ staging بيتعمل لكل تشغيل لوحده، مش جدول واحد مشترك.
- الكتابة في الجدول الأساسي وفي الفهرس بتحصل في ترانزاكشن واحدة.
- أي فشل بيرمي استثناء، ومفيش مكان بيكتم الخطأ ويسجل نجاح.
"""
import datetime
import os
import time
from typing import NamedTuple, Optional

from sqlalchemy import text

from utils import safe_table
from sqlalchemy.types import NVARCHAR

from utils import quote_identifier

# عدد محاولات إعادة التنفيذ عند تعارض مؤقت (deadlock أو إن كائن اتعمل في نفس اللحظة)
RETRY_ATTEMPTS = 3
# التشغيل اللي مافيهوش أي نشاط للمدة دي بيتقفل أوتوماتيك (جلسة اتقطعت)
STALE_RUN_IDLE_MINUTES = max(5, int(os.getenv("FGB_STALE_RUN_MINUTES", "30")))

RETRY_BACKOFF_SECONDS = 0.2


def is_transient_conflict(error):
    """
    هل الخطأ تعارض مؤقت بين تشغيلين في نفس الوقت؟

    على سيتركس أكتر من مستخدم بيشغّلوا الـ ETL على نفس الداتابيز، فالتعارض
    المتوقع: deadlock (1205)، انتهاء مهلة قفل (1222)، أو كائن اتعمل في نفس اللحظة (2714).
    """
    text_error = str(error).lower()
    markers = (
        "deadlock", "1205", "1222", "lock request time out",
        "already an object named", "2714", "already exists",
        # 2705: عمود بنفس الاسم اتضاف في نفس اللحظة من تشغيل تاني —
        # كان بيتعامل كفشل نهائي فمستخدم تاني يفشل بدل ما يعيد المحاولة
        "2705", "column names in each table must be unique",
    )
    return any(marker in text_error for marker in markers)


def acquire_app_lock(conn, resource, timeout_ms=0):
    """
    قفل تطبيقي على السيرفر (sp_getapplock) في نطاق الترانزاكشن الحالية.

    بيستخدم للعمليات اللي بتغيّر شكل الجدول (نسخ/تبديل) عشان تشغيلين
    ما يعملوش swap لنفس الجدول في نفس اللحظة. القفل بيطلع تلقائي مع
    commit/rollback، فمفيش قفل بيسيب الجلسة.
    """
    result = conn.execute(text("""
        DECLARE @rc int;
        EXEC @rc = sp_getapplock @Resource = :res, @LockMode = 'Exclusive',
                 @LockOwner = 'Transaction', @LockTimeout = :timeout;
        SELECT @rc AS rc;
    """), {"res": str(resource)[:255], "timeout": int(timeout_ms)})
    code = result.scalar()
    return int(code if code is not None else -1) >= 0


def column_label_upsert_sql(labels_table):
    """
    جملة واحدة تحدّث تسمية العمود أو تضيفها، من غير ما تتصادم مع تشغيل تاني.

    `UPDLOCK, HOLDLOCK` بتمسك نطاق المفتاح (الوجهة + اسم العمود) لحد ما الجملة
    تخلص، فالـINSERT اللي بعدها لو مافيش صف مابيتصادمش مع مستخدم تاني بيعمل نفس
    الحاجة في نفس اللحظة.
    """
    # اسم الجدول بيتحقق منه زي أي اسم جدول تاني بيدخل نص SQL
    labels_table = safe_table(labels_table)
    return f"""
        UPDATE {labels_table} WITH (UPDLOCK, HOLDLOCK)
           SET LABEL_AR = :label, UPDATED_AT = :ts
         WHERE DESTINATION = :destination AND COLUMN_NAME = :column;
        IF @@ROWCOUNT = 0
            INSERT INTO {labels_table} (DESTINATION, COLUMN_NAME, LABEL_AR, UPDATED_AT)
            VALUES (:destination, :column, :label, :ts);
    """


def stale_run_sweep_sql(runs_table="SYS_RUNS", files_table="SYS_FILES_LOG"):
    """
    جملة واحدة بتقفل التشغيلات المعلّقة اللي صاحبها مشي.

    على سيتركس الجلسة بتتقطع (VPN، قفل الشاشة، restart) والسطر بيفضل RUNNING
    للأبد لأن اللي بيكتب FINISHED_AT هو نفس العملية اللي اتقتلت.

    «آخر علامة حياة» = وقت بداية التشغيل أو وقت آخر ملف اتسجل فيه، أيهما أحدث.
    مافيش عمود heartbeat جديد: القرار ده مقصود عشان مانعملش أي DDL على قاعدة
    فيها داتا.
    """
    # أسماء الجداول بتتحقق زي أي اسم جدول بيدخل نص SQL
    runs_table = safe_table(runs_table)
    files_table = safe_table(files_table)
    return f"""
        UPDATE {runs_table}
           SET STATUS = 'ABANDONED', FINISHED_AT = GETDATE(),
               SUMMARY = 'الجلسة اتقطعت قبل ما التشغيل يخلص (اتقفل أوتوماتيك)'
         WHERE STATUS = 'RUNNING'
           AND STARTED_AT < DATEADD(minute, -:idle_minutes, GETDATE())
           AND NOT EXISTS (
                SELECT 1 FROM {files_table} f
                 WHERE f.RUN_ID = {runs_table}.RUN_ID
                   AND f.PROCESSED_AT > DATEADD(minute, -:idle_minutes, GETDATE())
           )
    """


class PublishResult(NamedTuple):
    """
    نتيجة نشر دفعة واحدة — كل الأرقام دي من **نفس الترانزاكشن**.

    - ``expected``: الصفوف الجديدة المتوقعة (هاشات مختلفة مش مسجلة في الفهرس).
    - ``inserted``: اللي اتكتب فعلاً، أو None لو السيرفر مابلّغش بالعدد.
    - ``collapsed``: صفوف الـ DISTINCT شالها من جوه الدفعة نفسها، لأن ليها
      نسخة مطابقة ليها في نفس الدفعة. دي الصفوف اللي كانت بتضيع من غير ما
      حد يعرف (إيداعين متطابقين في كشف واحد مثلاً).
    - ``already_stored``: صفوف ليها نسخة مطابقة في الجدول **بالفعل** — من تشغيل
      سابق، أو من ملف تاني، أو من تشغيل تاني كتبها في نفس اللحظة. دي إعادة
      الاستيراد الآمنة، مش تكرار جديد.
    """

    expected: int
    inserted: Optional[int]
    collapsed: int
    already_stored: int

    @property
    def written(self):
        """العدد اللي بنبلّغ بيه: المكتوب، أو المتوقع لو السيرفر مابلّغش بالعدد."""
        return self.expected if self.inserted is None else int(self.inserted)


class SqlTarget:
    """مستهدف SQL Server للـ ETL."""

    INDEX_TABLE = "SYS_ROW_INDEX"
    FILES_LOG_TABLE = "SYS_FILES_LOG"
    RUNS_TABLE = "SYS_RUNS"
    REJECTS_TABLE = "SYS_REJECTED_ROWS"
    LABELS_TABLE = "SYS_COLUMN_LABELS"

    def __init__(self, engine):
        self.engine = engine

    def _retry(self, action, label=""):
        """
        ينفذ action مع إعادة محاولة عند التعارض المؤقت بين تشغيلين.

        بيرمي الاستثناء الأصلي لو التعارض مش مؤقت أو المحاولات خلصت.
        """
        last_error = None
        for attempt in range(1, RETRY_ATTEMPTS + 1):
            try:
                return action()
            except Exception as exc:
                last_error = exc
                if not is_transient_conflict(exc) or attempt == RETRY_ATTEMPTS:
                    raise
                time.sleep(RETRY_BACKOFF_SECONDS * attempt)
        if last_error is not None:
            raise last_error

    # --------------------------------------------------------
    # الجداول النظامية
    # --------------------------------------------------------
    def init_system_tables(self):
        """
        ينشئ جداول الفهرس والسجل والتشغيلات، ويكمّل الأعمدة الناقصة.

        آمن لو أكتر من مستخدم بدأوا في نفس اللحظة: الإنشاء idempotent
        والتعارض المؤقت بيتعاد تلقائياً.
        """
        return self._retry(self._init_system_tables_once, label="init_system_tables")

    SYSTEM_TABLES = ("SYS_ROW_INDEX", "SYS_FILES_LOG", "SYS_RUNS")

    def _system_tables_exist(self, conn):
        """كل الجداول النظامية موجودة؟ (حساب بلا DDL بيعتمد على السكربت)"""
        try:
            rows = conn.execute(text(
                "SELECT COUNT(*) FROM sys.tables WHERE name IN ('SYS_ROW_INDEX', 'SYS_FILES_LOG', 'SYS_RUNS')"
            )).scalar()
            return int(rows or 0) >= len(self.SYSTEM_TABLES)
        except Exception:
            return False

    def _init_system_tables_once(self):
        index_sql = f"""
            IF OBJECT_ID('{self.INDEX_TABLE}', 'U') IS NULL
            BEGIN
                CREATE TABLE {self.INDEX_TABLE} (
                    DESTINATION NVARCHAR(255) NOT NULL,
                    SYS_HASH CHAR(64) NOT NULL,
                    CREATED_AT DATETIME NOT NULL DEFAULT GETDATE(),
                    -- بدون IGNORE_DUP_KEY: التكرار يبان كخطأ بدل ما يتشال بصمت
                    CONSTRAINT PK_{self.INDEX_TABLE} PRIMARY KEY (DESTINATION, SYS_HASH)
                );
            END
        """
        files_log_sql = f"""
            IF OBJECT_ID('{self.FILES_LOG_TABLE}', 'U') IS NULL
            BEGIN
                CREATE TABLE {self.FILES_LOG_TABLE} (
                    ID INT IDENTITY(1,1) PRIMARY KEY,
                    RUN_ID NVARCHAR(64) NULL,
                    FILE_NAME NVARCHAR(255) NULL,
                    ROW_COUNT INT NULL,
                    REJECT_COUNT INT NULL,
                    STATUS NVARCHAR(50) NULL,
                    MESSAGE NVARCHAR(1000) NULL,
                    PROCESSED_AT DATETIME DEFAULT GETDATE()
                );
            END
        """
        runs_sql = f"""
            IF OBJECT_ID('{self.RUNS_TABLE}', 'U') IS NULL
            BEGIN
                CREATE TABLE {self.RUNS_TABLE} (
                    RUN_ID NVARCHAR(64) NOT NULL PRIMARY KEY,
                    ROOT_FOLDER NVARCHAR(500) NULL,
                    DESTINATION NVARCHAR(255) NULL,
                    STARTED_AT DATETIME NOT NULL DEFAULT GETDATE(),
                    FINISHED_AT DATETIME NULL,
                    STATUS NVARCHAR(50) NULL,
                    TOTAL_NEW INT NULL,
                    TOTAL_REJECTS INT NULL,
                    SUMMARY NVARCHAR(2000) NULL
                );
            END
        """
        with self.engine.begin() as conn:
            # لو الأدمن عمل الجداول من deploy/sql، مبنبعتش أي DDL خالص
            if not self._system_tables_exist(conn):
                conn.execute(text(index_sql))
                conn.execute(text(files_log_sql))
                conn.execute(text(runs_sql))
            self._add_missing_columns(conn, self.FILES_LOG_TABLE, {
                "RUN_ID": "NVARCHAR(64) NULL",
                "REJECT_COUNT": "INT NULL",
                "MESSAGE": "NVARCHAR(1000) NULL",
            })

    def _existing_columns(self, conn, table):
        rows = conn.execute(text(
            "SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = :t"
        ), {"t": table}).fetchall()
        return {str(r[0]).upper() for r in rows}

    def _add_missing_columns(self, conn, table, columns):
        existing = self._existing_columns(conn, table)
        for name, ddl in columns.items():
            if name.upper() in existing:
                continue
            conn.execute(text(f"ALTER TABLE {quote_identifier(table)} ADD {quote_identifier(name)} {ddl}"))

    # --------------------------------------------------------
    # جدول الوجهة
    # --------------------------------------------------------
    def ensure_table(self, table, columns):
        """
        ينشئ جدول الوجهة لو مش موجود، ويزوّد أي عمود جديد اتظهر في الملفات.

        الأعمدة كلها NVARCHAR(MAX) عشان الأرقام وأكواد المستندات تفضل نص
        زي ما هي (الأصفار البادئة محفوظة).

        لو مستخدم تاني أنشأ نفس الجدول في نفس اللحظة، الإنشاء بيتعاد
        بدل ما التشغيل يفشل.
        """
        return self._retry(lambda: self._ensure_table_once(table, columns), label="ensure_table")

    def _ensure_table_once(self, table, columns):
        table_sql = quote_identifier(table)
        cols_sql = [f"{quote_identifier(c)} NVARCHAR(MAX) NULL" for c in columns]
        cols_sql.extend([
            "[SYS_FOLDER] NVARCHAR(255) NULL",
            "[SYS_FILE] NVARCHAR(255) NULL",
            "[SYS_CREATED] DATETIME DEFAULT GETDATE()",
            "[SYS_HASH] CHAR(64) NULL",
            "[SYS_ID] INT IDENTITY(1,1) PRIMARY KEY",
        ])
        create_sql = f"""
            IF OBJECT_ID('{table}', 'U') IS NULL
            BEGIN
                CREATE TABLE {table_sql} ( {', '.join(cols_sql)} );
                CREATE INDEX {quote_identifier('IDX_' + str(table)[:100] + '_HASH')} ON {table_sql}(SYS_HASH);
            END
        """
        with self.engine.begin() as conn:
            conn.execute(text(create_sql))
            # الأعمدة اللي اتضافت للملفات بعد أول إنشاء للجدول
            existing = self._existing_columns(conn, table)
            for col in columns:
                if str(col).upper() in existing:
                    continue
                conn.execute(text(
                    f"ALTER TABLE {table_sql} ADD {quote_identifier(col)} NVARCHAR(MAX) NULL"
                ))

    def count_rows(self, table):
        with self.engine.connect() as conn:
            return int(conn.execute(text(f"SELECT COUNT(*) FROM {quote_identifier(table)}")).scalar() or 0)

    # --------------------------------------------------------
    # الترحيل (staging) والنشر
    # --------------------------------------------------------
    def stage(self, df, staging_table):
        """ينسخ شيت واحد في جدول staging خاص بالتشغيل."""
        dtype = {col: NVARCHAR(None) for col in df.columns}
        with self.engine.begin() as conn:
            df.to_sql(staging_table, conn, if_exists='replace', index=False,
                      dtype=dtype, chunksize=5000)

    def _new_rows_filter(self, staging_table, lock=False):
        """
        فلتر الصفوف الجديدة بالنسبة للفهرس.

        lock=True بيحط قفل مدى (UPDLOCK, HOLDLOCK) على صفوف الفهرس بتاعة نفس
        الوجهة: لو مستخدمين شغّلوا نفس الملف في نفس اللحظة، التاني بيستنى
        الترانزاكشن الأولى تخلص وبعدها يشوف الصفوف مسجلة فيتخطاها —
        فمفيش صف بيتكرر ولا تشغيل بيتلغى.
        """
        hint = " WITH (UPDLOCK, HOLDLOCK)" if lock else ""
        return (
            f"NOT EXISTS (SELECT 1 FROM {self.INDEX_TABLE} AS M{hint} "
            f"WHERE M.DESTINATION = :dest AND M.SYS_HASH = S.SYS_HASH)"
        )

    def _count_rows_sql(self, staging_table, columns, lock):
        """
        جملة عد الصفوف الجديدة (بصفر أو بقفل على الفهرس).

        ``SYS_HASH`` بيتشال من قائمة الأعمدة قبل ما نضيف ``S.SYS_HASH``: المتصل
        (``etl.py``) بيبعت أعمدة النشر وفيهم ``SYS_HASH``، فكانت بتتكرر في
        ``SELECT DISTINCT`` وSQL Server بيرفض بـ 8156 "specified multiple times".
        الاختبار اللي بيفتح اتصال حقيقي هو اللي كشفها — الاختبار الوهمي مابيشوفش SQL.
        """
        business = [c for c in columns if str(c).upper() != "SYS_HASH"]
        cols = ", ".join(quote_identifier(c) for c in business)
        prefix = cols + ", " if cols else ""
        return f"""
            SELECT COUNT(*) FROM (
                SELECT DISTINCT {prefix}S.SYS_HASH
                FROM {quote_identifier(staging_table)} AS S
                WHERE {self._new_rows_filter(staging_table, lock=lock)}
            ) AS T
        """  # noqa: sql-safe: _new_rows_filter بترجّع ثوابت وparameters مربوطة بس

    def _batch_shape_sql(self, staging_table, lock):
        """
        جملة واحدة بترجّع عددين عن نفس الدفعة:

        - ``offered``: كل صفوف الدفعة زي ما هي، بالمكرر اللي جواها.
        - ``candidates``: الصفوف اللي هتتعرض على الـ DISTINCT (مش في الفهرس).

        الفرق بينهم هو الصفوف اللي ليها نسخة مطابقة في الجدول بالفعل، والفرق
        بين ``candidates`` والمكتوب هو اللي الـ DISTINCT شاله من جوه الدفعة.
        من غير الجملة دي، الصفوف اللي بتتشال كانت بتختفي من غير رقم يتسجل.
        """
        return f"""
            SELECT
                (SELECT COUNT(*) FROM {quote_identifier(staging_table)}) AS offered,
                (SELECT COUNT(*) FROM {quote_identifier(staging_table)} AS S
                  WHERE {self._new_rows_filter(staging_table, lock=lock)}) AS candidates
        """  # noqa: sql-safe: _new_rows_filter بترجّع ثوابت وparameters مربوطة بس

    def count_new(self, staging_table, destination, columns):
        """عدد الصفوف الجديدة اللي هتتكتب فعلاً (بدون تكرار داخل نفس الشيت)."""
        sql = self._count_rows_sql(staging_table, columns, lock=False)
        with self.engine.connect() as conn:
            return int(conn.execute(text(sql), {"dest": destination}).scalar() or 0)

    def publish(self, table, staging_table, destination, columns):
        """
        ينشر الصفوف الجديدة في جدول الوجهة ويسجلها في الفهرس — ترانزاكشن واحدة.

        يرجّع عدد الصفوف المكتوبة فعلاً، أو None لو السيرفر مابلّغش بالعدد.
        """
        return self.publish_with_expected(table, staging_table, destination, columns).inserted

    def publish_with_expected(self, table, staging_table, destination, columns):
        """
        ينشر الصفوف ويرجّع ``PublishResult`` — كل أرقامه من **نفس الترانزاكشن**.

        فيه كمان عدد الصفوف اللي الـ DISTINCT شالها (``collapsed``) وعدد اللي
        ليها نسخة مطابقة في الجدول من قبل (``already_stored``)، عشان التشغيل
        يقدر يقول للمستخدم بالظبط كام صف اتشال وليه، بدل ما يتشالوا بصمت.

        ليه: لو العد اتحسب في اتصال تاني قبل القفل، المستخدم التاني بيشوف
        الصفوف "جديدة" (مش متسجلة في الفهرس لسه)، وبعد القفل بيكتب صفر، فيسجل
        فرق بين المتوقع والمكتوب ويكتب في التقرير إنها صفوف مكررة — وده غلط.
        العد جوه نفس الترانزاكشن بيشوف الفهرس بعد القفل، فالرقمين بيتفقوا.

        التشغيل المتزامن: الفلتر بياخد قفل مدى على الفهرس بتاع نفس الوجهة،
        فأول تشغيل بيسجل الصفوف والتاني بيتخطاها بدل ما يكررها، والتعارض
        المؤقت (deadlock) بيتعاد تلقائياً بدل ما يفشل التشغيل.
        """
        cols = ", ".join(quote_identifier(c) for c in columns)
        count_rows = self._count_rows_sql(staging_table, columns, lock=True)
        batch_shape = self._batch_shape_sql(staging_table, lock=True)
        insert_rows = f"""
            INSERT INTO {quote_identifier(table)} ({cols})
            SELECT DISTINCT {cols}
            FROM {quote_identifier(staging_table)} AS S
            WHERE {self._new_rows_filter(staging_table, lock=True)}
        """  # noqa: sql-safe: _new_rows_filter بترجّع ثوابت وparameters مربوطة بس
        insert_index = f"""
            INSERT INTO {self.INDEX_TABLE} (DESTINATION, SYS_HASH)
            SELECT DISTINCT :dest, S.SYS_HASH
            FROM {quote_identifier(staging_table)} AS S
            WHERE {self._new_rows_filter(staging_table, lock=True)}
        """  # noqa: sql-safe: _new_rows_filter بترجّع ثوابت وparameters مربوطة بس

        def _publish_once():
            with self.engine.begin() as conn:
                # العد والقفل والكتابة في ترانزاكشن واحدة
                shape = conn.execute(text(batch_shape), {"dest": destination}).fetchone()
                offered = int(shape[0] or 0) if shape else 0
                candidates = int(shape[1] or 0) if shape else 0
                expected = int(conn.execute(text(count_rows), {"dest": destination}).scalar() or 0)
                result = conn.execute(text(insert_rows), {"dest": destination})
                conn.execute(text(insert_index), {"dest": destination})
                return offered, candidates, expected, result.rowcount

        result = self._retry(_publish_once, label="publish")
        if result is None:
            return PublishResult(0, None, 0, 0)
        offered, candidates, expected, rowcount = result
        if rowcount is None or rowcount < 0:
            # السيرفر مابلّغش بعدد الصفوف: بنحسب المتوقع، ومابنقولش إن فيه
            # صفوف اتشالت من غير ما نعرف العدد الحقيقي
            return PublishResult(expected, None, max(0, candidates - expected),
                                 max(0, offered - candidates))
        inserted = int(rowcount)
        return PublishResult(
            expected, inserted,
            max(0, candidates - inserted),
            max(0, offered - candidates),
        )

    def drop_table_if_exists(self, table):
        with self.engine.begin() as conn:
            conn.execute(text(
                f"IF OBJECT_ID('{table}', 'U') IS NOT NULL DROP TABLE {quote_identifier(table)}"
            ))

    # --------------------------------------------------------
    # السجل
    # --------------------------------------------------------
    def start_run(self, run_id, root_folder, destination):
        # أول حاجة: اقفل التشغيلات اللي صاحبها مشي (جلسة سيتركس اتقطعت)
        try:
            self.sweep_stale_runs()
        except Exception as exc:      # noqa: BLE001 - التنضيف مش يستاهل يفشّل تشغيل
            if getattr(self, "logger", None):
                self.logger.log(f"⚠️ تعذر تنضيف التشغيلات المعلّقة: {exc}", "WARNING")
        with self.engine.begin() as conn:
            conn.execute(text(f"""
                INSERT INTO {self.RUNS_TABLE} (RUN_ID, ROOT_FOLDER, DESTINATION, STATUS)
                VALUES (:run_id, :root, :dest, 'RUNNING')
            """), {"run_id": run_id, "root": str(root_folder)[:500], "dest": str(destination)[:255]})

    def finish_run(self, run_id, status, total_new, total_rejects, summary):
        with self.engine.begin() as conn:
            conn.execute(text(f"""
                UPDATE {self.RUNS_TABLE}
                SET FINISHED_AT = GETDATE(), STATUS = :status,
                    TOTAL_NEW = :new, TOTAL_REJECTS = :rejects, SUMMARY = :summary
                WHERE RUN_ID = :run_id
            """), {
                "run_id": run_id, "status": status, "new": int(total_new),
                "rejects": int(total_rejects), "summary": str(summary)[:2000],
            })

    def sweep_stale_runs(self, idle_minutes=STALE_RUN_IDLE_MINUTES):
        """
        يقفل التشغيلات اللي فضلت RUNNING من غير أي نشاط لمدة `idle_minutes`.

        بيرجّع عدد التشغيلات اللي اتقفلت. بيتنادى عند بداية أي تشغيل جديد،
        فالشاشة مابتفضلش تعرض «شغال» لتشغيل صاحبه مشي من ساعات.
        """
        idle = max(1, int(idle_minutes))
        with self.engine.begin() as conn:
            result = conn.execute(
                text(stale_run_sweep_sql(self.RUNS_TABLE, self.FILES_LOG_TABLE)),
                {"idle_minutes": idle},
            )
            return int(result.rowcount or 0)

    def record_file(self, run_id, file_name, status, row_count, reject_count, message=""):
        with self.engine.begin() as conn:
            conn.execute(text(f"""
                INSERT INTO {self.FILES_LOG_TABLE}
                    (RUN_ID, FILE_NAME, ROW_COUNT, REJECT_COUNT, STATUS, MESSAGE)
                VALUES (:run_id, :file, :rows, :rejects, :status, :message)
            """), {
                "run_id": run_id, "file": str(file_name)[:255], "rows": int(row_count),
                "rejects": int(reject_count), "status": str(status)[:50], "message": str(message)[:1000],
            })

    @property
    def _rejects_ddl(self):
        return f"""
            IF OBJECT_ID('{self.REJECTS_TABLE}', 'U') IS NULL
            BEGIN
                CREATE TABLE {self.REJECTS_TABLE} (
                    REJECT_ID BIGINT IDENTITY(1,1) PRIMARY KEY,
                    RUN_ID NVARCHAR(50) NOT NULL,
                    DESTINATION NVARCHAR(255) NOT NULL,
                    FILE_NAME NVARCHAR(255) NOT NULL,
                    REASON NVARCHAR(400) NOT NULL,
                    ROW_DATA NVARCHAR(MAX) NULL,
                    TS DATETIME2(3) NOT NULL
                );
                CREATE INDEX IX_{self.REJECTS_TABLE}_RUN ON {self.REJECTS_TABLE} (RUN_ID);
            END
        """

    @property
    def _labels_ddl(self):
        return f"""
            IF OBJECT_ID('{self.LABELS_TABLE}', 'U') IS NULL
            BEGIN
                CREATE TABLE {self.LABELS_TABLE} (
                    DESTINATION NVARCHAR(255) NOT NULL,
                    COLUMN_NAME NVARCHAR(255) NOT NULL,
                    LABEL_AR NVARCHAR(400) NULL,
                    UPDATED_AT DATETIME2(3) NOT NULL,
                    CONSTRAINT PK_{self.LABELS_TABLE} PRIMARY KEY (DESTINATION, COLUMN_NAME)
                );
            END
        """

    def _ensure_extra_table(self, ddl):
        """
        إنشاء جدول إضافي عند أول استخدام (مرة واحدة، آمن لو موجود).

        مش في ``_init_system_tables_once`` بقصد: الجداول التلاتة الأساسية هي اللي
        بتحدد إن الحساب عنده DDL، والجدولين الجداد إضافيين — فلو الحساب مالوش
        صلاحية إنشاء، الكتابة بتفشل ويتكتب تحذير، والتشغيل بيكمل زي الأول.
        """
        with self.engine.begin() as conn:
            conn.execute(text(ddl))

    def record_rejects(self, run_id, destination, file_name, samples):
        """
        كتابة الصفوف المرفوضة نفسها (مش العدد بس) في ``SYS_REJECTED_ROWS``.

        بنكتب أول عيّنة لكل ملف (حدها في ``RejectLog.SAMPLE_LIMIT``) عشان الجدول
        ما يكبرش مع ملف فيه ملايين السطور التالفة، والعدد الكامل بيفضل في
        ``SYS_FILES_LOG``. بيرجّع عدد الصفوف اللي اتكتبت.
        """
        rows = list(samples or [])
        if not rows:
            return 0
        self._ensure_extra_table(self._rejects_ddl)
        now = datetime.datetime.now()
        with self.engine.begin() as conn:
            for sample in rows:
                conn.execute(text(f"""
                    INSERT INTO {self.REJECTS_TABLE}
                        (RUN_ID, DESTINATION, FILE_NAME, REASON, ROW_DATA, TS)
                    VALUES (:run_id, :destination, :file, :reason, :row_data, :ts)
                """), {
                    "run_id": str(run_id)[:50],
                    "destination": str(destination)[:255],
                    "file": str(file_name)[:255],
                    "reason": str(sample.get("reason", ""))[:400],
                    "row_data": str(sample.get("row", ""))[:2000],
                    "ts": now,
                })
        return len(rows)

    def record_column_labels(self, table, labels):
        """
        تسميات الأعمدة العربية في ``SYS_COLUMN_LABELS`` بدل صف ترويسة مزروع في
        جدول البيانات نفسه.

        تحديث/إضافة بدون MERGE (متاح في كل النسخ)، وبيرجّع عدد التسميات.
        """
        items = [(str(name), str(label or "")) for name, label in (labels or {}).items()]
        if not items:
            return 0
        self._ensure_extra_table(self._labels_ddl)
        now = datetime.datetime.now()
        statement = text(column_label_upsert_sql(self.LABELS_TABLE))
        with self.engine.begin() as conn:
            for column, label in items:
                # جملة واحدة لكل تسمية: UPDATE ماسك نطاق المفتاح، وبعده INSERT
                # لو مافيش صف. قبل كده كان UPDATE وبعده INSERT منفصلين، فمستخدمين
                # اتنين بيستوردوا نفس الوجهة في نفس اللحظة كانوا بيتصادموا على
                # المفتاح الأساسي.
                conn.execute(statement, {
                    "destination": str(table)[:255],
                    "column": column[:255],
                    "label": label[:400],
                    "ts": now,
                })
        return len(items)

    def completed_file_exists(self, file_name):
        """هل الملف ده اتستورد بنجاح قبل كده؟ (بيستخدمه check_if_file_processed)."""
        with self.engine.connect() as conn:
            value = conn.execute(text(f"""
                SELECT COUNT(*) FROM {self.FILES_LOG_TABLE}
                WHERE FILE_NAME = :f AND STATUS IN ('COMPLETED', 'COMPLETED_WITH_REJECTS')
            """), {"f": file_name}).scalar()
        return int(value or 0) > 0
