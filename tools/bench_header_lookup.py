# -*- coding: utf-8 -*-
"""
قياس شكل استعلام اسم العميل: مسح كامل مقابل seek على فهرس.

السؤال: الاستعلام القديم (DISTINCT على EBCLNT لوحده) والجديد (TOP 1 على
EBBR + EBCLNT) — الفرق بينهم إيه بالأرقام؟

بيشتغل على SQLite محلي (مكتبة بايثون القياسية) بنفس شكل الاستعلامات، مش على
سيرفر العميل. الأرقام المطلقة مش هتساوي سيرفره — اللي بيهم هو الفرق بين
مسح جدول كامل وقراءة صف واحد، وعدد مرات القراءة من الداتابيز في كل بحث.

    python3 tools/bench_header_lookup.py [عدد_الصفوف]

الافتراضي 1000000 صف.
"""
import os
import sqlite3
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd

import statement_balance

ROWS = int(sys.argv[1]) if len(sys.argv) > 1 else 1_000_000
TARGET = 19152          # عميل عنده صفوف في البيانات الملغاة، قريب من أول الجدول
TARGET_LATE = 19153     # نفس الحالة لكن صفوفه في آخر الجدول
MISSING = -1            # عميل مش موجود


def build(path, rows):
    connection = sqlite3.connect(path)
    connection.execute(
        "CREATE TABLE TBL_cairo (NCLNT INTEGER, ngl INTEGER, ncur TEXT, ndatm TEXT,"
        " BCLNT INTEGER, Bname TEXT, BADRS3 TEXT, BADRS4 TEXT,"
        " EBBR INTEGER, EBCLNT INTEGER, EBNAME TEXT,"
        " EBADRS1 TEXT, EBADRS2 TEXT, EBADRS3 TEXT, EBADRS4 TEXT)"
    )
    batch = []
    for index in range(rows):
        client = 100000 + (index % 50000)
        # البيانات الملغاة نادرة: 3 صفوف لكل عميل ملغي. واحد قريب من الأول
        # وواحد في آخر الجدول، عشان يبان الفرق بين «لقاه بسرعة» و«لف الجدول».
        if index in (500, 501, 502):
            cancelled = TARGET
        elif index in (rows - 3, rows - 2, rows - 1):
            cancelled = TARGET_LATE
        else:
            cancelled = 0
        batch.append((
            client, 101, "001", "20240101",
            client, "اسم العميل", "عنوان ٣", "القاهرة",
            1 if cancelled else 0, cancelled,
            "0سوميه عبد الستار السيد" if cancelled else None,
            "تحفظ المراسلات بالبنك" if cancelled else None,
            "", "شبرا", "القاهرة",
        ))
        if len(batch) >= 50000:
            connection.executemany("INSERT INTO TBL_cairo VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", batch)
            batch.clear()
    if batch:
        connection.executemany("INSERT INTO TBL_cairo VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", batch)
    connection.commit()
    return connection


OLD = "SELECT DISTINCT EBNAME, EBADRS3, EBADRS4 FROM TBL_cairo WHERE EBCLNT = ?"
NEW = ("SELECT EBNAME, EBADRS1, EBADRS2, EBADRS3, EBADRS4 FROM TBL_cairo"
       " WHERE EBBR = ? AND EBCLNT = ? AND EBNAME IS NOT NULL AND EBNAME <> '' LIMIT 1")

CASES = (
    ("قديم DISTINCT, EBCLNT لوحده — عميل موجود (صفوفه في أول الجدول)", OLD, (TARGET,)),
    ("جديد TOP 1, EBBR + EBCLNT   — عميل موجود (صفوفه في أول الجدول)", NEW, (1, TARGET)),
    ("جديد TOP 1, EBBR + EBCLNT   — عميل موجود (صفوفه في آخر الجدول)", NEW, (1, TARGET_LATE)),
    ("قديم DISTINCT, EBCLNT لوحده — عميل مش موجود", OLD, (MISSING,)),
    ("جديد TOP 1, EBBR + EBCLNT   — عميل مش موجود", NEW, (1, MISSING)),
)


def timeit(connection, sql, params, repeats=3):
    best = None
    for _ in range(repeats):
        started = time.perf_counter()
        cursor = connection.execute(sql, params)
        cursor.fetchall()
        elapsed = (time.perf_counter() - started) * 1000
        best = elapsed if best is None else min(best, elapsed)
    return best


def report(title, connection):
    print("\n" + title)
    for label, sql, params in CASES:
        print(f"  {label}: {timeit(connection, sql, params):8.2f} ms")


def count_reads():
    """كام قراءة من الداتابيز لكل بحث، والكاش شغال ومقفول."""

    class Reader:
        def __init__(self):
            self.calls = 0

        def __call__(self, sql, params):
            self.calls += 1
            if "WHERE BCLNT" in sql:
                return pd.DataFrame(columns=["Bname", "BADRS3", "BADRS4"])
            return pd.DataFrame(
                [["اسم", "تحفظ المراسلات بالبنك", "", "شبرا", "القاهرة"]],
                columns=statement_balance.CANCELLED_HEADER_COLUMNS,
            )

    print("\nعدد قراءات الداتابيز لكل بحث (الدالة الحقيقية load_client_header)")
    for label, use_cache in (("الكاش مقفول", False), ("الكاش شغال ", True)):
        statement_balance.clear_client_header_cache()
        reader = Reader()
        statement_balance.load_client_header(reader, "TBL_cairo", TARGET, "1", use_cache=use_cache)
        first = reader.calls
        statement_balance.load_client_header(reader, "TBL_cairo", TARGET, "1", use_cache=use_cache)
        statement_balance.load_client_header(reader, "TBL_cairo", TARGET, "1", use_cache=use_cache)
        statement_balance.load_client_header(reader, "TBL_cairo", TARGET, "1", use_cache=use_cache)
        print(f"  {label}: أول بحث {first} قراءة، تلات بحث متكررين = {reader.calls - first} قراءة")


def main():
    path = os.path.join(tempfile.mkdtemp(), "bench.db")
    started = time.perf_counter()
    connection = build(path, ROWS)
    print(f"جدول اختبار: {ROWS:,} صف، اتبنى في {time.perf_counter() - started:.1f} ثانية (SQLite محلي)")

    report("من غير فهرس", connection)

    started = time.perf_counter()
    connection.execute(
        "CREATE INDEX IX_TBL_cairo_EBBR_EBCLNT ON TBL_cairo (EBBR, EBCLNT)")
    connection.commit()
    print(f"\nالفهرس (EBBR, EBCLNT) اتبنى في {time.perf_counter() - started:.1f} ثانية")
    report("بعد الفهرس (EBBR, EBCLNT)", connection)

    count_reads()
    connection.close()
    os.unlink(path)


if __name__ == "__main__":
    main()
