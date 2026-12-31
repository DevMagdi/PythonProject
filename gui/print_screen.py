# -*- coding: utf-8 -*-
"""
print_screen — زرار «طباعة»: صورة الشاشة جوّه **نفس مستند كشف الحساب**.

طلب محمد (31 ديسمبر): زرار «طباعة» في كل شاشة، يدوس عليه يطلع ملف PDF فيه
الشاشة **بصورة** — نفس الألوان ونفس الخط ونفس البيانات — جوّه نفس قالب كشف
الحساب اللي في البرنامج، مش قالب جديد شبهه.

عشان كده القالب هنا **مش مكتوب تاني**: الهيدر والفوتر ومقاس الورقة والخط
كلهم من ``gui/statement_pdf.py`` — نفس الموديول اللي ``nuwairy_export_pdf``
(كشف الحساب) بيرسم بيه. الصورة بتتحط في نفس مكان جدول الحركات: أول المحتوى
تحت الهيدر، بنفس عرض المساحة وبنفس حد الجدول.

قواعد مقصودة:

1. **الصورة هي المصدر**: مفيش نص بيتعاد رسمه في الـ PDF، فالمستند مطابق
   للشاشة بالحرف (بما فيها الأرقام والألوان) ومش ممكن يختلف عنها.
2. **الصورة بتتقص من الويدجت نفسه** (``winfo_rootx/rooty/width/height``) مش
   من الشاشة كلها — فالسايدبار وسطح المكتب مايطلعوش في الـ PDF.
3. **آخر المساحة الفاضية بتتقص** قبل ما الصورة تتحط، فالصفحة ماتطلعش نصها بياض.
4. **المنطق كله قابل للاختبار من غير Tk**: التقاط الصورة والرسم مفصولين عن
   بعض، والقرارات (نسبة الأبعاد، تقسيم الصفحات، اسم الملف) دوال خالصة.
"""
from __future__ import annotations

import datetime
import logging
import math
import os
import sys
import tempfile

from PIL import Image
from reportlab.lib.units import mm
from reportlab.platypus import Image as PdfImage
from reportlab.platypus import PageBreak, Table, TableStyle

from gui import statement_pdf

try:  # numpy بيجي مع pandas (تبعية موجودة) — بيخلي قص الفراغ الفاضي سريع
    import numpy as np
except Exception:  # pragma: no cover - لو مش موجود، مفيش قص ومفيش مشكلة
    np = None

SYSTEM_NAME = "FGS - ETL System"

# =========================================================
# ✂️ إعدادات قصّ المساحة الفاضية
# =========================================================
TRIM_TOLERANCE = 8      # فرق اللون المسموح لكل قناة (ضجيج الضغط والألوان)
TRIM_PADDING = 8        # بكسلات تفضل تحت آخر حاجة مرسومة
TRIM_MIN_HEIGHT = 40    # مفيش قص لو الناتج هيبقى أقل من كده

# =========================================================
# 💬 رسائل عربية للمستخدم — مفيش كلمة واحدة للمبرمجين
# =========================================================
CAPTURE_FAILED = "مش قادر آخد صورة الشاشة. جرّب تاني، ولو المشكلة فضلت كلّم الدعم."
NOT_READY = "منطقة الشاشة لسه مش ظاهرة. افتح الشاشة تاني واعمل البحث وبعدها اطبع."
SAVE_FAILED = "مش قادر أكتب ملف الـ PDF في المكان ده. اختار مكان تاني للـ Save."
FONT_MISSING = "ملف الخط Amiri-Regular.ttf مش موجود جنب البرنامج، فمفيش طباعة."
EMPTY_IMAGE = "الصورة اللي اتاخدت من الشاشة فاضية، فمفيش طباعة."
NO_DATA = "مفيش بيانات على الشاشة. اعمل البحث الأول وبعدها اطبع."


class PrintError(Exception):
    """خطأ جاهز للعرض للمستخدم — الرسالة نفسها اللي بتظهر في الرسالة العربية."""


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
    bases.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    bases.append(os.path.abspath("."))
    for base in bases:
        candidate = os.path.join(base, name)
        if os.path.exists(candidate):
            return candidate
    return ""


