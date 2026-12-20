# -*- coding: utf-8 -*-
"""
شاشة الاستفسار عن التوكيلات برقم العميل — نسخة فائقة السرعة (Index-Optimized + Pagination).
"""

import logging

import customtkinter as ctk
import pandas as pd
from sqlalchemy import text
from tkinter import messagebox

import statement_balance
from gui import query_cap
from gui.base_inquiry_page import BaseInquiryPage
from gui.components import DataTable
from gui.table_model import DATE, TEXT, column
from gui.constants import CARD_BG, BOX_BG, TEXT_MUTED, FIB_GREEN, DB_UNAVAILABLE_MESSAGE


# ألوان حالة التوكيل على صف الجدول (ttk بيلوّن الصف كله، مش خلية واحدة)
STATUS_STYLE_NAMES = {"ملغي 🛑": "cancelled", "ساري ✅": "active"}
STATUS_ROW_STYLES = {
    "cancelled": {"foreground": "#DC2626"},
    "active": {"foreground": "#005C34"},
}


def status_row_style(row):
    return STATUS_STYLE_NAMES.get(row.get("status"))


class MandatesPage(BaseInquiryPage):
    TITLE = "الاستفسار عن التوكيلات برقم العميل"
    SEARCH_PLACEHOLDER = "رقم العميل..."
    SEARCH_LABEL = "رقم العميل:"
    EMPTY_MESSAGE = "🔍 لا توجد توكيلات مسجلة لهذا العميل في هذا الفرع"
    LOADING_TEXT = "⚡ جاري البحث السريع عن التوكيلات..."

    def build(self):
        # أسماء توافقية مع الكود القديم
        self.ent_mandates_cust_no = self.search_entry
        self.cmb_mandates_branch = self.branch_combo
        self.mandates_results_scroll = self.results_scroll

        self._current_df = pd.DataFrame()
        self._client_name = "غير مسجل"
        self._cust_no = ""
        self._branch_name = ""

    # =========================================================
    # ⚙️ البحث (فائق السرعة)
    # =========================================================
    def on_search(self):
        branch_name = self.branch_combo.get()
        cust_no = self.search_entry.get().strip()

        if not cust_no:
            messagebox.showwarning("تنبيه", "يرجى إدخال رقم العميل أولاً")
            self.search_entry.focus()
            return

        branch = self.require_branch()
        if branch is None:
            return
        branch_code, _branch_name = branch

        self.show_loading()

        def work():
            engine = self.get_engine()
            if not engine:
                raise Exception(DB_UNAVAILABLE_MESSAGE)

            clean_branch = str(branch_code).strip()
            clean_cust = str(cust_no).strip()

            # تجهيز احتمالات الأصفار البادئة في بايثون لضرب الـ Index مباشرة
            branch_variants = list({clean_branch, clean_branch.lstrip('0'), clean_branch.zfill(3)})
            cust_variants = list({clean_cust, clean_cust.lstrip('0'), clean_cust.zfill(6), clean_cust.zfill(7)})

            # 1. الاستعلام المباشر والسريع عن التوكيلات (مطابق لترتيب IX_tbl_BAMandates_SCLNT_SBR)
            c_placeholders = ",".join(["?"] * len(cust_variants))
            b_placeholders = ",".join(["?"] * len(branch_variants))

            sql = f"""
                SELECT sname, sdatt, stknum, SEE
                FROM [dbo].[tbl_BAMandates]
                WHERE sclnt IN ({c_placeholders})
                  AND SBR IN ({b_placeholders})
            """
            df = query_cap.read_sql(sql, engine, params=tuple(cust_variants + branch_variants))

            # مفيش توكيلات: مفيش جدول نتايج يتحط فوقه الاسم، فمفيش داعي لاستعلامات الاسم
            if df.empty:
                return df, statement_balance.CLIENT_UNKNOWN

            # 2. اسم العميل بنفس منطق باقي الشاشات: الأساسية بـBCLNT وBNAME، ولو
            # مفيش، الملغاة بـEBCLNT وEBNAME ومعاها «(حساب ملغي)». الفرع جزء من
            # المفتاح (8c3efce)، فمفيش بحث برقم العميل لوحده على مستوى الفروع.
            # الفرع اللي جاي مع الصفوف هو نفس الفرع اللي اتاختار (الاستعلام فوق
            # مفلتر بـSBR)، ورقم العميل في كل صف هو نفس الرقم اللي اتكتب — فالاسم
            # بيتجاب مرة واحدة للعميل ده في الفرع ده، ومش استعلام لكل صف.
            target_table = getattr(self, "branch_table_mapping", {}).get(clean_branch)
            if not target_table and hasattr(self, "app"):
                target_table = getattr(self.app, "branch_table_mapping", {}).get(clean_branch)

            if not target_table:
                branch_query = "SELECT TOP 1 TableName FROM [dbo].[TBL_Branches] WHERE BranchCode = ?"
                branch_df = query_cap.read_sql(branch_query, engine, params=(clean_branch,))
                if not branch_df.empty and pd.notna(branch_df.iloc[0].get('TableName')):
                    target_table = branch_df.iloc[0].get('TableName')

            fetched_client_name = statement_balance.CLIENT_UNKNOWN
            if target_table and pd.notna(target_table) and str(target_table).strip():
                def read_named(sql, params):
                    return query_cap.read_sql(text(sql), engine, params=params)

                try:
                    fetched_client_name = statement_balance.client_display_name(
                        read_named, target_table, clean_cust, clean_branch,
                        fix=self.fix_arabic_name,
                    )
                except Exception as cl_err:
                    logging.warning("تعذر جلب اسم العميل: %s", cl_err)

            return df, fetched_client_name

        def on_success(result):
            df, client_name = result
            self._current_df = df
            self._client_name = client_name
            self._cust_no = cust_no
            self._branch_name = branch_name
            self._render_page()

        self.run_async(work, on_success)

    # =========================================================
    # 🖼️ عرض النتائج (جدول مشترك)
    # =========================================================
    def _render_page(self):
        self.clear_results()

        if self._current_df.empty:
            self.show_empty()
            return

        total_records = len(self._current_df)

        # 👤 كارت بيانات العميل — نفس شكل شاشة التعليمات: الاسم يمين، الفرع
        # ورقم العميل والإجمالي شمال. الاسم جاي من خيط البحث، مفيش قراءة هنا.
        client_header_card = ctk.CTkFrame(
            self.results_scroll,
            fg_color=CARD_BG,
            corner_radius=12,
            border_width=1,
            border_color="#CBD5E1",
        )
        client_header_card.pack(fill="x", padx=10, pady=(5, 12))

        client_inner = ctk.CTkFrame(client_header_card, fg_color="transparent")
        client_inner.pack(fill="x", padx=20, pady=12)

        ctk.CTkLabel(
            client_inner,
            text=f"👤 اسم العميل: {self._client_name}",
            font=("Segoe UI", 16, "bold"),
            text_color=FIB_GREEN,
        ).pack(side="right")

        ctk.CTkLabel(
            client_inner,
            text=f"الفرع: {self._branch_name} | رقم العميل: {self._cust_no} | الإجمالي: {total_records}",
            font=("Segoe UI", 13, "bold"),
            text_color=TEXT_MUTED,
            fg_color=BOX_BG,
            corner_radius=6,
        ).pack(side="left", ipadx=10, ipady=3)

        # قبل كده كان كل توكيل بيتبني كارت من 9 عناصر واجهة، والشاشة بتعرض 30
        # توكيل في الصفحة. دلوقتي كل التوكيلات في جدول واحد.
        rows = []
        for _, row in self._current_df.iterrows():
            agent_name = self.fix_arabic_name(row['sname'])
            mandate_num = str(row['stknum']).replace('.0', '') if pd.notna(row['stknum']) else "—"
            mandate_date = self.format_date_str(row['sdatt'])

            see_val = str(row['SEE']).replace('.0', '').strip() if pd.notna(row['SEE']) else ""
            if see_val == '1':
                status_text = "ملغي 🛑"
            elif see_val == '0':
                status_text = "ساري ✅"
            else:
                status_text = f"غير محدد ({see_val})"

            rows.append({
                "mandate": mandate_num,
                "agent": agent_name,
                "date": mandate_date,
                "status": status_text,
            })

        self.mandates_table = DataTable(
            self.results_scroll,
            [
                column("mandate", "رقم التوكيل", TEXT, 150),
                column("agent", "إسم الوكيل", TEXT, 240),
                column("date", "تاريخ التوكيل", DATE, 140),
                column("status", "الحالة", TEXT, 130),
            ],
            height=14,
            empty_text="لا توجد توكيلات لهذا العميل",
            row_style=status_row_style,
            row_styles=STATUS_ROW_STYLES,
        )
        self.mandates_table.pack(fill="x", padx=10, pady=(0, 10))
        self.mandates_table.set_rows(rows, more=query_cap.LAST_RESULT_MORE["more"])
        self._timing_rows = len(rows)
