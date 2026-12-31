# -*- coding: utf-8 -*-
"""
شاشة «أرباح كوبونات الأسهم» — أرباح كوبونات أسهم بنك فيصل لعميل عنده ملف أوراق مالية.

المدخل الوحيد (طلب محمد، 31 ديسمبر): **الرقم الكودي للعميل**. الشاشة بتروح
لجدول ``tbl_coponesprofitBrokerage`` وبتفلتر على العمود ``HCODL`` بالرقم ده،
وبتعرض الأعمدة العشرة اللي سماها:

``HNAME`` اسم العميل، ``HADRS`` العنوان، ``HNAT`` الجنسية، ``HSHRP`` عدد
الأسهم بالجنيه المصري، ``HSHRD`` عدد الأسهم بالدولار الأمريكي، ``HAMTPR``
أرباح الأسهم بالجنيه المصري، ``HAMTDR`` أرباح الأسهم بالدولار الأمريكي،
``HDATD`` تاريخ صرف الأرباح، ``HAMTD`` رصيد متراكم بالدولار الأمريكي،
``HAMTP`` رصيد متراكم بالجنيه المصري.

قواعد الشاشة:
- مفيش عمود فرع في الجدول، فمفيش اختيار فرع ومفيش فلتر فرع — مدخل واحد بس
  زي ما محمد طلب.
- الاستعلام في ``screen_queries.coupons_profit_rows`` بقيم مربوطة (parameters)
  مش نص من إدخال المستخدم.
- **كاردز مش جدول** (طلب محمد): العميل واحد، فبياناته (الاسم، العنوان،
  الجنسية) في كارت واحد فوق مرة واحدة، وكل تاريخ صرف في كارت لوحده فيه أرباح
  الأسهم جنيه/دولار، عدد الأسهم جنيه/دولار، والرصيد المتراكم جنيه/دولار —
  والأحدث فوق. الكاردز بعرض واحد وارتفاع واحد، والصف الأخير الناقص محاذي
  لليمين وبيتمددش.
- فوق الكاردز تلات خانات بس: آخر تاريخ صرف، وأحدث رصيد متراكم جنيه، وأحدث
  رصيد متراكم دولار. مفيش خانة «عدد السجلات» ولا أي رقم تاني مالوش أصل في
  الأعمدة اللي محمد سماها.
- **مفيش أي جمع**: الأرباح والرصيد المتراكم قيم لكل صرف، وجمعها على بعضها
  بيدي رقم غلط.
- الشكل: نفس هوية شاشة «الاستحقاقات» اللي عجبته — هيدر أخضر بتدرّج، خط ذهبي،
  وشريحة بالرقم الكودي.
- عنوان الشاشة جوه الهيدر طويل بالنص اللي محمد كتبه، واسمها في السايدبار قصير:
  ``SIDEBAR_LABEL``.
"""
import logging

import customtkinter as ctk
import pandas as pd
import tkinter as tk
from sqlalchemy import text
from tkinter import messagebox

import screen_queries

from gui import query_cap
from gui.base_inquiry_page import BaseInquiryPage
from gui.constants import (
    BG_MAIN, CARD_BG, DB_UNAVAILABLE_MESSAGE, ERROR_RED, FIB_GOLD, FIB_GOLD_TEXT,
    FIB_GREEN, FIB_GREEN_DARK, TEXT_DARK, TEXT_MUTED,
)
from gui.table_model import DATE, MONEY, NUMBER, cell_text

MAIN_FONT = "Segoe UI"

# العنوان جوه الهيدر — بالنص اللي محمد كتبه بالحرف (31 ديسمبر).
HEADER_TITLE = "الاستفسار عن أرباح كوبونات أسهم بنك فيصل لعميل معين اصحاب ملفات أوراق ماليه"
# اسم الشاشة في السايدبار — قصير، ومختلف عن العنوان عن قصد.
SIDEBAR_LABEL = "أرباح كوبونات الأسهم"

# =========================================================
# 🎨 ألوان الهيدر: أخضر البنك بتدرّج، وخط ذهبي واحد
# =========================================================
HEADER_H = 118
HDR_LEFT = "#0C7A4D"
HDR_RIGHT = "#00462C"
HDR_SUB = "#A9D6BE"
HDR_ICON = "#DCEEE3"
GRADIENT_BANDS = 90
# التدرّج في شمال الهيدر بس، واليمين سادة: العنوان الطويل بيقعد على لون واحد
# من غير أي حد باين تحته، ومكانه محسوب من عرض الشاشة (مش إحداثيات ثابتة).
GRADIENT_LEFT_SHARE = 0.34

