# -*- coding: utf-8 -*-
"""
print_screen — زرار «طباعة»: صورة الشاشة زي ما هي جوّه PDF بستايل تقرير الحسابات.

طلب محمد (31 ديسمبر): زرار «طباعة» في كل شاشة، يدوس عليه يطلع ملف PDF فيه
الشاشة **بصورة** — نفس الألوان ونفس الخط ونفس البيانات — جوّه نفس شكل مستند
الحسابات: هيدر بلوجو البنك، عنوان الشاشة، سطر التاريخ والمستخدم والفرع، إطار
رفيع حوالين الصورة، وفوتر برقم الصفحة و«FGS» ووقت الطباعة.

الورقة **A4 أفقي** (الشاشة عريضة فالأفقي بياخد عرض الصفحة)، والصورة بتتقص من
آخر مساحة فاضية لونها خلفية بس قبل ما تتحط، فالصفحة ماتطلعش نصها بياض.

الوحدة دي هي المكان الوحيد اللي بيعمل الحاجتين دول، فأي شاشة بتحتاج الزرار
بتنادي ``print_screen`` بس، ومفيش شاشة بتكتب قالب PDF من الصفر.

ثلاث قواعد مقصودة:

1. **الصورة هي المصدر**: مفيش نص بيتعاد رسمه في الـ PDF، فالمستند مطابق
   للشاشة بالحرف (بما فيها الأرقام والألوان) ومش ممكن يختلف عنها.
2. **الصورة بتتقص من الويدجت نفسه** (``winfo_rootx/rooty/width/height``) مش
   من الشاشة كلها — فالسايدبار وسطح المكتب مايطلعوش في الـ PDF.
3. **المنطق كله قابل للاختبار من غير Tk**: التقاط الصورة والرسم مفصولين عن
   بعض، والقرارات (نسبة الأبعاد، تقسيم الصفحات، اسم الملف) دوال خالصة.
"""
from __future__ import annotations

import datetime
import logging
import math
import os
import sys

from PIL import Image
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as pdf_canvas

try:  # numpy بيجي مع pandas (تبعية موجودة) — بيخلي قص الفراغ الفاضي سريع
    import numpy as np
except Exception:  # pragma: no cover - لو مش موجود، مفيش قص ومفيش مشكلة
    np = None

try:  # نفس مسار باقي التقارير: تشكيل عربي + اتجاه صحيح
    import arabic_reshaper
    from bidi.algorithm import get_display
except Exception:  # pragma: no cover - لو المكتبة مش متاحة، النص بيتكتب زي ما هو
    arabic_reshaper = None
    get_display = None

# =========================================================
# 🎨 ألوان المستند: أخضر البنك وذهبي هادي، والباقي رمادي محايد
# =========================================================
GREEN = colors.HexColor("#005C34")
GOLD = colors.HexColor("#C5A059")
INK = colors.HexColor("#0F172A")
MUTED = colors.HexColor("#64748B")
HAIRLINE = colors.HexColor("#E2E8F0")
FRAME = colors.HexColor("#D7DCE0")

# =========================================================
# 📐 مقاسات الصفحة (A4) — هوامش سخية ومتساوية، مفيش زحمة
# =========================================================
# الورقة أفقية: الشاشة عريضة، والأفقي بيخلي الصورة تاخد عرض الصفحة بهوامش
# متساوية بدل ما تسيب نص الورقة بياض (طلب محمد، 31 ديسمبر).
PAGE_W, PAGE_H = landscape(A4)
SIDE_MARGIN = 18 * mm
TOP_MARGIN = 14 * mm
BOTTOM_MARGIN = 14 * mm
LOGO_SIZE = 24 * mm
FOOTER_H = 9 * mm
FRAME_PAD = 2.2 * mm
TITLE_MAX_SIZE = 16.0
TITLE_MIN_SIZE = 10.0
TITLE_LEADING = 6.4 * mm
SUBTITLE_SIZE = 9.5
SUBTITLE_GAP = 5.4 * mm
IMAGE_GAP = 5.0 * mm

