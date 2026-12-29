# -*- coding: utf-8 -*-
"""
فورم تسجيل/تعديل شركة أوراق مالية — ويدجت مستقل عن الصفحة.

مفصول عن ``gui/pages/brokerage_companies.py`` بنفس سبب
``gui/securities_movement_form.py``: سجل الشاشات بيعتبر أي كلاس في ملف صفحة
شاشة لازم يكون شاشة مسجّلة، والفورم مش شاشة في السايد بار.

الفورم فيه الحقول العشرة اللي محمد طلبها بالحرف، بنفس ترتيبها:

    اسم الشركة، كود الشركة، القيمة الاسمية للسهم بالدولار الأمريكي، القيمة
    الاسمية للسهم بالجنيه المصري، القيمة السوقية للسهم بالدولار الأمريكي،
    القيمة السوقية للسهم بالجنيه المصري، تاريخ السعر، رقم الكوبون المرفق،
    تاريخ صرف آخر كوبون، صافي قيمة الكوبون.

كل حقل هنا ليه عمود في الجدول نفسه (``screen_queries.BROKERAGE_FORM_FIELDS``)،
فمفيش عمود مخترع. التحقق كله في ``screen_queries.brokerage_company_clean``
(منطق نقي ومختبر من غير شاشة)، والفورم بيعرض رسايله تحت الخانات.

الشكل: نفس لغة باقي الشاشات — أخضر البنك والذهبي، حواف دائرية، حقول RTL،
وقسم لكل مجموعة حقول في كارت فاتح. الفورم مضغوط عمدًا (510 عرض) عشان يبان
نافذة صغيرة مرتبة في نص الشاشة على شاشة Citrix العادية (1024×768).
"""
import datetime
import decimal
import logging
import os
import sys

import customtkinter as ctk

import screen_queries

from gui.constants import (
    CARD_BG, ERROR_RED, FIB_GOLD, FIB_GOLD_TEXT, FIB_GREEN, FIB_GREEN_DARK,
    TEXT_DARK, TEXT_MUTED,
)

RADIUS_CARD = 12
RADIUS_FIELD = 7
BORDER_SOFT = "#E2E8F0"
BORDER_FIELD = "#E2E8F0"
CARD_BORDER = "#E7ECF3"
FOOTER_LINE = "#EEF2F7"
FIELD_BG = "#FFFFFF"
FORM_BG = "#FFFFFF"          # خلفية الفورم بيضا — الفصل بالخطوط الرشيقة بس
SECTION_BG = "#FFFFFF"
NOTE_BG = "#F6F8FB"         # شريط «السجل اللي اتحمّل» — أفتح درجة من الأبيض
PLACEHOLDER = "#94A3B8"

# مقاسات الفورم: نافذة صغيرة في نص الشاشة (Citrix 1024×768 برضه)
FORM_WIDTH = 510
FORM_MIN_HEIGHT = 360
FORM_MAX_HEIGHT = 700
PAD_OUTER = 12
GAP_X = 9
ENTRY_HEIGHT = 28
LABEL_SIZE = 10
FIELD_SIZE = 11
NAME_SIZE = 11
ERROR_SIZE = 9
LOGO_HEIGHT = 40            # لوجو بنك فيصل في الهيدر — بنسبة أبعاده زي ما هي

# عرض الخانة في الشبكة (اتنين في السطر) — للرسايل اللي بتتلغي على سطرين
CELL_WIDTH = (FORM_WIDTH - 2 * PAD_OUTER - GAP_X) // 2

# اسم الشركة في سطر لوحده بالعرض الكامل — الأسماء الطويلة تبان كلها
FULL_WIDTH_FIELDS = {"company_name"}
# خانة قصيرة بعرض ثابت (كود الشركة) — مابتتمدش على عرض القسم
NARROW_FIELDS = {"company_code": 170}

# (المفتاح، العنوان زي ما محمد كتبه، النوع، مثال تحت الخانة)
FIELD_SPECS = (
    ("company_name", "اسم الشركة", "text", "مثال: شركة النيل للأوراق المالية"),
    ("company_code", "كود الشركة", "text", "مثال: 1001"),
    ("nominal_usd", "القيمة الاسمية للسهم بالدولار الأمريكي", "money", "مثال: 10.50"),
    ("nominal_egp", "القيمة الاسمية للسهم بالجنيه المصري", "money", "مثال: 480.00"),
    ("market_usd", "القيمة السوقية للسهم بالدولار الأمريكي", "money", "مثال: 12.75"),
    ("market_egp", "القيمة السوقية للسهم بالجنيه المصري", "money", "مثال: 600.00"),
    ("price_date", "تاريخ السعر", "date", "20261231"),
    ("coupon_no", "رقم الكوبون المرفق", "text", "مثال: 3"),
    ("last_coupon_date", "تاريخ صرف آخر كوبون", "date", "20261231"),
    ("coupon_net", "صافي قيمة الكوبون", "money", "مثال: 7.25"),
)

