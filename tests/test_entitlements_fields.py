# -*- coding: utf-8 -*-
"""
حقول قسمَي «الابدالات و المرتب» و«التأمينات الاجتماعية» في شاشة الاستحقاقات.

الأسماء والأعمدة دي جاية من قايمة محمد وصورة شاشة الـAS/400، والاختبار ده
بيمنع أي تغيير فيهم من غير ما يبان.
"""
import io
import os

import entitlements_fields

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCREEN = os.path.join(ROOT, "gui", "pages", "entitlements_basic_data.py")

EXPECTED = [
    ("مرتب شامل", "PAMTH"),
    ("بدل إشراف", "PAMTS44"),
    ("بدل تمثيل", "PAMTS3"),
    ("بدل صرافة", "PAMTS1"),
    ("بدل رزمة", "PAMTS66"),
    ("بدل حاسب", "PAMTS9"),
    ("مرتب أساسي", "PAMTS"),
    ("علاوة اجتماعية", "PAMTSA"),
    ("بدل انتقال", "PAMTS2"),
    ("بدل كاتبة", "PAMTS6"),
    ("بدل سماعة", "PAMTS7"),
    ("مرتب أساسي تأمينات", "PAMTST"),
    ("قسط تأمينات ربع سنوي", "PAMT1"),
    ("ت. انتهاء قسط مدة سابقة", "PDAT3"),
    ("مرتب اشتراك حالي في ن/خ", "PAMT6"),
]


def test_fifteen_fields_in_order():
    assert [(label, column) for _s, label, column in entitlements_fields.FIELDS] == EXPECTED


def test_two_sections_with_the_right_split():
    sections = entitlements_fields.sections()
    assert [name for name, _fields in sections] == [
        entitlements_fields.SECTION_SALARY,
        entitlements_fields.SECTION_INSURANCE,
    ]
    assert [len(fields) for _name, fields in sections] == [11, 4]


def test_pamts44_label_is_the_one_mohamed_confirmed():
    """الصورة فيها «بدل اشتراك»؛ محمد أكّد «بدل إشراف» — ده اللي بيتعرض."""
    label = dict((column, label) for _s, label, column in entitlements_fields.FIELDS)["PAMTS44"]
    assert label == "بدل إشراف"


def test_the_previous_period_installment_date_reads_pdat3():
    """محمد أكّد إن عمود الحقل ده PDAT3 — تاريخ، مش مبلغ."""
    field = [f for f in entitlements_fields.FIELDS if f[1] == "ت. انتهاء قسط مدة سابقة"]
    assert len(field) == 1
    assert field[0][2] == "PDAT3"


def test_the_date_column_is_shown_as_a_date():
    assert entitlements_fields.display_text("PDAT3", "2025-06-30 00:00:00") == "2025-06-30"
    assert entitlements_fields.display_text("PDAT3", None) == "—"
    # المبالغ فضلت زي ما هي
    assert entitlements_fields.display_text("PAMTH", 14497) == "14,497.00"


def test_missing_columns_are_reported_not_swallowed():
    assert entitlements_fields.missing_columns(entitlements_fields.COLUMNS) == []
    missing = entitlements_fields.missing_columns(["PAMTH", "PAMTS"])
    assert "PAMTS44" in missing
    assert "PAMTH" not in missing
    # الحقل اللي من غير عمود مش بيتحسب ناقص
    assert None not in missing


def test_amount_text():
    assert entitlements_fields.amount_text(14497) == "14,497.00"
    assert entitlements_fields.amount_text("250") == "250.00"
    assert entitlements_fields.amount_text(None) == "—"
    assert entitlements_fields.amount_text(float("nan")) == "—"
    assert entitlements_fields.amount_text("") == "—"


def test_the_screen_renders_every_field_with_its_arabic_name_only():
    """
    الشاشة بترسم الأقسام من نفس القايمة، وبتقرا من جدول الاستحقاقات.

    اسم العمود الإنجليزي (PAMT*) ليه لازمة في قراءة الداتابيز وفي القايمة هنا،
    بس محمد طلب إنه ما يظهرش على الشاشة — العربي بس.
    """
    source = io.open(SCREEN, encoding="utf-8").read()
    assert "entitlements_fields.sections()" in source
    assert "TBL_Entitlements" in source
    assert "PDOC = ?" in source
    # مفيش اسم عمود بيتعرض في أي ليبل على الشاشة
    assert "text=column" not in source
    assert "COLUMN_FONT" not in source
    # الحقل اللي من غير عمود بيشرح نفسه
    assert "اسم العمود غير معروف بعد" in source
