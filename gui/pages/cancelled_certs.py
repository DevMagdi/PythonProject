# -*- coding: utf-8 -*-
"""
شاشة الشهادات الملغاة برقم العميل — نسخة فائقة السرعة بدون تعديل قاعدة البيانات.
(In-Memory Results Caching + Branch Caching + Token Cancellation + Python Filtering + Pagination)
"""
import logging
import re
import threading
import time

import tkinter as tk
from tkinter import messagebox
import customtkinter as ctk
import pandas as pd

from gui import branch_loader
from gui import query_cap
from gui.constants import *

# الألوان بتجي من gui.constants — كانت معرّفة هنا نسخة تانية
from gui.components import DataTable
from gui.table_model import DATE, MONEY, TEXT, column
from gui.legacy_page import LegacyInquiryPage
from utils import qualified_table, strip_qualified_name


class CancelledCertsPage(LegacyInquiryPage):
    """شاشة الشهادات الملغاة برقم العميل."""
    LOAD_BRANCHES_ON_SHOW = True

    def build(self):
        parent = self

        # =========================================
        # 🎨 1. Premium Theme Colors
        # =========================================
        CANCEL_COLOR = "#DC2626"

        # كاش محلي لتسريع الاستعلامات المتكررة فوراً
        self._branch_table_cache = {}
        self._results_cache = {}
        self._name_fix_cache = {}
        self._search_token = 0
        # صلاحية كاش النتائج: أي إلغاء جديد يظهر من غير ما نقفل البرنامج
        self._cache_ttl_seconds = 300
        self._current_df = pd.DataFrame()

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
            text="استعلام الشهادات الملغاة برقم العميل",
            font=("Segoe UI", 22, "bold"),
            text_color=CARD_BG
        )
        title_lbl.pack(side="right", padx=30, pady=15)

        # =========================================
        # 🔍 2. Search Area (الفرع ورقم العميل)
        # =========================================
        search_frame = ctk.CTkFrame(
            main_container, fg_color=CARD_BG, corner_radius=15,
            border_width=1, border_color="#E2E8F0"
        )
        search_frame.pack(fill="x", padx=20, pady=20)

        search_inner = ctk.CTkFrame(search_frame, fg_color="transparent")
        search_inner.pack(side="right", fill="y", padx=20, pady=15)

        # --- زر البحث ---
        btn_search = ctk.CTkButton(
            search_inner, text="🔍 بحث", font=("Segoe UI", 15, "bold"),
            fg_color=FIB_GREEN, hover_color="#004426", text_color="white",
            width=120, height=40, corner_radius=8, command=lambda: execute_search()
        )
        btn_search.pack(side="left", padx=10)

        btn_refresh = ctk.CTkButton(
            search_inner, text="🔄 تحديث", font=("Segoe UI", 13, "bold"),
            fg_color=FIB_GOLD_DARK, hover_color="#B78F38", text_color="white",
            width=90, height=40, corner_radius=8,
            command=lambda: execute_search(force_refresh=True)
        )
        btn_refresh.pack(side="left", padx=(0, 10))

        # --- رقم العميل ---
        self.ent_canc_cust_no = ctk.CTkEntry(
            search_inner, font=("Segoe UI", 15, "bold"),
            justify="center", placeholder_text="رقم العميل...",
            width=200, height=40, border_color="#CBD5E1"
        )
        self.ent_canc_cust_no.pack(side="left", padx=10)

        ctk.CTkLabel(
            search_inner, text="رقم العميل:", font=("Segoe UI", 14, "bold"), text_color=TEXT_DARK
        ).pack(side="left", padx=(10, 2))

        # --- قائمة الفروع ---
        if hasattr(self, '_create_premium_select'):
            self.cmb_canc_branch_box, self.cmb_canc_branch = self._create_premium_select(
                search_inner,
                values=["جاري التحميل..."],
                default="جاري التحميل...",
                title="اختر الفرع"
            )
            self.cmb_canc_branch_box.pack(side="left", padx=10)
        else:
            self.cmb_canc_branch = ctk.CTkComboBox(
                search_inner, font=("Segoe UI", 14, "bold"), justify="right",
                width=250, height=40, border_color="#CBD5E1"
            )
            self.cmb_canc_branch.pack(side="left", padx=10)

        ctk.CTkLabel(
            search_inner, text="الفرع:", font=("Segoe UI", 14, "bold"), text_color=TEXT_DARK
        ).pack(side="left", padx=(10, 2))

        # تعبئة الفروع تلقائياً
        def load_branches_to_combo():
            if hasattr(self, 'branch_mapping') and self.branch_mapping:
                branches = list(self.branch_mapping.keys())
                self.cmb_canc_branch.configure(values=branches)
                self.cmb_canc_branch.set(branches[0])
            else:
                if hasattr(self, 'nuwairy_load_branches'):
                    self.nuwairy_load_branches()
                if branch_loader.retry_later(self, 500, load_branches_to_combo) is None:
                    branch_loader.offer_retry(self, self.cmb_canc_branch, load_branches_to_combo)

        load_branches_to_combo()
        self.ent_canc_cust_no.bind("<Return>", lambda event: execute_search())

        # =========================================
        # 📜 3. Results Area (كروت الشهادات)
        # =========================================
        self.canc_results_scroll = ctk.CTkScrollableFrame(main_container, fg_color="transparent")
        self.canc_results_scroll.pack(fill="both", expand=True, padx=15, pady=(0, 20))

        # دالة تنظيف الاسم مع كاش فوري
        def fix_arabic_name(raw_name):
            if pd.isna(raw_name) or not str(raw_name).strip():
                return "غير مسجل"
            raw_str = str(raw_name).strip()
            if raw_str in self._name_fix_cache:
                return self._name_fix_cache[raw_str]

            text = re.sub(r'\s+(يه|ية|ه|ة)\b', r'\1', raw_str)
            previous_text = ""
            while text != previous_text:
                previous_text = text
                text = re.sub(r'([ةىء])([\u0621-\u064A])', r'\1 \2', text)
                text = re.sub(r'([\u0621-\u064A]{2,})((?:ب|ك|ف|و)?ال[\u0621-\u064A]{2,})', r'\1 \2', text)
                for p in ['عبد', 'ابو', 'أبو', 'ام', 'أم', 'بن', 'بنت', 'ذو', 'ذي']:
                    text = re.sub(f'(?<![\u0621-\u064A])({p})(?=[\u0621-\u064A])', r'\1 ', text)
                for s in ['الدين', 'مخمد', 'الله', 'الاسلام', 'الإسلام', 'الحق']:
                    text = re.sub(f'(?<=[\u0621-\u064A])({s})(?![\u0621-\u064A])', r' \1', text)
                text = re.sub(r'\s+', ' ', text).strip()

            self._name_fix_cache[raw_str] = text
            return text

        # =========================================
        # ⚙️ 4. Search Engine Logic (بدون أي تعديل DB)
        # =========================================
        def execute_search(force_refresh=False):
            branch_name = self.cmb_canc_branch.get()
            cust_no = self.ent_canc_cust_no.get().strip()

            if not cust_no:
                messagebox.showwarning("تنبيه", "يرجى إدخال رقم العميل أولاً")
                self.ent_canc_cust_no.focus()
                return

            if not hasattr(self, 'branch_mapping') or branch_name not in self.branch_mapping:
                messagebox.showerror("خطأ", "برجاء اختيار فرع صحيح")
                return

            branch_info = self.branch_mapping[branch_name]
            if isinstance(branch_info, tuple):
                branch_code, mapped_table = branch_info
            else:
                branch_code = branch_info
                mapped_table = None

            clean_branch = str(branch_code).strip()
            clean_cust = str(cust_no).strip()
            cache_key = f"{clean_branch}_{clean_cust}"

            # رقم الطلب بياخد قبل أي حاجة — حتى لو النتيجة هتتعرض من الكاش،
            # عشان أي طلب قديم لسه شغال ما يستبدلهاش
            self._search_token += 1
            current_token = self._search_token

            cached = self._results_cache.get(cache_key)
            if cached is not None and not force_refresh:
                cached_at, cached_df = cached
                if (time.time() - cached_at) <= self._cache_ttl_seconds:
                    on_data_loaded(cached_df, current_token)
                    return

            for widget in self.canc_results_scroll.winfo_children():
                widget.destroy()

            lbl_loading = ctk.CTkLabel(
                self.canc_results_scroll, text="⚡ جاري البحث السريع عن الشهادات الملغاة...",
                font=("Segoe UI", 16, "bold"), text_color=FIB_GOLD_TEXT
            )
            lbl_loading.pack(pady=50)

            def fetch_data():
                try:
                    engine = getattr(self, '_get_db_connection', lambda: None)()
                    if not engine:
                        raise Exception(DB_UNAVAILABLE_MESSAGE)

                    # 2. جلب اسم الجدول من الكاش المحلي أو كاش التطبيق
                    target_table = mapped_table or self._branch_table_cache.get(clean_branch)
                    if not target_table and hasattr(self, "app"):
                        target_table = getattr(self.app, "branch_table_mapping", {}).get(clean_branch)

                    if not target_table:
                        branch_query = "SELECT TOP 1 TableName FROM [dbo].[TBL_Branches] WHERE BranchCode = ?"
                        branch_df = query_cap.read_sql(branch_query, engine, params=(clean_branch,))
                        if branch_df.empty:
                            raise Exception("لم يتم العثور على جدول هذا الفرع في قاعدة البيانات.")

                        target_table = branch_df.iloc[0].get('TableName')
                        if not target_table or pd.isna(target_table):
                            raise Exception("اسم الجدول (TableName) الخاص بالفرع غير معرف في قاعدة البيانات.")

                        target_table = str(target_table).strip()
                        self._branch_table_cache[clean_branch] = target_table

                    # اسم الجدول بيتحقق منه وياخد quote
                    clean_tbl = qualified_table(strip_qualified_name(target_table))

                    # 3. احتمالات الأصفار البادئة لضرب أي Index موجود
                    branch_variants = list({clean_branch, clean_branch.lstrip('0'), clean_branch.zfill(3)})
                    cust_variants = list({clean_cust, clean_cust.lstrip('0'), clean_cust.zfill(6), clean_cust.zfill(7)})

                    c_placeholders = ",".join(["?"] * len(cust_variants))
                    b_placeholders = ",".join(["?"] * len(branch_variants))

                    sql = f"""
                        SELECT CCER, CNO, CAMT, CDAT1, CNAME, CDAT10
                        FROM {clean_tbl}
                        WHERE CCLNT IN ({c_placeholders})
                          AND CBR IN ({b_placeholders})
                          AND CDAT10 IS NOT NULL
                    """
                    df = query_cap.read_sql(sql, engine, params=tuple(cust_variants + branch_variants))

                    if current_token != self._search_token:
                        return  # طلب أحدث بدأ — النتيجة دي مش هتتعرض ولا هتتكاش

                    # 4. فلترة الشهادات الملغاة في البايثون
                    if not df.empty:
                        cdat10_clean = df['CDAT10'].astype(str).str.strip().str.replace('.0', '', regex=False)
                        df = df[
                            (cdat10_clean != '') &
                            (cdat10_clean != '0') &
                            (cdat10_clean.str.lower() != 'none') &
                            (cdat10_clean.str.lower() != 'nan')
                        ]

                    # الكاش بيتكتب مع وقت القراءة، والطلب الأقدم ما بيكتبش فوق الأحدث
                    if current_token == self._search_token:
                        self._results_cache[cache_key] = (time.time(), df)

                    self.after(0, lambda d=df, t=current_token: on_data_loaded(d, t))
                except Exception as e:
                    logging.error(f"Error fetching cancelled certificates: {e}")
                    err_msg = str(e)
                    if current_token == self._search_token:
                        self.after(0, lambda: render_error(err_msg))

            threading.Thread(target=fetch_data, daemon=True).start()

        def render_error(error_msg):
            for widget in self.canc_results_scroll.winfo_children():
                widget.destroy()
            ctk.CTkLabel(
                self.canc_results_scroll, text=f"❌ حدث خطأ أثناء البحث:\n{error_msg}",
                font=("Segoe UI", 14, "bold"), text_color=ERROR_RED
            ).pack(pady=40)

        def on_data_loaded(df, token=None):
            if token is not None and token != self._search_token:
                return
            self._current_df = df
            render_page()

        def render_page():
            for widget in self.canc_results_scroll.winfo_children():
                widget.destroy()

            if self._current_df.empty:
                ctk.CTkLabel(
                    self.canc_results_scroll, text="🔍 لا توجد شهادات ملغاة لهذا العميل في هذا الفرع",
                    font=("Segoe UI", 18, "bold"), text_color=TEXT_MUTED
                ).pack(pady=60)
                return

            # قبل كده كان كل شهادة بتتبني كارت من 21 عنصر واجهة، والشاشة بتعرض
            # 30 شهادة في الصفحة الواحدة. دلوقتي كل الشهادات في جدول واحد.
            rows = []
            for _, row in self._current_df.iterrows():
                ccer_val = str(row['CCER']).replace('.0', '') if pd.notna(row['CCER']) else "غير معروف"
                cno_val = str(row['CNO']).replace('.0', '') if pd.notna(row['CNO']) else "—"

                try:
                    camt_val = float(row['CAMT']) if pd.notna(row['CAMT']) else 0.0
                except (TypeError, ValueError):
                    camt_val = 0.0

                cust_name = fix_arabic_name(row['CNAME']) if pd.notna(row['CNAME']) else "غير مسجل"
                cdat1_val = str(row['CDAT1']).split()[0] if pd.notna(row['CDAT1']) and str(row['CDAT1']).strip() else "—"
                cdat10_val = str(row['CDAT10']).split()[0] if pd.notna(row['CDAT10']) and str(row['CDAT10']).strip() else "—"

                rows.append({
                    "cert": ccer_val,
                    "client_no": cno_val,
                    "customer": cust_name,
                    "amount": camt_val,
                    "buy_date": cdat1_val,
                    "cancel_date": cdat10_val,
                })

            self.cancelled_table = DataTable(
                self.canc_results_scroll,
                [
                    column("cert", "رقم الشهادة", TEXT, 140),
                    column("client_no", "رقم العميل", TEXT, 130),
                    column("customer", "اسم العميل", TEXT, 220),
                    column("amount", "القيمة", MONEY, 140),
                    column("buy_date", "تاريخ الشراء", DATE, 130),
                    column("cancel_date", "تاريخ الإلغاء", DATE, 130),
                ],
                height=14,
                empty_text="لا توجد شهادات ملغاة لهذا العميل في هذا الفرع",
            )
            self.cancelled_table.pack(fill="x", padx=10, pady=(0, 10))
            self.cancelled_table.set_rows(rows, more=query_cap.LAST_RESULT_MORE["more"])
            self._timing_rows = len(rows)

        # الرسم متاح كـmethod عشان الاختبارات والقياس يستدعوه زي باقي الشاشات
        self._render_page = render_page