# الأقسام: عنوان، وبعده مفاتيح الحقول بترتيب محمد
SECTIONS = (
    ("بيانات الشركة", ("company_name", "company_code")),
    ("قيمة السهم", ("nominal_usd", "nominal_egp", "market_usd", "market_egp")),
    ("السعر والكوبون", ("price_date", "coupon_no", "last_coupon_date", "coupon_net")),
)

FIELD_LABELS = {key: label for key, label, _kind, _hint in FIELD_SPECS}

log = logging.getLogger(__name__)

ADD_TITLE = "إضافة شركة جديدة"
EDIT_TITLE = "تعديل بيانات شركة أوراق مالية موجودة"


def asset_path(name):
    """
    مسار ملف من أصول التطبيق (لوجو وغيره): من المصدر أو من نسخة Nuitka.

    بنجرّب مسار التطبيق (نفس منطق ``resource_path``)، وبعده جنب الملف ده،
    وجنب الـexe، والمجلد اللي البرنامج اتشغل منه.
    """
    candidates = []
    try:
        from gui.constants import resource_path

        candidates.append(resource_path(name))
    except Exception:
        pass
    here = os.path.dirname(os.path.abspath(__file__))
    candidates.append(os.path.join(os.path.dirname(here), name))
    candidates.append(os.path.join(here, name))
    for base in (os.path.dirname(os.path.abspath(sys.argv[0] or "")),
                 os.path.dirname(os.path.abspath(sys.executable or "")),
                 os.getcwd()):
        if base:
            candidates.append(os.path.join(base, name))
    for candidate in candidates:
        try:
            if candidate and os.path.exists(candidate):
                return candidate
        except Exception:
            continue
    return None


def _window_alive(window):
    """النافذة لسه موجودة وظاهرة؟ بنسأل Tk قبل أي نداء عليه."""
    try:
        return bool(window.winfo_exists()) and bool(window.winfo_viewable())
    except Exception:
        return False


def icon_photos(window):
    """
    صور أيقونة النافذة (32 و16) من ``logo.png`` عن طريق PIL.

    PIL بيعالج قناة الألفا صح، فمفيش ماجنتا زي ``tkinter.PhotoImage``.
    الصور بتتحفظ على النافذة نفسها، لأن Tk مش بيمسك مرجع ليها.
    """
    cached = getattr(window, "_instinct_icon_photos", None)
    if cached:
        return cached
    path = asset_path("logo.png")
    if not path:
        return []
    try:
        from PIL import Image, ImageTk
    except Exception:
        return []
    try:
        source = Image.open(path).convert("RGBA")
    except Exception:
        return []
    photos = []
    for size in (32, 16):
        try:
            frame = source.resize((size, size), Image.LANCZOS)
            photos.append(ImageTk.PhotoImage(frame, master=window))
        except Exception:
            continue
    try:
        window._instinct_icon_photos = photos
    except Exception:
        pass
    return photos


def apply_window_icon(window):
    """
    أيقونة النافذة = لوجو بنك فيصل، بالمساريْن مع بعض:

    1. ``wm_iconphoto`` بصور PIL (32 و16) — بيغطي التاسك بار، وPIL بيعالج
       الألفا صح، فمفيش ماجنتا زي ``tkinter.PhotoImage``.
    2. ``wm_iconbitmap`` بنفس ``logo.ico`` بتاع التطبيق — ده اللي ويندوز
       بيرسمه في شريط العنوان.

    النداء بيتم على نافذة موجودة وظاهرة بس: النداء على نافذة لسه ماظهرتش
    (زي ما كان في ``__init__``) هو اللي كان بيعمل fatal exception في الاختبارات.
    أي فشل هنا بيتكتب في اللوج وبيتجاهل — الأيقونة عمرها ما توقف اختبار.
    """
    try:
        if not _window_alive(window):
            return
    except Exception:
        return

    photos = []
    try:
        photos = icon_photos(window)
    except Exception as error:  # noqa: BLE001
        log.debug("icon photos failed: %s", error)

    if photos:
        try:
            window.wm_iconphoto(True, *photos)
        except Exception as error:  # noqa: BLE001
            log.debug("wm_iconphoto failed: %s", error)

    try:
        ico = asset_path("logo.ico")
    except Exception:  # noqa: BLE001
        ico = None
    if ico:
        try:
            window._instinct_icon_path = ico  # مرجع للمسار، عشان مايتمسحش
        except Exception:
            pass
        try:
            window.wm_iconbitmap(ico)
        except Exception as error:  # noqa: BLE001
            log.debug("wm_iconbitmap failed: %s", error)


