# -*- coding: utf-8 -*-
"""
table_model — منطق الجدول المشترك: أعمدة، ترتيب، فلترة، إجماليات، نسخ.

الشاشات كانت كل واحدة بتبني «كارت» لكل صف: عشر عناصر واجهة للصف الواحد،
مفيش ترتيب بالنقر، مفيش نسخ، ومفيش صف إجماليات. الموديول ده هو النص المنطقي
للجدول اللي هيبقى مشترك بين الشاشات، من غير tkinter، عشان يتختبر على أي جهاز.

قواعد ثابتة:
- الترتيب العربي بيتجاهل التشكيل وبيوحّد الألف والهمزة والتاء المربوطة،
  فالاسم «أحمد» و«احمد» يتجاوروا.
- الأرقام بتترتب كأرقام مش كنص (9 قبل 10).
- عمود المبالغ بيتنسّق بفاصلة آلاف وخانتين، والفاضي بيفضل فاضي.
- ترتيب الأعمدة للعرض بيبدأ من اليمين (RTL) في الواجهة، والموديول بيرجع
  الترتيب المنطقي والترتيب المعروض الاتنين.
"""
import re
from collections import namedtuple

TEXT = "text"
MONEY = "money"
NUMBER = "number"
DATE = "date"

Column = namedtuple("Column", "key label kind width min_width weight max_width")
Column.__doc__ = (
    "عمود واحد: المفتاح، العنوان، النوع، العرض المطلوب بالبكسل، أقل عرض مسموح، "
    "ووزن التمدد لما الشاشة تتوسّع، وأقصى عرض تقدر القيمة الطويلة توصله."
)
# min_width و weight و max_width اختياريين: أي عمود قديم بيتبني بأربعة قيم زي ما هو
Column.__new__.__defaults__ = (None, None, None)

# سقف عرض القيمة: أوسع قيمة في العمود بتوسّعه لحد السقف ده، والسقف موجود عشان
# قيمة واحدة شاذة (اسم شركة طويل أوي) ما تبلعش الشاشة كلها.
# النصوص ليها سقف واسع (800px) عشان أطول اسم شركة يبان كامل — القص في العمود
# اللي بيعرّف الصف أخطر من أي حاجة تانية. الأرقام والتواريخ مش محتاجة أكتر من
# 160% من عرضها المعلن.
TEXT_VALUE_CAP = 800
VALUE_CAP_RATIO = 1.6


def value_cap(col):
    """أقصى عرض العمود يقدر يوصله عشان أوسع قيمة فيه تبان كاملة."""
    if col.max_width is not None:
        return int(col.max_width)
    if col.kind == TEXT:
        return TEXT_VALUE_CAP
    return int(int(col.width) * VALUE_CAP_RATIO)

# أقصى عرض للنص في الخلية قبل النسخ/القياس — مش بيأثر على البيانات
_MONEY_FMT = "{:,.2f}"

_DIACRITICS = re.compile(r"[\u064B-\u0652\u0670\u0640]")
_AR_NORMAL = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ة": "ه", "ى": "ي", "ؤ": "و", "ئ": "ي"})


def column(key, label, kind=TEXT, width=120, min_width=None, weight=None,
           max_width=None):
    """
    يبني عمود بعد التحقق من النوع.

    ``min_width`` أقل عرض يقدر العمود ينزل له لما الشاشة تضيق، و``weight``
    نصيبه من المساحة الزايدة لما الشاشة تتوسّع. لو مش محددين، بيتحسبوا من
    العرض المطلوب — فالشاشات القديمة بتفضل زي ما هي.

    ``max_width`` أقصى عرض يقدر العمود يوصله بسبب قيمة طويلة. لو مش محدد،
    بياخد سقف نوعه من :func:`value_cap` — النصوص 800px والبقية 160% من العرض.
    """
    if kind not in (TEXT, MONEY, NUMBER, DATE):
        raise ValueError(f"نوع عمود غير معروف: {kind}")
    return Column(
        key=key, label=label, kind=kind, width=int(width),
        min_width=None if min_width is None else int(min_width),
        weight=None if weight is None else int(weight),
        max_width=None if max_width is None else int(max_width),
    )


