# -*- coding: utf-8 -*-
"""
شاشة الاستحقاقات - البيانات الأساسية للموظفين.

مُرحّلة حرفياً من gui.py الأصلي — منطق البحث والعرض كما هو دون تغيير.
"""
import entitlements_fields
import logging
import re
import threading
from datetime import datetime

import tkinter as tk
import tkinter.font as tkfont
from tkinter import filedialog, messagebox
import customtkinter as ctk
import pandas as pd

from gui import query_cap
from gui.constants import *

# الألوان بتجي من gui.constants — كانت معرّفة هنا نسخة تانية
from gui.legacy_page import LegacyInquiryPage

MAIN_FONT = "Arial"

# حدود ارتفاع بوكس الحقل: الشاشة مالهاش سكرول، فالبوكس بيصغر على الشاشات القصيرة
# مقاسات الشاشة بتيجي من سلم خطوات، والـfit بينزل فيه لحد ما المحتوى يدخل
# المساحة الظاهرة. مفيش رقم واحد محسوب مقدمًا.
LAYOUT_STEPS = (
    dict(card=64, label=11, label_h=18, base=15, base_h=24, money=21, money_h=32,
         pad_top=6, pad_bottom=6, head=16, head_h=26, gap=20, row_gap=5),
    dict(card=54, label=11, label_h=17, base=14, base_h=22, money=19, money_h=28,
         pad_top=5, pad_bottom=4, head=15, head_h=24, gap=16, row_gap=4),
    dict(card=48, label=11, label_h=16, base=14, base_h=21, money=17, money_h=25,
         pad_top=4, pad_bottom=3, head=14, head_h=22, gap=12, row_gap=4),
    dict(card=42, label=10, label_h=15, base=13, base_h=19, money=15, money_h=22,
         pad_top=3, pad_bottom=2, head=13, head_h=20, gap=10, row_gap=3),
    dict(card=36, label=9, label_h=13, base=12, base_h=17, money=13, money_h=19,
         pad_top=2, pad_bottom=2, head=12, head_h=18, gap=8, row_gap=2),
    dict(card=32, label=9, label_h=12, base=11, base_h=15, money=12, money_h=17,
         pad_top=1, pad_bottom=1, head=11, head_h=16, gap=7, row_gap=1),
)

# ألوان الشاشة: أخضر البنك أساسي، وخلفية هادية، وحدود رقيقة
BORDER_SOFT = "#E4E9F0"
SHADOW_SOFT = "#EDF1F6"
PILL_BG = "#F1F5F9"

# الهيدر: شريط أخضر بتدرّج — أفتح على الشمال وأغمق على اليمين
HEADER_H = 64
HDR_LEFT = "#0C7A4D"
HDR_RIGHT = "#00462C"
HDR_SUB = "#A9D6BE"
HDR_AVATAR = "#0A6B43"
HDR_ICON = "#DCEEE3"
GRADIENT_BANDS = 110


def _blend(color_a, color_b, ratio):
    """لون بين اتنين: ratio = 0 للون الأول، 1 للتاني."""
    ratio = max(0.0, min(1.0, float(ratio)))
    first = tuple(int(color_a[i:i + 2], 16) for i in (1, 3, 5))
    second = tuple(int(color_b[i:i + 2], 16) for i in (1, 3, 5))
    return "#%02X%02X%02X" % tuple(
        int(round(a + (b - a) * ratio)) for a, b in zip(first, second))


# شريحة شبه شفافة ولوحة الموظف: أبيض بنسبة صغيرة فوق الأخضر الغامق — الشفافية
# الحقيقية مش موجودة في customtkinter، فبنحسب اللون الناتج ونحطه صريح.
CHIP_FILL = _blend(HDR_RIGHT, "#FFFFFF", 0.16)
PLATE_FILL = _blend(HDR_RIGHT, "#FFFFFF", 0.10)


