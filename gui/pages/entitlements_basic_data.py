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
    # آخر درجة: للشاشات القصيرة (لابتوب ١٠٨٠×٦٠٠ بتكبير ١٢٥٪) — الصف الأخير
    # في «التأمينات الاجتماعية» كان بيتقطع ورا شريط المهام
    dict(card=28, label=9, label_h=11, base=10, base_h=14, money=11, money_h=16,
         pad_top=1, pad_bottom=1, head=10, head_h=15, gap=6, row_gap=1),
)

# ألوان الشاشة: أخضر البنك أساسي، وخلفية هادية، وحدود رقيقة
BORDER_SOFT = "#E4E9F0"
SHADOW_SOFT = "#EDF1F6"
PILL_BG = "#F1F5F9"

# الهيدر: شريط أخضر بتدرّج — أفتح على الشمال وأغمق على اليمين
# العنوان «الاستحقاقات» وبس — نفس اسم الشاشة في السايدبار، من غير سطر تحته
HEADER_TITLE = "الاستحقاقات"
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
        # التدرّج بس هو اللي بيتـرسم على Canvas. العنوان والاسم والشرائح ويدجت
        # حقيقية مرصوصة بـpack جوه الكانفس — مفيش place بإحداثيات محسوبة من
        # عرض الشاشة، فالنص بيظهر على أي مقاس ومن غير ما نستنى أي <Configure>.
        header = ctk.CTkFrame(main_container, fg_color=HDR_RIGHT, height=HEADER_H, corner_radius=0)
        header.pack(fill="x")
        header.pack_propagate(False)

        self.hdr_canvas = tk.Canvas(header, height=HEADER_H, bg=HDR_RIGHT,
                                    highlightthickness=0, bd=0)
        self.hdr_canvas.pack(fill="both", expand=True)
        self.hdr_canvas.bind("<Configure>", self._paint_header_gradient)

        # العنوان: «الاستحقاقات» وبس — نفس اسم الشاشة في السايدبار
        self.hdr_title_label = ctk.CTkLabel(self.hdr_canvas, text=HEADER_TITLE,
                                            font=(MAIN_FONT, 20, "bold"), text_color="#FFFFFF",
                                            fg_color=HDR_RIGHT, height=30)
        self.hdr_title_label.pack(side="right", padx=(0, 18))

        # فاصل ذهبي رفيع بين العنوان وهوية الموظف
        ctk.CTkFrame(self.hdr_canvas, fg_color=FIB_GOLD, width=2, height=34,
                     corner_radius=0).pack(side="right", padx=(0, 14))

        # لوحة الموظف: أفاتار دائري بحد ذهبي + الاسم + سطر صغير
        self.hdr_plate = ctk.CTkFrame(self.hdr_canvas, fg_color=PLATE_FILL, corner_radius=12)
        self.hdr_plate.pack(side="right", padx=(0, 14))

        self.hdr_avatar = tk.Canvas(self.hdr_plate, width=38, height=38, bg=PLATE_FILL,
                                    highlightthickness=0, bd=0)
        self.hdr_avatar.pack(side="right", padx=(10, 8), pady=4)
        self._paint_avatar(self.hdr_avatar)

        self.hdr_texts = ctk.CTkFrame(self.hdr_plate, fg_color="transparent")
        self.hdr_texts.pack(side="right", pady=4)

        # شرائح رقم الملف والفرع (بتتبني من جديد مع كل نتيجة)
        self.hdr_chips = ctk.CTkFrame(self.hdr_canvas, fg_color="transparent")
        self.hdr_chips.pack(side="left", padx=(16, 0))

        # الحالة الافتراضية قبل أي بحث
        self._header_name = "—"
        self._header_line = "بحث برقم الملف"
        self._header_chips = (("doc", "رقم الملف: —"), ("branch", "الفرع: —"))
        self.hdr_name_label = None
        self.hdr_line_label = None
        self.hdr_chip_labels = []
        self._build_header_texts()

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

        # منطقة النتائج: الفريم الخارجي ثابت، وجواه فريم محتوى. في الحالة
        # العادية المحتوى هو نفسه الفريم ده (بدون سكرول). لو المحتوى طلع أطول
        # من المساحة المتاحة بنبدّل المحتوى لـCTkScrollableFrame — سكرول
        # احتياطي بدل ما آخر صف يتقطع، والشكل العادي ما بيتغيّرش.
        self.basic_data_results_outer = ctk.CTkFrame(main_container, fg_color="transparent")
        self.basic_data_results_outer.pack(fill="both", expand=True, padx=15, pady=(0, 10))
        self.basic_data_results_frame = self.basic_data_results_outer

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
            self._reset_results_host()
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

                # لسه أطول من المساحة حتى بأصغر درجة: سكرول بدل قطع
                self._enable_results_scroll()
                clear_results()
                render(LAYOUT_STEPS[-1], cols)

            fit()

    # =========================================================
    # 🧱 قسم حقول مضغوط (اسم الحقل + اسم العمود + القيمة)
    # =========================================================
    # =========================================================
    # 🎩 الهيدر: تدرّج + هوية الموظف + شرائح رقم الملف والفرع
    # =========================================================
    def _paint_header_gradient(self, event=None):
        """
        التدرّج على خلفية الهيدر — بيتنادى مع كل تغيير مقاس.

        الرسم هنا خلفية بس: مفيش نص ولا إحداثي بيتحسب من عرض الشاشة، فلو المقاس
        لسه مش معروف (أول لحظة على ويندوز) النص بيفضل في مكانه والخلفية تفضل
        أخضر غامق سادة لحد ما المقاس يوصل.
        """
        canvas = getattr(self, 'hdr_canvas', None)
        if canvas is None:
            return
        width = int(getattr(event, 'width', 0) or 0)
        height = int(getattr(event, 'height', 0) or 0)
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
        # آخر ربع مسطّح عشان العنوان يقعد على لون واحد من غير أي حد باين
        ramp_end = max(2, int(width * 0.78))
        band = max(1, int(round(ramp_end / float(GRADIENT_BANDS))))
        for x in range(0, ramp_end, band):
            canvas.create_rectangle(x, 0, x + band, height,
                                    fill=_blend(HDR_LEFT, HDR_RIGHT, x / float(ramp_end)),
                                    outline="", tags="gradient")
        canvas.create_rectangle(ramp_end, 0, width, height, fill=HDR_RIGHT,
                                outline="", tags="gradient")
        canvas.tag_lower("gradient")

    @staticmethod
    def _paint_avatar(canvas):
        """أفاتار دائري بحد ذهبي — مرسوم، مش إيموجي."""
        canvas.delete("all")
        canvas.create_oval(0, 0, 37, 37, fill=HDR_AVATAR, outline=FIB_GOLD)
        canvas.create_oval(13, 7, 25, 19, fill="#EAF5EF", outline="")
        canvas.create_arc(6, 19, 32, 43, start=0, extent=180, fill="#EAF5EF", outline="")

    def _reset_results_host(self):
        """يرجّع منطقة النتائج لفريم عادي من غير سكرول — بيتنادى قبل أي بحث."""
        outer = getattr(self, 'basic_data_results_outer', None)
        if outer is None:
            return
        for child in outer.winfo_children():
            child.destroy()
        self.basic_data_results_frame = outer

    def _enable_results_scroll(self):
        """
        خطة احتياطية: المحتوى أطول من المساحة المتاحة (شاشة قصيرة أو تكبير
        كبير) — بنعرضه في سكرول بدل ما آخر صف يتقطع.
        """
        outer = getattr(self, 'basic_data_results_outer', None)
        if outer is None or self.basic_data_results_frame is not outer:
            return
        for child in outer.winfo_children():
            child.destroy()
        scroll = ctk.CTkScrollableFrame(outer, fg_color="transparent")
        scroll.pack(fill="both", expand=True)
        self.basic_data_results_frame = scroll

    def _header_name_budget(self):
        """أقصى عرض لاسم الموظف بالبكسل — نسبة من عرض الشاشة."""
        try:
            screen_w = int(self.winfo_screenwidth())
        except Exception:
            screen_w = 1080
        if screen_w <= 1:
            screen_w = 1080
        return max(190, min(340, int(screen_w * 0.30)))

    def _header_fonts(self):
        """خطوط الاسم بدرجات — بنقيس بيها قبل ما نختار المقاس."""
        fonts = getattr(self, '_hdr_fonts', None)
        if fonts is None:
            fonts = {size: tkfont.Font(family=MAIN_FONT, size=size, weight="bold")
                     for size in (15, 14, 13, 12)}
            self._hdr_fonts = fonts
        return fonts

    def _fit_name(self, name):
        """
        الاسم كامل من غير «…»: لو مش داخل بعرض اللوحة، بننزل بالخط درجة، وبعدين
        نعرضه على سطرين. القص ممنوع — اسم الموظف لازم يبان كله.
        """
        text = " ".join(str("—" if name in (None, "") else name).split())
        budget = self._header_name_budget()
        fonts = self._header_fonts()
        for size in (15, 14, 13, 12):
            if fonts[size].measure(text) <= budget:
                return text, size
        return self._split_name(text, fonts[12], budget), 12

    @staticmethod
    def _split_name(text, font, budget):
        """يقسم الاسم على سطرين عند أقرب مسافة بتخلي أطول سطر جوه العرض."""
        words = text.split()
        best = None
        for cut in range(1, len(words)):
            first = " ".join(words[:cut])
            second = " ".join(words[cut:])
            widest = max(font.measure(first), font.measure(second))
            if best is None or widest < best[0]:
                best = (widest, first, second)
        if best is not None and best[0] <= budget * 1.15:
            return best[1] + "\n" + best[2]
        middle = max(1, len(text) // 2)
        return text[:middle].strip() + "\n" + text[middle:].strip()

    @staticmethod
    def _clip_name(text, limit):
        """نص طويل بيتقص بـ… بدل ما اللوحة تزقّ باقي الهيدر بره الشاشة."""
        text = " ".join(str("—" if text in (None, "") else text).split())
        if limit and len(text) > limit:
            return text[:limit - 1].rstrip() + "…"
        return text

    def _build_header_texts(self):
        """
        نصوص الهيدر: الاسم والسطر الصغير والشرائح.

        بتتبني من جديد كل مرة (مش configure) — تحديث نص عربي على CTkLabel
        بيسيب النص القديم في بعض البيئات.
        """
        texts = getattr(self, 'hdr_texts', None)
        if texts is not None:
            for child in texts.winfo_children():
                child.destroy()
            name_text, name_size = self._fit_name(self._header_name)
            self.hdr_name_label = ctk.CTkLabel(
                texts, text=name_text, font=(MAIN_FONT, name_size, "bold"),
                text_color="#FFFFFF", fg_color="transparent", anchor="e", justify="right")
            self.hdr_name_label.pack(side="top", anchor="e")
            self.hdr_line_label = ctk.CTkLabel(
                texts, text=self._clip_name(self._header_line, 30),
                font=(MAIN_FONT, 10, "bold"), text_color=HDR_SUB,
                fg_color="transparent", height=14, anchor="e")
            self.hdr_line_label.pack(side="top", anchor="e")

        chips = getattr(self, 'hdr_chips', None)
        if chips is None:
            return
        for child in chips.winfo_children():
            child.destroy()
        self.hdr_chip_labels = []
        # من الشمال لليمين: الفرع ثم رقم الملف (رقم الملف أقرب للوحة الموظف)
        for kind, text in reversed(list(self._header_chips)):
            chip = ctk.CTkFrame(chips, fg_color=CHIP_FILL, corner_radius=14)
            chip.pack(side="left", padx=(0, 8))
            icon = tk.Canvas(chip, width=15, height=16, bg=CHIP_FILL,
                             highlightthickness=0, bd=0)
            icon.pack(side="left", padx=(10, 5))
            if kind == "doc":
                self._icon_doc(icon, 1, 1)
            else:
                self._icon_branch(icon, 0, 1)
            label = ctk.CTkLabel(
                chip, text=self._clip_name(text, 34 if kind == "branch" else 24),
                font=(MAIN_FONT, 11, "bold"), text_color="#EAF5EF",
                fg_color="transparent", height=22)
            label.pack(side="left", padx=(0, 12), pady=4)
            self.hdr_chip_labels.append(label)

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

    def _render_header_info(self, emp_data, file_no):
        """هوية الموظف (أفاتار + اسم + سطر صغير) وشرائح رقم الملف والفرع."""
        administration = emp_data.get('PADM')
        administration = administration if administration and administration != "—" else "بيانات الاستحقاقات"

        self._header_name = emp_data.get('name') or "—"
        self._header_line = administration
        self._header_chips = (("doc", f"رقم الملف: {file_no}"),
                              ("branch", f"الفرع: {emp_data.get('branch') or '—'}"))

        self._build_header_texts()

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

