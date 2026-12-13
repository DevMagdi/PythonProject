# -*- coding: utf-8 -*-
"""
gl_report — تجهيز بيانات تقرير الأستاذ العام (منطق نقي، بدون واجهة ولا ملفات).

الشاشة والتصدير (Excel/PDF) بيقروا من نفس التجهيز ده، فمستحيل يختلفوا:

- كل صف: التاريخ | رقم النمارة | البيان | نوع الحركة (إضافة/خصم) | مبلغ الحركة
- إجماليات الحركة فقط (عدد، إجمالي إضافة، إجمالي خصم)
- **مفيش أي رصيد**: لا افتتاحي، ولا ختامي، ولا رصيد جاري، ولا رصيد تاريخي
"""
import datetime

from ledger import ADDITION, summarize


def parse_date_safe(value):
    """تاريخ من نص بأنساق مختلفة (بيرجع None لو مش تاريخ)."""
    text = "" if value is None else str(value).strip()
    if not text:
        return None
    text = text.split(" ")[0]
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y%m%d", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _sorted_days(days):
    return sorted(days, key=lambda value: (parse_date_safe(value) or datetime.date.max, value))


def prepare_report(rows, meta=None):
    """
    يحوّل صفوف الشاشة (list of dict من ledger.build_movement_rows) لبيانات التقرير.

    يرجّع dict فيه كل اللي التصدير محتاجه — من غير أي حساب رصيد.
    """
    meta = meta or {}
    table_rows = [
        (
            str(row.get("date", "") or ""),
            str(row.get("nseq", "") or ""),
            str(row.get("desc", "") or ""),
            str(row.get("movement", "") or ""),
            float(row.get("amount") or 0.0),
        )
        for row in (rows or [])
    ]

    totals = summarize([{"movement": t[3], "amount": t[4]} for t in table_rows])

    date_from = str(meta.get("date_from") or "")
    date_to = str(meta.get("date_to") or "")
    if (not date_from or not date_to) and table_rows:
        parsed = [parse_date_safe(t[0]) for t in table_rows]
        parsed = [value for value in parsed if value]
        if parsed:
            date_from = date_from or min(parsed).strftime("%Y-%m-%d")
            date_to = date_to or max(parsed).strftime("%Y-%m-%d")

    additions_only = [t for t in table_rows if t[3] == ADDITION and t[4] > 0]
    deductions_only = [t for t in table_rows if t[3] != ADDITION and t[4] > 0]

    daily = {}
    for date_text, _nseq, _desc, movement, amount in table_rows:
        bucket = daily.setdefault(date_text, {"additions": 0.0, "deductions": 0.0})
        if movement == ADDITION:
            bucket["additions"] += amount
        else:
            bucket["deductions"] += amount

    return {
        "rows": table_rows,
        "totals": totals,
        "date_from": date_from,
        "date_to": date_to,
        "daily": daily,
        "daily_days": _sorted_days(daily.keys()),
        "top_additions": sorted(additions_only, key=lambda t: t[4], reverse=True)[:5],
        "top_deductions": sorted(deductions_only, key=lambda t: t[4], reverse=True)[:5],
        "account": str(meta.get("gl_acc_name") or "—"),
        "branch": str(meta.get("branch_name") or "—"),
        "currency": str(meta.get("currency") or "—"),
    }
