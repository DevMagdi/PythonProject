# -*- coding: utf-8 -*-
"""
قياس أداء حساب كشف الحساب — قبل وبعد.

مش اختبار، ومابيتجمعش مع pytest (الاسم مش `test_`). بيتشغل بالأمر:

    python tests/bench_statement_balance.py

بيقيس اللي ممكن يتقاس على أي جهاز من غير شاشة ولا قاعدة بيانات:

1. تجهيز صفوف الكشف (اشتقاق دائن/مدين + الترتيب + الرصيد الجاري) على
   100 و1000 و10000 صف.
2. حساب الرصيد الافتتاحي: الخوارزمية القديمة كانت بتقرا كل تاريخ العميل
   في بايثون، والجديدة بتقرا الحركات اللي قبل 2016-06-30 بس.

اللي مابيقيسهوش: زمن الرسم على الشاشة، وزمن استعلام SQL Server نفسه.
الاتنين دول محتاجين جهاز فيه واجهة وقاعدة بيانات حقيقية.
"""
import os
import statistics
import sys
import time
from collections import namedtuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd  # noqa: E402
import statement_balance as sb  # noqa: E402

DBRow = namedtuple("DBRow", "ngl ncur ndatm nbian namt ncod1 nsb nseq ncod2")


def make_db_rows(count, start_year=2019):
    rows = []
    for index in range(count):
        year = start_year + (index // 1000)
        month = 1 + (index % 12)
        day = 1 + (index % 28)
        code = ("1", "3", "2", "4")[index % 4]
        rows.append(DBRow(
            ngl="1010", ncur="1", ndatm=f"{year}{month:02d}{day:02d}",
            nbian=f"حركة رقم {index}", namt=100.0 + (index % 97),
            ncod1=code, nsb="1", nseq=str(index), ncod2="12",
        ))
    return rows


# ---------------------------------------------------------------------------
# الخوارزمية القديمة (منقولة من الشاشة قبل التعديل)
# ---------------------------------------------------------------------------
TRX_MAP = {"1": "قبض", "3": "صرف"}
ACC_MAP = {"1010": "حساب جاري"}
ADD_MAP = {"12": "سند"}


def legacy_build(view_rows, opening, pbal, date_from):
    """حلقة الشاشة القديمة بالحرف، بما فيها حل أسماء الحركة والحساب والمستند."""
    rows_data = []
    for r in view_rows:
        ndatm = str(r.ndatm).strip()
        ndatm_fmt = f"{ndatm[:4]}-{ndatm[4:6]}-{ndatm[6:]}" if len(ndatm) == 8 and ndatm.isdigit() else ndatm
        trx_code = str(r.ncod1).strip()
        trx_name = str(TRX_MAP.get(trx_code, trx_code) or "").strip()
        ncod2_val = str(r.ncod2).strip()
        doc_name = str(ADD_MAP.get(ncod2_val, "")).strip()
        amt = float(r.namt or 0.0)
        amt_abs = abs(amt)
        if trx_code in ("3", "4"):
            credit, debit = 0.0, amt_abs
        elif trx_code in ("1", "2"):
            credit, debit = amt_abs, 0.0
        else:
            credit, debit = (0.0, amt_abs) if amt < 0 else (amt_abs, 0.0)
        gl_code = str(r.ngl).strip()
        rows_data.append({
            "ndatm_raw": ndatm, "ndatm_fmt": ndatm_fmt,
            "desc": r.nbian, "credit": credit, "debit": debit,
            "trx_name": trx_name, "doc_code": ncod2_val,
            "gl_main_name": ACC_MAP.get(gl_code, gl_code),
            "gl_sub": str(r.nsb).strip(), "nseq": str(r.nseq).strip(), "doc_name": doc_name,
        })

    rows_data.sort(key=lambda x: (x["ndatm_raw"], x["debit"] > 0, max(x["credit"], x["debit"])))

    running = opening
    passed = bool(date_from) and date_from > "20160630"
    out = []
    for item in rows_data:
        if not passed and item["ndatm_raw"] > "20160630":
            out.append({"balance": pbal})
            running = pbal
            passed = True
        running += item["credit"] - item["debit"]
        if running < 0 and item["ndatm_raw"] <= "20160630":
            running = 0.0
        item["balance"] = running
        out.append(item)
    return out


def new_build(view_rows, opening, pbal, date_from):
    rows_data = sb.rows_from_records(view_rows, TRX_MAP, ACC_MAP, ADD_MAP)
    sb.sort_rows(rows_data)
    return sb.build_statement_rows(rows_data, opening, pbal, date_from)


def legacy_opening(history_rows):
    balance = 0.0
    for row in history_rows:
        code = str(row.ncod1).strip()
        amount = float(row.namt or 0.0)
        absolute = abs(amount)
        if code in ("3", "4"):
            balance -= absolute
        elif code in ("1", "2"):
            balance += absolute
        else:
            balance = balance - absolute if amount < 0 else balance + absolute
        if balance < 0 and str(row.ndatm).strip() <= "20160630":
            balance = 0.0
    return balance


def timeit(func, repeats=5):
    func()  # تسخين قبل القياس
    samples = []
    for _ in range(repeats):
        started = time.perf_counter()
        func()
        samples.append((time.perf_counter() - started) * 1000.0)
    return statistics.median(samples)


def main():
    print("=" * 78)
    print("1) بناء صفوف الكشف (اشتقاق + ترتيب + رصيد جاري)")
    print(f"{'صفوف':>10} | {'القديم (م.ث)':>14} | {'الجديد (م.ث)':>14} | {'الفرق':>10}")
    print("-" * 78)
    for count in (100, 1000, 10000):
        rows = make_db_rows(count)
        old = timeit(lambda: legacy_build(rows, 0.0, 0.0, "20190101"))
        new = timeit(lambda: new_build(rows, 0.0, 0.0, "20190101"))
        delta = ((new - old) / old * 100.0) if old else 0.0
        print(f"{count:>10,} | {old:>14.2f} | {new:>14.2f} | {delta:>9.1f}%")

    print()
    print("2) الرصيد الافتتاحي: قراءة تاريخ العميل")
    print("   القديم: كل الحركات قبل تاريخ البداية بترجع من SQL وتتحول DataFrame وتتقري صف صف")
    print("   الجديد: الحركات اللي قبل 2016-06-30 بس بترجع، والباقي مجموع في صف واحد")
    print(f"{'صفوف التاريخ':>14} | {'القديم (م.ث)':>14} | {'الجديد (م.ث)':>14} | ملاحظة")
    print("-" * 78)
    for count in (1000, 10000, 100000):
        history = make_db_rows(count, start_year=2012)
        historical = [r for r in history if str(r.ndatm) <= sb.CUTOFF]

        def legacy_path():
            frame = pd.DataFrame([r._asdict() for r in history])
            return legacy_opening(frame.itertuples(index=False))

        def new_path():
            frame = pd.DataFrame([r._asdict() for r in historical])
            return sb.opening_balance_records(frame.itertuples(index=False))

        old = timeit(legacy_path)
        new = timeit(new_path)
        print(f"{count:>14,} | {old:>14.2f} | {new:>14.2f} | "
              f"اتقري {len(historical):,} صف بدل {count:,}")

    print()
    print("3) تغطية الحركات في الكشف (تصحيح مش أداء)")
    print(f"{'حركات مطابقة':>14} | {'القديم بيعرض':>14} | {'الجديد بيعرض':>14} | الرصيد الختامي")
    print("-" * 78)
    for count in (1000, 5000, 20000):
        rows = make_db_rows(count)
        old_shown = min(count, 5000)
        old_out = legacy_build(rows[:old_shown], 0.0, 0.0, "20190101")
        new_out = new_build(rows, 0.0, 0.0, "20190101")
        old_close = old_out[-1]["balance"] if old_out else 0.0
        new_close = sb.totals(new_out)["closing_balance"]
        flag = "صح" if abs(old_close - new_close) < 0.001 else "غلط"
        print(f"{count:>14,} | {old_shown:>14,} | {count:>14,} | "
              f"{old_close:,.2f} مقابل {new_close:,.2f} ({flag})")


if __name__ == "__main__":
    main()
