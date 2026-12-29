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
وقسم لكل مجموعة حقول. مفيش زينة زيادة.
"""
import datetime
import decimal

import customtkinter as ctk

import screen_queries

from gui.constants import (
    CARD_BG, ERROR_RED, FIB_GOLD, FIB_GOLD_TEXT, FIB_GREEN, FIB_GREEN_DARK,
    TEXT_DARK, TEXT_MUTED,
)

RADIUS_CARD = 16
RADIUS_FIELD = 10
BORDER_SOFT = "#E2E8F0"
BORDER_FIELD = "#CBD5E1"
FIELD_BG = "#FFFFFF"
SECTION_BG = "#F8FAFC"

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

ADD_TITLE = "إضافة شركة جديدة"
EDIT_TITLE = "تعديل بيانات شركة أوراق مالية موجودة"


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
        self.geometry("900x700")
        self.minsize(820, 620)
        self.configure(fg_color=CARD_BG)
        try:
            self.transient(master)
            self.grab_set()
        except Exception:  # مش نافذة حقيقية (اختبار) — مفيش مشكلة
            pass

        self.entries = {}
        self.error_labels = {}
        self._build(title, dict(values or {}), note)
        self._fit_height()
        self._focus_first()

    def _fit_height(self):
        """ارتفاع النافذة على قد المحتوى — من غير فراغ تحت ولا زراير مقصوصة."""
        try:
            self.update_idletasks()
            needed = int(self.winfo_reqheight())
        except Exception:
            return
        height = max(620, min(needed + 6, 880))
        try:
            self.geometry(f"900x{height}")
        except Exception:
            pass

    # =========================================================
    # 🎨 البناء
    # =========================================================
    def _build(self, title, values, note):
        ctk.CTkFrame(self, fg_color=self._accent, height=5, corner_radius=0).pack(fill="x")

        head = ctk.CTkFrame(self, fg_color="transparent")
        head.pack(fill="x", padx=28, pady=(16, 2))
        head.grid_columnconfigure(0, weight=1)

        # العنوان على اليمين، والشارة على شماله — شبكة مش pack عشان مايتداخلوش
        ctk.CTkLabel(head, text=title, font=_font(22, "bold"),
                     text_color=TEXT_DARK).grid(row=0, column=1, sticky="e")

        badge = "جديدة" if self.mode == "add" else "تعديل"
        ctk.CTkLabel(head, text=badge, font=_font(11, "bold"),
                     fg_color=self._accent, text_color=self._accent_text,
                     corner_radius=999).grid(row=0, column=0, sticky="w", padx=(0, 12),
                                             ipadx=14, ipady=4)

        if note:
            ctk.CTkLabel(self, text=f"السجل اللي اتحمّل: {note}", font=_font(12, "bold"),
                         text_color=TEXT_MUTED, justify="right", wraplength=820,
                         anchor="e").pack(fill="x", padx=28, pady=(0, 2))

        self.body = ctk.CTkFrame(self, fg_color="transparent")
        self.body.pack(fill="both", expand=True, padx=24, pady=(2, 0))
        self.body.grid_columnconfigure(0, weight=1, uniform="form")
        self.body.grid_columnconfigure(1, weight=1, uniform="form")

        row = 0
        for section_title, fields in SECTIONS:
            row = self._build_section(row, section_title, fields, values)

        self.code_status_label = ctk.CTkLabel(self, text="", font=_font(11, "bold"),
                                              text_color=TEXT_MUTED, justify="right",
                                              wraplength=820, anchor="e")
        self.code_status_label.pack(fill="x", padx=28, pady=(2, 0))

        self.message_label = ctk.CTkLabel(self, text="", font=_font(12, "bold"),
                                          text_color=ERROR_RED, justify="right",
                                          wraplength=820)
        self.message_label.pack(fill="x", padx=28, pady=(4, 0))

        actions = ctk.CTkFrame(self, fg_color="transparent")
        actions.pack(fill="x", padx=28, pady=(10, 16))

        self.save_button = ctk.CTkButton(
            actions, text="حفظ", font=_font(15, "bold"),
            fg_color=FIB_GREEN, hover_color=FIB_GREEN_DARK, text_color="#FFFFFF",
            width=170, height=48, corner_radius=RADIUS_FIELD, command=self._save,
        )
        self.save_button.pack(side="right")

        self.cancel_button = ctk.CTkButton(
            actions, text="إلغاء", font=_font(14, "bold"),
            fg_color=CARD_BG, hover_color="#F1F5F9", text_color=TEXT_MUTED,
            border_width=1, border_color=BORDER_FIELD,
            width=130, height=48, corner_radius=RADIUS_FIELD, command=self.destroy,
        )
        self.cancel_button.pack(side="right", padx=(0, 10))

    def _build_section(self, row, title, fields, values):
        """قسم: عنوان صغير على اليمين، وتحته حقوله اتنين في السطر."""
        header = ctk.CTkFrame(self.body, fg_color="transparent", height=24)
        header.grid(row=row, column=0, columnspan=2, sticky="ew", padx=4, pady=(10, 0))
        header.pack_propagate(False)
        ctk.CTkLabel(header, text=title, font=_font(13, "bold"),
                     text_color=FIB_GREEN).pack(side="right")
        ctk.CTkFrame(header, fg_color=BORDER_SOFT, height=1).pack(
            side="right", fill="x", expand=True, padx=(10, 0), pady=11)

        row += 1
        for index, field in enumerate(fields):
            # RTL: أول حقل في القسم على اليمين
            column = 1 - (index % 2)
            self._build_field(row, column, field, values.get(field, ""))
            if index % 2 == 1:
                row += 1
        if len(fields) % 2 == 1:
            row += 1
        return row

    def _build_field(self, row, column, field, value):
        label = FIELD_LABELS[field]
        kind = next(spec[2] for spec in FIELD_SPECS if spec[0] == field)
        hint = next(spec[3] for spec in FIELD_SPECS if spec[0] == field)

        cell = ctk.CTkFrame(self.body, fg_color="transparent")
        cell.grid(row=row, column=column, sticky="ew", padx=4, pady=(6, 0))

        ctk.CTkLabel(cell, text=label, font=_font(11, "bold"), height=16,
                     text_color=TEXT_MUTED).pack(anchor="e")

        entry = ctk.CTkEntry(
            cell, font=_font(14, "bold"), justify="right", height=38,
            corner_radius=RADIUS_FIELD, border_color=BORDER_FIELD, fg_color=FIELD_BG,
            placeholder_text=hint,
        )
        entry.pack(fill="x")
        if value:
            entry.insert(0, str(value))
        entry.bind("<Return>", lambda _event: self._save())
        if field == "company_code" and self.mode == "add":
            entry.bind("<FocusOut>", lambda _event: self._check_code())
        self.entries[field] = entry

        error = ctk.CTkLabel(cell, text="", font=_font(10, "bold"), height=14,
                             text_color=ERROR_RED, anchor="e")
        error.pack(fill="x")
        self.error_labels[field] = error
        self._field_kinds = getattr(self, "_field_kinds", {})
        self._field_kinds[field] = kind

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
        """رسالة تحت كل خانة غلط، وحدود الخانة حمراء."""
        for field, label in self.error_labels.items():
            message = errors.get(field, "")
            label.configure(text=message)
            entry = self.entries.get(field)
            if entry is not None:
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

    def no_saved_record(self, code):
        self.set_busy(False)
        self.status_label.configure(
            text=f"الشركة {code} مسجلة بس مفيش ليها سجل محفوظ بعد. سجّلها من «إضافة شركة جديدة».",
            text_color=ERROR_RED)

    def failed(self, message):
        self.set_busy(False)
        self.status_label.configure(text=message, text_color=ERROR_RED)