def rtl_columns(columns):
    """
    ترتيب الأعمدة للعرض في واجهة عربية.

    القارئ بيبدأ من اليمين، وأول عمود منطقي (التاريخ مثلاً) لازم يبقى أول
    حاجة على اليمين — فاللي بيتبني في الواجهة هو العكس.
    """
    return list(reversed(list(columns)))


def arabic_key(value):
    """مفتاح ترتيب عربي: من غير تشكيل، وبألف/تاء/ياء موحّدة."""
    text = "" if value is None else str(value)
    text = _DIACRITICS.sub("", text).translate(_AR_NORMAL)
    return " ".join(text.split()).casefold()


def cell_text(value, kind=TEXT):
    """نص الخلية زي ما المستخدم هيشوفه."""
    if kind == MONEY:
        try:
            return _MONEY_FMT.format(float(value))
        except (TypeError, ValueError):
            return "" if value in (None, "") else str(value)
    if kind == NUMBER:
        try:
            number = float(value)
        except (TypeError, ValueError):
            return "" if value in (None, "") else str(value)
        return f"{number:,.0f}" if number == int(number) else f"{number:,}"
    if value is None:
        return ""
    return str(value)


def _sort_key(value, kind):
    if kind in (MONEY, NUMBER):
        try:
            return (0, float(value))
        except (TypeError, ValueError):
            return (1, 0.0)
    if kind == DATE:
        return (0, str(value or ""))
    return (0, arabic_key(value))


def sort_rows(rows, columns, key, ascending=True):
    """
    ترتيب ثابت (stable) على عمود واحد.

    الترتيب بالنقر على نفس العمود بيقلب الاتجاه، والصفوف المتساوية بتحافظ
    على ترتيبها الأصلي.
    """
    kinds = {col.key: col.kind for col in columns}
    if key not in kinds:
        raise KeyError(f"عمود غير معروف: {key}")
    kind = kinds[key]
    return sorted(rows, key=lambda row: _sort_key(row.get(key), kind), reverse=not ascending)


def filter_rows(rows, query, columns=None):
    """فلترة حرة: النص موجود في أي خلية (عربي موحّد أو رقم)."""
    text = (query or "").strip()
    if not text:
        return list(rows)
    keys = [col.key for col in columns] if columns else None
    needle = arabic_key(text)
    raw = text.casefold()

    out = []
    for row in rows:
        values = row.values() if keys is None else (row.get(key) for key in keys)
        for value in values:
            if value is None:
                continue
            as_text = str(value)
            if raw and raw in as_text.casefold():
                out.append(row)
                break
            if needle and needle in arabic_key(as_text):
                out.append(row)
                break
    return out


def totals_row(rows, columns):
    """
    صف الإجماليات: مجموع أعمدة المبالغ والأرقام، وعدد الصفوف.

    بيرجع (dict, count). الأعمدة النصية مابتتجمعش.
    """
    totals = {}
    for col in columns:
        if col.kind == MONEY:
            total = 0.0
            for row in rows:
                try:
                    total += float(row.get(col.key) or 0.0)
                except (TypeError, ValueError):
                    continue
            totals[col.key] = total
        elif col.kind == NUMBER:
            total = 0
            for row in rows:
                try:
                    total += int(float(row.get(col.key) or 0))
                except (TypeError, ValueError):
                    continue
            totals[col.key] = total
    return totals, len(rows)


def totals_display(rows, columns):
    """صف إجماليات جاهز للعرض: أرقام منسّقة، وأول خلية فيها عدد الصفوف."""
    totals, count = totals_row(rows, columns)
    cells = {}
    for col in columns:
        if col.key in totals:
            cells[col.key] = cell_text(totals[col.key], col.kind)
    if columns:
        cells[columns[0].key] = f"{count:,}"
    return cells, count