FONT_NAME = "AmiriPrint"
FONT_FILE = "Amiri-Regular.ttf"
SYSTEM_NAME = "FGS - ETL System"

# =========================================================
# 💬 رسائل عربية للمستخدم — مفيش كلمة واحدة للمبرمجين
# =========================================================
CAPTURE_FAILED = "مش قادر آخد صورة الشاشة. جرّب تاني، ولو المشكلة فضلت كلّم الدعم."
NOT_READY = "منطقة الشاشة لسه مش ظاهرة. افتح الشاشة تاني واعمل البحث وبعدها اطبع."
SAVE_FAILED = "مش قادر أكتب ملف الـ PDF في المكان ده. اختار مكان تاني للـ Save."
FONT_MISSING = "ملف الخط Amiri-Regular.ttf مش موجود جنب البرنامج، فمفيش طباعة."
EMPTY_IMAGE = "الصورة اللي اتاخدت من الشاشة فاضية، فمفيش طباعة."
NO_DATA = "مفيش بيانات على الشاشة. اعمل بحث الأول وبعدها اطبع."


class PrintError(Exception):
    """خطأ جاهز للعرض للمستخدم — الرسالة نفسها اللي بتظهر في الرسالة العربية."""


# =========================================================
# 🔤 العربي: تشكيل + اتجاه، مرة واحدة لكل نص
# =========================================================
def shape(text):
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


def _is_latin(text):
    """نص لاتيني خالص (اسم النظام) — بيتكتب زي ما هو من غير تشكيل."""
    raw = "" if text is None else str(text)
    return all(ord(char) < 128 for char in raw)


def label(text):
    """نص المستند: لاتيني خالص زي ما هو، وغير كده بيتشكّل عربي."""
    return ("" if text is None else str(text)) if _is_latin(text) else shape(text)


# =========================================================
# 🗂️ مسار الخط واللوجو (تطوير / Nuitka / PyInstaller)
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
    bases.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # جذر المشروع
    bases.append(os.path.abspath("."))
    for base in bases:
        candidate = os.path.join(base, name)
        if os.path.exists(candidate):
            return candidate
    return ""


def register_font(font_path=None):
    """تسجيل خط Amiri مرة واحدة وإرجاع اسمه في reportlab."""
    path = font_path or resource_path(FONT_FILE)
    if not path or not os.path.exists(path):
        raise PrintError(FONT_MISSING)
    if FONT_NAME not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(FONT_NAME, path))
    return FONT_NAME


# =========================================================
# 📄 اسم الملف الافتراضي: اسم الشاشة + التاريخ والوقت
# =========================================================
def default_file_name(stem, when=None):
    """«أرباح_كوبونات_الأسهم_20261231_2050.pdf» — اسم الشاشة والتاريخ والوقت."""
    moment = when or datetime.datetime.now()
    return f"{_safe_stem(stem)}_{moment.strftime('%Y%m%d_%H%M')}.pdf"


def _safe_stem(stem):
    """اسم ملف نضيف: مفيش رموز ممنوعة في ويندوز، والمسافات تبقى شرطة سفلية."""
    raw = "" if stem is None else str(stem).strip()
    for bad in '\\/*?:"<>|':
        raw = raw.replace(bad, "_")
    raw = "_".join(raw.split())
    raw = raw.strip("._")
    return raw or "شاشة"


# =========================================================
# 🖼️ التقاط صورة الويدجت (bbox الويدجت نفسه، مش الشاشة)
# =========================================================
def widget_box(widget):
    """(x, y, w, h) الويدجت على الشاشة، أو PrintError لو لسه مش مرسوم."""
    widget.update_idletasks()
    try:
        x = int(widget.winfo_rootx())
        y = int(widget.winfo_rooty())
        width = int(widget.winfo_width())
        height = int(widget.winfo_height())
    except Exception as exc:  # النافذة اتقفلت أو الويدجت اتدمر
        raise PrintError(NOT_READY) from exc
    if width <= 1 or height <= 1:
        raise PrintError(NOT_READY)
    return x, y, width, height


