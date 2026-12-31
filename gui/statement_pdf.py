# -*- coding: utf-8 -*-
"""
statement_pdf — قالب مستند كشف الحساب: مكان واحد للهيدر والفوتر ومقاس الورقة.

الكود ده هو نفس كود كشف الحساب اللي كان جوه ``gui/pages/nuwairy.py`` بالحرف
(نفس اللوجو، نفس شريط الأخضر والذهبي، نفس العنوان في النص، نفس سطر الفوتر،
نفس الهوامش والخط). اتطلّع هنا عشان **كشف الحساب** و**زرار الطباعة** يرسموا
نفس المستند من نفس الكود، مش نسختين شبه بعض.

القاعدة: أي حاجة بتتغير في شكل المستند بتتغير هنا مرة واحدة، والاتنين بيتأثروا.
"""
from __future__ import annotations

import os
import sys

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import SimpleDocTemplate

try:
    import arabic_reshaper
    from bidi.algorithm import get_display
except Exception:  # pragma: no cover - لو المكتبة مش متاحة، النص بيتكتب زي ما هو
    arabic_reshaper = None
    get_display = None

# =========================================================
# 🎨 ألوان المستند (زي كشف الحساب بالحرف)
# =========================================================
GREEN = colors.HexColor("#1F6B4B")
GOLD = colors.HexColor("#B08D2D")
DGRAY = colors.HexColor("#5B6770")
GRID = colors.HexColor("#E7ECEF")
BORDER = colors.HexColor("#C9D1D8")
ZEBRA = colors.HexColor("#FAFBFC")
OPEN_BG = colors.HexColor("#FFF1D6")
CLOSE_BG = colors.HexColor("#FFF5DB")

# =========================================================
# 📐 مقاسات الصفحة والهيدر (زي كشف الحساب بالحرف)
# =========================================================
PAGE_W, PAGE_H = A4
HEADER_H = 34 * mm
SIDE_MARGIN = 14 * mm
BOTTOM_MARGIN = 14 * mm
TOP_GAP = 12 * mm
LOGO_BOX = 26 * mm
LOGO_INSET = 2 * mm
LOGO_X = 13 * mm
GOLD_STRIP = 2.0 * mm
TITLE_SIZE = 16.2
TITLE_MIN_SIZE = 9.0
FOOTER_SIZE = 9.2
# المسافة بين الصورة والهيدر/الفوتر: نفس الهامش الجانبي في كشف الحساب
IMAGE_GAP = SIDE_MARGIN
# خط الفوتر: على ارتفاع 15مم من تحت (تحته الهوامش)
FOOTER_LINE_FROM_BOTTOM = 15 * mm

FONT_NAME = "AR"
FONT_FILE = "Amiri-Regular.ttf"

LABEL_PRINTED_AT = "تاريخ الطباعة:"
LABEL_PAGE = "صفحة"


# =========================================================
# 🔤 العربي: تشكيل + اتجاه
# =========================================================
def ar(text):
    """النص العربي جاهز للرسم في PDF (حروف متصلة واتجاه من اليمين)."""
    raw = "" if text is None else str(text)
    if not raw:
        return ""
    if arabic_reshaper is None or get_display is None:
        return raw
    try:
        return get_display(arabic_reshaper.reshape(raw), base_dir="R")
    except Exception:
        return raw


def ar_with_date(label, stamp):
    """
    سطر عربي فيه تاريخ لاتيني في آخره.

    التاريخ بيتحط في آخر السطر ومش بيتعرض على bidi، فالترتيب مايتقلبش:
    «تاريخ الطباعة: 2026-12-31 20:58» — مش «20:58 31-12-2026».
    """
    return f"{ar(label)} {stamp}"


# =========================================================
# 🗂️ الخط واللوجو
# =========================================================
def resource_path(name):
    """أول مسار موجود للملف ده من مسارات التثبيت المعروفة، أو نص فاضي."""
    bases = []
    meipass = getattr(sys, "_MEIPASS", "")
    if meipass:
        bases.append(meipass)
    try:
        bases.append(os.path.dirname(os.path.abspath(sys.argv[0])))
    except Exception:
        pass
    bases.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    bases.append(os.path.abspath("."))
    for base in bases:
        candidate = os.path.join(base, name)
        if os.path.exists(candidate):
            return candidate
    return ""


