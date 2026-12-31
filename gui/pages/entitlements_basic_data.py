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
from tkinter import filedialog, messagebox
import customtkinter as ctk
import pandas as pd

from gui import query_cap
from gui.constants import *

# الألوان بتجي من gui.constants — كانت معرّفة هنا نسخة تانية
from gui.legacy_page import LegacyInquiryPage

MAIN_FONT = "Arial"

# حدود ارتفاع بوكس الحقل: الشاشة مالهاش سكرول، فالبوكس بيصغر على الشاشات القصيرة
MIN_CARD_HEIGHT = 50
MAX_CARD_HEIGHT = 70
# تحت الحد ده البوكس يبقى ضيق على الخط العادي، فبننزل بالخط كمان مش بالارتفاع بس
COMPACT_TRIGGER_HEIGHT = 48
COMPACT_CARD_HEIGHT = 40
# 96 = عنواني القسمين + المسافات الثابتة (كارت الموظف بقى جوه الهيدر،
# وسطر التحذير بره الحساب لأنه بيظهر بس لما يكون فيه عمود ناقص،
# و`fit` بتصحح بعد القياس لو ظهر)
OVERHEAD_HEIGHT = 60

# ألوان الشاشة: أخضر البنك أساسي، وخلفية هادية، وحدود رقيقة
BORDER_SOFT = "#E4E9F0"
SHADOW_SOFT = "#EDF1F6"
PILL_BG = "#F1F5F9"