def _grab(box=None):
    """صورة من الشاشة عبر ImageGrab (box بالبكسل، أو None للشاشة كلها)."""
    from PIL import ImageGrab

    kwargs = {"all_screens": True}
    if box is not None:
        kwargs["bbox"] = box
    try:
        return ImageGrab.grab(**kwargs)
    except TypeError:  # نسخة Pillow قديمة مابتقبلش all_screens
        if box is not None:
            return ImageGrab.grab(bbox=box)
        return ImageGrab.grab()


def capture_widget(widget, grabber=None):
    """
    صورة الويدجت نفسه، من غير سايدبار ولا سطح مكتب.

    على ويندوز مع تكبير الشاشة (125%/150%) إحداثيات Tk ممكن تطلع منطقية
    والصورة فعلية بالبكسل، فحجم الصورة مايطابقش المقاس المطلوب. ساعتها بناخد
    الشاشة كلها ونقص بنسبة التكبير — نفس النتيجة، ومن غير صورة مقصوصة غلط.
    """
    x, y, width, height = widget_box(widget)
    grab = grabber or _grab

    try:
        image = grab((x, y, x + width, y + height))
    except PrintError:
        raise
    except Exception as exc:
        logging.exception("تعذر التقاط صورة الشاشة: %s", exc)
        raise PrintError(CAPTURE_FAILED) from exc

    if image is None:
        raise PrintError(CAPTURE_FAILED)
    if tuple(image.size) == (width, height):
        return _as_rgb(image)
    return _as_rgb(_ratio_crop(grab, widget, x, y, width, height))


def _ratio_crop(grab, widget, x, y, width, height):
    """
    قص من صورة الشاشة الكاملة بنسبة التكبير.

    لما الصورة المباشرة ترجع بمقاس مختلف، معناها إن إحداثيات Tk مش بكسل
    الشاشة. بناخد الشاشة كلها، ونقيس النسبة من عرضها، وبنقص، ولو الناتج غلط
    بنرمي رسالة واضحة بدل ما نبعت PDF فيه حتة من سطح المكتب.
    """
    try:
        full_image = grab(None)
    except Exception as exc:
        logging.exception("تعذر التقاط صورة الشاشة الكاملة: %s", exc)
        raise PrintError(CAPTURE_FAILED) from exc
    if full_image is None:
        raise PrintError(CAPTURE_FAILED)
    if tuple(full_image.size) == (width, height):
        return full_image

    try:
        screen_w = int(widget.winfo_screenwidth())
        screen_h = int(widget.winfo_screenheight())
    except Exception:
        screen_w = screen_h = 0
    if screen_w <= 0 or screen_h <= 0:
        raise PrintError(CAPTURE_FAILED)

    full_w, full_h = full_image.size
    ratio_x = full_w / float(screen_w)
    ratio_y = full_h / float(screen_h)
    box = (int(round(x * ratio_x)), int(round(y * ratio_y)),
           int(round((x + width) * ratio_x)), int(round((y + height) * ratio_y)))
    box = (max(0, box[0]), max(0, box[1]), min(full_w, box[2]), min(full_h, box[3]))
    if box[2] - box[0] < 2 or box[3] - box[1] < 2:
        raise PrintError(CAPTURE_FAILED)
    return full_image.crop(box)


def _as_rgb(image):
    """صورة PDF بنظام RGB (الشاشة بترجع RGBA أحياناً)."""
    if image.mode == "RGB":
        return image
    if image.mode in ("RGBA", "LA", "P"):
        background = Image.new("RGB", image.size, (255, 255, 255))
        rgba = image.convert("RGBA")
        background.paste(rgba, mask=rgba.split()[-1])
        return background
    return image.convert("RGB")


# =========================================================
# ✂️ قصّ آخر المساحة الفاضية (خلفية بس) قبل ما الصورة تدخل الصفحة
# =========================================================
TRIM_TOLERANCE = 8      # فرق اللون المسموح لكل قناة (ضجيج الضغط والألوان)
TRIM_PADDING = 8        # بكسلات تفضل تحت آخر حاجة مرسومة
TRIM_MIN_HEIGHT = 40    # مفيش قص لو الناتج هيبقى أقل من كده


