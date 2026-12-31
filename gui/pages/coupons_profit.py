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
- الشكل (تعديل 31 ديسمبر بعد ملاحظة محمد على اللابتوب): هيدر أخضر سادة زي باقي
  الشاشات وخط ذهبي تحته، من غير تدرّج ولا مساحة ميتة على الشمال، ومن غير شريحة
  الرقم الكودي في الهيدر — الرقم مكانه كارت البحث وكارت العميل بس.
- عنوان الشاشة جوه الهيدر طويل بالنص اللي محمد كتبه، واسمها في السايدبار قصير:
  ``SIDEBAR_LABEL``.
"""
import logging
import re

import customtkinter as ctk
import pandas as pd
import tkinter as tk
from sqlalchemy import text
from tkinter import messagebox

import screen_queries

from gui import query_cap
from gui.base_inquiry_page import BaseInquiryPage
from gui.constants import (
    BG_MAIN, BOX_BG, CARD_BG, DB_UNAVAILABLE_MESSAGE, ERROR_RED, FIB_GOLD,
    FIB_GOLD_TEXT, FIB_GREEN, FIB_GREEN_DARK, TEXT_DARK, TEXT_MUTED,
)
from gui.table_model import DATE, MONEY, NUMBER, TEXT, cell_text

MAIN_FONT = "Segoe UI"

# العنوان جوه الهيدر — بالنص اللي محمد كتبه بالحرف (31 ديسمبر).
HEADER_TITLE = "الاستفسار عن أرباح كوبونات أسهم بنك فيصل لعميل معين اصحاب ملفات أوراق ماليه"
# اسم الشاشة في السايدبار — قصير، ومختلف عن العنوان عن قصد.
SIDEBAR_LABEL = "أرباح كوبونات الأسهم"

# =========================================================
# 🎨 ألوان الهيدر: أخضر البنك سادة، وخط ذهبي واحد
# =========================================================
# ارتفاع الهيدر: سطر عنوان واحد + حشو رفيع. كان ١١٨ وفيه تدرّج على الشمال
# ومساحة ميتة تحته — وده اللي محمد شافه «مستطيل فاضي».
HEADER_H = 66
HDR_BG = FIB_GREEN

RADIUS_CARD = 14
RADIUS_FIELD = 8
BORDER_SOFT = "#E2E8F0"
BORDER_FIELD = "#CBD5E1"
ZEBRA_ROW = "#F8FAFC"
PAGE_PAD = 16
DANGER_BG = "#FEF2F2"

# =========================================================
# 📐 مقاسات ثابتة بالبكسل — الشكل مايتحركش مع الخط
# =========================================================
# كل عرض وارتفاع هنا رقم ثابت، مش ناتج عن حجم النص: نفس الشكل على Segoe UI
# على ويندوز وعلى أي خط تاني أعرض أو أضيق. اللي بيتغيّر هو النص جوّه المساحة
# المحجوزة (بيلف أو بيتقص)، والكادر مايتحركش.
SEARCH_LABEL_W = 132
CHIP_W_CODE = 180
CHIP_W_NAT = 150
NAME_MAX_W = 340
METRIC_LABEL_WRAP = 150
METRIC_LABEL_H = 44
METRIC_CELL_H = 104
FOOTER_VALUE_H = 20
FOOTER_LABEL_H = 30
# ارتفاع كارت النتيجة: مجموع أجزائه الثابتة (١٢ + بيانات العميل ٥٢ + ٨ +
# فاصل ذهبي ٢ + ٦ + خانات ١٠٤ + ١ + شريط سفلي ٥٠ + ١١). رقم واحد ثابت.
RESULT_CARD_H = 246


def _font(size, weight="normal"):
    """خط واحد لكل الشاشة: Segoe UI اللي بييجي مع ويندوز."""
    return (MAIN_FONT, size, weight)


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

# الأرقام اللي بتاخد الخانات الكبيرة: أرباح الأسهم وعددها بالعملتين.
# تاريخ الصرف والرصيد المتراكم بيلوا في شريط رفيع تحتهم.
PRIMARY_KEYS = ("profit_egp", "profit_usd", "shares_egp", "shares_usd")
# الأرباح نفسها (مش عدد الأسهم) هي الأرقام اللي بتاخد لون البنك.
PROFIT_KEYS = ("profit_egp", "profit_usd")

EMPTY_MESSAGE = "🔍 لا توجد أرباح كوبونات أسهم لهذا الرقم الكودي"
# نص زرار الطباعة في مكان واحد — بيتشال وقت التصوير ويرجع بعديه.
PRINT_BUTTON_TEXT = "🖨 طباعة"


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


# أرقام عربية هندية (٠١٢…) بترجع أرقام عادية، والفواصل العربية بترجع . و ,
_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_NUMBER_MARKS = str.maketrans({"٫": ".", "٬": ",", "،": ",", "\u200f": "", "\u200e": ""})
_NUMBER_TEXT = re.compile(r"[0-9][0-9.,\s]*")


def plain_digits(value):
    """
    نص الأرقام بأرقام عادية (0-9) وفاصلة عشرية نقطة.

    جدول الكوبونات بيرجّع المبالغ كنص، وبعض صفوفه متخزنة بأرقام عربية هندية
    (٠١٢…) — على الشاشة دي كانت بتطلع «٨ ٠ ١ ١٥» بدل «801.15» (محمد،
    31 ديسمبر). التحويل هنا للعرض بس، والاستعلام ما اتغيّرش.
    """
    text_out = str("" if value is None else value).translate(_ARABIC_DIGITS)
    return text_out.translate(_NUMBER_MARKS).strip()


def _tight_number(text_out):
    """الرقم متصل: مسافات جوه الرقم أو حوالين الفاصلة بتتشال."""
    if _NUMBER_TEXT.fullmatch(text_out):
        return re.sub(r"\s*([.,])\s*", r"\1", text_out).replace(" ", "")
    return text_out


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
        return float(_tight_number(plain_digits(value)).replace(",", "").strip())
    except (TypeError, ValueError):
        return str(value).strip()


def date_value(value, default="—"):
    """تاريخ بصيغة YYYY-MM-DD، والفاضي «—» (بيقبل 20250630 و2025-06-30)."""
    if _is_blank(value):
        return default
    text_out = plain_digits(value)
    digits = text_out.split()[0].split(".")[0]
    if len(digits) == 8 and digits.isdigit():
        return f"{digits[:4]}-{digits[4:6]}-{digits[6:]}"
    try:
        return pd.to_datetime(text_out).strftime("%Y-%m-%d")
    except (TypeError, ValueError):
        return text_out


def fit_text(text, font, max_width, ellipsis="…"):
    """نص على سطر واحد جوه عرض محجوز: بيتقص بـ«…» لو عدّاه."""
    text_out = " ".join(str("" if text is None else text).split())
    if not text_out:
        return "—"
    try:
        if font.measure(text_out) <= max_width:
            return text_out
        cut = text_out
        while cut and font.measure(cut + ellipsis) > max_width:
            cut = cut[:-1]
        return (cut.rstrip() + ellipsis) if cut else ellipsis
    except Exception:
        return text_out


def display_value(value, kind=TEXT):
    """القيمة زي ما تتعرض على الشاشة: رقم واحد متصل، والفاضي «—»."""
    if _is_blank(value):
        return "—"
    if isinstance(value, str):
        text_out = cell_text(_tight_number(plain_digits(value)), kind)
    else:
        text_out = cell_text(value, kind)
    return text_out or "—"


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
        self.results_host.pack(fill="both", expand=True, padx=PAGE_PAD, pady=(8, 10))
        self.results_scroll = self.results_host
        self._show_start_hint()

    # =========================================================
    # 🎩 الهيدر: شريط أخضر سادة + العنوان الطويل + خط ذهبي
    # =========================================================
    def _build_header(self):
        """
        هيدر الشاشة: شريط أخضر سادة زي باقي الشاشات، وخط ذهبي تحته.

        العنوان الطويل هو اللي بيملأ الشريط من اليمين. مفيش تدرّج ومفيش شريحة
        رقم كودي جوه الهيدر (محمد شالها 31 ديسمبر) — الرقم مكانه كارت البحث
        وكارت العميل بس — فمفيش مستطيل فاضي على الشمال.
        """
        header = ctk.CTkFrame(self.main_container, fg_color=HDR_BG, height=HEADER_H,
                              corner_radius=0)
        header.pack(fill="x")
        header.pack_propagate(False)
        self.hdr_bar = header

        self.hdr_title = ctk.CTkLabel(header, text=HEADER_TITLE, font=_font(14, "bold"),
                                      text_color="#FFFFFF", anchor="e", justify="right")
        self.hdr_title.pack(side="right", padx=(14, 18))

        # العنوان نص واحد طويل: بنختار أكبر خط يخليه في سطر واحد جوه الشريط،
        # فمايتقصّش ولا يلف على سطرين على أي مقاس نافذة.
        self._title_width = 0
        header.bind("<Configure>", self._fit_header_title)

        ctk.CTkFrame(self.main_container, fg_color=FIB_GOLD, height=2,
                     corner_radius=0).pack(fill="x")

    def _fit_header_title(self, event=None):
        """أكبر حجم خط يخلي العنوان في سطر واحد جوه عرض الهيدر الحالي."""
        try:
            width = int(self.hdr_bar.winfo_width()) - 32
        except Exception:
            return
        if width <= 1 or width == self._title_width:
            return
        self._title_width = width
        font = ctk.CTkFont(family=MAIN_FONT, size=10, weight="bold")
        for size in (14, 13, 12, 11, 10):
            font = ctk.CTkFont(family=MAIN_FONT, size=size, weight="bold")
            if font.measure(HEADER_TITLE) <= width:
                break
        try:
            self.hdr_title.configure(font=font)
        except Exception:
            pass

    # =========================================================
    # 🔍 كارت البحث: مدخل واحد وزر، في سطر واحد
    # =========================================================
    def _build_search_area(self):
        card = ctk.CTkFrame(self.main_container, fg_color=CARD_BG, corner_radius=RADIUS_CARD,
                            border_width=1, border_color=BORDER_SOFT)
        card.pack(fill="x", padx=PAGE_PAD, pady=(8, 0))

        # التسمية ثم الحقل ثم الزر على سطر واحد في أقصى يمين الكارت. الحشو ثابت
        # (10) فالكارت بارتفاع سطر واحد: كان فيه فريم فاضي بارتفاع ٢٠٠
        # (الافتراضي في customtkinter) هو اللي عمل الفراغ الكبير فوق الحقل وتحته.
        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=10)

        ctk.CTkLabel(row, text="الرقم الكودي للعميل", font=_font(11, "bold"),
                     text_color=TEXT_MUTED, width=SEARCH_LABEL_W, anchor="e").pack(
            side="right", padx=(0, 8))

        self.search_entry = ctk.CTkEntry(
            row, font=_font(13, "bold"), justify="center",
            placeholder_text=self.SEARCH_PLACEHOLDER, width=180, height=34,
            corner_radius=RADIUS_FIELD, border_color=BORDER_FIELD)
        self.search_entry.pack(side="right", padx=(0, 8))
        self.search_entry.bind("<Return>", lambda _event: self.on_search())

        self.btn_search = ctk.CTkButton(
            row, text="بحث", font=_font(13, "bold"), fg_color=FIB_GREEN,
            hover_color=FIB_GREEN_DARK, text_color="#FFFFFF", width=92, height=34,
            corner_radius=RADIUS_FIELD, command=self.on_search)
        self.btn_search.pack(side="right")

        # زرار «طباعة» (طلب محمد، 31 ديسمبر): صورة الشاشة زي ما هي في PDF
        # بستايل تقرير الحسابات. نفس شكل زرار التصدير في شاشات الحسابات
        # (أخضر سادة وأيقونة طابعة)، ومكانه في صف الأدوات. مقفول لحد ما تبقى
        # فيه بيانات، عشان مايتطبعش PDF فاضي.
        self.btn_print = ctk.CTkButton(
            row, text=PRINT_BUTTON_TEXT, font=_font(12, "bold"), fg_color=FIB_GREEN,
            hover_color=FIB_GREEN_DARK, text_color="#FFFFFF", width=96, height=34,
            corner_radius=RADIUS_FIELD, state="disabled", command=self.on_print)
        self.btn_print.pack(side="left", padx=(8, 0))

        ctk.CTkLabel(row, text="بيانات البحث", font=_font(10, "bold"),
                     text_color=TEXT_MUTED).pack(side="left")

    # =========================================================
    # 🖨️ الطباعة: صورة الشاشة في PDF بستايل تقرير الحسابات
    # =========================================================
    def _set_print_state(self, enabled):
        """الزرار بيتفتح لما يبقى على الشاشة بيانات تتعرض."""
        button = getattr(self, "btn_print", None)
        if button is None:
            return
        try:
            button.configure(state="normal" if enabled else "disabled")
        except Exception:
            pass

    def on_print(self):
        """
        يدوس «طباعة» → صورة الشاشة زي ما هي (ألوانها وخطها وبياناتها) في PDF
        بنفس قالب تقرير الحسابات: هيدر بلوجو البنك، عنوان الشاشة، التاريخ
        والمستخدم، إطار حوالين الصورة، وفوتر برقم الصفحة.

        بنستنى لحظة قصيرة قبل التصوير عشان الزرار يرجع لحالته العادية، والصورة
        تبقى هي الشاشة نفسها مش الزرار وهو مضغوط.
        """
        if not self._rows:
            messagebox.showinfo("طباعة", "مفيش بيانات على الشاشة. اعمل بحث الأول وبعدها اطبع.")
            return
        self._log_step("طباعة", "فتح نافذة الحفظ", step="coupons_profit_print")
        self.after(120, self._do_print)

    def _ghost_print_button(self, ghost=True):
        """
        الزرار بلون الكارت من غير نص — وقت التصوير بس.

        المستند المطبوع مايعرضش زرار «طباعة» جوّه نفسه (طلب محمد، 31 ديسمبر)،
        وبنسيبه في مكانه (مش بنشيله) عشان الصف مايتحركش والصورة تفضل مطابقة
        للشاشة. بعد التصوير بيرجع شكله الطبيعي في كل الحالات.
        """
        button = getattr(self, "btn_print", None)
        if button is None:
            return
        try:
            if ghost:
                button.configure(text="", fg_color=CARD_BG, hover_color=CARD_BG,
                                 text_color=CARD_BG, border_width=0)
            else:
                button.configure(text=PRINT_BUTTON_TEXT, fg_color=FIB_GREEN,
                                 hover_color=FIB_GREEN_DARK, text_color="#FFFFFF",
                                 border_width=0)
            self.update_idletasks()
        except Exception as exc:  # الشكل مش شرط للطباعة
            logging.debug("تعذر تغيير شكل زرار الطباعة: %s", exc)

    def _do_print(self):
        """التصوير والـ PDF — أي فشل بيطلع رسالة عربية، والبرنامج مايقعش."""
        self._ghost_print_button(True)
        try:
            from gui import print_screen
            path = print_screen.print_screen(
                self.main_container, HEADER_TITLE,
                file_stem=SIDEBAR_LABEL,
                parent=self.winfo_toplevel(),
                log=self._log_print)
        except Exception as exc:  # آخر شبكة أمان: الزرار مايوقّعش البرنامج
            logging.exception("تعذرت طباعة الشاشة: %s", exc)
            messagebox.showerror("تعذرت الطباعة",
                                 "مش قادر أطلع ملف الطباعة. جرّب تاني.")
            self._log_print("فشل الطباعة", str(exc))
            return
        finally:
            self._ghost_print_button(False)
        if path:
            self._log_print("حفظ ملف الطباعة", path)

    def _log_print(self, description, detail=""):
        """سطر الطباعة في السجل — باسم خطوة مستقل عن البحث."""
        self._log_step(description, detail, step="coupons_profit_print")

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
        self._render_page()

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
                            border_width=1, border_color=BORDER_SOFT, height=RESULT_CARD_H)
        card.pack(fill="x")
        card.pack_propagate(False)

        self._render_identity(card, record)
        ctk.CTkFrame(card, fg_color=FIB_GOLD, height=2, corner_radius=0).pack(
            fill="x", padx=16, pady=(0, 10))
        self._render_values(card, record)
        self._set_print_state(True)

    def _render_identity(self, card, record):
        """بيانات العميل: الاسم والعنوان على اليمين، والرقم الكودي والجنسية على الشمال."""
        block = ctk.CTkFrame(card, fg_color="transparent")
        block.pack(fill="x", padx=16, pady=(12, 10))

        right = ctk.CTkFrame(block, fg_color="transparent")
        right.pack(side="right", anchor="e")
        name_font = ctk.CTkFont(family=MAIN_FONT, size=16, weight="bold")
        address_font = ctk.CTkFont(family=MAIN_FONT, size=11)
        ctk.CTkLabel(right, text=fit_text(record.get("name"), name_font, NAME_MAX_W),
                     font=name_font, text_color=TEXT_DARK, anchor="e",
                     height=30).pack(anchor="e")
        ctk.CTkLabel(right, text=fit_text(record.get("address"), address_font, NAME_MAX_W),
                     font=address_font, text_color=TEXT_MUTED, anchor="e",
                     height=22).pack(anchor="e")

        chips = ctk.CTkFrame(block, fg_color="transparent")
        chips.pack(side="left", anchor="w")
        for text, width in ((f"الرقم الكودي: {self._client_code}", CHIP_W_CODE),
                            (f"الجنسية: {record.get('nationality') or '—'}", CHIP_W_NAT)):
            chip = ctk.CTkFrame(chips, fg_color=BOX_BG, corner_radius=12, width=width,
                                height=30)
            chip.pack(side="left", padx=(6, 0))
            chip.pack_propagate(False)
            chip_font = ctk.CTkFont(family=MAIN_FONT, size=11, weight="bold")
            ctk.CTkLabel(chip, text=fit_text(text, chip_font, width - 24),
                         font=chip_font, text_color="#334155", height=22).place(
                relx=0.5, rely=0.5, anchor="center")

    def _render_values(self, card, record):
        """
        الأرباح وعدد الأسهم في أربع خانات متساوية، وتحتها شريط رفيع للبيانات
        الثانوية (تاريخ الصرف والرصيد المتراكم).

        الأربعة المهمين هما اللي بيلفتوا النظر، والباقي مقروء من غير ما ينافسهم —
        وكل الخانات بنفس العرض والارتفاع فتبقى كتلة واحدة، مش أرقام مفرودة على
        عرض الشاشة.
        """
        primary = [field for field in RECORD_FIELDS if field[0] in PRIMARY_KEYS]
        secondary = [field for field in RECORD_FIELDS if field[0] not in PRIMARY_KEYS]

        grid = ctk.CTkFrame(card, fg_color="transparent")
        grid.pack(fill="x", padx=12, pady=(0, 6))
        for column in range(len(primary)):
            grid.grid_columnconfigure(column, weight=1, uniform="value")

        for index, (key, label, kind) in enumerate(primary):
            box = ctk.CTkFrame(grid, fg_color=BOX_BG, corner_radius=10,
                               height=METRIC_CELL_H)
            box.grid(row=0, column=(len(primary) - 1) - index, sticky="nsew", padx=4, pady=4)
            box.grid_propagate(False)
            # المحتوى في نص الخانة، والتسمية بيلف نصها جوه عرض محجوز (wraplength
            # ثابت) فمابتوسّعش العمود ولا تحرّك الشكل على أي خط.
            ctk.CTkFrame(box, fg_color="transparent", height=1).pack(fill="x", expand=True)
            ctk.CTkLabel(box, text=label, font=_font(10, "bold"), text_color=TEXT_MUTED,
                         anchor="s", justify="right", wraplength=METRIC_LABEL_WRAP,
                         height=METRIC_LABEL_H).pack(fill="x", padx=12)
            # الأرباح هي اللي بترمي العين: أخضر البنك. عدد الأسهم بيان مساعد:
            # أسود عادي. الاتنين بنفس الحجم، والفرق في اللون بس.
            emphasised = key in PROFIT_KEYS
            ctk.CTkLabel(box, text=display_value(record.get(key), kind),
                         font=_font(17, "bold"),
                         text_color=FIB_GREEN if emphasised else TEXT_DARK,
                         anchor="n", height=26).pack(fill="x", padx=12)
            ctk.CTkFrame(box, fg_color="transparent", height=1).pack(fill="x", expand=True)

        # شريط سفلي: تاريخ الصرف والرصيد المتراكم، سطر واحد على اليمين،
        # بخط رفيع فاصل فوقه يفصله عن الأرقام الكبيرة.
        ctk.CTkFrame(card, fg_color="#E2E8F0", height=1, corner_radius=0).pack(
            fill="x", padx=16, pady=(2, 0))
        footer = ctk.CTkFrame(card, fg_color="transparent")
        footer.pack(fill="x", padx=16, pady=(9, 11))
        for index, (key, label, kind) in enumerate(secondary):
            item = ctk.CTkFrame(footer, fg_color="transparent")
            item.pack(side="right", padx=(0, 26) if index else 0)
            ctk.CTkLabel(item, text=label, font=_font(10), text_color=TEXT_MUTED,
                         anchor="e", height=FOOTER_LABEL_H).pack(side="right", padx=(8, 0))
            ctk.CTkLabel(item, text=display_value(record.get(key), kind),
                         font=_font(12, "bold"),
                         text_color=FIB_GREEN if key == "payout_date" else TEXT_DARK,
                         anchor="e", height=FOOTER_VALUE_H).pack(side="right")

    # =========================================================
    # ⏳ حالات الشاشة: بداية، تحميل، مفيش نتيجة، خطأ
    # =========================================================
    def _notice_card(self, text, color=TEXT_MUTED, background=CARD_BG, pady=26, ipady=22):
        ctk.CTkLabel(self.results_host, text=text, font=_font(14, "bold"), text_color=color,
                     justify="right", fg_color=background, corner_radius=RADIUS_CARD).pack(
            fill="x", ipadx=20, ipady=ipady, pady=pady)

    def _show_start_hint(self):
        self.clear_results()
        self._notice_card("اكتب الرقم الكودي للعميل واضغط بحث", pady=32)
        self._set_print_state(False)

    def show_loading(self, text=None):
        self.clear_results()
        self._notice_card(text or self.LOADING_TEXT, pady=32)
        self._set_print_state(False)

    def show_empty(self, message=None):
        self.clear_results()
        self._notice_card(message or self.EMPTY_MESSAGE, pady=32, ipady=24)
        self._set_print_state(False)

    def show_error(self, error):
        self.clear_results()
        self._notice_card(f"{self.ERROR_TITLE}{error}", color=ERROR_RED,
                          background=DANGER_BG, pady=32)
        self._set_print_state(False)

    # =========================================================
    # 🧾 السجل
    # =========================================================
    def _log_step(self, description, detail="", step="coupons_profit_search"):
        """سطر في سجل البرنامج — نفس مسار باقي الشاشات (audit_log + logging)."""
        message = f"أرباح كوبونات الأسهم: {description} — {detail}"
        logging.info(message)
        try:
            from audit_log import get_step_logger
            get_step_logger().step(screen=type(self).__name__, step=step,
                                   description=description, detail=detail)
        except Exception as log_error:  # السجل مش شرط لعرض الشاشة
            logging.debug("تعذر الكتابة في سجل الخطوات: %s", log_error)