def _metrics(card_h):
    """
    مقاسات الخطوط والحشو حسب ارتفاع البوكس المتاح.

    البوكس الكبير بياخد خط أكبر للقيمة المالية، وعلى الشاشات القصيرة بننزل
    بالخط بدل ما نقصّ النص أو نستعمل سكرول.
    """
    if card_h >= 58:
        return dict(label=11, label_h=18, base=15, base_h=24, money=21, money_h=32,
                    pad_top=6, pad_bottom=6, head=16, head_h=26, gap=20, row_gap=5)
    if card_h >= 48:
        return dict(label=11, label_h=17, base=14, base_h=22, money=18, money_h=27,
                    pad_top=5, pad_bottom=4, head=15, head_h=24, gap=16, row_gap=4)
    return dict(label=10, label_h=15, base=12, base_h=18, money=15, money_h=21,
                pad_top=2, pad_bottom=2, head=13, head_h=20, gap=10, row_gap=3)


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

        # هيدر واحد: عنوان الشاشة والموظف في نفس الشريط — مفيش مساحة خضراء ميتة
        header = ctk.CTkFrame(main_container, fg_color=FIB_GREEN, height=72, corner_radius=0)
        header.pack(fill="x")
        header.pack_propagate(False)

        title_box = ctk.CTkFrame(header, fg_color="transparent")
        title_box.pack(side="right", padx=(25, 0))
        ctk.CTkLabel(title_box, text="الاستحقاقات — البيانات الأساسية للموظفين",
                     font=(MAIN_FONT, 12, "bold"), text_color="#BFDCCB", height=17).pack(anchor="e")
        self.hdr_name = ctk.CTkLabel(title_box, text="—", font=(MAIN_FONT, 21, "bold"),
                                     text_color="#FFFFFF", height=31)
        self.hdr_name.pack(anchor="e")

        ctk.CTkLabel(header, text="👤", font=(MAIN_FONT, 18), width=42, height=42, fg_color="#0B6B41",
                     corner_radius=21, text_color="#FFFFFF").pack(side="right", padx=(20, 20))

        self.hdr_file = ctk.CTkLabel(header, text="رقم الملف  —", font=(MAIN_FONT, 13, "bold"),
                                     text_color="#FFFFFF", fg_color="#0B6B41", corner_radius=8, height=32)
        self.hdr_file.pack(side="left", padx=(0, 8), ipadx=14)
        self.hdr_branch = ctk.CTkLabel(header, text="الفرع  —", font=(MAIN_FONT, 13, "bold"),
                                       text_color="#FFFFFF", fg_color="#0B6B41", corner_radius=8, height=32)
        self.hdr_branch.pack(side="left", padx=(25, 12), ipadx=14)

        ctk.CTkFrame(main_container, fg_color=FIB_GOLD, height=3, corner_radius=0).pack(fill="x")

        # =========================================
        # 🔍 منطقة البحث
        # =========================================
        search_frame = ctk.CTkFrame(main_container, fg_color=CARD_BG, corner_radius=12, border_width=1,
                                    border_color="#E2E8F0")
        search_frame.pack(fill="x", padx=15, pady=(8, 6))

        search_inner = ctk.CTkFrame(search_frame, fg_color="transparent")
        search_inner.pack(side="right", fill="y", padx=15, pady=6)

        btn_clear = ctk.CTkButton(search_inner, text="🧹 مسح", font=(MAIN_FONT, 13, "bold"), fg_color="#64748B",
                                  hover_color="#475569", width=80, height=36, corner_radius=6,
                                  command=lambda: clear_search())
        btn_clear.pack(side="left", padx=(8, 12))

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

        def clear_search():
            self.ent_basic_data_file_no.delete(0, 'end')
            clear_results()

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
                        extra_values[column] = entitlements_fields.amount_text(row.get(column))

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

            def render(card_h, compact=False):
                """
                رسم منطقة النتائج: كارت الموظف، شبكة البيانات الأساسية، وقسمَي المرتب والتأمينات.

                الشكل واحد في كل المقاسات — اللي بيتغيّر هو مقاسات الخط والحشو
                حسب المساحة المتاحة، عشان كله يفضل ظاهر من غير سكرول.
                """
                m = _metrics(card_h)

                def shadowed_box(parent, height, row, column, padx, pady):
                    """بوكس أبيض بحدود رقيقة وفوقه ظل خفيف (فريم أغمق بفرق بكسلين لتحت)."""
                    shadow = ctk.CTkFrame(parent, fg_color=SHADOW_SOFT, corner_radius=12, height=height)
                    shadow.grid(row=row, column=column, sticky="nsew",
                                padx=(padx, padx), pady=(pady + 2, pady))
                    shadow.grid_propagate(False)
                    box = ctk.CTkFrame(parent, fg_color=CARD_BG, corner_radius=12, border_width=1,
                                       border_color=BORDER_SOFT, height=height)
                    box.grid(row=row, column=column, sticky="nsew", padx=padx, pady=(pady, pady + 2))
                    box.grid_propagate(False)
                    box.pack_propagate(False)
                    return box

                # بيانات الموظف بقت في الهيدر فوق — بنحدّثها هنا
                try:
                    self.hdr_name.configure(text=str(emp_data.get('name') or "—"))
                    self.hdr_file.configure(text=f"رقم الملف  {file_no}")
                    self.hdr_branch.configure(text=f"الفرع  {emp_data.get('branch') or '—'}")
                except Exception:
                    pass

                # ==================== شبكة البيانات الأساسية (4 صفوف × 4 أعمدة) ====================
                grid_container = ctk.CTkFrame(self.basic_data_results_frame, fg_color="transparent")
                grid_container.pack(fill="x", padx=9, pady=(m['gap'] - 4, 0))

                for i in range(4):
                    grid_container.grid_columnconfigure(i, weight=1, uniform="col")

                fields_layout = [
                    [("الإدارة", emp_data['PADM']), ("مستوى وظيفي جديد", emp_data['PJOB']),
                     ("كود الوظيفة", emp_data['PCOD']), ("رقم الحساب", emp_data['PCLNT'])],
                    [("تاريخ الميلاد", emp_data['PDATMM']), ("ت. التعيين - هجري", emp_data['PDATH']),
                     ("الحالة الاجتماعية", emp_data['PCOD1']), ("المدة الاعتبارية", emp_data['PDAY'])],
                    [("المؤهل الدراسي 1", emp_data['PBAH1']), ("سنة الحصول عليه", emp_data['PDAT1']),
                     ("المؤهل الدراسي 2", emp_data['PBAH2']), ("سنة الحصول عليه", emp_data['PDAT2'])],
                    [("ت. اشتراك ن/خ - م", emp_data['PDATM1']), ("كود اشتراك ن/خ", emp_data['PCOD2']),
                     ("كود اشتراك نقابة", emp_data['PCOD3']), ("كود استثناء حد/ق", emp_data['PCOD4'])]
                ]

                for r_idx, row_data in enumerate(fields_layout):
                    for c_idx, (title, val) in enumerate(row_data):
                        actual_col = 3 - c_idx  # ترتيب من اليمين لليسار
                        box = shadowed_box(grid_container, card_h, r_idx, actual_col, 5, m['row_gap'])

                        inner_box = ctk.CTkFrame(box, fg_color="transparent")
                        inner_box.pack(expand=True, fill="x", padx=10)
                        ctk.CTkLabel(inner_box, text=title, font=(MAIN_FONT, m['label'], "bold"),
                                     text_color=TEXT_MUTED, height=m['label_h']).pack()
                        ctk.CTkLabel(inner_box, text=val, font=(MAIN_FONT, m['base'], "bold"),
                                     text_color=TEXT_DARK, height=m['base_h']).pack()

                # ============ الابدالات و المرتب + التأمينات الاجتماعية ============
                # بالاسم العربي بس — اسم العمود الإنجليزي فاضل في entitlements_fields.py
                for section_title, section_fields in entitlements_fields.sections():
                    self._build_field_section(section_title, section_fields, emp_data, card_h, m)

                # عمود مطلوب مش موجود في الجدول: نقولها بصراحة بدل ما نعرض شرطة ونسكت
                if emp_data.get('missing_columns'):
                    ctk.CTkLabel(
                        self.basic_data_results_frame,
                        text="أعمدة مش موجودة في جدول الاستحقاقات: " + "، ".join(emp_data['missing_columns']),
                        font=(MAIN_FONT, 10, "bold"), text_color=COLOR_WARNING,
                    ).pack(pady=(2, 0))

            def fit():
                """
                يرسم مرة واحدة، ويقيس، ولو المحتوى طالع عن مساحة العرض يصغّر البوكسات مرة واحدة بس.

                المساحة اللي بنقيس عليها هي المساحة الظاهرة فعلاً لمنطقة النتائج
                (viewport)، والمحتوى المطلوب هو ارتفاع المحتوى الطبيعي
                (`winfo_reqheight`) — مش مواضع الولاد. الفرق مهم: الـpack بيضغط
                آخر صف بدل ما يسيب المحتوى يخرج، فقياس المواضع بيقول «كله تمام»
                والصف بيتقص من غير ما حد يحس.
                """
                card_h = self._card_height()
                clear_results()
                render(card_h)

                try:
                    self.update_idletasks()
                    frame = self.basic_data_results_frame
                    viewport = int(frame.winfo_height())
                    needed = int(frame.winfo_reqheight())
                except Exception:
                    return
                if viewport <= 1 or needed <= viewport + 2:
                    return

                deficit = needed - viewport
                rows = max(1, self._box_row_count())
                target = card_h - (-(-deficit // rows)) - 1
                # الخط العادي محتاج بوكس 42 على الأقل؛ تحته بننزل بالخط كمان
                compact = target < COMPACT_TRIGGER_HEIGHT
                target = max(COMPACT_CARD_HEIGHT if compact else COMPACT_TRIGGER_HEIGHT, target)
                if target >= card_h:
                    return
                clear_results()
                render(target, compact=compact)


            fit()

    # =========================================================
    # 🧱 قسم حقول مضغوط (اسم الحقل + اسم العمود + القيمة)
    # =========================================================
    def _build_field_section(self, title, fields, emp_data, card_h, metrics=None):
        """
        قسم بعنوان أخضر تحته خط ذهبي، وبعده بوكسات 4 في الصف.

        البوكس بيوري الاسم العربي والقيمة بس — اسم العمود الإنجليزي (PAMT*)
        موجود في `entitlements_fields.py` وبيتستخدم في قراءة الداتابيز،
        ومش بيتعرض للعميل.
        """
        m = metrics or _metrics(card_h)
        # سطر «اسم العمود غير معروف بعد» محتاج مساحة زيادة جوه البوكس
        note_extra = 16 if card_h < 56 else 18

        wrapper = ctk.CTkFrame(self.basic_data_results_frame, fg_color="transparent")
        wrapper.pack(fill="x", padx=9, pady=(m['gap'], 0))

        head = ctk.CTkFrame(wrapper, fg_color="transparent", height=m['head_h'])
        head.pack(fill="x")
        head.pack_propagate(False)
        ctk.CTkLabel(head, text="", fg_color=FIB_GREEN, width=5, corner_radius=2,
                     height=m['head_h'] - 6).pack(side="right", padx=(0, 10))
        ctk.CTkLabel(head, text=title, font=(MAIN_FONT, m['head'], "bold"),
                     text_color=FIB_GREEN, height=m['head_h']).pack(side="right")
        ctk.CTkFrame(head, fg_color=BORDER_SOFT, height=1).pack(side="left", fill="x", expand=True, padx=(16, 2))
        ctk.CTkFrame(wrapper, fg_color=FIB_GOLD, height=3, corner_radius=0).pack(fill="x", pady=(0, 7))

        grid = ctk.CTkFrame(wrapper, fg_color="transparent")
        grid.pack(fill="x")
        for i in range(4):
            grid.grid_columnconfigure(i, weight=1, uniform="col")

        # الحقل اللي لسه من غير اسم عمود بياخد سطر صغير تحت القيمة يشرح كده،
        # وكل بوكسات القسم بتاخد نفس الارتفاع عشان الصف يفضل مستوي.
        box_height = card_h + (note_extra if any(col is None for _lbl, col in fields) else 0)

        extra = emp_data.get('extra') or {}
        for idx, (label, column) in enumerate(fields):
            r_idx, c_idx = divmod(idx, 4)
            actual_col = 3 - c_idx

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
                         height=m['label_h']).pack(fill="x", padx=12, pady=(m['pad_top'], 0))

            if column:
                ctk.CTkLabel(box, text=extra.get(column, "—"), font=(MAIN_FONT, m['money'], "bold"),
                             text_color=TEXT_DARK, height=m['money_h']).pack(
                    fill="x", padx=12, pady=(1, m['pad_bottom']))
            else:
                # الحقل اللي من غير عمود: بنقولها بالنص بدل شرطة فاضية،
                # عشان العميل ما يشوفش خانة فاضية من غير تفسير
                note_holder = ctk.CTkFrame(box, fg_color="transparent")
                note_holder.pack(fill="both", expand=True)
                ctk.CTkLabel(note_holder, text="اسم العمود غير معروف بعد", font=(MAIN_FONT, 10, "bold"),
                             text_color=TEXT_MUTED, height=16).pack(expand=True)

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

    def _box_row_count(self):
        """عدد صفوف البوكسات اللي بيكبر ويصغر معاها ارتفاع البوكس (4 + صفوف الأقسام)."""
        try:
            rows = 4
            for _title, fields in entitlements_fields.sections():
                rows += -(-len(fields) // 4)
            return max(1, rows)
        except Exception:
            return 8

    def _card_height(self):
        """
        ارتفاع البوكس على حسب المساحة الظاهرة.

        الشاشة فيها صفوف بوكسات + عنوانين أقسام تحت الهيدر والبحث وكارت
        الموظف، والمطلوب كله يبان من غير سكرول — فالبوكس بيصغر على الشاشات
        القصيرة ويفضل مريح على الطويلة. الرقم ده نقطة بداية بس؛ `fit` بيقيس
        بعد الرسم ويصححه لو لزم.
        """
        available = self._viewport_height()
        rows = self._box_row_count()
        # 8px لكل صف = المسافة بين البوكسات، والباقي بيتقسم على ارتفاع البوكس
        usable = available - OVERHEAD_HEIGHT - (8 * rows)
        return max(MIN_CARD_HEIGHT, min(MAX_CARD_HEIGHT, int(usable / rows)))
