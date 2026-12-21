# -*- coding: utf-8 -*-
"""
شاشة الاستفسار عن تعليمات عميل — نسخة فائقة السرعة (Index-Optimized + Pagination).
"""
import logging
import re
import threading
import time

import tkinter as tk
from tkinter import messagebox
import customtkinter as ctk
import pandas as pd
from sqlalchemy import text

import database
import statement_balance

from gui import branch_loader
from gui import query_cap
from gui.constants import *

# الألوان بتجي من gui.constants — كانت معرّفة هنا نسخة تانية
from gui.components import DataTable
from gui.table_model import DATE, TEXT, column
from gui.legacy_page import LegacyInquiryPage


# ألوان كود الإلغاء على صف الجدول (ttk بيلوّن الصف كله، مش خلية واحدة)
STATUS_STYLE_NAMES = {"الحالة: 1": "cancelled", "الحالة: 0": "active"}
STATUS_ROW_STYLES = {
    "cancelled": {"foreground": "#DC2626"},
    "active": {"foreground": "#005C34"},
}


def status_row_style(row):
    return STATUS_STYLE_NAMES.get(row.get("status"))


class InstructionsPage(LegacyInquiryPage):
    """شاشة الاستفسار عن تعليمات عميل."""
    LOAD_BRANCHES_ON_SHOW = True

    def build(self):
        parent = self

        # =========================================
        # 🎨 1. Premium Theme Colors
        # =========================================

        self._current_df = pd.DataFrame()
        self._client_name = statement_balance.CLIENT_UNKNOWN
        self._client_name_label = None
        self._search_key = None
        self._cust_no = ""
        self._branch_name = ""

        # حاوية الشاشة الرئيسية
        main_container = ctk.CTkFrame(parent, fg_color=BG_MAIN)
        main_container.pack(fill="both", expand=True)

        # الهيدر العلوي
        header = ctk.CTkFrame(main_container, fg_color=FIB_GREEN, height=65, corner_radius=0)
        header.pack(fill="x")
        header.pack_propagate(False)

        ctk.CTkFrame(main_container, fg_color=FIB_GOLD, height=4, corner_radius=0).pack(fill="x")

        title_lbl = ctk.CTkLabel(
            header,
            text="الاستفسار عن تعليمات عميل 📜",
            font=("Segoe UI", 22, "bold"),
            text_color=CARD_BG
        )
        title_lbl.pack(side="right", padx=30, pady=15)

        # =========================================
        # 🔍 2. Search Area (الفرع ورقم العميل)
        # =========================================
        search_frame = ctk.CTkFrame(
            main_container,
            fg_color=CARD_BG,
            corner_radius=15,
            border_width=1,
            border_color="#E2E8F0"
        )
        search_frame.pack(fill="x", padx=20, pady=15)

        search_inner = ctk.CTkFrame(search_frame, fg_color="transparent")
        search_inner.pack(side="right", fill="y", padx=20, pady=15)

        # --- زر مسح البيانات ---
        btn_clear = ctk.CTkButton(
            search_inner,
            text="🧹 مسح",
            font=("Segoe UI", 14, "bold"),
            fg_color="#64748B",
            hover_color="#475569",
            text_color="white",
            width=90,
            height=40,
            corner_radius=8,
            command=lambda: clear_search()
        )
        btn_clear.pack(side="left", padx=(5, 10))

        # --- زر البحث ---
        btn_search = ctk.CTkButton(
            search_inner,
            text="🔍 بحث",
            font=("Segoe UI", 15, "bold"),
            fg_color=FIB_GREEN,
            hover_color="#004426",
            text_color="white",
            width=110,
            height=40,
            corner_radius=8,
            command=lambda: execute_search()
        )
        btn_search.pack(side="left", padx=5)

        # --- رقم العميل ---
        self.ent_instructions_cust_no = ctk.CTkEntry(
            search_inner,
            font=("Segoe UI", 15, "bold"),
            justify="center",
            placeholder_text="رقم العميل...",
            width=180,
            height=40,
            border_color="#CBD5E1"
        )
        self.ent_instructions_cust_no.pack(side="left", padx=10)

        ctk.CTkLabel(
            search_inner,
            text="رقم العميل:",
            font=("Segoe UI", 14, "bold"),
            text_color=TEXT_DARK
        ).pack(side="left", padx=(10, 2))

        # --- قائمة الفروع ---
        if hasattr(self, '_create_premium_select'):
            self.cmb_instructions_branch_box, self.cmb_instructions_branch = self._create_premium_select(
                search_inner,
                values=["جاري التحميل..."],
                default="جاري التحميل...",
                title="اختر الفرع"
            )
            self.cmb_instructions_branch_box.pack(side="left", padx=10)
        else:
            self.cmb_instructions_branch = ctk.CTkComboBox(
                search_inner,
                font=("Segoe UI", 14, "bold"),
                justify="right",
                width=230,
                height=40,
                border_color="#CBD5E1"
            )
            self.cmb_instructions_branch.pack(side="left", padx=10)

        ctk.CTkLabel(
            search_inner,
            text="الفرع:",
            font=("Segoe UI", 14, "bold"),
            text_color=TEXT_DARK
        ).pack(side="left", padx=(10, 2))

        # تعبئة الفروع تلقائياً
        def load_branches_to_combo():
            if hasattr(self, 'branch_mapping') and self.branch_mapping:
                branches = list(self.branch_mapping.keys())
                self.cmb_instructions_branch.configure(values=branches)
                self.cmb_instructions_branch.set(branches[0])
            else:
                if hasattr(self, 'nuwairy_load_branches'):
                    self.nuwairy_load_branches()
                if branch_loader.retry_later(self, 500, load_branches_to_combo) is None:
                    branch_loader.offer_retry(self, self.cmb_instructions_branch, load_branches_to_combo)

        load_branches_to_combo()

        # ربط زر الـ Enter بالبحث
        self.ent_instructions_cust_no.bind("<Return>", lambda event: execute_search())

        # =========================================
        # 📜 3. Results Area (كروت التعليمات)
        # =========================================
        self.instructions_results_scroll = ctk.CTkScrollableFrame(main_container, fg_color="transparent")
        self.instructions_results_scroll.pack(fill="both", expand=True, padx=15, pady=(0, 20))

        # --- دالة تنسيق التاريخ ---
        def format_date_str(raw_date):
            if pd.isna(raw_date) or not str(raw_date).strip():
                return "—"
            d_str = str(raw_date).split()[0].split('.')[0].strip()
            if len(d_str) == 8 and d_str.isdigit():
                return f"{d_str[:4]}-{d_str[4:6]}-{d_str[6:]}"
            return d_str

        def clear_search():
            self.ent_instructions_cust_no.delete(0, 'end')
            self._current_df = pd.DataFrame()
            self._search_key = None
            for widget in self.instructions_results_scroll.winfo_children():
                widget.destroy()

        # =========================================
        # ⚙️ 4. Search Engine Logic (فائق السرعة)
        # =========================================
        def execute_search():
            branch_name = self.cmb_instructions_branch.get().strip()
            cust_no = self.ent_instructions_cust_no.get().strip()

            if not cust_no:
                messagebox.showwarning("تنبيه", "يرجى إدخال رقم العميل أولاً")
                self.ent_instructions_cust_no.focus()
                return

            if not hasattr(self, 'branch_mapping') or branch_name not in self.branch_mapping:
                messagebox.showerror("خطأ", "برجاء اختيار فرع صحيح")
                return

            branch_info = self.branch_mapping[branch_name]
            branch_code = branch_info[0] if isinstance(branch_info, (tuple, list)) else branch_info

            for widget in self.instructions_results_scroll.winfo_children():
                widget.destroy()

            lbl_loading = ctk.CTkLabel(
                self.instructions_results_scroll,
                text="⚡ جاري البحث السريع عن تعليمات العميل...",
                font=("Segoe UI", 16, "bold"),
                text_color=FIB_GOLD_TEXT
            )
            lbl_loading.pack(pady=50)

            # مفتاح البحث الحالي: الاسم اللي بيرجع متأخر بيتعرض بس لو البحث لسه
            # هو هو (نفس العميل ونفس الفرع).
            self._search_key = (cust_no, branch_name)

            def fetch_client_name(engine, target_table, clean_cust, clean_branch,
                                  cust_variants, branch_variants):
                """
                اسم العميل من المسار المشترك — بميزانية مهلة الاسم كلها.

                الشاشة كانت بتقرا الاسم على مهلة التطبيق العامة (8 ثواني)،
                وقراءة الملغاة (EBBR + EBCLNT) مسح على جدول حركات كبير زي
                TBL_cairo: الثمانية ثواني بتخلص قبل ما الصف يتلقى، فالموظف
                بيشوف «مهلة الاستعلام» حتى لو الاسم موجود. هنا القراءة على
                اتصال لوحدها بمهلة الاسم (DB_HEADER_QUERY_TIMEOUT، 20 ثانية
                افتراضيًا)، والميزانية واحدة للخطوات التلاتة كلها عشان الشاشة
                ما تستناش 3 × 20.
                """
                started = time.monotonic()

                def read_named(sql_text, params):
                    left = statement_balance.remaining_budget(
                        started, database.HEADER_QUERY_TIMEOUT_SECONDS)
                    with engine.connect() as conn:
                        with database.query_timeout(conn, left):
                            return query_cap.read_sql(text(sql_text), conn, params=params)

                def note_timeout(step):
                    """
                    مهلة الاسم بتتكتب في سجل الخطوات بتاع البرنامج.

                    سجل بايثون العادي مش مربوط بملف في البرنامج ده، فالرسالة
                    اللي في السجل لازم تروح لسجل الخطوات (اللي بيتكتب في
                    الداتابيز باسم مستخدم السيتركس) عشان حد يلاقيها بعدين.
                    """
                    step_logger = getattr(getattr(self, "app", None), "sys_logger", None)
                    if step_logger is None:
                        return
                    try:
                        step_logger.log(
                            "⚠️ مهلة في قراءة اسم العميل — الخطوة: "
                            + statement_balance.HEADER_STEP_NAMES.get(step, str(step)),
                            "WARNING",
                        )
                    except Exception:
                        pass

                table = (str(target_table).strip()
                         if target_table is not None and pd.notna(target_table) else None)
                try:
                    return statement_balance.client_display_name(
                        read_named,
                        table,
                        clean_cust,
                        clean_branch,
                        fix=self.fix_arabic_name,
                        client_variants=cust_variants,
                        branch_variants=branch_variants,
                        on_timeout=note_timeout,
                    )
                except Exception as cl_err:
                    logging.warning(f"Could not fetch client name: {cl_err}")
                    return statement_balance.CLIENT_UNKNOWN

            def fetch_data():
                try:
                    engine = getattr(self, '_get_db_connection', lambda: None)()
                    if not engine:
                        raise Exception(DB_UNAVAILABLE_MESSAGE)

                    clean_branch = str(branch_code).strip()
                    clean_cust = str(cust_no).strip()

                    # توليد احتمالات الأصفار البادئة في بايثون لضرب الـ Index مباشرة بدون دوال ثقيلة في SQL
                    branch_variants = list({clean_branch, clean_branch.lstrip('0'), clean_branch.zfill(3)})
                    cust_variants = list({clean_cust, clean_cust.lstrip('0'), clean_cust.zfill(6), clean_cust.zfill(7)})

                    # 1. جلب اسم الجدول الخاص بالفرع (من الكاش أولاً لتوفير استعلام)
                    target_table = getattr(self, "branch_table_mapping", {}).get(clean_branch)
                    if not target_table and hasattr(self, 'app'):
                        target_table = getattr(self.app, "branch_table_mapping", {}).get(clean_branch)

                    if not target_table:
                        branch_query = "SELECT TOP 1 TableName FROM [dbo].[TBL_Branches] WHERE BranchCode = ?"
                        branch_df = query_cap.read_sql(branch_query, engine, params=(clean_branch,))
                        if not branch_df.empty and pd.notna(branch_df.iloc[0]['TableName']):
                            target_table = str(branch_df.iloc[0]['TableName']).strip()

                    # 2. تعليمات العميل الأول (استعلام مفهرس، بيرجع فورًا):
                    # الشاشة بقت بترسم الجدول قبل ما تستنى اسم العميل، والاسم
                    # بيملا مكانه لما يرجع. قبل كده اسم العميل كان بيتبعت قبل
                    # الاستعلام ده، فخطوة بطيئة واحدة كانت بتمسك الشاشة كلها.
                    c_placeholders = ",".join(["?"] * len(cust_variants))
                    b_placeholders = ",".join(["?"] * len(branch_variants))

                    sql = f"""
                        SELECT tmm, tnm1, tnm2, tdat, tmh
                        FROM [dbo].[tbl_instructionsBankAccounts]
                        WHERE tclnt IN ({c_placeholders})
                          AND tbr IN ({b_placeholders})
                    """
                    df = query_cap.read_sql(sql, engine, params=tuple(cust_variants + branch_variants))

                    self.after(0, lambda: on_data_loaded(df, statement_balance.CLIENT_FETCHING,
                                                        clean_cust, branch_name))

                    # 3. اسم العميل من المسار المشترك اللي كل الشاشات بتستخدمه:
                    # البيانات الأساسية المركزية بالفرع ورقم العميل، بعدين جدول
                    # الفرع، بعدين الملغاة (والاسم الجاي من الملغاة بياخد
                    # «(حساب ملغي)»).
                    # كان هنا استعلام على جدول الفرع لوحده بـBCLNT من غير
                    # الفرع، فعميل موجود في البيانات الأساسية كان بيطلع
                    # «غير مسجل» (باج 20 ديسمبر). احتمالات الأصفار اللي الشاشة
                    # بتبنيها بتتبعت زي ما هي، فالمفتاح بيفضل بنفس شكله في
                    # البيانات.
                    #
                    # الاسم بيتقرا مهما كانت نتيجة التعليمات: العميل اللي ملهوش
                    # تعليمات لسه ليه اسم، والشاشة بتعرضه وتحته سطر «لا توجد
                    # تعليمات». القراءة لسه في الخلفية على مهلة الاسم، فالسطر
                    # الفاضي بيظهر على طول والاسم بيملا مكانه لما يوصل.
                    fetched_client_name = fetch_client_name(
                        engine, target_table, clean_cust, clean_branch,
                        cust_variants, branch_variants,
                    )
                    self.after(0, lambda: on_name_loaded(fetched_client_name, clean_cust, branch_name))
                except Exception as e:
                    logging.error(f"Error fetching instructions: {e}")
                    err_msg = str(e)
                    self.after(0, lambda: render_error(err_msg))

            threading.Thread(target=fetch_data, daemon=True).start()

        def render_error(error_msg):
            for widget in self.instructions_results_scroll.winfo_children():
                widget.destroy()
            ctk.CTkLabel(
                self.instructions_results_scroll,
                text=f"❌ حدث خطأ أثناء البحث:\n{error_msg}",
                font=("Segoe UI", 14, "bold"),
                text_color=ERROR_RED
            ).pack(pady=40)

        def on_data_loaded(df, client_name, cust_no, branch_name):
            self._current_df = df
            # الاسم جاي جاهز من client_display_name (اللي بيصلّحه بنفس
            # fix_arabic_name)، فمفيش تصليح تاني هنا عشان مايتصلحش مرتين.
            self._client_name = client_name
            self._cust_no = cust_no
            self._branch_name = branch_name
            render_page()

        def on_name_loaded(client_name, cust_no, branch_name):
            """الاسم وصل بعد ما الجدول اترسم: بيتحط مكانه لو البحث لسه هو هو."""
            if self._search_key != (cust_no, branch_name):
                return          # الموظف غيّر البحث: النتيجة دي بقت قديمة
            self._client_name = client_name
            label = getattr(self, "_client_name_label", None)
            if label is None:
                return
            try:
                label.configure(text=f"👤 اسم العميل: {client_name}")
            except Exception:
                pass

        def render_page():
            self._client_name_label = None
            for widget in self.instructions_results_scroll.winfo_children():
                widget.destroy()

            total_records = len(self._current_df)

            # =========================================
            # 👤 1. كارت بيانات العميل
            # =========================================
            client_header_card = ctk.CTkFrame(
                self.instructions_results_scroll,
                fg_color=CARD_BG,
                corner_radius=12,
                border_width=1,
                border_color="#CBD5E1"
            )
            client_header_card.pack(fill="x", padx=10, pady=(5, 12))

            client_inner = ctk.CTkFrame(client_header_card, fg_color="transparent")
            client_inner.pack(fill="x", padx=20, pady=12)

            # اللابل محفوظ عشان الاسم اللي بيرجع بعد الرسم يتحدث مكانه من غير
            # ما الصفحة كلها تترسم تاني.
            self._client_name_label = ctk.CTkLabel(
                client_inner,
                text=f"👤 اسم العميل: {self._client_name}",
                font=("Segoe UI", 16, "bold"),
                text_color=FIB_GREEN
            )
            self._client_name_label.pack(side="right")

            ctk.CTkLabel(
                client_inner,
                text=f"الفرع: {self._branch_name} | رقم العميل: {self._cust_no} | الإجمالي: {total_records}",
                font=("Segoe UI", 13, "bold"),
                text_color=TEXT_MUTED,
                fg_color=BOX_BG,
                corner_radius=6
            ).pack(side="left", ipadx=10, ipady=3)

            # مفيش تعليمات: الكارت بيفضل معروض بالاسم، وتحته السطر ده — بدل ما
            # الشاشة كانت بتشيل الكارت كله وتسيب السطر لوحده، فاسم العميل
            # ماكانش بيظهر خالص لو ملهوش تعليمات في الفرع.
            if self._current_df.empty:
                ctk.CTkLabel(
                    self.instructions_results_scroll,
                    text="🔍 لا توجد تعليمات مسجلة لهذا العميل في هذا الفرع",
                    font=("Segoe UI", 18, "bold"),
                    text_color=TEXT_MUTED
                ).pack(pady=40)
                self._timing_rows = 0
                return

            # =========================================
            # 📑 2. جدول التعليمات (بدل كارت لكل تعليمات)
            # =========================================
            rows = []
            for _, row in self._current_df.iterrows():
                instruction_serial = str(row['tmm']).replace('.0', '') if pd.notna(row['tmm']) else "—"
                text1 = str(row['tnm1']).strip() if pd.notna(row['tnm1']) else ""
                text2 = str(row['tnm2']).strip() if pd.notna(row['tnm2']) else ""
                trans_date = format_date_str(row['tdat'])

                tmh_val = str(row['tmh']).replace('.0', '').strip() if pd.notna(row['tmh']) else ""
                # الكود نفسه بيفضل ظاهر زي ما كان على الكارت
                if tmh_val == '1':
                    status_text = "الحالة: 1"
                elif tmh_val == '0':
                    status_text = "الحالة: 0"
                else:
                    status_text = f"غير محدد ({tmh_val})" if tmh_val else "غير محدد"

                instruction_text = " ".join(part for part in (text1, text2) if part)

                rows.append({
                    "serial": instruction_serial,
                    "status": status_text,
                    "text": instruction_text,
                    "date": trans_date,
                })

            self.instructions_table = DataTable(
                self.instructions_results_scroll,
                [
                    column("serial", "مسلسل التعليمات", TEXT, 140),
                    column("status", "كود الإلغاء", TEXT, 130),
                    column("text", "التعليمات", TEXT, 420),
                    column("date", "تاريخ الحركة", DATE, 130),
                ],
                height=14,
                empty_text="لا توجد تعليمات مسجلة لهذا العميل في هذا الفرع",
                row_style=status_row_style,
                row_styles=STATUS_ROW_STYLES,
            )
            self.instructions_table.pack(fill="x", padx=10, pady=(0, 10))
            self.instructions_table.set_rows(rows, more=query_cap.LAST_RESULT_MORE["more"])
            self._timing_rows = len(rows)

        # الرسم متاح كـmethod عشان الاختبارات والقياس يستدعوه زي باقي الشاشات
        self._render_page = render_page