def trim_empty_bottom(image, tolerance=TRIM_TOLERANCE, padding=TRIM_PADDING,
                      min_height=TRIM_MIN_HEIGHT):
    """
    قصّ آخر الصفوف اللي لونها خلفية سادة بس.

    الشاشة بتملا النافذة كلها، فتحت آخر كارت فيه مساحة فاضية بلون الخلفية.
    لو سبتها، نص الورقة يبقى بياض والإحساس بالبريميوم يضيع (محمد، 31 ديسمبر).
    القص لآخر صف فيه أي حاجة مرسومة + هامش صغير، ولو الصورة كلها فاضية أو
    الناتج هيبقى أصغر من اللازم، الصورة بتفضل زي ما هي.
    """
    if image is None or np is None:
        return image
    array = np.asarray(image.convert("RGB"))
    if array.ndim != 3 or array.shape[0] <= min_height:
        return image

    last_row = array[-1].reshape(-1, 3)
    colors, counts = np.unique(last_row, axis=0, return_counts=True)
    background = colors[int(counts.argmax())]

    diff = np.abs(array.astype(np.int16) - background.astype(np.int16)).max(axis=2)
    empty_rows = (diff <= tolerance).all(axis=1)
    drawn = np.where(~empty_rows)[0]
    if drawn.size == 0:            # الشاشة كلها لون واحد: مفيش حاجة نعملها
        return image

    bottom = int(drawn[-1]) + 1 + padding
    bottom = min(array.shape[0], bottom)
    if bottom >= array.shape[0] or bottom < min_height:
        return image
    return image.crop((0, 0, image.width, bottom))


def prepare_image(image, trim=True):
    """الصورة النهائية اللي بتدخل الـ PDF: RGB، ومن غير الفراغ الفاضي تحت."""
    if image is None:
        raise PrintError(EMPTY_IMAGE)
    prepared = _as_rgb(image)
    return trim_empty_bottom(prepared) if trim else prepared


# =========================================================
# 📐 تخطيط الصفحة وشرائحها — دوال خالصة (بتتختبر من غير شاشة)
# =========================================================
def header_layout(title, font_name=FONT_NAME):
    """
    مقاسات الهيدر والعنوان على الصفحة (بالبوينت).

    بيتحسب قبل الصورة، لأن ارتفاع العنوان (سطر أو سطرين) هو اللي بيحدد من
    فين تبدأ مساحة الصورة — فمفيش تداخل بين العنوان والصورة.
    """
    lines, size = fit_title(title, PAGE_W - 2 * SIDE_MARGIN, font_name)
    logo_y = PAGE_H - TOP_MARGIN - LOGO_SIZE
    rule_y = logo_y - 4.5 * mm
    title_baseline = rule_y - 7.5 * mm
    subtitle_baseline = title_baseline - (len(lines) - 1) * TITLE_LEADING - SUBTITLE_GAP
    return {
        "lines": lines,
        "size": size,
        "logo_y": logo_y,
        "rule_y": rule_y,
        "title_baseline": title_baseline,
        "subtitle_baseline": subtitle_baseline,
    }


def image_y(area_bottom, avail_h, piece_h, centered=True):
    """
    مكان الصورة رأسيًا.

    صفحة واحدة: الصورة في نص المساحة (الفراغ فوق وتحت بالتساوي). أكتر من
    صفحة: الشريحة من فوق عشان الصفحات تتكمل ورا بعضها.
    """
    if centered:
        return area_bottom + (avail_h - piece_h) / 2.0
    return area_bottom + avail_h - piece_h


def image_area(subtitle_baseline):
    """(العرض, الارتفاع, الحد السفلي) لمساحة الصورة — الهوامش متساوية."""
    width = PAGE_W - 2 * SIDE_MARGIN
    bottom = BOTTOM_MARGIN + FOOTER_H
    top = subtitle_baseline - IMAGE_GAP
    return width, top - bottom, bottom


