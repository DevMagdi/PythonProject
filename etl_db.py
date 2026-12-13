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
from sqlalchemy import text
from sqlalchemy.types import NVARCHAR

from utils import quote_identifier


class SqlTarget:
    """مستهدف SQL Server للـ ETL."""

    INDEX_TABLE = "SYS_ROW_INDEX"
    FILES_LOG_TABLE = "SYS_FILES_LOG"
    RUNS_TABLE = "SYS_RUNS"

    def __init__(self, engine):
        self.engine = engine

    # --------------------------------------------------------
    # الجداول النظامية
    # --------------------------------------------------------
    def init_system_tables(self):
        """ينشئ جداول الفهرس والسجل والتشغيلات، ويكمّل الأعمدة الناقصة."""
        index_sql = f"""
            IF OBJECT_ID('{self.INDEX_TABLE}', 'U') IS NULL
            BEGIN
                CREATE TABLE {self.INDEX_TABLE} (
                    DESTINATION NVARCHAR(255) NOT NULL,
                    SYS_HASH CHAR(64) NOT NULL,
                    CREATED_AT DATETIME NOT NULL DEFAULT GETDATE(),
                    CONSTRAINT PK_{self.INDEX_TABLE} PRIMARY KEY (DESTINATION, SYS_HASH)
                        WITH (IGNORE_DUP_KEY = ON)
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
        """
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

    def insert_decor_row(self, table, values_by_column):
        """سطر ترويسة عربي للعرض فقط — بيتكتب مرة واحدة عند إنشاء الجدول."""
        columns = list(values_by_column.keys())
        placeholders = ", ".join(f":{c}" for c in columns)
        sql = (
            f"INSERT INTO {quote_identifier(table)} "
            f"({', '.join(quote_identifier(c) for c in columns)}) VALUES ({placeholders})"
        )
        with self.engine.begin() as conn:
            conn.execute(text(sql), values_by_column)

    # --------------------------------------------------------
    # الترحيل (staging) والنشر
    # --------------------------------------------------------
    def stage(self, df, staging_table):
        """ينسخ شيت واحد في جدول staging خاص بالتشغيل."""
        dtype = {col: NVARCHAR(None) for col in df.columns}
        with self.engine.begin() as conn:
            df.to_sql(staging_table, conn, if_exists='replace', index=False,
                      dtype=dtype, chunksize=5000)

    def _new_rows_filter(self, staging_table):
        return (
            f"NOT EXISTS (SELECT 1 FROM {self.INDEX_TABLE} AS M "
            f"WHERE M.DESTINATION = :dest AND M.SYS_HASH = S.SYS_HASH)"
        )

    def count_new(self, staging_table, destination, columns):
        """عدد الصفوف الجديدة اللي هتتكتب فعلاً (بدون تكرار داخل نفس الشيت)."""
        cols = ", ".join(quote_identifier(c) for c in columns)
        sql = f"""
            SELECT COUNT(*) FROM (
                SELECT DISTINCT {cols}, S.SYS_HASH
                FROM {quote_identifier(staging_table)} AS S
                WHERE {self._new_rows_filter(staging_table)}
            ) AS T
        """
        with self.engine.connect() as conn:
            return int(conn.execute(text(sql), {"dest": destination}).scalar() or 0)

    def publish(self, table, staging_table, destination, columns):
        """
        ينشر الصفوف الجديدة في جدول الوجهة ويسجلها في الفهرس — ترانزاكشن واحدة.

        يرجّع عدد الصفوف المكتوبة فعلاً، أو None لو السيرفر مابلّغش بالعدد.
        """
        cols = ", ".join(quote_identifier(c) for c in columns)
        insert_rows = f"""
            INSERT INTO {quote_identifier(table)} ({cols})
            SELECT DISTINCT {cols}
            FROM {quote_identifier(staging_table)} AS S
            WHERE {self._new_rows_filter(staging_table)}
        """
        insert_index = f"""
            INSERT INTO {self.INDEX_TABLE} (DESTINATION, SYS_HASH)
            SELECT DISTINCT :dest, S.SYS_HASH
            FROM {quote_identifier(staging_table)} AS S
            WHERE {self._new_rows_filter(staging_table)}
        """
        with self.engine.begin() as conn:
            result = conn.execute(text(insert_rows), {"dest": destination})
            conn.execute(text(insert_index), {"dest": destination})
            inserted = result.rowcount
        if inserted is None or inserted < 0:
            return None  # السيرفر مابلّغش بعدد الصفوف
        return int(inserted)

    def drop_table_if_exists(self, table):
        with self.engine.begin() as conn:
            conn.execute(text(
                f"IF OBJECT_ID('{table}', 'U') IS NOT NULL DROP TABLE {quote_identifier(table)}"
            ))

    # --------------------------------------------------------
    # السجل
    # --------------------------------------------------------
    def start_run(self, run_id, root_folder, destination):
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

    def completed_file_exists(self, file_name):
        """هل الملف ده اتستورد بنجاح قبل كده؟ (بيستخدمه check_if_file_processed)."""
        with self.engine.connect() as conn:
            value = conn.execute(text(f"""
                SELECT COUNT(*) FROM {self.FILES_LOG_TABLE}
                WHERE FILE_NAME = :f AND STATUS IN ('COMPLETED', 'COMPLETED_WITH_REJECTS')
            """), {"f": file_name}).scalar()
        return int(value or 0) > 0
