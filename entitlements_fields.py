# -*- coding: utf-8 -*-
"""
حقول قسمَي «الابدالات و المرتب» و«التأمينات الاجتماعية» في شاشة الاستحقاقات.

الأسماء العربية مأخوذة من شاشة الـAS/400 اللي بعتها محمد (تسجيل البيانات
الاساسيه للموظفين — تابع)، وأسماء الأعمدة من قايمته اللي كتبها بنفسه.
«ت. انتهاء قسط مدة سابقة» كان جاي من غير كود، ومحمد أكّد إن عموده PDAT3
(تاريخ، مش مبلغ) — وبيتعرض بالتنسيق YYYY-MM-DD.

الملف ده منطق نقي (مفيش tkinter ولا pandas) عشان الاختبارات تشغّله مباشرة.
"""

import re

SECTION_SALARY = "الابدالات و المرتب"
SECTION_INSURANCE = "التأمينات الاجتماعية"

# (القسم، الاسم العربي اللي بيتعرض، اسم العمود في الداتابيز أو None)
FIELDS = (
    (SECTION_SALARY, "مرتب شامل", "PAMTH"),
    # الصورة فيها «بدل اشتراك» — محمد أكّد إن اللي بيتعرض «بدل إشراف»
    (SECTION_SALARY, "بدل إشراف", "PAMTS44"),
    (SECTION_SALARY, "بدل تمثيل", "PAMTS3"),
    (SECTION_SALARY, "بدل صرافة", "PAMTS1"),
    (SECTION_SALARY, "بدل رزمة", "PAMTS66"),
    (SECTION_SALARY, "بدل حاسب", "PAMTS9"),
    (SECTION_SALARY, "مرتب أساسي", "PAMTS"),
    (SECTION_SALARY, "علاوة اجتماعية", "PAMTSA"),
    (SECTION_SALARY, "بدل انتقال", "PAMTS2"),
    (SECTION_SALARY, "بدل كاتبة", "PAMTS6"),
    (SECTION_SALARY, "بدل سماعة", "PAMTS7"),
    (SECTION_INSURANCE, "مرتب أساسي تأمينات", "PAMTST"),
    (SECTION_INSURANCE, "قسط تأمينات ربع سنوي", "PAMT1"),
    (SECTION_INSURANCE, "ت. انتهاء قسط مدة سابقة", "PDAT3"),
    (SECTION_INSURANCE, "مرتب اشتراك حالي في ن/خ", "PAMT6"),
)

COLUMNS = tuple(column for _section, _label, column in FIELDS if column)

# أعمدة تاريخ مش مبالغ: بتتعرض YYYY-MM-DD مش بخانتين عشريتين
DATE_COLUMNS = ("PDAT3",)


def sections():
    """
    الحقول مجمّعة بالقسم وبنفس ترتيب الشاشة.

    بترجع list of (اسم القسم، [(الاسم العربي، اسم العمود), ...]).
    """
    grouped = []
    for section, label, column in FIELDS:
        if not grouped or grouped[-1][0] != section:
            grouped.append((section, []))
        grouped[-1][1].append((label, column))
    return grouped


def missing_columns(available):
    """
    أعمدة القايمة اللي مش موجودة فعلاً في جدول الاستحقاقات.

    الحقل اللي من غير عمود (None) مش بيتحسب ناقص — هو ناقص عمود من الأصل.
    """
    present = {str(name).strip().lower() for name in (available or ())}
    return [column for column in COLUMNS if column.lower() not in present]


def date_text(value):
    """تاريخ للعرض: YYYY-MM-DD، والفراغ شرطة."""
    if value is None:
        return "—"
    try:
        # NaN مش بيساوي نفسه
        if value != value:
            return "—"
    except Exception:
        pass
    text = str(value).strip()
    if not text or text.lower() in ("nan", "none", "nat"):
        return "—"
    match = re.match(r"^(\d{4})-(\d{2})-(\d{2})", text)
    if match:
        return f"{match.group(1)}-{match.group(2)}-{match.group(3)}"
    return text


def display_text(column, value):
    """نص العرض لعمود معيّن: تاريخ لو العمود تاريخ، وإلا مبلغ."""
    if column in DATE_COLUMNS:
        return date_text(value)
    return amount_text(value)


def amount_text(value):
    """قيمة مبلغ للعرض: خانات بالآلاف وخانتين عشريتين، والفراغ شرطة."""
    if value is None:
        return "—"
    try:
        # NaN مش بيساوي نفسه
        if value != value:
            return "—"
    except Exception:
        pass
    if isinstance(value, str):
        text = value.strip()
        if not text or text.lower() in ("nan", "none", "nat"):
            return "—"
        try:
            value = float(text.replace(",", ""))
        except ValueError:
            return text
    try:
        return f"{float(value):,.2f}"
    except (TypeError, ValueError):
        return str(value).strip() or "—"
