# -*- coding: utf-8 -*-
"""مستهدف ETL وهمي في الذاكرة — بيسمح باختبار التشغيل كله بدون SQL Server."""


class FakeTarget:
    def __init__(self):
        self.engine = None
        self.tables = {}      # table -> {"columns": [...], "rows": [dict]}
        self.index = set()    # (destination, hash)
        self.files = []       # سجل الملفات
        self.runs = {}        # سجل التشغيلات
        self.rejected = []    # الصفوف المرفوضة (SYS_REJECTED_ROWS)
        self.labels = {}      # destination -> {column: label}
        self.staged = {}      # staging name -> DataFrame
        self.fail_publish = False
        self.fail_stage = False

    # --- جداول نظامية ---
    def init_system_tables(self):
        pass

    # --- جدول الوجهة ---
    def ensure_table(self, table, columns):
        info = self.tables.setdefault(table, {"columns": [], "rows": []})
        for column in columns:
            if column not in info["columns"]:
                info["columns"].append(column)

    def count_rows(self, table):
        return len(self.tables.get(table, {"rows": []})["rows"])

    def insert_decor_row(self, table, values_by_column):
        info = self.tables.setdefault(table, {"columns": list(values_by_column), "rows": []})
        info["rows"].append(dict(values_by_column))

    # --- staging والنشر ---
    def stage(self, df, staging_table):
        if self.fail_stage:
            raise RuntimeError("staging failed")
        self.staged[staging_table] = df.copy()

    def count_new(self, staging_table, destination, columns):
        df = self.staged[staging_table]
        return sum(1 for value in df["SYS_HASH"] if (destination, value) not in self.index)

    def publish(self, table, staging_table, destination, columns):
        _expected, inserted = self.publish_with_expected(table, staging_table, destination, columns)
        return inserted

    def publish_with_expected(self, table, staging_table, destination, columns):
        """زي publish بس بيرجّع (المتوقع، المكتوب) — الاتنين من "نفس الترانزاكشن"."""
        if self.fail_publish:
            raise RuntimeError("write failed")
        df = self.staged[staging_table]
        info = self.tables.setdefault(table, {"columns": [], "rows": []})
        inserted = 0
        for _, row in df.iterrows():
            value = row["SYS_HASH"]
            if (destination, value) in self.index:
                continue
            self.index.add((destination, value))
            info["rows"].append({c: row[c] for c in columns if c in df.columns})
            inserted += 1
        return inserted + 0, inserted

    def drop_table_if_exists(self, table):
        self.tables.pop(table, None)
        self.staged.pop(table, None)

    # --- السجل ---
    def start_run(self, run_id, root_folder, destination):
        self.runs[run_id] = {
            "root_folder": root_folder, "destination": destination,
            "status": "RUNNING", "total_new": 0, "total_rejects": 0, "summary": "",
        }

    def finish_run(self, run_id, status, total_new, total_rejects, summary):
        self.runs.setdefault(run_id, {}).update({
            "status": status, "total_new": total_new,
            "total_rejects": total_rejects, "summary": summary,
        })

    def record_file(self, run_id, file_name, status, row_count, reject_count, message=""):
        self.files.append({
            "run_id": run_id, "file_name": file_name, "status": status,
            "row_count": row_count, "reject_count": reject_count, "message": message,
        })

    def record_rejects(self, run_id, destination, file_name, samples):
        rows = list(samples or [])
        for sample in rows:
            self.rejected.append({
                "run_id": run_id, "destination": destination, "file_name": file_name,
                "reason": sample.get("reason", ""), "row": sample.get("row", ""),
            })
        return len(rows)

    def record_column_labels(self, table, labels):
        target = self.labels.setdefault(table, {})
        for column, label in (labels or {}).items():
            target[column] = label
        return len(target)

    def completed_file_exists(self, file_name):
        return any(
            f["file_name"] == file_name and f["status"] in ("COMPLETED", "COMPLETED_WITH_REJECTS")
            for f in self.files
        )

    # --- مساعدات للاختبار ---
    def data_rows(self, table):
        """كل الصفوف ما عدا سطر الترويسة العربي."""
        return [r for r in self.tables.get(table, {"rows": []})["rows"]
                if r.get("SYS_FILE") != "HEADER"]