def negative_row_style(row, key="balance"):
    """
    ستايل الصف لما قيمة رقمية تبقى أقل من صفر، وإلا None.

    ده اللي بيلوّن صف الشيك المرفوض لما رصيد الحساب يبقى سالب: إشارة حقيقية
    موجودة في الشاشة، مش زينة. أي قيمة مش رقم بترجع None بدل ما توقع.
    """
    try:
        return "negative" if float(row.get(key) or 0) < 0 else None
    except (TypeError, ValueError):
        return None


def row_tags(row, row_style=None, index=0):
    """
    وسوم الصف في الجدول: ستايل الصف (لو فيه) + تظليل الصفوف المتبادلة.

    `row_style` دالة بترجع اسم ستايل أو None. الاسم بيتحوّل لوسم على الصف،
    والجدول بيربط الاسم بالألوان. ttk مابيدعمش لون لخلية واحدة، فاللون
    بيكون للصف كله.
    """
    tags = []
    if row_style is not None:
        style = row_style(row)
        if style:
            tags.append(str(style))
    if index % 2:
        tags.append("odd")
    return tuple(tags)


def copy_text(rows, columns, separator="\t"):
    """الصفوف كنص للنسخ: عنوان، وبعده صف لكل سجل، مفصولين بتاب."""
    lines = [separator.join(col.label for col in columns)]
    for row in rows:
        lines.append(separator.join(cell_text(row.get(col.key), col.kind) for col in columns))
    return "\n".join(lines)


def column_align(kind):
    """محاذاة الخلية: الأرقام والمبالغ يمين، والنص يمين برضه في واجهة عربية."""
    return "e"


def column_min_widths(columns):
    """عروض الأعمدة بالترتيب المنطقي (مش المعروض)."""
    return [col.width for col in columns]


# =========================================================
# 📐 توزيع العروض على المساحة المتاحة (شاشة عريضة أو ضيقة)
# =========================================================
MIN_COLUMN_WIDTH = 60      # أقل عرض يقدر أي عمود يوصل له بالبكسل
DEFAULT_MIN_RATIO = 0.6    # أقل عرض افتراضي = 60% من العرض المطلوب


def column_limits(col):
    """(أقل عرض، وزن التمدد) لعمود — بالقيم الافتراضية لو مش محددة."""
    width = int(col.width)
    minimum = int(col.min_width) if col.min_width else int(round(width * DEFAULT_MIN_RATIO))
    # أقل عرض ممكن يبقى أكبر من العرض المطلوب: لو المحتوى (اسم شركة طويل)
    # محتاج مساحة أكتر، المحتوى بيكسب — العمود ما بيقصّش الكلام.
    minimum = max(MIN_COLUMN_WIDTH, minimum)
    weight = int(col.weight) if col.weight else max(1, width)
    return minimum, weight