def register_font(font_path):
    """تسجيل خط Amiri باسم «AR» — نفس الاسم اللي كشف الحساب بيستخدمه."""
    if not font_path or not os.path.exists(font_path):
        raise RuntimeError("ملف الخط Amiri-Regular.ttf مش موجود")
    if FONT_NAME not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(FONT_NAME, font_path))
    return FONT_NAME


def logo_reader(logo_path):
    """ImageReader للوجو، أو None لو مش موجود (المستند بيكمل من غيره)."""
    if not logo_path or not os.path.exists(logo_path):
        return None
    try:
        return ImageReader(logo_path)
    except Exception:
        return None


# =========================================================
# 📄 الصفحة
# =========================================================
def document(file_path):
    """SimpleDocTemplate بنفس هوامش كشف الحساب (المحتوى بيبدأ تحت الهيدر)."""
    return SimpleDocTemplate(
        file_path, pagesize=A4,
        leftMargin=SIDE_MARGIN, rightMargin=SIDE_MARGIN,
        topMargin=(HEADER_H + TOP_GAP), bottomMargin=BOTTOM_MARGIN,
    )


def content_width():
    """عرض المحتوى على ورقة A4 بعرض 210مم (نفس عرض كشف الحساب)."""
    return A4[0] - 2 * SIDE_MARGIN - 2 * FRAME_PADDING


def max_content_height():
    """أطول محتوى ممكن على ورقة A4 من غير ما الطول يعدّي 297مم."""
    return A4[1] - HEADER_H - 2 * IMAGE_GAP - FOOTER_LINE_FROM_BOTTOM


def fitted_page_height(content_h):
    """
    طول الورقة اللي على قد المحتوى بالظبط.

    الهيدر + مسافة + الصورة + مسافة + الفوتر، مفيش مساحة زيادة. المسافتين
    فوق وتحت الصورة بنفس هامش كشف الحساب الجانبي (14مم).
    """
    return HEADER_H + 2 * IMAGE_GAP + FOOTER_LINE_FROM_BOTTOM + content_h


def fitted_document(file_path, content_h):
    """
    صفحة واحدة على قد المحتوى: نفس عرض A4، والطول محسوب من المحتوى نفسه.

    الهوامش بتتظبط عشان المساحة الصافية تساوي ارتفاع المحتوى بالظبط
    (reportlab بيحط حشو داخلي 6pt فوق وتحت، فبنشيله من الهامش).
    """
    page_h = fitted_page_height(content_h)
    return SimpleDocTemplate(
        file_path, pagesize=(A4[0], page_h),
        leftMargin=SIDE_MARGIN, rightMargin=SIDE_MARGIN,
        topMargin=(HEADER_H + IMAGE_GAP - FRAME_PADDING),
        bottomMargin=(FOOTER_LINE_FROM_BOTTOM + IMAGE_GAP - FRAME_PADDING),
    )


def _frame_padding():
    """
    الحشو الداخلي اللي reportlab بيحطه حوالين مساحة المحتوى (6pt افتراضي).

    بيتقرا من تعريف Frame نفسه مش رقم مكتوب بالإيد، فلو اتغيّر في نسخة
    reportlab جديدة الحساب يفضل صح.
    """
    try:
        import inspect
        from reportlab.platypus import Frame
        return float(inspect.signature(Frame.__init__).parameters["topPadding"].default)
    except Exception:
        return 6.0


FRAME_PADDING = _frame_padding()


def content_size(doc):
    """(عرض, ارتفاع) مساحة المحتوى اللي الجدول/الصورة بيقعدوا فيها فعلاً."""
    return doc.width - 2 * FRAME_PADDING, doc.height - 2 * FRAME_PADDING


