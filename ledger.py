# -*- coding: utf-8 -*-
"""
ledger — قواعد الحركة في الأستاذ العام (منطق نقي، من غير واجهة ولا داتابيز).

شاشة "استعلام الحسابات العامة" بتعرض كل حركة بنوعها ومبلغها، من غير أي رصيد
(لا افتتاحي ولا ختامي ولا جاري) — ده طلب العميل وده اللي شاشة النظام القديمة بتعمله.

نوع الحركة بيتحدد من كود الحركة (ACOD1):

- ``1`` و ``4``  → دائن  → **إضافة**
- ``2`` و ``3``  → مدين  → **خصم**
- أي كود تاني    → بنمشي على إشارة المبلغ زي الشاشة القديمة: مبلغ سالب أو صفر = إضافة،
  مبلغ موجب = خصم (نفس ترتيب الاستعلام القديم اللي كان بيحط ``AAMT <= 0`` مع الدائن).

المبلغ المعروض دايمًا القيمة المطلقة (من غير إشارة)، والنوع هو اللي بيقول إضافة ولا خصم.
"""

CREDIT_CODES = ("1", "4")
DEBIT_CODES = ("2", "3")

ADDITION = "إضافة"
DEDUCTION = "خصم"

ADDITION_EN = "Addition"
DEDUCTION_EN = "Deduction"

CREDIT = "credit"
DEBIT = "debit"


def to_amount(value):
    """يحوّل قيمة المبلغ لرقم — أي قيمة مش رقمية بترجع 0.0 بدل ما ترمي استثناء."""
    if value is None:
        return 0.0
    if isinstance(value, (int, float)):
        try:
            if value != value:  # NaN
                return 0.0
        except Exception:
            pass
        return float(value)
    text = str(value).strip().replace(",", "")
    if not text:
        return 0.0
    try:
        return float(text)
    except (TypeError, ValueError):
        return 0.0


def normalize_code(code):
    """كود الحركة كنص نظيف (بيرفع الأصفار الزيادة و ``.0`` الجاية من الداتابيز)."""
    text = "" if code is None else str(code).strip()
    if text.endswith(".0"):
        text = text[:-2]
    return text


def movement_direction(code, amount):
    """
    اتجاه الحركة: ``credit`` (دائن/إضافة) أو ``debit`` (مدين/خصم).

    الكود هو المصدر الأول، وإشارة المبلغ بديل لما الكود مش من الأكواد المعروفة.
    """
    normalized = normalize_code(code)
    if normalized in CREDIT_CODES:
        return CREDIT
    if normalized in DEBIT_CODES:
        return DEBIT
    return CREDIT if to_amount(amount) <= 0 else DEBIT


def movement_type(code, amount):
    """نوع الحركة بالعربي: ``إضافة`` أو ``خصم``."""
    return ADDITION if movement_direction(code, amount) == CREDIT else DEDUCTION


def movement_type_label(code, amount, lang="ar"):
    """نوع الحركة للطباعة (PDF/Excel) — عربي أو إنجليزي."""
    addition = ADDITION if lang == "ar" else ADDITION_EN
    deduction = DEDUCTION if lang == "ar" else DEDUCTION_EN
    return addition if movement_direction(code, amount) == CREDIT else deduction


def movement_amount(amount):
    """المبلغ المعروض: القيمة المطلقة دايمًا (النوع هو اللي بيوضح الاتجاه)."""
    return abs(to_amount(amount))


def summarize(rows):
    """
    إجماليات الحركة (مش أرصدة): عدد الحركات ومجموع الإضافات ومجموع الخصومات.

    ``rows`` أي تسلسل فيه ``movement`` و ``amount``.
    """
    additions = 0.0
    deductions = 0.0
    count = 0
    for row in rows or []:
        amount = to_amount(row.get("amount"))
        count += 1
        if str(row.get("movement") or "") == ADDITION:
            additions += amount
        else:
            deductions += amount
    return {"count": count, "additions": additions, "deductions": deductions}

# ========================================================
# 🧾 تحويل صفوف الاستعلام لصفوف الشاشة
# ========================================================
def _field(record, name, default=None):
    """قراءة حقل من dict أو من صف DataFrame/namedtuple."""
    if isinstance(record, dict):
        return record.get(name, default)
    return getattr(record, name, default)


def _text(value):
    """نص نظيف من قيمة جاية من الداتابيز (NaN و None بيبقوا فراغ)."""
    if value is None:
        return ""
    if isinstance(value, float) and value != value:  # NaN
        return ""
    text = str(value).strip()
    if text.lower() in ("nan", "none", "nat", "<na>"):
        return ""
    return text


def build_movement_rows(records):
    """
    يحوّل صفوف الاستعلام (ADATM, ABIAN, AAMT, ASEQ, ACOD1) لصفوف الشاشة.

    كل صف: التاريخ، رقم النمارة، البيان، نوع الحركة (إضافة/خصم)، المبلغ (مطلق)،
    وكود الحركة الأصلي (للتشخيص). مفيش أي رصيد هنا.
    """
    rows = []
    for record in records or []:
        amount_raw = _field(record, "AAMT")
        code = _text(_field(record, "ACOD1"))
        rows.append({
            "date": _text(_field(record, "ADATM")),
            "nseq": _text(_field(record, "ASEQ")),
            "desc": _text(_field(record, "ABIAN")),
            "movement": movement_type(code, amount_raw),
            "amount": movement_amount(amount_raw),
            "code": code,
        })
    return rows