def slice_plan(img_w, img_h, avail_w, avail_h):
    """
    خطة الرسم: عرض الصورة على الورق وشرائح الصفحات (بالبكسل).

    العرض بيتملا الورق (نسبة الأبعاد زي ما هي، مفيش قص ولا تمديد)، ولو الطول
    أطول من صفحة بيتقسم على صفحات **بالساوي** — عشان مايطلعش آخر صفحة شريط
    رفيع. بيرجع ``(draw_w, slices)`` وكل شريحة ``(top_px, bottom_px)``.
    """
    if img_w <= 0 or img_h <= 0:
        raise PrintError(EMPTY_IMAGE)
    if avail_w <= 0 or avail_h <= 0:
        raise PrintError(EMPTY_IMAGE)

    draw_w = float(avail_w)
    draw_h = img_h * (draw_w / float(img_w))
    if draw_h <= avail_h:
        return draw_w, [(0, int(img_h))]

    pages = max(1, int(math.ceil(draw_h / float(avail_h))))
    step = img_h / float(pages)
    slices = []
    for index in range(pages):
        top = int(round(index * step))
        bottom = int(img_h) if index == pages - 1 else int(round((index + 1) * step))
        if bottom - top >= 1:
            slices.append((top, bottom))
    if not slices:
        raise PrintError(EMPTY_IMAGE)
    return draw_w, slices


def _text_width(text, size, font_name=FONT_NAME):
    """عرض النص بالبوينت — ولو الخط مش مسجّل بعد، تقدير بدل ما نقع."""
    try:
        return pdfmetrics.stringWidth(text, font_name, size)
    except Exception:
        return len(str(text)) * size * 0.5


def fit_title(text, max_width, font_name=FONT_NAME, max_size=TITLE_MAX_SIZE,
              min_size=TITLE_MIN_SIZE):
    """
    عنوان الشاشة: أكبر خط يخليه في سطر واحد، وإلا سطرين متوازنين.

    بيرجع ``(lines, size)``. العنوان الطويل (زي شاشة الكوبونات) بيلف على
    سطرين بنفس الحجم، ومايتقصّش ولا تطلع حروفه مقطوعة.
    """
    shaped = label(text)
    if not shaped:
        return [""], max_size

    size = max_size
    while size >= min_size:
        if _text_width(shaped, size, font_name) <= max_width:
            return [shaped], size
        size -= 0.5

    words = str(text).split()
    for cut in range(1, len(words)):
        first = label(" ".join(words[:cut]))
        second = label(" ".join(words[cut:]))
        widest = max(_text_width(first, min_size, font_name),
                     _text_width(second, min_size, font_name))
        if widest <= max_width:
            return [first, second], min_size
    return [shaped], min_size


# =========================================================
# 🖋️ الرسم: هيدر + عنوان + صورة في إطار + فوتر
# =========================================================
def _stamp(when):
    return (when or datetime.datetime.now()).strftime("%Y-%m-%d %H:%M")


def subtitle_pieces(when=None, user_name="", branch_name=""):
    """
    قطع سطر العنوان الفرعي: كل قطعة عربية أو لاتينية لوحدها.

    بنرسمهم قطعة قطعة من اليمين للشمال بدل ما نحط السطر كله في سطر واحد،
    لأن التاريخ «2026-12-31 20:52» بيتقلب جوّه نص عربي (ترتيب bidi بيرتّب
    الأرقام على مزاجه). القطع بتخلي التاريخ يتكتب زي ما هو بالظبط.
    """
    pieces = [{"text": "التاريخ:", "rtl": True}, {"text": _stamp(when), "rtl": False}]
    user = str(user_name or "").strip()
    if user:
        pieces += [SEP, {"text": "المستخدم:", "rtl": True}, {"text": user, "rtl": False}]
    branch = str(branch_name or "").strip()
    if branch:
        pieces += [SEP, {"text": "الفرع:", "rtl": True}, {"text": branch, "rtl": True}]
    return pieces


def subtitle_text(when=None, user_name="", branch_name=""):
    """نفس سطر العنوان الفرعي كنص واحد (للسجل والاختبارات)."""
    parts = [f"التاريخ: {_stamp(when)}"]
    if str(user_name or "").strip():
        parts.append(f"المستخدم: {str(user_name).strip()}")
    if str(branch_name or "").strip():
        parts.append(f"الفرع: {str(branch_name).strip()}")
    return "   ·   ".join(parts)