RADIUS_CARD = 16
RADIUS_FIELD = 10
BORDER_SOFT = "#E2E8F0"
BORDER_FIELD = "#CBD5E1"
ZEBRA_ROW = "#F8FAFC"
PAGE_PAD = 20
DANGER_BG = "#FEF2F2"


def _font(size, weight="normal"):
    """خط واحد لكل الشاشة: Segoe UI اللي بييجي مع ويندوز."""
    return (MAIN_FONT, size, weight)


def _blend(color_a, color_b, ratio):
    """لون بين اتنين: ratio = 0 للون الأول، 1 للتاني."""
    ratio = max(0.0, min(1.0, float(ratio)))
    first = tuple(int(color_a[i:i + 2], 16) for i in (1, 3, 5))
    second = tuple(int(color_b[i:i + 2], 16) for i in (1, 3, 5))
    return "#%02X%02X%02X" % tuple(
        int(round(a + (b - a) * ratio)) for a, b in zip(first, second))


# شريحة ولوحة العميل: أبيض بنسبة صغيرة فوق الأخضر الغامق (customtkinter ماعندهاش
# شفافية حقيقية، فبنحسب اللون الناتج ونحطه صريح).
CHIP_FILL = _blend(HDR_RIGHT, "#FFFFFF", 0.16)
PLATE_FILL = _blend(HDR_RIGHT, "#FFFFFF", 0.10)

# حقول السجل الواحد: (المفتاح، العنوان، نوع القيمة) — بنفس أسماء محمد وترتيبه
RECORD_FIELDS = (
    ("profit_egp", "أرباح الأسهم بالجنيه المصري", MONEY),
    ("profit_usd", "أرباح الأسهم بالدولار الأمريكي", MONEY),
    ("shares_egp", "عدد الأسهم بالجنيه المصري", NUMBER),
    ("shares_usd", "عدد الأسهم بالدولار الأمريكي", NUMBER),
    ("payout_date", "تاريخ صرف الأرباح", DATE),
    ("balance_egp", "رصيد متراكم بالجنيه المصري", MONEY),
    ("balance_usd", "رصيد متراكم بالدولار الأمريكي", MONEY),
)

EMPTY_MESSAGE = "🔍 لا توجد أرباح كوبونات أسهم لهذا الرقم الكودي"


# =========================================================
# 🔢 تحويل القيم: نص من الداتابيز ← قيمة تتعرض
# =========================================================
def _is_blank(value):
    """القيمة فاضية؟ (None أو NaN أو نص فاضي أو «nan»)."""
    if value is None:
        return True
    try:
        if pd.isna(value):
            return True
    except (TypeError, ValueError):
        pass
    return str(value).strip().lower() in ("", "nan", "none", "nat")


def text_value(value, default="—"):
    """نص الخلية: من غير أصفار عشرية زايدة، والفاضي «—»."""
    if _is_blank(value):
        return default
    text_out = str(value).strip()
    if text_out.endswith(".0"):
        text_out = text_out[:-2]
    return text_out or default


def number_value(value):
    """
    رقم للعرض، أو النص زي ما هو لو مش رقم.

    الداتابيز بتخزن المبالغ كنص في بعض الجداول، فبنشيل الفواصل قبل التحويل؛
    والقيمة اللي مش رقم بتتعرض زي ما هي بدل ما تتحول لصفر غلط.
    """
    if _is_blank(value):
        return None
    try:
        return float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return str(value).strip()


def date_value(value, default="—"):
    """تاريخ بصيغة YYYY-MM-DD، والفاضي «—» (بيقبل 20250630 و2025-06-30)."""
    if _is_blank(value):
        return default
    text_out = str(value).strip()
    digits = text_out.split()[0].split(".")[0]
    if len(digits) == 8 and digits.isdigit():
        return f"{digits[:4]}-{digits[4:6]}-{digits[6:]}"
    try:
        return pd.to_datetime(text_out).strftime("%Y-%m-%d")
    except (TypeError, ValueError):
        return text_out


