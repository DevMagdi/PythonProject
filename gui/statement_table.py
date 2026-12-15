# -*- coding: utf-8 -*-
"""
حساب أعمدة جدول الكشف — دوال خالصة، من غير Tk، عشان تتختبر من غير شاشة.

الشاشة كانت بتحدد عرض كل عمود برقم ثابت (1860px مجموعها)، والمساحة الحقيقية
عند المستخدم حوالي 970px، فالسكرول الأفقي كان مضمون وكل عمود مضغوط.

القاعدة هنا: الأعمدة بتتقسم على المساحة الفعلية بنسب، مع حد أدنى لكل عمود.
لو المساحة مش كفاية للحد الأدنى، بنرجّع `fits=False` — وساعتها السكرول الأفقي
هو الإجابة الصادقة بدل ما نضغط النص لحد ما يبقى مش مقروء.
"""
from typing import List, NamedTuple, Sequence


class Column(NamedTuple):
    """عمود: الحد الأدنى بالبكسل، ووزنه في المساحة الزيادة."""

    title: str
    minimum: int
    weight: int


# ترتيب الأعمدة هو ترتيب `nuwairy` نفسه (RTL: العمود 0 على اليمين).
# الأوزان بتدي «البيان» أكبر نصيب، والتاريخ والأرقام حدودها معروفة.
COLUMNS: Sequence[Column] = (
    Column("التاريخ", 76, 2),            # 0
    Column("البيان", 150, 12),           # 1
    Column("دائن", 84, 3),               # 2
    Column("مدين", 84, 3),               # 3
    Column("الرصيد", 92, 4),             # 4
    Column("اسم الحركة", 84, 3),         # 5
    Column("الحساب الرئيسي", 62, 2),      # 6
    Column("الحساب الفرعي", 62, 2),       # 7
    Column("رقم النمارة", 56, 2),        # 8
    Column("كود المستند", 40, 1),         # 9
    Column("نوع المستند", 62, 2),         # 10
)

# أقل مساحة نعرض بيها كل الأعمدة بحدودها الدنيا.
MIN_TOTAL = sum(column.minimum for column in COLUMNS)

# أعمدة الأرقام والتاريخ: محاذاة يمين مع أرقام ثابتة العرض.
RIGHT_ALIGNED = (0, 2, 3, 4, 8, 9)
CENTER_ALIGNED = (10,)


class Layout(NamedTuple):
    widths: List[int]
    fits: bool