def _piece_text(piece):
    """نص القطعة جاهز للرسم: العربي بيتشكّل واللاتيني بيتكتب زي ما هو."""
    raw = str(piece.get("text") or "")
    return shape(raw) if piece.get("rtl", True) else raw


SEPARATOR = "·"
SEP = {"sep": True}
SEPARATOR_GAP = 5.0
WORD_GAP = 2.5


def rtl_line_width(pieces, size):
    """عرض سطر القطع بالبوينت — بيتحسب قبل الرسم (للفوتر في الشمال)."""
    font = FONT_NAME
    total = 0.0
    has_text = False
    for piece in pieces:
        if piece.get("sep"):
            total += 2 * SEPARATOR_GAP + pdfmetrics.stringWidth(SEPARATOR, font, size)
            has_text = False
            continue
        if has_text:
            total += WORD_GAP
        total += pdfmetrics.stringWidth(_piece_text(piece), font, size)
        has_text = True
    return total


def draw_rtl_line(canv, right_x, baseline, pieces, size, color):
    """
    سطر من قطع، من اليمين للشمال، بينهم نقطة فاصلة.

    كل قطعة بتترسم لوحدها: العربي بيتشكّل، والتاريخ والأسماء اللاتينية
    بتتكتب زي ما هي — فمفيش ترتيب أرقام بيتقلب. النقطة الفاصلة بتتحط بين
    المجموعات بس، مش بين العنوان وقيمته.
    """
    font = FONT_NAME
    x = right_x
    has_text = False
    canv.setFillColor(color)
    canv.setFont(font, size)
    for piece in pieces:
        if piece.get("sep"):
            width = pdfmetrics.stringWidth(SEPARATOR, font, size)
            x -= SEPARATOR_GAP
            canv.drawString(x - width, baseline, SEPARATOR)
            x -= width + SEPARATOR_GAP
            has_text = False
            continue
        text = _piece_text(piece)
        width = pdfmetrics.stringWidth(text, font, size)
        if has_text:
            x -= WORD_GAP
        canv.drawString(x - width, baseline, text)
        x -= width
        has_text = True
    return x


def _draw_header(canv, layout, subtitle, logo_path):
    """هيدر المستند: اللوجو يمين، اسم النظام شمال، وخط بلون البنك تحته."""
    font = FONT_NAME

    if logo_path and os.path.exists(logo_path):
        try:
            canv.drawImage(ImageReader(logo_path), PAGE_W - SIDE_MARGIN - LOGO_SIZE,
                           layout["logo_y"], width=LOGO_SIZE, height=LOGO_SIZE,
                           preserveAspectRatio=True, anchor="ne", mask="auto")
        except Exception as exc:  # لوجو تالف مايمنعش الطباعة
            logging.warning("تعذر رسم اللوجو في الـ PDF: %s", exc)

    canv.setFillColor(MUTED)
    canv.setFont(font, 10)
    canv.drawString(SIDE_MARGIN, layout["logo_y"] + LOGO_SIZE / 2 - 3, SYSTEM_NAME)

    rule_y = layout["rule_y"]
    canv.setStrokeColor(GREEN)
    canv.setLineWidth(0.9)
    canv.line(SIDE_MARGIN, rule_y, PAGE_W - SIDE_MARGIN, rule_y)
    canv.setStrokeColor(GOLD)
    canv.setLineWidth(1.6)
    canv.line(PAGE_W - SIDE_MARGIN - 26 * mm, rule_y, PAGE_W - SIDE_MARGIN, rule_y)

    canv.setFillColor(INK)
    canv.setFont(font, layout["size"])
    for index, line in enumerate(layout["lines"]):
        canv.drawRightString(PAGE_W - SIDE_MARGIN,
                             layout["title_baseline"] - index * TITLE_LEADING, line)

    draw_rtl_line(canv, PAGE_W - SIDE_MARGIN, layout["subtitle_baseline"],
                  subtitle if isinstance(subtitle, list) else [{"text": subtitle}],
                  SUBTITLE_SIZE, MUTED)