def _font(size, weight="normal"):
    """خط واحد لكل الشاشة: Segoe UI اللي بييجي مع ويندوز."""
    return ("Segoe UI", size, weight)


# =========================================================
# 🔢 السجل → نصوص الفورم
# =========================================================
def _amount_text(value):
    """مبلغ من السجل كنص نظيف: 10.5000 → 10.5، والـNULL فاضي."""
    if value is None:
        return ""
    if isinstance(value, decimal.Decimal):
        return format(value.normalize(), "f")
    if isinstance(value, float):
        text = f"{value:.4f}".rstrip("0").rstrip(".")
        return text or "0"
    return str(value).strip()


def _date_text(value):
    """تاريخ من السجل كـ8 أرقام زي ما الجدول بيخزنه، وأي حاجة تانية زي ما هي."""
    if value is None:
        return ""
    if isinstance(value, (datetime.datetime, datetime.date)):
        return value.strftime("%Y%m%d")
    text = str(value).strip()
    digits = "".join(character for character in text if character.isdigit())
    return digits[:8] if len(digits) >= 8 else text


def form_values_from_row(row):
    """
    سجل من الجدول → قيم الفورم كنصوص.

    الأعمدة اللي مش من نوعها حاجة (نص) بتتعرض زي ما هي، عشان التعديل يبدأ من
    القيمة اللي في الداتابيز بالظبط مش من صيغة مخترعة.
    """
    row = dict(row or {})
    values = {}
    for field, column in screen_queries.BROKERAGE_FORM_FIELDS:
        raw = screen_queries.brokerage_row_value(row, column)
        if field in screen_queries.BROKERAGE_AMOUNT_FIELDS:
            values[field] = _amount_text(raw)
        elif field in screen_queries.BROKERAGE_DATE_FIELDS:
            values[field] = _date_text(raw)
        else:
            values[field] = "" if raw is None else str(raw).strip()
    return values


def saved_record_note(row):
    """
    سطر «أحدث سجل» في وضع التعديل: تاريخ ووقت الحركة، الاسم، الكوبون.

    فاضي = مفيش سجل.
    """
    if not row:
        return ""
    parts = []
    move_date = _date_text(screen_queries.brokerage_row_value(row, "CDATE"))
    move_time = screen_queries.brokerage_row_value(row, "CTIM")
    moment = " ".join(part for part in (move_date, str(move_time or "").strip()) if part)
    if moment:
        parts.append(f"حركة {moment}")
    name_value = screen_queries.brokerage_row_value(row, "CNAME")
    name = "" if name_value is None else str(name_value).strip()
    if name:
        parts.append(name)
    coupon_value = screen_queries.brokerage_row_value(row, "CNO")
    coupon = "" if coupon_value is None else str(coupon_value).strip()
    if coupon:
        parts.append(f"كوبون {coupon}")
    price_date = _date_text(screen_queries.brokerage_row_value(row, "CDAT"))
    if price_date:
        parts.append(f"تاريخ السعر {price_date}")
    return " — ".join(parts)


