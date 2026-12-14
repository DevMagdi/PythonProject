# -*- coding: utf-8 -*-
"""
license_footer — سطرين الترخيص في فوتر السايد بار: تاريخ الانتهاء والأيام الباقية.

منطق خالص: بياخد قاموس الترخيص اللي في الذاكرة (``license_data``) ويرجّع
النصوص وحالة التحذير. مفيش قراءة ملف ولا استعلام داتابيز ولا واجهة هنا — عشان
كده الشاشة تقدر ترسمه في أي وقت من غير أي تكلفة على التحديث.
"""
import datetime

# تحت العدد ده الأيام الباقية بتتعرض بلون تحذير
WARNING_DAYS = 30

NORMAL = "normal"
WARNING = "warning"


def days_in_arabic(days):
    """صيغة عربية سليمة لعدد الأيام: يوم واحد، يومين، 5 أيام، 30 يوم."""
    if days <= 0:
        return "0 يوم"
    if days == 1:
        return "يوم واحد"
    if days == 2:
        return "يومين"
    if 3 <= days <= 10:
        return f"{days} أيام"
    return f"{days} يوم"


def footer_lines(data, today=None):
    """
    (سطر تاريخ الانتهاء, سطر الأيام الباقية, الحالة).

    الحالة ``WARNING`` لما يفضل أقل من 30 يوم، و``NORMAL`` غير كده.
    لو الترخيص مش مفعّل أو التاريخ مش مفهوم، السطرين بيرجعوا فاضيين —
    الشاشة بتعرض حالة الترخيص لوحدها في الحالة دي.
    """
    today = today or datetime.date.today()
    if not (data or {}).get("active"):
        return "", "", NORMAL
    try:
        expires = datetime.date.fromisoformat(str(data.get("expiry") or "").strip())
    except ValueError:
        return "", "", NORMAL
    days = (expires - today).days
    return (f"ينتهي في {expires.isoformat()}",
            "باقي " + days_in_arabic(days),
            WARNING if days < WARNING_DAYS else NORMAL)