def _draw_footer(canv, page_no, page_total, when=None):
    """فوتر: رقم الصفحة يمين، «FGS» في النص، وقت الطباعة شمال."""
    font = FONT_NAME
    baseline = BOTTOM_MARGIN
    canv.setStrokeColor(HAIRLINE)
    canv.setLineWidth(0.6)
    canv.line(SIDE_MARGIN, baseline + 5 * mm, PAGE_W - SIDE_MARGIN, baseline + 5 * mm)

    canv.setFillColor(MUTED)
    canv.setFont(font, 8.5)
    canv.drawRightString(PAGE_W - SIDE_MARGIN, baseline, shape(f"صفحة {page_no} من {page_total}"))
    canv.drawCentredString(PAGE_W / 2, baseline, "FGS")
    pieces = [{"text": "وقت الطباعة:", "rtl": True}, {"text": _stamp(when), "rtl": False}]
    draw_rtl_line(canv, SIDE_MARGIN + rtl_line_width(pieces, 8.5), baseline, pieces, 8.5, MUTED)


def render_screen_pdf(image, file_path, title, *, logo_path=None, font_path=None,
                      user_name="", branch_name="", when=None, trim=True):
    """
    كتابة PDF فيه صورة الشاشة بستايل تقرير الحسابات. بيرجع عدد الصفحات.

    الصورة بتتقص من الفراغ الفاضي تحت، بتتحط بنسبة أبعادها على عرض الصفحة،
    متوسّطة رأسيًا، في إطار رفيع رمادي، وبتتقسم على أكتر من صفحة لو المحتوى
    أطول من صفحة.
    """
    register_font(font_path)
    if image is None:
        raise PrintError(EMPTY_IMAGE)

    image = prepare_image(image, trim=trim)
    img_w, img_h = image.size
    layout = header_layout(title)
    avail_w, avail_h, area_bottom = image_area(layout["subtitle_baseline"])
    draw_w, slices = slice_plan(img_w, img_h, avail_w, avail_h)

    logo = logo_path if logo_path is not None else resource_path("logo.png")
    subtitle = subtitle_pieces(when, user_name, branch_name)
    total = len(slices)
    scale = draw_w / float(img_w)

    try:
        canvas_obj = pdf_canvas.Canvas(file_path, pagesize=(PAGE_W, PAGE_H))
        # خصائص الملف: بتظهر في خصائص الـ PDF وفي نافذة الطباعة
        canvas_obj.setTitle(str(title))
        canvas_obj.setAuthor(SYSTEM_NAME)
        canvas_obj.setSubject("Screen print")
        canvas_obj.setCreator(SYSTEM_NAME)
    except Exception as exc:
        raise PrintError(SAVE_FAILED) from exc

    try:
        for index, (top, bottom) in enumerate(slices):
            _draw_header(canvas_obj, layout, subtitle, logo)
            piece = image if (top, bottom) == (0, img_h) else image.crop((0, top, img_w, bottom))
            piece_h = (bottom - top) * scale
            x = SIDE_MARGIN + (avail_w - draw_w) / 2.0
            # صفحة واحدة: الفراغ فوق وتحت بالتساوي. أكتر من صفحة: الشريحة
            # من فوق عشان الصفحات تتكمل ورا بعضها.
            y = image_y(area_bottom, avail_h, piece_h, centered=(total == 1))

            canvas_obj.setStrokeColor(FRAME)
            canvas_obj.setLineWidth(0.6)
            canvas_obj.rect(x - FRAME_PAD, y - FRAME_PAD,
                            draw_w + 2 * FRAME_PAD, piece_h + 2 * FRAME_PAD,
                            fill=0, stroke=1)
            canvas_obj.drawImage(ImageReader(piece), x, y, width=draw_w, height=piece_h,
                                 preserveAspectRatio=False, mask="auto")

            _draw_footer(canvas_obj, index + 1, total, when)
            canvas_obj.showPage()
        canvas_obj.save()
    except PrintError:
        raise
    except Exception as exc:
        logging.exception("تعذر إنشاء ملف الطباعة: %s", exc)
        raise PrintError(SAVE_FAILED) from exc

    return total