def _spread(values, weights, extra):
    """يوزّع ``extra`` بكسل على ``values`` بنسبة ``weights`` من غير ما يضيع كسر."""
    if extra <= 0 or not values:
        return list(values)
    total_weight = sum(weights) or len(weights)
    shares = [extra * weight // total_weight for weight in weights]
    out = [value + share for value, share in zip(values, shares)]
    rest = extra - sum(shares)
    order = sorted(range(len(out)), key=lambda i: weights[i], reverse=True)
    index = 0
    while rest > 0:
        out[order[index % len(order)]] += 1
        rest -= 1
        index += 1
    return out


def fit_widths(columns, available):
    """
    عروض الأعمدة اللي تملأ ``available`` بكسل بالظبط (بنفس ترتيب الأعمدة الداخلة).

    - المساحة أكبر من مجموع العروض المطلوبة: الزيادة بتتوزع بالنِسَب (weight)،
      فالعمود المهم (اسم الشركة) بياخد أكبر نصيب.
    - المساحة أصغر: كل عمود بيتقلّص من عرضه المطلوب لحد أقل عرض مسموح له،
      والتقليص بالتناسب مع المساحة المتاحة للتقليص (مش بنسبة واحدة للكل).
    - المساحة أصغر من مجموع أقل العروض: بترجع أقل العروض، والجدول بيسكرول
      أفقي بدل ما يقصّ عمود من غير ما حد يشوفه.
    """
    widths = [max(int(col.width), column_limits(col)[0]) for col in columns]
    if not widths:
        return []
    available = int(available or 0)
    if available <= 0:
        return widths

    limits = [column_limits(col) for col in columns]
    minimums = [minimum for minimum, _weight in limits]
    weights = [weight for _minimum, weight in limits]
    total = sum(widths)

    if total == available:
        return widths
    if total < available:
        return _spread(widths, weights, available - total)
    if available <= sum(minimums):
        return minimums

    slack = [width - minimum for width, minimum in zip(widths, minimums)]
    slack_total = sum(slack)
    if slack_total <= 0:
        return minimums

    deficit = total - available
    cuts = [deficit * room // slack_total for room in slack]
    out = [width - cut for width, cut in zip(widths, cuts)]
    leftover = sum(out) - available
    order = sorted(range(len(out)), key=lambda i: out[i] - minimums[i], reverse=True)
    index = 0
    while leftover > 0 and index < len(order) * 4:
        position = order[index % len(order)]
        if out[position] - 1 >= minimums[position]:
            out[position] -= 1
            leftover -= 1
        index += 1
    return out


def wrap_label(text, max_width, measure, max_lines=None):
    """
    يقسّم عنوان العمود على سطور بحيث كل سطر يدخل في ``max_width``.

    ``measure`` دالة بترجع عرض النص بالبكسل (خط الـTk في الشاشة، ودالة وهمية
    في الاختبارات). الكلمة الواحدة اللي أوسع من العمود بتفضل في سطر لوحدها —
    مفيش تقسيم جوه الكلمة — و``max_lines`` بيلمّ الباقي في آخر سطر.
    """
    text = " ".join(str(text or "").split())
    if not text:
        return []
    max_width = int(max_width or 0)
    if max_width <= 0:
        return [text]

    lines = []
    current = ""
    for word in text.split(" "):
        candidate = word if not current else f"{current} {word}"
        if not current or measure(candidate) <= max_width:
            current = candidate
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)

    if max_lines and len(lines) > max_lines:
        head = lines[:max_lines - 1]
        head.append(" ".join(lines[max_lines - 1:]))
        lines = head
    return lines


class SortState:
    """
    حالة ترتيب الجدول: عمود واحد واتجاه.

    النقر على نفس العمود بيقلب الاتجاه، والنقر على عمود جديد بيبدأ تصاعدي.
    المنطق هنا مش في الواجهة عشان يتختبر.
    """

    def __init__(self, key=None, ascending=True):
        self.key = key
        self.ascending = bool(ascending)

    def toggle(self, key):
        """يرجع حالة جديدة بعد النقر على عنوان العمود."""
        if key == self.key:
            return SortState(key, not self.ascending)
        return SortState(key, True)

    def apply(self, rows, columns):
        """الصفوف بعد الترتيب الحالي (أو زي ما هي لو مفيش عمود)."""
        if not self.key:
            return list(rows)
        return sort_rows(rows, columns, self.key, self.ascending)

    def heading(self, label, key):
        """عنوان العمود مع علامة الاتجاه لما يكون هو عمود الترتيب."""
        if key != self.key:
            return label
        return f"{label} {'▲' if self.ascending else '▼'}"

    def __repr__(self):
        return f"SortState(key={self.key!r}, ascending={self.ascending!r})"