def content_top(doc):
    """أعلى مساحة المحتوى — أول نقطة بيتبني منها المحتوى جوه الصفحة."""
    return doc.pagesize[1] - doc.topMargin - FRAME_PADDING


def content_band():
    """
    (أعلى, أسفل) المساحة المرئية بين الشريط الذهبي وخط الفوتر.

    الصورة بتتوسّط فيها: نفس الفراغ فوقها ونفس الفراغ تحتها.
    """
    return PAGE_H - HEADER_H, FOOTER_LINE_FROM_BOTTOM


def title_size(title, max_width, font_name=FONT_NAME, start=TITLE_SIZE,
               minimum=TITLE_MIN_SIZE):
    """أكبر خط للعنوان يخليه في سطر واحد بين اللوجو وطرف الصفحة."""
    shaped = ar(title)
    if not shaped:
        return start
    size = start
    while size > minimum:
        try:
            if pdfmetrics.stringWidth(shaped, font_name, size) <= max_width:
                break
        except Exception:
            break
        size -= 0.2
    return max(minimum, size)


def draw_header_footer(canv, doc, *, title, printed_at, logo_img, font_name=FONT_NAME):
    """
    هيدر وفوتر كشف الحساب: شريط أخضر + خط ذهبي، لوجو في مربع أبيض على الشمال،
    العنوان في نص الشريط، وتحت: تاريخ الطباعة شمال ورقم الصفحة يمين.
    """
    canv.saveState()
    ww, hh = getattr(canv, "_pagesize", A4)

    canv.setFillColor(GREEN)
    canv.rect(0, hh - HEADER_H, ww, HEADER_H, fill=1, stroke=0)
    canv.setFillColor(GOLD)
    canv.rect(0, hh - HEADER_H, ww, GOLD_STRIP, fill=1, stroke=0)

    if logo_img:
        box_x, box_y = LOGO_X, hh - HEADER_H + 4.5 * mm
        canv.setFillColor(colors.white)
        canv.roundRect(box_x, box_y, LOGO_BOX, LOGO_BOX, 3 * mm, fill=1, stroke=0)
        canv.drawImage(logo_img, box_x + LOGO_INSET, box_y + LOGO_INSET,
                       width=LOGO_BOX - 2 * LOGO_INSET, height=LOGO_BOX - 2 * LOGO_INSET,
                       preserveAspectRatio=True, mask="auto")

    # العنوان مايدخلش تحت اللوجو: أكبر خط يخليه في السطر الآمن
    safe_left = LOGO_X + LOGO_BOX + 4 * mm
    max_title_width = ww - 2 * safe_left
    canv.setFillColor(colors.white)
    canv.setFont(font_name, title_size(title, max_title_width, font_name))
    canv.drawCentredString(ww / 2, hh - 17.5 * mm, ar(title))

    footer_y = 9 * mm
    canv.setStrokeColor(colors.HexColor("#D7DCE0"))
    canv.setLineWidth(0.55)
    canv.line(SIDE_MARGIN, FOOTER_LINE_FROM_BOTTOM, ww - SIDE_MARGIN, FOOTER_LINE_FROM_BOTTOM)
    canv.setFillColor(DGRAY)
    canv.setFont(font_name, FOOTER_SIZE)
    canv.drawString(SIDE_MARGIN, footer_y, ar_with_date(LABEL_PRINTED_AT, printed_at))
    canv.drawRightString(ww - SIDE_MARGIN, footer_y, ar(f"{LABEL_PAGE} {doc.page}"))
    canv.restoreState()


def page_callbacks(title, printed_at, logo_img, font_name=FONT_NAME):
    """دالتين جاهزتين لـ doc.build (أول صفحة وباقي الصفحات)."""
    def draw(canv, doc):
        draw_header_footer(canv, doc, title=title, printed_at=printed_at,
                           logo_img=logo_img, font_name=font_name)

    return draw, draw


def table_box_style():
    """حدود الجدول في كشف الحساب (الصورة بتاخد نفس الحد بالظبط)."""
    return 0.95, BORDER