def widths_for(available: int, minimums: Sequence[int] = None) -> Layout:
    """
    توزيع `available` بكسل على الأعمدة.

    بيوزّع الحد الأدنى أولاً، والباقي بالنسبة للأوزان. لو المساحة أقل من
    `MIN_TOTAL` بترجع الحد الأدنى زي ما هو و`fits=False` عشان الشاشة تعرف
    إن السكرول الأفقي بقى ضروري.
    """
    try:
        available = int(available)
    except (TypeError, ValueError):
        available = 0
    minimums = list(minimums) if minimums else [column.minimum for column in COLUMNS]
    if len(minimums) != len(COLUMNS):
        minimums = [column.minimum for column in COLUMNS]
    total_minimum = sum(minimums)
    if available <= 0:
        return Layout(minimums, False)
    if available < total_minimum:
        return Layout(minimums, False)

    extra = available - total_minimum
    weight_total = sum(column.weight for column in COLUMNS) or 1
    widths = list(minimums)

    # توزيع صحيح مع إعطاء الباقي لأكبر وزن، عشان المجموع يساوي المساحة بالظبط
    shares = [(column.weight * extra) // weight_total for column in COLUMNS]
    widths = [base + share for base, share in zip(widths, shares)]
    remainder = available - sum(widths)
    if remainder:
        order = sorted(range(len(COLUMNS)), key=lambda index: COLUMNS[index].weight, reverse=True)
        for step in range(remainder):
            widths[order[step % len(order)]] += 1
    return Layout(widths, True)


def content_minimums(rows, measure, minimums, columns=(1, 5, 6, 7, 10),
                     cap: int = 260, padding: int = 14, sample: int = 200) -> List[int]:
    """
    يوسّع الحد الأدنى للأعمدة النصية لحد أوسع قيمة موجودة فعلاً في الكشف.

    الهدف: الموظف يشوف «صرف شيك رقم 905585» كاملة بدل «صرف شيك رقم 9…».
    السقف (cap) بيمنع عمود واحد من إنه ياكل الشاشة، والعيّنة (sample) بتحافظ
    على سرعة التوزيع لو الكشف طويل.
    """
    widened = list(minimums)
    for index in columns:
        if index >= len(widened):
            continue
        widest = 0
        for row in rows[:sample]:
            if index >= len(row):
                continue
            try:
                widest = max(widest, int(measure(str(row[index]))))
            except Exception:
                continue
        if widest:
            widened[index] = max(widened[index], min(cap, widest + padding))
    return widened


def ellipsize(text: str, width_px: int, measure) -> str:
    """
    قص النص بـ«…» على مقاس البكسل، بـ`measure` اللي بيقيس عرض النص.

    `measure` دالة بترجع عرض النص بالبكسل (من tkinter.font.Font.measure)،
    فالدالة دي نفسها بتتختبر من غير شاشة بدالة قياس مزيّفة.
    """
    text = "" if text is None else str(text)
    if not text or width_px <= 0:
        return text
    if measure(text) <= width_px:
        return text
    ellipsis = "…"
    budget = width_px - measure(ellipsis)
    if budget <= 0:
        return ellipsis
    low, high = 0, len(text)
    while low < high:
        middle = (low + high + 1) // 2
        if measure(text[:middle]) <= budget:
            low = middle
        else:
            high = middle - 1
    return text[:low].rstrip() + ellipsis


def display_rows(rows, widths, measure, ellipsis_columns=(1, 5, 6, 7, 10)):
    """
    نسخة العرض من الصفوف: بتقص النصوص الطويلة على عرض عمودها.

    الصفوف الأصلية مابتتغيرش — التصدير لـExcel وPDF بياخد النص الكامل.
    """
    out = []
    for row in rows:
        display = list(row)
        for index in ellipsis_columns:
            if index < len(display) and index < len(widths):
                # هامش بسيط عشان النص مايلزقش في حدود الخلية
                display[index] = ellipsize(display[index], max(1, widths[index] - 12), measure)
        out.append(display)
    return out


# نصوص مرجعية بتتقاس بالخط الحقيقي وقت التشغيل: الحد الأدنى لأي عمود لازم
# يستوعب أوسع قيمة متوقعة، وإلا اليوم في التاريخ بيتقص زي ما حصل فعلاً.
REFERENCE_TEXTS = {
    0: "2088-12-31",      # التاريخ — ١٠ خانات، اليوم مايتقصّش أبداً
    2: "9,999,999.99",    # دائن
    3: "9,999,999.99",    # مدين
    4: "9,999,999.99",    # الرصيد
    8: "9999999",         # رقم النمارة
}


def measured_minimums(measure, padding: int = 16, header_measure=None,
                      header_padding: int = 14) -> List[int]:
    """
    الحد الأدنى لكل عمود مقاس بالخط الفعلي (tkinter.font.Font.measure).

    التاريخ والأرقام مالهاش قص: لو ضاقت بتفقد خانة كاملة، فحدّها الأدنى
    بيتقاس من أوسع قيمة ممكنة + هامش الخلية.

    وعنوان العمود نفسه حد أدنى كمان: «الحساب الرئيسي» و«نوع المستند» أوسع من
    عمودهم، ولما العمود يضيق عن العنوان بيتلف على سطرين — وساعتها على بعض
    الأنظمة السطر التاني بيضيع والناس بتشوف «الحساب» بس. القياس هنا بخط
    الرأس عشان العنوان يظهر كامل في سطر واحد.
    """
    minimums = [column.minimum for column in COLUMNS]
    for index, reference in REFERENCE_TEXTS.items():
        try:
            width = int(measure(reference)) + padding
        except Exception:
            continue
        minimums[index] = max(minimums[index], width)
    if header_measure is not None:
        for index, column in enumerate(COLUMNS):
            try:
                width = int(header_measure(column.title)) + header_padding
            except Exception:
                continue
            minimums[index] = max(minimums[index], width)
    return minimums