# =========================================================
# 🧾 الفورم
# =========================================================
class CompanyForm(ctk.CTkToplevel):
    """فورم إضافة شركة جديدة أو تعديل سجل شركة موجود."""

    def __init__(self, master, mode="add", values=None, original=None,
                 on_submit=None, note="", on_code_check=None):
        super().__init__(master)
        self.mode = mode
        self.note = note
        self.loaded = {key: str(value) for key, value in dict(values or {}).items()}
        self.original = dict(original or {})
        self._on_submit = on_submit
        self._on_code_check = on_code_check
        self._checked_code = None
        self._busy = False

        self._accent = FIB_GREEN if mode == "add" else FIB_GOLD
        self._accent_text = "#FFFFFF" if mode == "add" else FIB_GOLD_TEXT
        title = ADD_TITLE if mode == "add" else EDIT_TITLE

        self.title(title)
        self._set_window_icon()
        self.geometry(f"{FORM_WIDTH}x480")
        self.minsize(400, 320)
        self.configure(fg_color=FORM_BG)
        try:
            self.transient(master)
            self.grab_set()
        except Exception:  # مش نافذة حقيقية (اختبار) — مفيش مشكلة
            pass

        self.entries = {}
        self.error_labels = {}
        self._error_fields = set()
        self._build(title, dict(values or {}), note)
        self._fit_height()
        self._center(master)
        self._focus_first()

    def _fit_height(self):
        """ارتفاع النافذة على قد المحتوى — من غير فراغ تحت ولا زراير مقصوصة."""
        try:
            self.update_idletasks()
            needed = int(self.winfo_reqheight())
        except Exception:
            return
        height = max(FORM_MIN_HEIGHT, min(needed + 2, FORM_MAX_HEIGHT))
        try:
            self.geometry(f"{FORM_WIDTH}x{height}")
        except Exception:
            pass

    def _center(self, master):
        """الفورم في نص الشاشة (أو نص نافذة البرنامج لو كانت مفتوحة)."""
        try:
            self.update_idletasks()
            width = FORM_WIDTH
            height = int(self.winfo_height() or self.winfo_reqheight())
        except Exception:
            return
        try:
            top = master.winfo_toplevel() if master is not None else None
            if (top is not None and top is not self and top.winfo_viewable()
                    and top.winfo_width() > 240 and top.winfo_height() > 240):
                left = top.winfo_rootx() + max(0, (top.winfo_width() - width) // 2)
                top_edge = top.winfo_rooty() + max(0, (top.winfo_height() - height) // 2)
                self.geometry(f"{width}x{height}+{left}+{top_edge}")
                return
        except Exception:
            pass
        try:
            left = max(0, (self.winfo_screenwidth() - width) // 2)
            top_edge = max(0, (self.winfo_screenheight() - height) // 2)
            self.geometry(f"{width}x{height}+{left}+{top_edge}")
        except Exception:
            pass

    # =========================================================
    # 🎨 البناء
    # =========================================================
    def _build(self, title, values, note):
        ctk.CTkFrame(self, fg_color=self._accent, height=3, corner_radius=0).pack(fill="x")

        head = ctk.CTkFrame(self, fg_color="transparent")
        head.pack(fill="x", padx=PAD_OUTER, pady=(7, 0))

        # اللوجو على الشمال، والعنوان والشارة على اليمين — سطر واحد بنفس الارتفاع
        self._build_logo(head)

        ctk.CTkLabel(head, text=title, font=_font(15, "bold"),
                     text_color=TEXT_DARK).pack(side="right")

        badge = "جديدة" if self.mode == "add" else "تعديل"
        ctk.CTkLabel(head, text=badge, font=_font(8, "bold"),
                     fg_color=self._accent, text_color=self._accent_text,
                     corner_radius=999).pack(side="right", padx=(0, 8), ipadx=7, ipady=2)

        wrap = FORM_WIDTH - 2 * PAD_OUTER - 14
        if note:
            # ارتفاع الشريط محسوب على عدد سطور النص، عشان مايقصّش أول سطر
            note_text = f"السجل اللي اتحمّل: {note}"
            per_line = max(20, int(wrap / 4.6))
            note_lines = max(1, min(4, -(-len(note_text) // per_line)))
            ctk.CTkLabel(self, text=note_text, font=_font(9, "bold"),
                         text_color=TEXT_MUTED, justify="right", wraplength=wrap,
                         anchor="e", fg_color=NOTE_BG, corner_radius=7,
                         height=note_lines * 16 + 10,
                         ).pack(fill="x", padx=PAD_OUTER, pady=(5, 0), ipadx=8)

        self.body = ctk.CTkFrame(self, fg_color="transparent")
        # من غير expand: الجسم بياخد قد محتواه بالظبط، فالزراير بتيجي لازقة في آخر قسم
        self.body.pack(fill="x", padx=PAD_OUTER, pady=(2, 0))
        self.body.grid_columnconfigure(0, weight=1)

        row = 0
        for section_title, fields in SECTIONS:
            row = self._build_section(row, section_title, fields, values)

        # خط فاصل رفيع قبل الزراير — الزراير سطر لوحدها
        ctk.CTkFrame(self, fg_color=FOOTER_LINE, height=1).pack(
            fill="x", padx=PAD_OUTER, pady=(4, 0))

        actions = ctk.CTkFrame(self, fg_color="transparent")
        actions.pack(fill="x", padx=PAD_OUTER, pady=(5, 10))

        # شريط سفلي بنفس لون الشريط العلوي — الفورم بيخلص بشكل مقفول تحت الزراير
        ctk.CTkFrame(self, fg_color=self._accent, height=3, corner_radius=0).pack(fill="x")

        self.save_button = ctk.CTkButton(
            actions, text="حفظ", font=_font(11, "bold"),
            fg_color=FIB_GREEN, hover_color=FIB_GREEN_DARK, text_color="#FFFFFF",
            width=104, height=30, corner_radius=RADIUS_FIELD, command=self._save,
        )
        self.save_button.pack(side="right")

        self.cancel_button = ctk.CTkButton(
            actions, text="إلغاء", font=_font(10, "bold"),
            fg_color=CARD_BG, hover_color="#F1F5F9", text_color=TEXT_MUTED,
            border_width=1, border_color=BORDER_FIELD,
            width=78, height=30, corner_radius=RADIUS_FIELD, command=self.destroy,
        )
        self.cancel_button.pack(side="right", padx=(0, 7))

        # رسايل التحقق والحفظ جنب الزراير على الشمال — مفيش فراغ تحت آخر خانة
        texts = ctk.CTkFrame(actions, fg_color="transparent")
        texts.pack(side="left", fill="x", expand=True, padx=(0, 10))

        self.code_status_label = ctk.CTkLabel(texts, text="", font=_font(LABEL_SIZE, "bold"),
                                              text_color=TEXT_MUTED, justify="right",
                                              wraplength=wrap - 200, anchor="e", height=11)
        self.code_status_label.pack(fill="x")

        self.message_label = ctk.CTkLabel(texts, text="", font=_font(ERROR_SIZE + 1, "bold"),
                                          text_color=ERROR_RED, justify="right",
                                          wraplength=wrap - 200, anchor="e", height=11)
        self.message_label.pack(fill="x")

    def iconbitmap(self, bitmap=None, default=None):
        """
        CTk بيعمل ``after(200, lambda: self.iconbitmap(<أيقونته هو>))`` بعد
        إنشاء كل Toplevel. بنمنع أيقونته هو بس، فمحتاجينش نستبقها بمؤقّت.
        """
        if bitmap and "customtkinter" in str(bitmap).lower():
            return
        try:
            super().iconbitmap(bitmap, default)
        except Exception as error:  # noqa: BLE001
            log.debug("iconbitmap override failed: %s", error)

    def _set_window_icon(self):
        """
        أيقونة النافذة = لوجو بنك فيصل، أول ما النافذة تظهر.

        مفيش أي مؤقّت: النداء بيتم على ``<Map>`` والنافذة موجودة وظاهرة،
        فمافيش كولباك ممكن يلمس نافذة مهدومة. وأيقونة CTk الافتراضية بقت
        no-op من ``iconbitmap`` فوق.
        """
        for sequence, handler in (("<Map>", self._on_window_map),
                                  ("<Destroy>", self._on_window_destroy)):
            try:
                self.bind(sequence, handler, add="+")
            except Exception as error:  # noqa: BLE001
                log.debug("icon bind failed: %s", error)

    def _on_window_map(self, event=None):
        """أول ما النافذة تبان — من غير مؤقّتات."""
        if event is not None and getattr(event, "widget", None) is not self:
            return  # <Map> بيوصل كمان من كل ويدجت جوه النافذة — بناخد النافذة بس
        if not _window_alive(self):
            return  # النافذة نفسها لسه مش ظاهرة (اختبار) — مفيش أي لمس للأيقونة
        self._apply_window_icon()

    def _on_window_destroy(self, event=None):
        """النافذة بتتقفل: بنفلت صور الأيقونة (مفيش مؤقّتات تتلغي)."""
        if event is not None and getattr(event, "widget", None) is not self:
            return
        try:
            self._instinct_icon_photos = None
        except Exception:
            pass

    def _apply_window_icon(self):
        """الأيقونة على النافذة دي، وعلى نافذة البرنامج كأيقونة افتراضية."""
        if not _window_alive(self):
            return
        apply_window_icon(self)
        for getter in ("_root", "winfo_toplevel"):
            try:
                root = getattr(self, getter)()
            except Exception:
                continue
            if root is not None and root is not self and _window_alive(root):
                apply_window_icon(root)

    def _build_logo(self, master):
        """لوجو بنك فيصل في الهيدر — نفس ملف التطبيق، بنسبة أبعاده زي ما هي."""
        try:
            from PIL import Image

            from gui.constants import resource_path

            path = resource_path("logo.png")
            if not path or not os.path.exists(path):
                return
            image = Image.open(path)
            ratio = image.width / float(image.height or 1)
            width = max(1, int(round(LOGO_HEIGHT * ratio)))
            self._logo_image = ctk.CTkImage(light_image=image, dark_image=image,
                                            size=(width, LOGO_HEIGHT))
            ctk.CTkLabel(master, text="", image=self._logo_image).pack(side="left")
        except Exception:  # مفيش صورة أو مفيش Pillow — الفورم بيفتح عادي من غير لوجو
            return

    def _build_section(self, row, title, fields, values):
        """قسم: عنوان صغير على اليمين وخط رشيق على الشمال، وتحته حقوله اتنين في السطر."""
        head = ctk.CTkFrame(self.body, fg_color="transparent")
        head.grid(row=row, column=0, sticky="ew", pady=(6 if row else 2, 1))

        ctk.CTkFrame(head, fg_color=FOOTER_LINE, height=1).pack(
            side="left", fill="x", expand=True, padx=(0, 8), pady=(6, 0))
        ctk.CTkLabel(head, text=title, font=_font(LABEL_SIZE, "bold"),
                     text_color=FIB_GREEN).pack(side="right", padx=(5, 0))
        ctk.CTkFrame(head, fg_color=self._accent, width=3, height=9,
                     corner_radius=1).pack(side="right")

        grid = ctk.CTkFrame(self.body, fg_color="transparent")
        grid.grid(row=row + 1, column=0, sticky="ew")

        columns = 2 if len(fields) > 1 else 1
        for index in range(columns):
            grid.grid_columnconfigure(index, weight=1, uniform="fields")

        # RTL: أول حقل في السطر على اليمين، واسم الشركة بياخد سطر لوحده بالعرض الكامل
        rows = []
        current = []
        for field in fields:
            if field in FULL_WIDTH_FIELDS and columns > 1:
                if current:
                    rows.append(current)
                    current = []
                rows.append([field])
                continue
            current.append(field)
            if len(current) == columns:
                rows.append(current)
                current = []
        if current:
            rows.append(current)

        for index, row_fields in enumerate(rows):
            top = index * 2
            if len(row_fields) == 1 and row_fields[0] in FULL_WIDTH_FIELDS:
                self._build_field(grid, top, 0, row_fields[0],
                                  values.get(row_fields[0], ""), span=columns)
            else:
                for position, field in enumerate(row_fields):
                    self._build_field(grid, top, columns - 1 - position, field,
                                      values.get(field, ""))

            # سطر واحد لرسالة الخطأ تحت السطر كله: بياخد العرض كامل، مكانه محجوز
            error = ctk.CTkLabel(grid, text="", font=_font(ERROR_SIZE, "bold"), height=10,
                                 wraplength=FORM_WIDTH - 2 * PAD_OUTER - 6,
                                 text_color=ERROR_RED, anchor="ne", justify="right")
            error.grid(row=top + 1, column=0, columnspan=columns, sticky="ew", pady=(0, 1))
            for field in row_fields:
                self.error_labels[field] = error
        return row + 2

    def _build_field(self, grid, row, column, field, value, span=1):
        label = FIELD_LABELS[field]
        kind = next(spec[2] for spec in FIELD_SPECS if spec[0] == field)
        hint = next(spec[3] for spec in FIELD_SPECS if spec[0] == field)

        if span > 1:
            padx = 0
        else:
            padx = (0, GAP_X // 2) if column == 0 else (GAP_X // 2, 0)

        cell = ctk.CTkFrame(grid, fg_color="transparent")
        cell.grid(row=row, column=column, columnspan=span, sticky="ew",
                  pady=(2, 0), padx=padx)

        ctk.CTkLabel(cell, text=label, font=_font(LABEL_SIZE, "bold"), height=12,
                     text_color=TEXT_MUTED, anchor="e").pack(fill="x")

        size = NAME_SIZE if field in FULL_WIDTH_FIELDS else FIELD_SIZE
        narrow = NARROW_FIELDS.get(field)
        entry = ctk.CTkEntry(
            cell, font=_font(size, "bold"), justify="right", height=ENTRY_HEIGHT,
            corner_radius=RADIUS_FIELD, border_width=1, border_color=BORDER_FIELD,
            fg_color=FIELD_BG, placeholder_text=hint, placeholder_text_color=PLACEHOLDER,
            **({"width": narrow} if narrow else {}),
        )
        if narrow:
            entry.pack(anchor="e", pady=(1, 0))
        else:
            entry.pack(fill="x", pady=(1, 0))
        if value:
            entry.insert(0, str(value))
        entry.bind("<Return>", lambda _event: self._save())
        entry.bind("<FocusIn>", lambda _event, name=field: self._mark_focus(name, True))
        entry.bind("<FocusOut>", lambda _event, name=field: self._mark_focus(name, False))
        if field == "company_code" and self.mode == "add":
            entry.bind("<FocusOut>", lambda _event: self._check_code())
        self.entries[field] = entry
        self._field_kinds = getattr(self, "_field_kinds", {})
        self._field_kinds[field] = kind

    def _mark_focus(self, field, focused):
        """الخانة اللي عليها المؤشر حدودها بتاخد لون الشاشة — والخطأ بيفضل أحمر."""
        entry = self.entries.get(field)
        if entry is None or field in self._error_fields:
            return
        try:
            entry.configure(border_color=self._accent if focused else BORDER_FIELD)
        except Exception:
            pass

    def _check_code(self):
        """الكود اتكتب؟ بنسأل جدول الشركات عنه مرة واحدة لكل كود."""
        if self._on_code_check is None:
            return
        code = self.entries["company_code"].get().strip()
        if not code or code == self._checked_code:
            return
        self._checked_code = code
        self.set_code_status("بنتحقق من الكود…", TEXT_MUTED)
        self._on_code_check(code)

    def set_code_status(self, message, color=TEXT_MUTED):
        label = getattr(self, "code_status_label", None)
        if label is not None:
            label.configure(text=message, text_color=color)

    def code_checked(self, exists, name=""):
        """
        نتيجة التحقق من الكود.

        موجود في جدول الشركات: الاسم بيتجاب منه لو الخانة فاضية. مش موجود:
        الشركة هتتضاف كسجل جديد. الحالتين الحفظ فيهم شغال.
        """
        if exists:
            self.set_code_status(
                "الشركة مسجلة في جدول الشركات — الاسم اتجاب منه لو الخانة كانت فاضية.",
                FIB_GREEN)
            if name and not self.entries["company_name"].get().strip():
                entry = self.entries["company_name"]
                entry.delete(0, "end")
                entry.insert(0, name)
        else:
            self.set_code_status(
                "الشركة مش مسجلة في جدول الشركات — هتتسجل كشركة جديدة.", FIB_GOLD_TEXT)

    def code_check_failed(self):
        self.set_code_status(
            "تعذر التحقق من الكود دلوقتي — تقدر تكمل وتحفظ عادي.", ERROR_RED)

    def _focus_first(self):
        first = self.entries.get("company_name")
        if first is not None:
            try:
                first.focus_set()
            except Exception:
                pass

    # =========================================================
    # 💾 الحفظ
    # =========================================================
    def raw_values(self):
        """اللي المستخدم كتبه بالظبط — قبل أي تنضيف."""
        return {field: entry.get() for field, entry in self.entries.items()}

    def _save(self):
        if self._busy:
            return
        clean, errors = screen_queries.brokerage_company_clean(self.raw_values())
        self.show_errors(errors)
        if errors:
            return
        if self._on_submit is None:
            self.destroy()
            return
        self.set_busy(True)
        self._on_submit(clean, self.original, self.unchanged_fields())

    def unchanged_fields(self):
        """
        الحقول اللي لسه بنصها اللي اتحمّل من الجدول.

        اللي ما اتلمسش بيتكتب زي ما هو (مش بصيغة مُعاد تحويلها)، عشان تعديل
        خانة ما يغيّرش صيغة تاريخ متخزن أصلاً بشكل تاني.
        """
        if self.mode != "edit":
            return set()
        return {field for field, value in self.loaded.items()
                if field in self.entries and self.entries[field].get() == value}

    def show_errors(self, errors):
        """رسالة تحت كل سطر، وحدود الخانات الغلط حمراء — من غير ما الشكل يتزحزح."""
        self._error_fields = set(errors)
        grouped = {}
        for field, label in self.error_labels.items():
            grouped.setdefault(label, []).append(errors.get(field, ""))
        for label, messages in grouped.items():
            label.configure(text="  ·  ".join(message for message in messages if message))
        for field, entry in self.entries.items():
            message = errors.get(field, "")
            entry.configure(border_color=ERROR_RED if message else BORDER_FIELD)
        if errors:
            first = next(iter(errors))
            entry = self.entries.get(first)
            if entry is not None:
                try:
                    entry.focus_set()
                except Exception:
                    pass

    def set_busy(self, busy, message=""):
        """أثناء الحفظ: الزرار بيتقفل والرسالة بتظهر — مفيش ضغطتين."""
        self._busy = busy
        state = "disabled" if busy else "normal"
        try:
            self.save_button.configure(state=state, text="جاري الحفظ…" if busy else "حفظ")
        except Exception:
            pass
        self.message_label.configure(text=message, text_color=TEXT_MUTED if busy else ERROR_RED)

    def show_message(self, message):
        """رسالة خطأ من السيرفر جوه الفورم، والزرار يرجع شغال."""
        self.set_busy(False)
        self.message_label.configure(text=message, text_color=ERROR_RED)

    def saved(self):
        """الحفظ نجح — الفورم بيتقفل."""
        self.destroy()


# =========================================================
# 🔎 نافذة كود الشركة (وضع التعديل)
# =========================================================
class CompanyLookup(ctk.CTkToplevel):
    """نافذة صغيرة: اكتب كود الشركة، وهنحمّل آخر سجل ليها."""

    def __init__(self, master, on_lookup=None):
        super().__init__(master)
        self._on_lookup = on_lookup
        self._busy = False

        self.title(EDIT_TITLE)
        try:
            self.bind("<Map>", self._on_lookup_map, add="+")
        except Exception as error:  # noqa: BLE001
            log.debug("lookup icon bind failed: %s", error)
        self.geometry("520x330")
        self.resizable(False, False)
        self.configure(fg_color=CARD_BG)
        try:
            self.transient(master)
            self.grab_set()
        except Exception:
            pass

        self._build()
        try:
            self.code_entry.focus_set()
        except Exception:
            pass

    def iconbitmap(self, bitmap=None, default=None):
        """زي فورم الشركة: أيقونة CTk الافتراضية بتتجاهل."""
        if bitmap and "customtkinter" in str(bitmap).lower():
            return
        try:
            super().iconbitmap(bitmap, default)
        except Exception as error:  # noqa: BLE001
            log.debug("lookup iconbitmap override failed: %s", error)

    def _on_lookup_map(self, event=None):
        """أيقونة نافذة البحث أول ما تبان — من غير ما ناخد <Map> بتاع الويدجتس جواها."""
        if event is not None and getattr(event, "widget", None) is not self:
            return
        apply_window_icon(self)

    def _build(self):
        ctk.CTkFrame(self, fg_color=FIB_GOLD, height=5, corner_radius=0).pack(fill="x")

        head = ctk.CTkFrame(self, fg_color="transparent")
        head.pack(fill="x", padx=26, pady=(18, 2))
        ctk.CTkLabel(head, text=EDIT_TITLE, font=_font(18, "bold"),
                     text_color=TEXT_DARK).pack(side="right")

        ctk.CTkLabel(self, text="اكتب كود الشركة، وهنجيب آخر سجل مسجل ليها ونفتحه للتعديل.",
                     font=_font(12, "bold"), text_color=TEXT_MUTED,
                     justify="right", wraplength=440).pack(anchor="e", padx=26, pady=(2, 10))

        ctk.CTkLabel(self, text="كود الشركة", font=_font(11, "bold"),
                     text_color=TEXT_MUTED).pack(anchor="e", padx=26, pady=(0, 4))

        self.code_entry = ctk.CTkEntry(
            self, font=_font(20, "bold"), justify="center", height=54,
            corner_radius=RADIUS_FIELD, border_color=BORDER_FIELD, fg_color=FIELD_BG,
            placeholder_text="مثال: 1001",
        )
        self.code_entry.pack(fill="x", padx=26)
        self.code_entry.bind("<Return>", lambda _event: self.submit())

        self.status_label = ctk.CTkLabel(self, text="", font=_font(11, "bold"),
                                         text_color=ERROR_RED, justify="right",
                                         wraplength=440)
        self.status_label.pack(anchor="e", padx=26, pady=(6, 0))

        actions = ctk.CTkFrame(self, fg_color="transparent")
        actions.pack(fill="x", padx=26, pady=(10, 16))

        self.search_button = ctk.CTkButton(
            actions, text="بحث", font=_font(15, "bold"),
            fg_color=FIB_GREEN, hover_color=FIB_GREEN_DARK, text_color="#FFFFFF",
            width=150, height=46, corner_radius=RADIUS_FIELD, command=self.submit,
        )
        self.search_button.pack(side="right")

        ctk.CTkButton(
            actions, text="إلغاء", font=_font(14, "bold"),
            fg_color=CARD_BG, hover_color="#F1F5F9", text_color=TEXT_MUTED,
            border_width=1, border_color=BORDER_FIELD,
            width=120, height=46, corner_radius=RADIUS_FIELD, command=self.destroy,
        ).pack(side="right", padx=(0, 10))

    def code(self):
        return self.code_entry.get().strip()

    def submit(self):
        """الكود لازم يكون مكتوب قبل أي استعلام."""
        if self._busy:
            return
        code = self.code()
        if not code:
            self.status_label.configure(text="اكتب كود الشركة الأول", text_color=ERROR_RED)
            try:
                self.code_entry.focus_set()
            except Exception:
                pass
            return
        if self._on_lookup is None:
            return
        self.set_busy(True)
        self._on_lookup(code)

    def set_busy(self, busy, message=""):
        self._busy = busy
        try:
            self.search_button.configure(state="disabled" if busy else "normal",
                                         text="جاري البحث…" if busy else "بحث")
        except Exception:
            pass
        self.status_label.configure(text=message, text_color=TEXT_MUTED)

    def not_found(self, code):
        self.set_busy(False)
        self.status_label.configure(
            text=f"مفيش شركة مسجلة بالكود {code}. راجع الكود وجرّب تاني.",
            text_color=ERROR_RED)

    def failed(self, message):
        self.set_busy(False)
        self.status_label.configure(text=message, text_color=ERROR_RED)
