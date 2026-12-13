# -*- coding: utf-8 -*-
"""
ترحيل قاعدة بيانات Access إلى SQL Server.

المشاكل اللي كانت في النسخة القديمة واتصلحت هنا:

- `AccessToSQL` مكانش بياخد user/password، فالاتصال كان بيفشل لو SQL Auth مطلوب.
- الجدول القديم كان بيتمسح (DROP) قبل الترحيل، ولو الترحيل فشل بتضيع النسخة القديمة.
  دلوقتي: نقرأ في جداول staging، نتحقق من عدد الصفوف، وبعدين ننشر في ترانزاكشن واحدة
  مع الاحتفاظ بنسخة احتياطية من الجدول القديم لحد ما كل الجداول تتحقق.
- كان بيكمل في وضع append حتى لو الـ DROP فشل، وبيسجل نجاح بعد فشل.
- اتصال Access ماكانش بيتقفل في finally.
"""
import datetime
import os
import uuid

import pandas as pd
from sqlalchemy import text

try:  # pyodbc محتاج ODBC driver على الجهاز — بنستورده وقت الحاجة فقط
    import pyodbc
except Exception:  # pragma: no cover - يعتمد على الجهاز
    pyodbc = None

from database import DatabaseEngine
from etl_db import acquire_app_lock
from utils import quote_identifier


class AccessConnectionError(RuntimeError):
    """اتصال SQL Server فشل قبل بدء الترحيل."""


def require_pyodbc():
    """يرجّع pyodbc أو يرمي رسالة واضحة لو مش متاح على الجهاز."""
    if pyodbc is None:
        raise AccessConnectionError(
            "مكتبة pyodbc أو ODBC driver مش متاحة على الجهاز، فمش ممكن نقرأ ملف Access. "
            "ثبّت Microsoft Access Database Engine و pyodbc."
        )
    return pyodbc


class _CallbackLogger:
    """يحوّل callback الواجهة (msg, level) لشكل logger فيه .log()."""

    def __init__(self, callback):
        self.callback = callback

    def log(self, message, level="INFO"):
        if self.callback:
            try:
                self.callback(message, level)
                return
            except TypeError:
                try:
                    self.callback(message)
                    return
                except Exception:
                    pass
        print(message)


class TableResult:
    PENDING = "PENDING"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"

    def __init__(self, name):
        self.name = name
        self.status = self.PENDING
        self.rows = 0
        self.error = ""


class MigrationResult:
    def __init__(self):
        self.tables = []
        self.error = ""

    def add(self, result):
        self.tables.append(result)

    @property
    def ok(self):
        return not self.error and bool(self.tables) and all(t.status == TableResult.SUCCESS for t in self.tables)

    @property
    def failed(self):
        return [t for t in self.tables if t.status == TableResult.FAILED]

    @property
    def total_rows(self):
        return sum(t.rows for t in self.tables)

    def summary_lines(self):
        lines = [f"جداول: {len(self.tables)} | صفوف: {self.total_rows} | فشل: {len(self.failed)}"]
        for t in self.tables:
            line = f"  - [{t.status}] {t.name}: {t.rows} صف"
            if t.error:
                line += f" ({t.error})"
            lines.append(line)
        if self.error:
            lines.append(f"  خطأ عام: {self.error}")
        return lines


