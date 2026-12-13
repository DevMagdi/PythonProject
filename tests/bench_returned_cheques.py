# -*- coding: utf-8 -*-
"""
قياس شاشة الشيكات المرتدة قبل وبعد الجدول المشترك.

    python tests/bench_returned_cheques.py

اللي بيقيسه:
1. عدد عناصر الواجهة لكل صف (قبل: كارت، بعد: صفر — الصف بقى بيانات).
2. تجهيز الصفوف في بايثون عند 100 و1000 و10000 صف.
3. شغل الجدول نفسه على نفس الأحجام: ترتيب، إجماليات، نص النسخ.

اللي مابيقيسهوش: زمن رسم Tk على الشاشة. ده محتاج جهاز فيه واجهة
(هارنس التوقيت في gui/timing.py هو اللي بيقيسه على جهاز المستخدم).
"""
import os
import statistics
import sys
import time
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd  # noqa: E402

import gui.table_model as tm  # noqa: E402

# عدّ العناصر دي من كود الشاشة قبل التعديل (كوميت 4604816):
#   لكل شيك: 8 عناصر CTk (فريمات وليبلات) + 5 نداءات create_stat_box
#   وكل create_stat_box = فريم + 2 ليبل = 3 عناصر
WIDGETS_PER_ROW_BEFORE = 8 + 5 * 3
WIDGETS_PER_ROW_AFTER = 0


def make_df(count):
    base = date(2024, 1, 1)
    rows = []
    for index in range(count):
        rows.append({
            "cchno": str(100000 + index),
            "CURR_NAME": "جنيه مصري" if index % 3 else "دولار أمريكي",
            "camt1": 1000.0 + index,
            "camt7": float(index % 7),
            "cdat1": pd.Timestamp(base + timedelta(days=index % 365)),
            "cgl": "1201",
            "csub": str(index % 50),
        })
    return pd.DataFrame(rows)


def legacy_prepare(df):
    """تجهيز الصف قبل التعديل: نفس الشغل اللي كان بيتعمل لكل كارت."""
    out = []
    for _index, row in df.iterrows():
        cchno_val = str(row.get("cchno", "")).strip()
        if cchno_val in ("nan", "None", ""):
            cchno_val = "—"
        cdat1_val = row.get("cdat1")
        if pd.isna(cdat1_val):
            cdat1_str = "—"
        else:
            try:
                cdat1_str = pd.to_datetime(cdat1_val).strftime("%Y-%m-%d")
            except Exception:
                cdat1_str = str(cdat1_val)
        cgl_val = str(row.get("cgl", "")).strip() or "—"
        csub_val = str(row.get("csub", "")).strip() or "—"
        # القيم دي كانت بتتحوّل لنص قبل ما تتحط في المربعات
        amount = "{:,.2f}".format(float(row.get("camt1", 0)))
        overdue = "{:,.2f}".format(float(row.get("camt7", 0)))
        out.append((cchno_val, cdat1_str, cgl_val, csub_val, amount, overdue))
    return out


def new_prepare(df):
    """تجهيز الصف بعد التعديل: نفس التنضيف، من غير تنسيق مبالغ (الجدول بيعمله)."""
    out = []
    for _index, row in df.iterrows():
        cchno_val = str(row.get("cchno", "")).strip()
        if cchno_val in ("nan", "None", ""):
            cchno_val = "—"
        cdat1_val = row.get("cdat1")
        if pd.isna(cdat1_val):
            cdat1_str = "—"
        else:
            try:
                cdat1_str = pd.to_datetime(cdat1_val).strftime("%Y-%m-%d")
            except Exception:
                cdat1_str = str(cdat1_val)
        cgl_val = str(row.get("cgl", "")).strip() or "—"
        csub_val = str(row.get("csub", "")).strip() or "—"
        out.append({
            "cchno": cchno_val,
            "currency": row.get("CURR_NAME", ""),
            "amount": row.get("camt1", 0),
            "overdue": row.get("camt7", 0),
            "due_date": cdat1_str,
            "gl": cgl_val,
            "sub": csub_val,
        })
    return out


COLUMNS = [
    tm.column("cchno", "رقم الشيك", tm.TEXT, 130),
    tm.column("currency", "العملة", tm.TEXT, 110),
    tm.column("amount", "قيمة الشيك", tm.MONEY, 140),
    tm.column("overdue", "المتأخرات", tm.MONEY, 140),
    tm.column("due_date", "تاريخ الاستحقاق", tm.DATE, 130),
    tm.column("gl", "أستاذ عام", tm.TEXT, 110),
    tm.column("sub", "أستاذ فرعي", tm.TEXT, 110),
]


def timeit(func, repeats=5):
    func()
    samples = []
    for _ in range(repeats):
        started = time.perf_counter()
        func()
        samples.append((time.perf_counter() - started) * 1000.0)
    return statistics.median(samples)


def main():
    print("=" * 84)
    print("1) عناصر الواجهة لكل شيك")
    print(f"   قبل: {WIDGETS_PER_ROW_BEFORE} عنصر لكل شيك (8 عناصر + 5 مربعات × 3)")
    print(f"   بعد: {WIDGETS_PER_ROW_AFTER} — الصف بقى بيانات في جدول واحد")
    for count in (100, 1000, 10000):
        before = count * WIDGETS_PER_ROW_BEFORE
        after = 0
        print(f"   {count:>6,} شيك: {before:>8,} عنصر ← {after:>4} (توفير {before:,})")

    print()
    print("2) تجهيز الصفوف في بايثون (مللي ثانية، متوسط 5 تشغيلات)")
    print(f"{'صفوف':>8} | {'قبل':>10} | {'بعد':>10} | {'الفرق':>10}")
    print("-" * 84)
    for count in (100, 1000, 10000):
        df = make_df(count)
        before = timeit(lambda: legacy_prepare(df))
        after = timeit(lambda: new_prepare(df))
        delta = (after - before) / before * 100.0 if before else 0.0
        print(f"{count:>8,} | {before:>10.2f} | {after:>10.2f} | {delta:>9.1f}%")

    print()
    print("3) شغل الجدول نفسه على نفس الأحجام (مللي ثانية)")
    print(f"{'صفوف':>8} | {'ترتيب':>10} | {'إجماليات':>10} | {'نص النسخ':>10}")
    print("-" * 84)
    for count in (100, 1000, 10000):
        rows = new_prepare(make_df(count))
        sort_ms = timeit(lambda: tm.sort_rows(rows, COLUMNS, "amount"))
        totals_ms = timeit(lambda: tm.totals_row(rows, COLUMNS))
        copy_ms = timeit(lambda: tm.copy_text(rows, COLUMNS))
        print(f"{count:>8,} | {sort_ms:>10.2f} | {totals_ms:>10.2f} | {copy_ms:>10.2f}")


if __name__ == "__main__":
    main()