class EntitlementsBasicDataPage(LegacyInquiryPage):
    """شاشة الاستحقاقات - البيانات الأساسية للموظفين."""
    LOAD_BRANCHES_ON_SHOW = False

    def build(self):
        """بناء الشاشة — الكود القديم كما هو (parent = الشاشة نفسها)."""
        parent = self
        # =========================================
        # 🎨 الألوان والتنسيقات المعتمدة (Premium Grid)
        # =========================================

        MAIN_FONT = "Arial"

        main_container = ctk.CTkFrame(parent, fg_color=BG_MAIN)
        main_container.pack(fill="both", expand=True)

        # =========================================
        # 🎩 الهيدر: شريط أخضر بتدرّج، هوية الموظف، وشرائح رقم الملف والفرع
        # =========================================
        # الرسم كله على Canvas: التدرّج والأشكال المدوّرة والأيقونات. النصوص
        # بس هي ويدجت (عشان العربي يتشكّل زي باقي الشاشات).
        header = ctk.CTkFrame(main_container, fg_color=HDR_RIGHT, height=HEADER_H, corner_radius=0)
        header.pack(fill="x")
        header.pack_propagate(False)

        self.hdr_canvas = tk.Canvas(header, height=HEADER_H, bg=HDR_RIGHT,
                                    highlightthickness=0, bd=0)
        self.hdr_canvas.pack(fill="both", expand=True)
        self.hdr_canvas.bind("<Configure>", lambda _event: self._paint_header())

        # العنوان الكبير: «الاستحقاقات» — نفس اسم الشاشة في السايدبار
        self.hdr_title_label = ctk.CTkLabel(self.hdr_canvas, text="الاستحقاقات",
                                            font=(MAIN_FONT, 20, "bold"), text_color="#FFFFFF",
                                            fg_color=HDR_RIGHT, height=28)
        self.hdr_sub_label = ctk.CTkLabel(self.hdr_canvas, text="البيانات الأساسية للموظفين",
                                          font=(MAIN_FONT, 10, "bold"), text_color=HDR_SUB,
                                          fg_color=HDR_RIGHT, height=15)

        # الحالة الافتراضية قبل أي بحث
        self._header_name = "—"
        self._header_line = "بحث برقم الملف"
        self._header_chips = (("doc", "رقم الملف: —"), ("branch", "الفرع: —"))
        self.hdr_name_label = None
        self.hdr_line_label = None
        self.hdr_chip_labels = []
        self._hdr_chip_widths = []
        self._hdr_plate_w = 240
        self._hdr_dynamic_labels = []

        ctk.CTkFrame(main_container, fg_color=FIB_GOLD, height=2, corner_radius=0).pack(fill="x")

        # =========================================
        # 🔍 منطقة البحث
        # =========================================
        search_frame = ctk.CTkFrame(main_container, fg_color=CARD_BG, corner_radius=12, border_width=1,
                                    border_color="#E2E8F0")
        search_frame.pack(fill="x", padx=15, pady=(8, 6))

        search_inner = ctk.CTkFrame(search_frame, fg_color="transparent")
        search_inner.pack(side="right", fill="y", padx=15, pady=6)

        btn_search = ctk.CTkButton(search_inner, text="🔍 بحث", font=(MAIN_FONT, 14, "bold"), fg_color=FIB_GREEN,
                                   hover_color="#004426", width=100, height=36, corner_radius=6,
                                   command=lambda: execute_search())
        btn_search.pack(side="left", padx=8)

        self.ent_basic_data_file_no = ctk.CTkEntry(search_inner, font=(MAIN_FONT, 15, "bold"), justify="center",
                                                   placeholder_text="رقم الملف...", width=180, height=36,
                                                   border_color="#CBD5E1")
        self.ent_basic_data_file_no.pack(side="left", padx=12)
        ctk.CTkLabel(search_inner, text="رقم الملف:", font=(MAIN_FONT, 14, "bold"), text_color=TEXT_DARK).pack(
            side="left", padx=(12, 4))

        # فريم النتائج الثابت (بدون سكرول)
        self.basic_data_results_frame = ctk.CTkFrame(main_container, fg_color="transparent")
        self.basic_data_results_frame.pack(fill="both", expand=True, padx=15, pady=(0, 10))

        # =========================================
        # ⚙️ إعدادات الأحداث ودوال المساعدة (محدثة لضمان عرض الداتا)
        # =========================================
        self.ent_basic_data_file_no.bind("<Return>", lambda event: execute_search())

        def clear_results():
            """يمسح كل حاجة في منطقة النتائج — بيتنادى قبل أي رسم، عشان مفيش رسم مكرر."""
            for widget in self.basic_data_results_frame.winfo_children():
                widget.destroy()

        def safe_str(val):
            if pd.isna(val): return "—"
            val_str = str(val).strip()
            if val_str.lower() in ['', 'nan', 'none', 'nat']: return "—"
            try:
                if float(val).is_integer():
                    return str(int(float(val)))
            except Exception:
                pass
            return val_str

        def format_date(val):
            if pd.isna(val): return "—"
            val_str = str(val).strip()
            if val_str.lower() in ['', 'nan', 'none', 'nat']: return "—"
            try:
                return pd.to_datetime(val).strftime('%Y-%m-%d')
            except Exception:
                return val_str

        # =========================================
        # 🚀 تنفيذ الاستعلام فائق السرعة
        # =========================================
        def execute_search():
            file_no = self.ent_basic_data_file_no.get().strip()

            if not file_no:
                messagebox.showwarning("تنبيه", "يرجى إدخال رقم الملف")
                return

            for widget in self.basic_data_results_frame.winfo_children():
                widget.destroy()

            ctk.CTkLabel(self.basic_data_results_frame, text="⚡ جاري جلب البيانات الأساسية...",
                         font=(MAIN_FONT, 15, "bold"), text_color=FIB_GOLD_TEXT).pack(pady=40)

            def fetch_data():
                try:
                    engine = getattr(self, '_get_db_connection', lambda: None)()
                    if not engine:
                        raise Exception(DB_UNAVAILABLE_MESSAGE)

                    # الاستعلام مبني على TOP 1 للسرعة القصوى
                    # SELECT * مقصودة: حقول قسمَي «الابدالات و المرتب» و«التأمينات
                    # الاجتماعية» (PAMT*) اتضافت على نفس السطر، والجدول بيتقرأ صف
                    # واحد بس، فالقراءة الكاملة أرخص من إننا نسمّي أعمدة مش متأكدين
                    # من وجودها في الداتابيز. أي عمود ناقص بيتقال للموظف بصراحة
                    # تحت الشاشة، ومابيوقفش الشاشة بخطأ SQL.
                    query = """
                            SELECT TOP 1 *
                            FROM [dbo].[TBL_Entitlements] \
                            WHERE PDOC = ? \
                            """
                    df_data = query_cap.read_sql(query, engine, params=(file_no,), notice=self.basic_data_results_frame)

                    if df_data.empty:
                        self.after(0, lambda: update_results_ui(None, file_no,
                                                                empty="لم يتم العثور على بيانات لرقم الملف المدخل."))
                        return

                    row = df_data.iloc[0]

                    # 🛠️ معالجة الاسم وتنظيفه
                    raw_name = str(row.get('PNAME', '')).strip()
                    if raw_name.lower() in ['nan', '', 'none']:
                        emp_name = "غير مدرج"
                    else:
                        emp_name = raw_name
                        prefixes = ['عبد', 'ابو', 'أبو', 'ابن', 'بن', 'الدين', 'الله', 'جلال']
                        for p in prefixes:
                            emp_name = re.sub(rf'({p})([أ-ي])', r'\1 \2', emp_name)
                        emp_name = " ".join(emp_name.split())

                    # 🛠️ مطابقة الفرع
                    pbr = str(row.get('PBR', '')).strip()
                    branch_name = pbr
                    if pbr and pbr.lower() not in ['nan', 'none', '']:
                        query_branch = "SELECT branchname FROM [dbo].[tbl_branches] WHERE branchcode = ?"
                        df_branch = query_cap.read_sql(query_branch, engine, params=(pbr,), notice=self.basic_data_results_frame)
                        if not df_branch.empty:
                            branch_name = str(df_branch.iloc[0]['branchname']).strip()

                    emp_data = {
                        'name': emp_name,
                        'branch': branch_name,
                        'PADM': safe_str(row.get('PADM')),
                        'PJOB': safe_str(row.get('PJOB')),
                        'PCOD': safe_str(row.get('PCOD')),
                        'PCLNT': safe_str(row.get('PCLNT')),
                        'PDATH': safe_str(row.get('PDATH')),
                        'PDATM1': format_date(row.get('PDATM1')),
                        'PCOD1': safe_str(row.get('PCOD1')),
                        'PDATMM': format_date(row.get('PDATMM')),
                        'PBAH1': safe_str(row.get('PBAH1')),
                        'PDAT1': safe_str(row.get('PDAT1')),
                        'PBAH2': safe_str(row.get('PBAH2')),
                        'PDAT2': safe_str(row.get('PDAT2')),
                        'PCOD2': safe_str(row.get('PCOD2')),
                        'PCOD3': safe_str(row.get('PCOD3')),
                        'PCOD4': safe_str(row.get('PCOD4')),
                        'PDAY': safe_str(row.get('PDAY'))
                    }

                    # حقول قسمَي «الابدالات و المرتب» و«التأمينات الاجتماعية»
                    available_columns = [str(name) for name in df_data.columns]
                    extra_values = {}
                    for _section, _label, column in entitlements_fields.FIELDS:
                        if column is None:
                            continue
                        extra_values[column] = entitlements_fields.display_text(column, row.get(column))

                    emp_data['extra'] = extra_values
                    emp_data['missing_columns'] = entitlements_fields.missing_columns(available_columns)

                    self.after(0, lambda d=emp_data, f=file_no: update_results_ui(d, f))
                except Exception as e:
                    err_msg = str(e)
                    logging.error(f"Error fetching basic data: {err_msg}")
                    self.after(0, lambda err=err_msg: update_results_ui(None, file_no, error=err))

            threading.Thread(target=fetch_data, daemon=True).start()

        # =========================================
        # 📑 عرض الواجهة (باستخدام نظام Grid الهندسي الجديد)
        # =========================================
        def update_results_ui(emp_data, file_no, error=None, empty=None):
            clear_results()

            if error:
                ctk.CTkLabel(self.basic_data_results_frame, text=f"❌ {error}", font=(MAIN_FONT, 14, "bold"),
                             text_color=ERROR_RED).pack(pady=30)
                return

            if empty:
                # نتيجة فاضية مش خطأ: نفس الحالة المحايدة اللي باقي الشاشات بتعرضها
                ctk.CTkLabel(self.basic_data_results_frame, text=f"🔍 {empty}", font=(MAIN_FONT, 18, "bold"),
                             text_color=TEXT_MUTED).pack(pady=60)
                return

            if not emp_data:
                return

            def render(m, cols):
                """
                رسم منطقة النتائج بمقاس خطوة معيّنة وعدد أعمدة معيّن.

                m = خطوة من LAYOUT_STEPS (مقاسات الخطوط والحشو)، cols = 3 أو 4.
                """

                def shadowed_box(parent, height, row, column, padx, pady):
                    """بوكس أبيض بحدود رقيقة وظل خفيف تحته."""
                    shadow = ctk.CTkFrame(parent, fg_color=SHADOW_SOFT, corner_radius=12, height=height)
                    shadow.grid(row=row, column=column, sticky="nsew", padx=padx, pady=(pady + 2, pady))
                    shadow.grid_propagate(False)
                    box = ctk.CTkFrame(parent, fg_color=CARD_BG, corner_radius=12, border_width=1,
                                       border_color=BORDER_SOFT, height=height)
                    box.grid(row=row, column=column, sticky="nsew", padx=padx, pady=(pady, pady + 2))
                    box.grid_propagate(False)
                    box.pack_propagate(False)
                    return box

                # بيانات الموظف في الهيدر: بنعيد بناء النص بدل تحديثه
                self._render_header_info(emp_data, file_no)

                # ==================== شبكة البيانات الأساسية ====================
                grid_container = ctk.CTkFrame(self.basic_data_results_frame, fg_color="transparent")
                grid_container.pack(fill="x", padx=9, pady=(max(2, m['gap'] - 6), 0))

                for i in range(cols):
                    grid_container.grid_columnconfigure(i, weight=1, uniform="col")

                base_fields = [
                    ("الإدارة", emp_data['PADM']), ("مستوى وظيفي جديد", emp_data['PJOB']),
                    ("كود الوظيفة", emp_data['PCOD']), ("رقم الحساب", emp_data['PCLNT']),
                    ("تاريخ الميلاد", emp_data['PDATMM']), ("ت. التعيين - هجري", emp_data['PDATH']),
                    ("الحالة الاجتماعية", emp_data['PCOD1']), ("المدة الاعتبارية", emp_data['PDAY']),
                    ("المؤهل الدراسي 1", emp_data['PBAH1']), ("سنة الحصول عليه", emp_data['PDAT1']),
                    ("المؤهل الدراسي 2", emp_data['PBAH2']), ("سنة الحصول عليه", emp_data['PDAT2']),
                    ("ت. اشتراك ن/خ - م", emp_data['PDATM1']), ("كود اشتراك ن/خ", emp_data['PCOD2']),
                    ("كود اشتراك نقابة", emp_data['PCOD3']), ("كود استثناء حد/ق", emp_data['PCOD4']),
                ]

                for idx, (title, val) in enumerate(base_fields):
                    r_idx, c_idx = divmod(idx, cols)
                    # كل البوكسات بعرض واحد، وآخر صف ناقص بيبدأ من اليمين
                    box = shadowed_box(grid_container, m['card'], r_idx, (cols - 1) - c_idx, 5, m['row_gap'])

                    inner_box = ctk.CTkFrame(box, fg_color="transparent")
                    inner_box.pack(expand=True, fill="x", padx=10)
                    ctk.CTkLabel(inner_box, text=title, font=(MAIN_FONT, m['label'], "bold"),
                                 text_color=TEXT_MUTED, height=m['label_h']).pack()
                    ctk.CTkLabel(inner_box, text=val, font=(MAIN_FONT, m['base'], "bold"),
                                 text_color=TEXT_DARK, height=m['base_h']).pack()

                # ============ الابدالات و المرتب + التأمينات الاجتماعية ============
                # بالاسم العربي بس — اسم العمود الإنجليزي فاضل في entitlements_fields.py
                for section_title, section_fields in entitlements_fields.sections():
                    self._build_field_section(section_title, section_fields, emp_data, m, cols)

                # عمود مطلوب مش موجود في الجدول: نقولها بصراحة بدل ما نعرض شرطة ونسكت
                if emp_data.get('missing_columns'):
                    ctk.CTkLabel(
                        self.basic_data_results_frame,
                        text="أعمدة مش موجودة في جدول الاستحقاقات: " + "، ".join(emp_data['missing_columns']),
                        font=(MAIN_FONT, 10, "bold"), text_color=COLOR_WARNING,
                    ).pack(pady=(2, 0))

            def fit():
                """
                يقيس بعد الرسم فعليًا وينزل في سلم المقاسات لحد ما المحتوى يدخل.

                القياس على ارتفاع المحتوى المطلوب (`winfo_reqheight`) مقابل
                ارتفاع المساحة الظاهرة، لأن الـpack بيضغط آخر صف بدل ما يخرجه
                بره الشاشة — فقياس مواضع الولاد بيكدب.
                """
                frame = self.basic_data_results_frame
                try:
                    self.update_idletasks()
                    viewport = int(frame.winfo_height())
                except Exception:
                    viewport = 0

                start_step = self._starting_step(viewport)
                # 4 أعمدة في كل المقاسات: صفوف أقل، وتراص أحسن، والـfit بيتصرف في الارتفاع
                cols = 4

                for step in LAYOUT_STEPS[start_step:]:
                    clear_results()
                    render(step, cols)
                    try:
                        self.update_idletasks()
                        viewport = int(frame.winfo_height())
                        needed = int(frame.winfo_reqheight())
                    except Exception:
                        return
                    if viewport <= 1 or needed <= viewport + 2:
                        return

            fit()

    # =========================================================
    # 🧱 قسم حقول مضغوط (اسم الحقل + اسم العمود + القيمة)
    # =========================================================
    # =========================================================
    # 🎩 الهيدر: تدرّج + هوية الموظف + شرائح رقم الملف والفرع
    # =========================================================
    def _header_fonts(self):
        """خطوط الهيدر مرة واحدة — بنستخدمها في قياس النصوص قبل رسمها."""
        fonts = getattr(self, '_hdr_fonts', None)
        if fonts is None:
            fonts = {
                'title': tkfont.Font(family=MAIN_FONT, size=20, weight="bold"),
                'sub': tkfont.Font(family=MAIN_FONT, size=10, weight="bold"),
                'name': tkfont.Font(family=MAIN_FONT, size=15, weight="bold"),
                'line': tkfont.Font(family=MAIN_FONT, size=10, weight="bold"),
                'chip': tkfont.Font(family=MAIN_FONT, size=11, weight="bold"),
            }
            self._hdr_fonts = fonts
        return fonts

    @staticmethod
    def _clip_to(text, font, max_width):
        """نص طويل بيتقص بـ… بدل ما يزقّ باقي الهيدر بره الشاشة."""
        text = " ".join(str("—" if text in (None, "") else text).split())
        if max_width <= 12:
            return ""
        if font.measure(text) <= max_width:
            return text
        cut = text
        while cut and font.measure(cut + "…") > max_width:
            cut = cut[:-1]
        return (cut.rstrip() + "…") if cut else "…"

    @staticmethod
    def _round_rect(canvas, x1, y1, x2, y2, radius, fill):
        """مستطيل بحواف مدوّرة — CTkFrame بيطلع مكسور على الخلفيات المتدرّجة."""
        points = (
            x1 + radius, y1, x2 - radius, y1, x2, y1, x2, y1 + radius,
            x2, y2 - radius, x2, y2, x2 - radius, y2, x1 + radius, y2,
            x1, y2, x1, y2 - radius, x1, y1 + radius, x1, y1,
        )
        return canvas.create_polygon(points, smooth=True, fill=fill, outline=fill)

    @staticmethod
    def _icon_doc(canvas, x, y):
        """أيقونة ورقة: مستطيل وسطرين — مرسومة، مش إيموجي، عشان تطلع في أي بيئة."""
        canvas.create_rectangle(x, y, x + 10, y + 14, outline=HDR_ICON, width=1)
        canvas.create_line(x + 3, y + 5, x + 8, y + 5, fill=HDR_ICON)
        canvas.create_line(x + 3, y + 8, x + 8, y + 8, fill=HDR_ICON)
        canvas.create_line(x + 3, y + 11, x + 6, y + 11, fill=HDR_ICON)

    @staticmethod
    def _icon_branch(canvas, x, y):
        """أيقونة فرع: مبنى بنوافذ."""
        canvas.create_rectangle(x + 1, y + 4, x + 12, y + 14, outline=HDR_ICON, width=1)
        for row in range(2):
            for col in range(2):
                canvas.create_rectangle(x + 3 + col * 4, y + 6 + row * 4,
                                        x + 5 + col * 4, y + 8 + row * 4,
                                        outline=HDR_ICON, fill=HDR_ICON)

    def _paint_header(self):
        """بيرسم التدرّج والأشكال ويحط النصوص في مكانها — بيتنادى مع كل تغيير مقاس."""
        canvas = getattr(self, 'hdr_canvas', None)
        if canvas is None:
            return
        try:
            width = int(canvas.winfo_width())
            height = int(canvas.winfo_height())
        except Exception:
            return
        if width <= 1:
            return
        height = height if height > 1 else HEADER_H

        canvas.delete("all")

        # التدرّج: شرائح من الأفتح (شمال) للأغمق (يمين). آخر ربع مسطّح عشان
        # نصوص العنوان تقعد على لون واحد من غير أي حد باين.
        ramp_end = max(2, int(width * 0.78))
        band = max(1, int(round(ramp_end / float(GRADIENT_BANDS))))
        for x in range(0, ramp_end, band):
            canvas.create_rectangle(x, 0, x + band, height,
                                    fill=_blend(HDR_LEFT, HDR_RIGHT, x / float(ramp_end)),
                                    outline="")
        canvas.create_rectangle(ramp_end, 0, width, height, fill=HDR_RIGHT, outline="")

        # بنجرّب قصّات مختلفة للاسم والفرع لحد ما الهيدر يدخل العرض
        metrics = None
        for name_chars, branch_chars in ((26, 24), (20, 18), (16, 14), (12, 10)):
            self._build_header_labels(name_chars, branch_chars)
            metrics = self._header_metrics(width)
            if metrics['total'] <= width - 6:
                break
        if metrics is None:
            return

        right_pad = 16
        gap = 12
        cy = height // 2

        # ---- يمين: العنوان ----
        cursor = width - right_pad
        self.hdr_title_label.place(x=cursor, y=7, anchor="ne")
        self.hdr_sub_label.place(x=cursor, y=35, anchor="ne")
        cursor -= metrics['title'] + gap

        # ---- فاصل ذهبي رفيع ----
        canvas.create_rectangle(cursor, 16, cursor + 2, height - 16, fill=FIB_GOLD, outline="")
        cursor -= 2 + gap

        # ---- وسط: بلوك الموظف (أفاتار دائري بحد ذهبي + الاسم + سطر صغير) ----
        plate_w = metrics['plate']
        x2 = cursor
        x1 = x2 - plate_w
        self._round_rect(canvas, x1, 12, x2, height - 12, 12, PLATE_FILL)

        avatar_cx = x2 - 12 - 19
        canvas.create_oval(avatar_cx - 19, cy - 19, avatar_cx + 19, cy + 19,
                           fill=HDR_AVATAR, outline=FIB_GOLD)
        canvas.create_oval(avatar_cx - 6, cy - 13, avatar_cx + 6, cy - 1,
                           fill="#EAF5EF", outline="")
        canvas.create_arc(avatar_cx - 11, cy - 2, avatar_cx + 11, cy + 22,
                          start=0, extent=180, fill="#EAF5EF", outline="")

        text_right = avatar_cx - 19 - 10
        self.hdr_name_label.place(x=text_right, y=13, anchor="ne")
        self.hdr_line_label.place(x=text_right, y=33, anchor="ne")
        cursor = x1 - gap

        # ---- شمال: شرائح رقم الملف والفرع (من اليمين للشمال) ----
        for index, label in enumerate(getattr(self, 'hdr_chip_labels', [])):
            pill_w = metrics['pills'][index]
            chip_x2 = cursor
            chip_x1 = chip_x2 - pill_w
            self._round_rect(canvas, chip_x1, cy - 14, chip_x2, cy + 14, 14, CHIP_FILL)

            kind = self._header_chips[index][0]
            icon_x = chip_x2 - 12 - 15
            if kind == "doc":
                self._icon_doc(canvas, icon_x, cy - 7)
            else:
                self._icon_branch(canvas, icon_x, cy - 8)

            label.place(x=icon_x - 6, y=cy - 11, anchor="ne")
            cursor = chip_x1 - 8

    def _header_metrics(self, width):
        """
        مقاسات الهيدر من عرض النصوص الحقيقي اللي اتزرع فعلاً.

        قياس الخط قبل التشكيل بيكدب مع العربي (الحروف بتتوصّل وبتضيق/بتوسّع)،
        فبنقيس الويدجت نفسه بعد ما يترسم.
        """
        self.update_idletasks()
        title_w = max(self.hdr_title_label.winfo_reqwidth(), self.hdr_sub_label.winfo_reqwidth())
        name_w = max(self.hdr_name_label.winfo_reqwidth(), self.hdr_line_label.winfo_reqwidth())
        plate_w = 12 + name_w + 10 + 38 + 12
        pills = [label.winfo_reqwidth() + 12 + 15 + 6 + 12
                 for label in getattr(self, 'hdr_chip_labels', [])]
        gap = 12
        total = (16 + title_w + gap + 2 + gap + plate_w + gap
                 + sum(pills) + 8 * max(0, len(pills) - 1))
        return {'title': title_w, 'plate': plate_w, 'pills': pills, 'total': total}

    def _build_header_labels(self, name_chars=26, branch_chars=24):
        """
        نصوص الهيدر المتغيّرة: الاسم، السطر الصغير تحته، ونص الشرائح.

        بتتبني من جديد كل مرة (مش configure) — تحديث نص عربي على CTkLabel
        بيسيب النص القديم في بعض البيئات.
        """
        canvas = getattr(self, 'hdr_canvas', None)
        if canvas is None:
            return
        try:
            width = int(canvas.winfo_width())
        except Exception:
            width = 0
        if width <= 1:
            width = 760

        for label in getattr(self, '_hdr_dynamic_labels', []):
            try:
                label.destroy()
            except Exception:
                pass
        self._hdr_dynamic_labels = []

        fonts = self._header_fonts()

        def clipped(text, font, max_px, max_chars):
            text = " ".join(str("—" if text in (None, "") else text).split())
            if max_chars and len(text) > max_chars:
                text = text[:max_chars - 1].rstrip() + "…"
            return self._clip_to(text, font, max_px)

        # عرض الاسم محدود عشان اللوحة ماتاكلش الهيدر كله على 1080
        name_max = 178
        self.hdr_name_label = ctk.CTkLabel(
            canvas, text=clipped(getattr(self, '_header_name', '—'), fonts['name'], name_max, name_chars),
            font=(MAIN_FONT, 15, "bold"), text_color="#FFFFFF", fg_color=PLATE_FILL, height=20)
        self.hdr_line_label = ctk.CTkLabel(
            canvas, text=clipped(getattr(self, '_header_line', ''), fonts['line'], name_max, name_chars),
            font=(MAIN_FONT, 10, "bold"), text_color=HDR_SUB, fg_color=PLATE_FILL, height=14)
        self._hdr_dynamic_labels += [self.hdr_name_label, self.hdr_line_label]

        self.hdr_chip_labels = []
        for kind, text in list(getattr(self, '_header_chips', ())):
            limit = None if kind == "doc" else branch_chars
            label = ctk.CTkLabel(canvas, text=clipped(text, fonts['chip'], 190, limit),
                                 font=(MAIN_FONT, 11, "bold"), text_color="#EAF5EF",
                                 fg_color=CHIP_FILL, height=22)
            self.hdr_chip_labels.append(label)
            self._hdr_dynamic_labels.append(label)

    def _render_header_info(self, emp_data, file_no):
        """هوية الموظف (أفاتار + اسم + سطر صغير) وشرائح رقم الملف والفرع."""
        administration = emp_data.get('PADM')
        administration = administration if administration and administration != "—" else "بيانات الاستحقاقات"

        self._header_name = emp_data.get('name') or "—"
        self._header_line = administration
        self._header_chips = (("doc", f"رقم الملف: {file_no}"),
                              ("branch", f"الفرع: {emp_data.get('branch') or '—'}"))

        self._paint_header()

    def _build_field_section(self, title, fields, emp_data, m, cols):
        """
        قسم بعنوان أخضر تحته خط ذهبي، وبعده بوكسات الصفوف.

        البوكس بيوري الاسم العربي والقيمة بس — اسم العمود الإنجليزي (PAMT*)
        موجود في `entitlements_fields.py` وبيتستخدم في قراءة الداتابيز،
        ومش بيتعرض للعميل.
        """
        note_extra = 16 if m['card'] < 50 else 18

        wrapper = ctk.CTkFrame(self.basic_data_results_frame, fg_color="transparent")
        wrapper.pack(fill="x", padx=9, pady=(m['gap'], 0))

        head = ctk.CTkFrame(wrapper, fg_color="transparent", height=m['head_h'])
        head.pack(fill="x")
        head.pack_propagate(False)
        ctk.CTkLabel(head, text="", fg_color=FIB_GREEN, width=5, corner_radius=2,
                     height=max(10, m['head_h'] - 8)).pack(side="right", padx=(0, 8))
        ctk.CTkLabel(head, text=title, font=(MAIN_FONT, m['head'], "bold"),
                     text_color=FIB_GREEN, height=m['head_h']).pack(side="right")
        ctk.CTkFrame(head, fg_color=BORDER_SOFT, height=1).pack(side="left", fill="x", expand=True, padx=(14, 2))
        ctk.CTkFrame(wrapper, fg_color=FIB_GOLD, height=2, corner_radius=0).pack(fill="x", pady=(0, 4))

        grid = ctk.CTkFrame(wrapper, fg_color="transparent")
        grid.pack(fill="x")
        for i in range(cols):
            grid.grid_columnconfigure(i, weight=1, uniform="col")

        # الحقل اللي لسه من غير اسم عمود بياخد سطر صغير تحت القيمة يشرح كده،
        # وكل بوكسات القسم بتاخد نفس الارتفاع عشان الصف يفضل مستوي.
        box_height = m['card'] + (note_extra if any(col is None for _lbl, col in fields) else 0)

        extra = emp_data.get('extra') or {}
        for idx, (label, column) in enumerate(fields):
            r_idx, c_idx = divmod(idx, cols)
            actual_col = (cols - 1) - c_idx

            shadow = ctk.CTkFrame(grid, fg_color=SHADOW_SOFT, corner_radius=12, height=box_height)
            shadow.grid(row=r_idx, column=actual_col, sticky="nsew", padx=5,
                        pady=(m['row_gap'] + 2, m['row_gap']))
            shadow.grid_propagate(False)
            box = ctk.CTkFrame(grid, fg_color=CARD_BG, corner_radius=12, border_width=1,
                               border_color=BORDER_SOFT, height=box_height)
            box.grid(row=r_idx, column=actual_col, sticky="nsew", padx=5,
                     pady=(m['row_gap'], m['row_gap'] + 2))
            box.grid_propagate(False)
            box.pack_propagate(False)

            ctk.CTkLabel(box, text=label, font=(MAIN_FONT, m['label'], "bold"), text_color=TEXT_MUTED,
                         height=m['label_h']).pack(fill="x", padx=10, pady=(m['pad_top'], 0))

            if column:
                ctk.CTkLabel(box, text=extra.get(column, "—"), font=(MAIN_FONT, m['money'], "bold"),
                             text_color=TEXT_DARK, height=m['money_h']).pack(
                    fill="x", padx=10, pady=(1, m['pad_bottom']))
            else:
                # الحقل اللي من غير عمود: بنقولها بالنص بدل شرطة فاضية
                note_holder = ctk.CTkFrame(box, fg_color="transparent")
                note_holder.pack(fill="both", expand=True)
                ctk.CTkLabel(note_holder, text="اسم العمود غير معروف بعد", font=(MAIN_FONT, 9, "bold"),
                             text_color=TEXT_MUTED, height=14).pack(expand=True)

    def _starting_step(self, viewport):
        """أول خطوة في السلم على حسب المساحة المتاحة — عشان مانرسمش خمس مرات ببلاش."""
        for index, limit in enumerate((660, 560, 480, 420)):
            if viewport >= limit:
                return index
        return 4

    def _viewport_height(self):
        """
        المساحة الظاهرة فعلاً لمنطقة النتائج.

        لو الفريم اترسم خلاص، ارتفاعه هو مساحة العرض (مش ارتفاع المحتوى اللي
        جواه). ولو لسه ماترسمش، بنحسبها من النافذة ناقص اللي فوق منطقة النتائج
        (هيدر + بحث) مقاس بالبكسل مش برقم مفترض.
        """
        frame = self.basic_data_results_frame
        try:
            if frame.winfo_ismapped():
                height = int(frame.winfo_height())
                if height > 1:
                    return height
        except Exception:
            pass
        try:
            toplevel = self.winfo_toplevel()
            window_height = int(toplevel.winfo_height())
            if window_height > 1:
                chrome = int(frame.winfo_rooty()) - int(toplevel.winfo_rooty())
                if chrome > 0:
                    return max(120, window_height - chrome - 10)
                # 181 = حشو الصفحة + الهيدر + شريط البحث
                return max(120, window_height - 181)
        except Exception:
            pass
        return 519