def register_font(font_path=None):
    """تسجيل خط Amiri بنفس اسم كشف الحساب («AR»)."""
    path = font_path or resource_path(statement_pdf.FONT_FILE)
    if not path or not os.path.exists(path):
        raise PrintError(FONT_MISSING)
    try:
        return statement_pdf.register_font(path)
    except Exception as exc:
        raise PrintError(FONT_MISSING) from exc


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
# 📐 تقسيم الصورة على صفحات — دالة خالصة (بتتختبر من غير شاشة)
# =========================================================
def slice_plan(img_w, img_h, avail_w, avail_h):
    """
    خطة الرسم: عرض الصورة على الورق وشرائح الصفحات (بالبكسل).

    العرض بيتملا مساحة المحتوى (نسبة الأبعاد زي ما هي، مفيش قص ولا تمديد)،
    ولو الطول أطول من صفحة بيتقسم على صفحات **بالساوي** — عشان مايطلعش آخر
    صفحة شريط رفيع. بيرجع ``(draw_w, slices)`` وكل شريحة ``(top_px, bottom_px)``.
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


# =========================================================
# 📄 المستند: صورة الشاشة مكان جدول كشف الحساب
# =========================================================
def temp_png(piece):
    """
    الصورة في ملف PNG مؤقت.

    reportlab بياخد الصورة كمسار أو ملف، مش كصورة في الذاكرة، فبنكتبها في
    مجلد المستخدم المؤقت وبنمسحها بعد بناء الـ PDF.
    """
    directory = None
    try:
        import app_paths
        directory = app_paths.user_temp_dir()
    except Exception:
        directory = None
    handle = tempfile.NamedTemporaryFile(suffix=".png", delete=False, dir=directory)
    handle.close()
    piece.save(handle.name, "PNG")
    return handle.name


def image_block(piece_path, width, height):
    """الصورة في إطار بنفس حدود جدول كشف الحساب (BOX 0.95)."""
    thickness, color = statement_pdf.table_box_style()
    block = Table([[PdfImage(piece_path, width=width, height=height)]],
                  colWidths=[width], hAlign="CENTER")
    block.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), thickness, color),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
    ]))
    return block


def render_screen_pdf(image, file_path, title, *, logo_path=None, font_path=None,
                      when=None, trim=True):
    """
    كتابة PDF فيه صورة الشاشة بقالب كشف الحساب. بيرجع عدد الصفحات.

    الهيدر والفوتر ومقاس الورقة من ``statement_pdf`` (نفس كود كشف الحساب)،
    والصورة بتتحط مكان جدول الحركات: أول المحتوى، بعرض المساحة، بنسبة أبعادها.
    """
    font_name = register_font(font_path)
    if image is None:
        raise PrintError(EMPTY_IMAGE)

    image = prepare_image(image, trim=trim)
    img_w, img_h = image.size

    # عرض الصورة = عرض المحتوى، والطول بيطلع من نسبة أبعادها.
    avail_w = statement_pdf.content_width()
    scale = avail_w / float(img_w)
    full_h = img_h * scale

    # الورقة على قد المحتوى: هيدر + مسافة + صورة + مسافة + فوتر.
    # لو الطول هيعدّي A4، بنرجع لتقسيم الصفحات على A4 زي الأول.
    fitted = full_h <= statement_pdf.max_content_height()
    try:
        if fitted:
            doc = statement_pdf.fitted_document(file_path, full_h)
        else:
            doc = statement_pdf.document(file_path)
    except Exception as exc:
        raise PrintError(SAVE_FAILED) from exc

    if fitted:
        draw_w, slices = avail_w, [(0, int(img_h))]
    else:
        avail_w, avail_h = statement_pdf.content_size(doc)
        draw_w, slices = slice_plan(img_w, img_h, avail_w, avail_h)

    logo = statement_pdf.logo_reader(logo_path if logo_path is not None
                                     else resource_path("logo.png"))
    printed_at = (when or datetime.datetime.now()).strftime("%Y-%m-%d %H:%M")
    first_page, later_pages = statement_pdf.page_callbacks(title, printed_at, logo, font_name)

    story = []
    temporary = []
    try:
        for index, (top, bottom) in enumerate(slices):
            piece = image if (top, bottom) == (0, img_h) else image.crop((0, top, img_w, bottom))
            piece_path = temp_png(piece)
            temporary.append(piece_path)
            piece_h = (bottom - top) * scale
            if index:
                story.append(PageBreak())
            story.append(image_block(piece_path, draw_w, piece_h))

        doc.build(story, onFirstPage=first_page, onLaterPages=later_pages)
    except PrintError:
        raise
    except Exception as exc:
        logging.exception("تعذر إنشاء ملف الطباعة: %s", exc)
        raise PrintError(SAVE_FAILED) from exc
    finally:
        for path in temporary:
            try:
                os.remove(path)
            except OSError:
                pass

    return len(slices)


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
    زرار «طباعة»: صورة الويدجت → PDF بقالب كشف الحساب.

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
            logo_path=logo_path, font_path=font_path, when=moment,
        )
    except PrintError as exc:
        tell("تعذرت الطباعة", str(exc), parent)
        _log(log, "فشل إنشاء ملف الـ PDF", str(exc))
        return None

    _log(log, "طباعة الشاشة", f"{file_path} ({pages} صفحة)")
    return file_path


def _log(log, description, detail):
    """سطر في سجل البرنامج — نفس مسار باقي الشاشات، وفشله مايمنعش الطباعة."""
    logging.info("طباعة شاشة: %s — %s", description, detail)
    if log is None:
        return
    try:
        log(description, detail)
    except Exception as exc:
        logging.debug("تعذر الكتابة في سجل الطباعة: %s", exc)