class AccessToSQL:
    ACCESS_DRIVER = os.getenv("ACCESS_DRIVER", "Microsoft Access Driver (*.mdb, *.accdb)")

    def __init__(self, access_path, server, sql_db, logger_callback=None,
                 user=None, password=None, sql_engine=None):
        self.access_path = access_path
        self.server = server
        self.sql_db = sql_db
        self.logger = logger_callback
        self.user = user
        self.password = password
        self.run_id = datetime.datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:6]

        if sql_engine is not None:
            self.sql_engine = sql_engine
            self._db = None
        else:
            self._db = DatabaseEngine(server, sql_db, user, password,
                                      logger=_CallbackLogger(logger_callback))
            self.sql_engine = self._db.engine
            if self.sql_engine is None:
                raise AccessConnectionError(
                    self._db.last_error or "فشل الاتصال بـ SQL Server قبل بدء الترحيل."
                )

    def log(self, msg):
        """يبعت الرسالة للواجهة (لو موجودة) ويكتبها في ملف اللوج."""
        if self.logger:
            try:
                self.logger(msg)
            except TypeError:
                self.logger(msg, "INFO")
        else:
            print(msg)

        try:
            # 🧭 ملف اللوج في مساحة المستخدم (مجلد التثبيت على سيتركس للقراءة فقط)
            import app_paths
            log_path = app_paths.user_log_file("FibLogSystem")
            timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            with open(log_path, "a", encoding="utf-8") as f:
                f.write(f"[{timestamp}] [INFO] {msg}\n")
        except Exception:
            pass

    # --------------------------------------------------------
    # قراءة Access
    # --------------------------------------------------------
    def access_connection_string(self):
        return (
            f"DRIVER={{{self.ACCESS_DRIVER}}};"
            f"DBQ={self.access_path};"
        )

    def get_access_tables(self):
        """أسماء جداول Access (بدون جداول النظام). الاتصال بيتقفل دايماً."""
        conn = None
        try:
            conn = require_pyodbc().connect(self.access_connection_string())
            cursor = conn.cursor()
            table_list = []
            for row in cursor.tables():
                if row.table_type == 'TABLE' and 'MSys' not in row.table_name:
                    table_list.append(row.table_name)
            return sorted(table_list), self.access_connection_string()
        except Exception as e:
            self.log(f"❌ Error connecting to Access: {e}")
            return [], None
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass

    def _staging_name(self, destination):
        safe = ''.join(ch if ch.isalnum() or ch == '_' else '_' for ch in str(destination))
        return f"STG_ACC_{safe[:80]}_{self.run_id}"[:120]

    # --------------------------------------------------------
    # الترحيل
    # --------------------------------------------------------
    def migrate(self, mode='replace', target_table=None):
        """
        :param mode: 'replace' (استبدال كامل) أو 'append' (إضافة على الموجود)
        :param target_table: اسم جدول مجمّع؛ لو فاضي كل جدول Access ينزل بجدول باسمه
        :return: MigrationResult
        """
        result = MigrationResult()
        self.log(f"🔍 Scanning Access File: {self.access_path}...")

        tables, conn_str = self.get_access_tables()
        if not tables:
            result.error = "مفيش جداول في ملف Access أو الاتصال بيه فشل."
            self.log("⚠️ No tables found or Connection failed.")
            return result

        if mode not in ('replace', 'append'):
            result.error = f"وضع غير معروف: {mode}"
            return result

        # 1️⃣ قراءة كل الجداول في staging والتحقق من عدد الصفوف
        staged = []
        failures = []
        conn = None
        try:
            conn = require_pyodbc().connect(conn_str)
            for tbl in tables:
                item = TableResult(tbl)
                try:
                    self.log(f"🔄 Reading source: [{tbl}]...")
                    df = pd.read_sql(f"SELECT * FROM {quote_identifier(tbl)}", conn)
                    dest_name = target_table if target_table else tbl
                    if target_table:
                        df['Source_Origin'] = tbl

                    staging = self._staging_name(dest_name)
                    df.to_sql(staging, self.sql_engine, if_exists='replace', index=False)

                    # التحقق: عدد الصفوف في staging لازم يساوي اللي اتقرأ
                    with self.sql_engine.connect() as check_conn:
                        staged_count = int(check_conn.execute(
                            text(f"SELECT COUNT(*) FROM {quote_identifier(staging)}")
                        ).scalar() or 0)
                    if staged_count != len(df):
                        raise RuntimeError(
                            f"عدد الصفوف في staging ({staged_count}) مش مطابق للمقروء ({len(df)})"
                        )

                    item.rows = len(df)
                    staged.append((item, dest_name, staging))
                except Exception as e:
                    item.status = TableResult.FAILED
                    item.error = str(e)
                    failures.append(item)
                    self.log(f"❌ Failed to read [{tbl}]: {e}")
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass

        # لو أي جدول فشل في القراءة أو التحقق: مفيش أي تعديل على الجداول القديمة
        if failures:
            self._drop_staging(staged)
            result.tables.extend([t for t, _, _ in staged])
            result.tables.extend(failures)
            self.log("⚠️ الترحيل اتوقف قبل أي تعديل على الجداول القديمة.")
            return result

        # 2️⃣ النشر في ترانزاكشن واحدة: نسخة احتياطية ثم تبديل
        backups = []
        published = set()
        try:
            with self.sql_engine.begin() as sql_conn:
                # 🔒 قفل تطبيقي لكل جدول وجهة: مستخدمين على سيتركس ممكن يشغّلوا
                # الترحيل في نفس اللحظة. واحد بس بيعمل swap للجدول، والتاني بياخد
                # رسالة واضحة بدل ما الاتنين يبوّظوا الجدول.
                for dest_name in sorted({dest for _, dest, _ in staged}):
                    if not acquire_app_lock(sql_conn, f"FGS_ACCESS_MIGRATE:{dest_name}", timeout_ms=0):
                        raise RuntimeError(
                            f"مستخدم آخر بيعمل ترحيل لنفس الجدول [{dest_name}] دلوقتي. "
                            "استنى لما يخلص وجرب تاني — مفيش أي تغيير اتعمل."
                        )

                for item, dest_name, staging in staged:
                    # في وضع الدمج: أول جدول بس هو اللي بيستبدل الوجهة، والباقي بيتضاف عليها
                    force_append = dest_name in published
                    self._publish_table(sql_conn, staging, dest_name, mode, backups, force_append)
                    published.add(dest_name)
                    item.status = TableResult.SUCCESS
                    self.log(f"✅ Loaded data from [{item.name}] into SQL Table [{dest_name}] ({item.rows} rows).")
        except Exception as e:
            result.error = str(e)
            for item, _, _ in staged:
                if item.status != TableResult.SUCCESS:
                    item.status = TableResult.FAILED
                    item.error = item.error or str(e)
            self.log(f"❌ Critical Error: {e}")
            self.log("↩️ تم التراجع — الجداول القديمة زي ما هي.")
            self._drop_staging(staged)
            result.tables.extend([t for t, _, _ in staged])
            return result

        # 3️⃣ بعد نجاح كل الجداول: مسح نسخ الاحتياطي والـ staging
        for backup in backups:
            self._drop_if_exists(backup)
        self._drop_staging(staged)

        result.tables.extend([t for t, _, _ in staged])
        if result.ok:
            self.log("🏁 Migration Completed Successfully!")
        else:
            self.log("⚠️ الترحيل خلص وفيه جداول فشلت — راجع اللوج.")
        return result

    def _publish_table(self, conn, staging, dest_name, mode, backups, force_append=False):
        """
        ينشر جدول staging في جدول الوجهة.

        - replace: نعمل نسخة احتياطية من القديم (sp_rename) وبعدين نرقّي الـ staging.
        - append: نضيف الأعمدة الناقصة ونعمل INSERT..SELECT.
        """
        staging_sql = quote_identifier(staging)
        dest_sql = quote_identifier(dest_name)

        dest_exists = conn.execute(text(
            "SELECT COUNT(*) FROM INFORMATION_SCHEMA.TABLES "
            "WHERE TABLE_SCHEMA = 'dbo' AND TABLE_NAME = :t"
        ), {"t": dest_name}).scalar() or 0

        if mode == 'replace' and not force_append:
            if dest_exists:
                backup = f"{dest_name}__prev_{self.run_id}"[:120]
                conn.execute(text(f"EXEC sp_rename N'{self._rename_target(dest_name)}', "
                                  f"N'{quote_identifier(backup)}'"))
                backups.append(backup)
            conn.execute(text(f"EXEC sp_rename N'{self._rename_target(staging)}', "
                              f"N'{quote_identifier(dest_name)}'"))
            return

        # append
        if not dest_exists:
            conn.execute(text(f"EXEC sp_rename N'{self._rename_target(staging)}', "
                              f"N'{quote_identifier(dest_name)}'"))
            return

        staging_cols = self._table_columns(conn, staging)
        dest_cols = self._table_columns(conn, dest_name)
        for col in staging_cols:
            if col.upper() not in {c.upper() for c in dest_cols}:
                conn.execute(text(
                    f"ALTER TABLE {dest_sql} ADD {quote_identifier(col)} NVARCHAR(MAX) NULL"
                ))
                dest_cols.append(col)

        cols_sql = ", ".join(quote_identifier(c) for c in staging_cols)
        conn.execute(text(
            f"INSERT INTO {dest_sql} ({cols_sql}) SELECT {cols_sql} FROM {staging_sql}"
        ))

    @staticmethod
    def _rename_target(name):
        """
        الاسم اللي sp_rename بياخده: `[dbo].[Table]`.

        الأسماء جاية من ملف Access (يعني من ملف ممكن حد يسلّمه لك)، فبتمر على
        نفس quote_identifier اللي بيمنع أي حقن في باقي الملف. sp_rename بيقبل
        الاسم بين أقواس مربعة، وده اللي بيخلي اسم فيه مسافة أو قوس يشتغل صح.
        """
        return f"{quote_identifier('dbo')}.{quote_identifier(name)}"

    def _table_columns(self, conn, table):
        rows = conn.execute(text(
            "SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = :t ORDER BY ORDINAL_POSITION"
        ), {"t": table}).fetchall()
        return [str(r[0]) for r in rows]

    def _drop_staging(self, staged):
        for _, _, staging in staged:
            self._drop_if_exists(staging)

    def _drop_if_exists(self, table):
        try:
            with self.sql_engine.begin() as conn:
                conn.execute(text(
                    f"IF OBJECT_ID('{table}', 'U') IS NOT NULL DROP TABLE {quote_identifier(table)}"
                ))
        except Exception as e:
            self.log(f"⚠️ تعذر مسح الجدول المؤقت {table}: {e}")