# =========================================================
# 🖨️ الزرار: من الويدجت لملف PDF
# =========================================================
def ask_save_path(default_name, default_dir=None, parent=None):
    """Save As بالعربي، بمجلد افتراضي معقول. بيرجع المسار أو None لو اتلغى."""
    from tkinter import filedialog

    if not default_dir:
        try:
            import app_paths
            default_dir = app_paths.user_export_dir()
        except Exception:
            default_dir = os.path.expanduser("~")
    try:
        return filedialog.asksaveasfilename(
            parent=parent,
            title="حفظ الشاشة كملف PDF",
            defaultextension=".pdf",
            filetypes=[("PDF Files", "*.pdf")],
            initialfile=default_name,
            initialdir=default_dir,
        )
    except Exception as exc:  # مفيش Save As (نافذة مقفولة)
        logging.warning("تعذر فتح نافذة الحفظ: %s", exc)
        return None


def notify_user(title, message, parent=None):
    """رسالة للمستخدم — استيراد tkinter هنا مش في أول الوحدة (عشان الاختبار)."""
    try:
        from tkinter import messagebox
        messagebox.showerror(title, message, parent=parent)
    except Exception as exc:  # مفيش رسالة (نافذة مقفولة) — السجل بيفضل يقول
        logging.warning("تعذر عرض رسالة الطباعة: %s", exc)


def print_screen(widget, title, *, file_stem=None, branch_name="", user_name=None,
                 parent=None, when=None, grabber=None, ask_path=None, notify=None,
                 default_dir=None, logo_path=None, font_path=None, log=None):
    """
    زرار «طباعة»: صورة الويدجت → PDF بنفس ستايل تقرير الحسابات.

    بيرجع مسار الملف، أو None لو المستخدم لغى الحفظ. أي فشل بيطلع رسالة عربية
    واحدة مفهومة (من غير ما البرنامج يقع).
    """
    tell = notify or notify_user
    moment = when or datetime.datetime.now()
    stem = file_stem or title

    try:
        image = capture_widget(widget, grabber=grabber)
    except PrintError as exc:
        tell("تعذرت الطباعة", str(exc), parent)
        _log(log, "فشل التقاط صورة الشاشة", str(exc))
        return None

    asker = ask_path or ask_save_path
    try:
        file_path = asker(default_file_name(stem, moment), default_dir, parent)
    except Exception as exc:
        logging.exception("تعذر فتح نافذة الحفظ: %s", exc)
        tell("تعذرت الطباعة", SAVE_FAILED, parent)
        _log(log, "فشل فتح نافذة الحفظ", str(exc))
        return None
    if not file_path:
        _log(log, "تم إلغاء الطباعة", "")
        return None

    try:
        pages = render_screen_pdf(
            image, file_path, title,
            logo_path=logo_path, font_path=font_path,
            user_name=user_name if user_name is not None else _current_user(),
            branch_name=branch_name, when=moment,
        )
    except PrintError as exc:
        tell("تعذرت الطباعة", str(exc), parent)
        _log(log, "فشل إنشاء ملف الـ PDF", str(exc))
        return None

    _log(log, "طباعة الشاشة", f"{file_path} ({pages} صفحة)")
    return file_path


def _current_user():
    """اسم المستخدم اللي على الجلسة (سيتركس: المستخدم الحقيقي)."""
    try:
        import app_paths
        return app_paths.current_user_name()
    except Exception:
        try:
            import getpass
            return getpass.getuser()
        except Exception:
            return ""


def _log(log, description, detail):
    """سطر في سجل البرنامج — نفس مسار باقي الشاشات، وفشله مايمنعش الطباعة."""
    logging.info("طباعة شاشة: %s — %s", description, detail)
    if log is None:
        return
    try:
        log(description, detail)
    except Exception as exc:
        logging.debug("تعذر الكتابة في سجل الطباعة: %s", exc)