def coupon_records(df):
    """
    صفوف الجدول من نتيجة الاستعلام — عشرة أعمدة، والأحدث صرفًا فوق.

    الترتيب في بايثون مش في SQL: ``HDATD`` متخزن نص، والترتيب عليه في السيرفر
    بيبقى ترتيب حروف مش ترتيب تواريخ.
    """
    rows = []
    for _, row in df.iterrows():
        rows.append({
            "name": text_value(row.get("HNAME")),
            "address": text_value(row.get("HADRS")),
            "nationality": text_value(row.get("HNAT")),
            "shares_egp": number_value(row.get("HSHRP")),
            "shares_usd": number_value(row.get("HSHRD")),
            "profit_egp": number_value(row.get("HAMTPR")),
            "profit_usd": number_value(row.get("HAMTDR")),
            "payout_date": date_value(row.get("HDATD")),
            "balance_usd": number_value(row.get("HAMTD")),
            "balance_egp": number_value(row.get("HAMTP")),
        })
    return newest_first(rows)


def newest_first(rows):
    """الصفوف الأحدث صرفًا الأول، والصفوف اللي تاريخها مش معروف في الآخر."""
    dated = [row for row in rows if row.get("payout_date") not in (None, "", "—")]
    undated = [row for row in rows if row.get("payout_date") in (None, "", "—")]
    return sorted(dated, key=lambda row: row["payout_date"], reverse=True) + undated


def newest_record(rows):
    """السجل اللي بيتعرض: الأحدث صرفًا (العميل الواحد ليه سجل واحد عادةً)."""
    return rows[0] if rows else {}


class CouponsProfitPage(BaseInquiryPage):
    """أرباح كوبونات الأسهم لعميل — رقم كودي واحد، وجدول بالأرباح والأرصدة."""

    TITLE = HEADER_TITLE
    SEARCH_PLACEHOLDER = "الرقم الكودي للعميل..."
    SEARCH_LABEL = "الرقم الكودي للعميل:"
    EMPTY_MESSAGE = EMPTY_MESSAGE
    LOADING_TEXT = "جاري البحث عن أرباح كوبونات الأسهم…"
    # الشاشة بتبني هيدرها ومنطقة بحثها بنفسها (هيدر بتدرّج زي الاستحقاقات)
    USE_STANDARD_CHROME = False
    SHOW_BRANCH = False

    # =========================================================
    # 🧩 البناء
    # =========================================================
    def build(self):
        self._rows = []
        self._client_code = "—"
        self._client_name = "—"
        self._nationality = "—"
        self._count = 0
        self._more = False

        self.main_container = ctk.CTkFrame(self, fg_color=BG_MAIN)
        self.main_container.pack(fill="both", expand=True)
        self._build_header()
        self._build_search_area()

        # منطقة النتائج إطار عادي مش صفحة بتسكرول: الجدول نفسه بيسكرول رأسيًا.
        self.results_host = ctk.CTkFrame(self.main_container, fg_color="transparent")
        self.results_host.pack(fill="both", expand=True, padx=PAGE_PAD, pady=(0, 10))
        self.results_scroll = self.results_host
        self._show_start_hint()

    # =========================================================
    # 🎩 الهيدر: تدرّج + العنوان الطويل + لوحة العميل + شرائح
    # =========================================================
    def _build_header(self):
        header = ctk.CTkFrame(self.main_container, fg_color=HDR_RIGHT, height=HEADER_H,
                              corner_radius=0)
        header.pack(fill="x")
        header.pack_propagate(False)

        self.hdr_canvas = tk.Canvas(header, height=HEADER_H, bg=HDR_RIGHT,
                                    highlightthickness=0, bd=0)
        self.hdr_canvas.pack(fill="both", expand=True)
        self.hdr_canvas.bind("<Configure>", self._paint_header_gradient)

        # العنوان على اليمين — نص واحد طويل بيلف لو المساحة ضاقت، وبيفضل جوه
        # المنطقة السادة من الهيدر (مفيش إحداثيات محسوبة).
        top = ctk.CTkFrame(self.hdr_canvas, fg_color="transparent")
        top.pack(side="top", fill="x", padx=18, pady=(14, 0))
        self.hdr_title = ctk.CTkLabel(
            top, text=HEADER_TITLE, font=_font(15, "bold"), text_color="#FFFFFF",
            fg_color=HDR_RIGHT, justify="right", anchor="e", wraplength=620)
        self.hdr_title.pack(side="right")

        # تحت العنوان: شريحة واحدة بالرقم الكودي اللي اتكتب في البحث
        bottom = ctk.CTkFrame(self.hdr_canvas, fg_color="transparent")
        bottom.pack(side="top", fill="x", padx=18, pady=(10, 8))
        self.hdr_chips = ctk.CTkFrame(bottom, fg_color="transparent")
        self.hdr_chips.pack(side="right")
        self._build_header_chips()

        ctk.CTkFrame(self.main_container, fg_color=FIB_GOLD, height=2,
                     corner_radius=0).pack(fill="x")

    def _paint_header_gradient(self, event=None):
        """
        التدرّج على خلفية الهيدر — بيتنادى مع كل تغيير مقاس.

        التدرّج في الشمال بس، واليمين سادة عشان العنوان يقعد على لون واحد.
        الرسم خلفية بس: مفيش نص ولا إحداثي بيتحسب من عرض الشاشة، فلو المقاس لسه
        مش معروف النص بيفضل في مكانه.
        """
        canvas = getattr(self, "hdr_canvas", None)
        if canvas is None:
            return
        width = int(getattr(event, "width", 0) or 0)
        height = int(getattr(event, "height", 0) or 0)
        try:
            if width <= 1:
                width = int(canvas.winfo_width())
            if height <= 1:
                height = int(canvas.winfo_height())
        except Exception:
            return
        if width <= 1:
            return
        if height <= 1:
            height = HEADER_H

        canvas.delete("gradient")
        ramp_end = max(2, int(width * GRADIENT_LEFT_SHARE))
        band = max(1, int(round(ramp_end / float(GRADIENT_BANDS))))
        for x in range(0, ramp_end, band):
            canvas.create_rectangle(x, 0, x + band, height,
                                    fill=_blend(HDR_LEFT, HDR_RIGHT, x / float(ramp_end)),
                                    outline="", tags="gradient")
        canvas.create_rectangle(ramp_end, 0, width, height, fill=HDR_RIGHT,
                                outline="", tags="gradient")
        canvas.tag_lower("gradient")

        # عرض سطر العنوان = المنطقة السادة ناقص الحشو، فالنص مايخرجش عن الخلفية
        flat = max(240, width - ramp_end - 36)
        try:
            self.hdr_title.configure(wraplength=flat)
        except Exception:
            pass

    def _build_header_chips(self):
        """شريحة الرقم الكودي — بتتبني من جديد بعد كل بحث."""
        chips = getattr(self, "hdr_chips", None)
        if chips is None:
            return
        for child in chips.winfo_children():
            child.destroy()
        chip = ctk.CTkFrame(chips, fg_color=CHIP_FILL, corner_radius=14)
        chip.pack(side="right")
        icon = tk.Canvas(chip, width=15, height=16, bg=CHIP_FILL, highlightthickness=0, bd=0)
        icon.pack(side="left", padx=(10, 5))
        self._icon_rows(icon, 1, 1)
        ctk.CTkLabel(chip, text=self._clip(f"الرقم الكودي للعميل: {self._client_code}", 40),
                     font=_font(11, "bold"), text_color="#EAF5EF", fg_color="transparent",
                     height=22).pack(side="left", padx=(0, 12), pady=4)

    @staticmethod
    def _icon_rows(canvas, x, y):
        """أيقونة صفوف: تلات خطوط — مرسومة، مش إيموجي."""
        for offset in (0, 5, 10):
            canvas.create_line(x, y + offset, x + 12, y + offset, fill=HDR_ICON, width=1)

    @staticmethod
    def _clip(text, limit):
        """نص طويل بيتقص بـ… بدل ما يزقّ باقي الهيدر بره الشاشة."""
        text = " ".join(str("—" if text in (None, "") else text).split())
        if limit and len(text) > limit:
            return text[:limit - 1].rstrip() + "…"
        return text

    # =========================================================
    # 🔍 كارت البحث: مدخل واحد وزر
    # =========================================================
    def _build_search_area(self):
        card = ctk.CTkFrame(self.main_container, fg_color=CARD_BG, corner_radius=RADIUS_CARD,
                            border_width=1, border_color=BORDER_SOFT)
        card.pack(fill="x", padx=PAGE_PAD, pady=(14, 10))

        ctk.CTkLabel(card, text="بيانات البحث", font=_font(11, "bold"),
                     text_color=TEXT_MUTED).pack(anchor="e", padx=22, pady=(10, 0))

        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(fill="x", padx=16, pady=(2, 10))

        group = ctk.CTkFrame(row, fg_color="transparent")
        ctk.CTkLabel(group, text="الرقم الكودي للعميل", font=_font(11, "bold"),
                     text_color=TEXT_MUTED).pack(anchor="e", pady=(0, 4))
        self.search_entry = ctk.CTkEntry(
            group, font=_font(14, "bold"), justify="center",
            placeholder_text=self.SEARCH_PLACEHOLDER, width=220, height=44,
            corner_radius=RADIUS_FIELD, border_color=BORDER_FIELD)
        self.search_entry.pack()
        self.search_entry.bind("<Return>", lambda _event: self.on_search())

        self.btn_search = ctk.CTkButton(
            row, text="بحث", font=_font(14, "bold"), fg_color=FIB_GREEN,
            hover_color=FIB_GREEN_DARK, text_color="#FFFFFF", width=120, height=44,
            corner_radius=RADIUS_FIELD, command=self.on_search)

        # الفيلد والزرار جنب بعض على نفس السطر (طلب محمد): الحقل على اليمين
        # والزرار ملزوق فيه على الشمال، والاتنين في أقصى يمين الكارت —
        # المساحة الزايدة كلها على الشمال في عمود فاضي.
        spacer = ctk.CTkFrame(row, fg_color="transparent", width=1)
        spacer.grid(row=0, column=0, sticky="ew")
        self.btn_search.grid(row=0, column=1, sticky="w", padx=(0, 10), pady=(18, 0))
        group.grid(row=0, column=2, sticky="e")
        row.grid_columnconfigure(0, weight=1)

    # =========================================================
    # 🔍 البحث
    # =========================================================
    def on_search(self):
        code = self.search_entry.get().strip()
        if not code:
            messagebox.showwarning("تنبيه", "يرجى إدخال الرقم الكودي للعميل")
            self.search_entry.focus()
            return

        self._client_code = code
        self._log_step("بحث", f"الرقم الكودي={code}")
        self.show_loading()

        def work():
            engine = self.get_engine()
            if not engine:
                raise RuntimeError(DB_UNAVAILABLE_MESSAGE)
            sql, params = screen_queries.coupons_profit_rows(code)
            try:
                return query_cap.read_sql(text(sql), engine, params=params)
            except Exception as exc:
                logging.exception("تعذر تحميل أرباح كوبونات الأسهم: %s", exc)
                raise RuntimeError("تعذر تحميل أرباح كوبونات الأسهم. حاول مرة أخرى.") from exc

        self.run_async(work, self._on_data_loaded)

    def _on_data_loaded(self, df):
        self._more = bool(query_cap.LAST_RESULT_MORE.get("more"))
        self._rows = coupon_records(df)
        self._count = len(self._rows)
        first = self._rows[0] if self._rows else {}
        self._client_name = first.get("name") or "—"
        self._nationality = first.get("nationality") or "—"
        self._render_header_info()
        self._render_page()

    def _render_header_info(self):
        """تحديث شريحة الرقم الكودي بعد نتيجة جديدة."""
        self._build_header_chips()

    # =========================================================
    # 📋 العرض: سجل واحد في كارت واحد
    # =========================================================
    def _render_page(self):
        """
        العميل الواحد ليه سجل واحد: بلوك بياناته، وتحته القيم المالية مرة واحدة.

        لو رجع أكتر من صف (حالة نادرة)، اللي بيتعرض هو الأحدث صرفًا بس.
        """
        self.clear_results()
        if not self._rows:
            self.show_empty()
            return

        record = self._rows[0]
        card = ctk.CTkFrame(self.results_host, fg_color=CARD_BG, corner_radius=RADIUS_CARD,
                            border_width=1, border_color=BORDER_SOFT)
        card.pack(fill="x")

        self._render_identity(card, record)
        ctk.CTkFrame(card, fg_color=FIB_GOLD, height=2, corner_radius=0).pack(
            fill="x", padx=20, pady=(0, 14))
        self._render_values(card, record)

    def _render_identity(self, card, record):
        """بيانات العميل: الاسم والعنوان على اليمين، والرقم الكودي والجنسية على الشمال."""
        block = ctk.CTkFrame(card, fg_color="transparent")
        block.pack(fill="x", padx=20, pady=(18, 12))

        right = ctk.CTkFrame(block, fg_color="transparent")
        right.pack(side="right", anchor="e")
        ctk.CTkLabel(right, text=record.get("name") or "—", font=_font(22, "bold"),
                     text_color=TEXT_DARK, anchor="e").pack(anchor="e")
        ctk.CTkLabel(right, text=record.get("address") or "—", font=_font(13),
                     text_color=TEXT_MUTED, anchor="e").pack(anchor="e", pady=(4, 0))

        chips = ctk.CTkFrame(block, fg_color="transparent")
        chips.pack(side="left", anchor="w")
        for text in (f"الرقم الكودي: {self._client_code}",
                     f"الجنسية: {record.get('nationality') or '—'}"):
            chip = ctk.CTkFrame(chips, fg_color="#F1F5F9", corner_radius=14)
            chip.pack(side="left", padx=(8, 0))
            ctk.CTkLabel(chip, text=text, font=_font(12, "bold"), text_color="#334155",
                         height=26).pack(padx=14, pady=5)

    def _render_values(self, card, record):
        """القيم المالية مرة واحدة: أربع خانات في الصف الأول وتلات في التاني."""
        grid = ctk.CTkFrame(card, fg_color="transparent")
        grid.pack(fill="x", padx=14, pady=(0, 16))
        columns = 4
        for column in range(columns):
            grid.grid_columnconfigure(column, weight=1, uniform="value")

        for index, (key, label, kind) in enumerate(RECORD_FIELDS):
            row, cell = divmod(index, columns)
            box = ctk.CTkFrame(grid, fg_color="#F8FAFC", corner_radius=10)
            box.grid(row=row, column=(columns - 1) - cell, sticky="nsew", padx=4, pady=4)
            is_date = key == "payout_date"
            ctk.CTkLabel(box, text=label, font=_font(10, "bold"), text_color=TEXT_MUTED,
                         anchor="e").pack(anchor="e", padx=12, pady=(10, 0))
            ctk.CTkLabel(box, text=cell_text(record.get(key), kind) or "—",
                         font=_font(16 if is_date else 18, "bold"),
                         text_color=FIB_GREEN if is_date else TEXT_DARK,
                         anchor="e").pack(anchor="e", padx=12, pady=(2, 12))

    # =========================================================
    # ⏳ حالات الشاشة: بداية، تحميل، مفيش نتيجة، خطأ
    # =========================================================
    def _notice_card(self, text, color=TEXT_MUTED, background=CARD_BG, pady=36, ipady=24):
        ctk.CTkLabel(self.results_host, text=text, font=_font(14, "bold"), text_color=color,
                     justify="right", fg_color=background, corner_radius=RADIUS_CARD).pack(
            fill="x", ipadx=20, ipady=ipady, pady=pady)

    def _show_start_hint(self):
        self.clear_results()
        self._notice_card("اكتب الرقم الكودي للعميل واضغط بحث", pady=48)

    def show_loading(self, text=None):
        self.clear_results()
        self._notice_card(text or self.LOADING_TEXT, pady=48)

    def show_empty(self, message=None):
        self.clear_results()
        self._notice_card(message or self.EMPTY_MESSAGE, pady=48, ipady=28)

    def show_error(self, error):
        self.clear_results()
        self._notice_card(f"{self.ERROR_TITLE}{error}", color=ERROR_RED,
                          background=DANGER_BG, pady=40)

    # =========================================================
    # 🧾 السجل
    # =========================================================
    def _log_step(self, description, detail=""):
        """سطر في سجل البرنامج — نفس مسار باقي الشاشات (audit_log + logging)."""
        message = f"أرباح كوبونات الأسهم: {description} — {detail}"
        logging.info(message)
        try:
            from audit_log import get_step_logger
            get_step_logger().step(screen=type(self).__name__, step="coupons_profit_search",
                                   description=description, detail=detail)
        except Exception as log_error:  # السجل مش شرط لعرض الشاشة
            logging.debug("تعذر الكتابة في سجل الخطوات: %s", log_error)
