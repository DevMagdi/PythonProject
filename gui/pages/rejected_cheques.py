# -*- coding: utf-8 -*-
import logging

import customtkinter as ctk
import pandas as pd
from sqlalchemy import text
from utils import safe_table
from tkinter import messagebox

import statement_balance

from gui import query_cap
from gui.base_inquiry_page import BaseInquiryPage
from gui.components import DataTable
from gui.table_model import DATE, MONEY, TEXT, column, negative_row_style
from gui.constants import CARD_BG, FIB_GREEN, DB_UNAVAILABLE_MESSAGE


# الرصيد السالب هو الإشارة الوحيدة في الشاشة اللي بتقول إن الحساب تحت الصفر
BALANCE_ROW_STYLES = {"negative": {"foreground": "#DC2626"}}


def balance_row_style(row):
    return negative_row_style(row, "balance")


class RejectedChequesPage(BaseInquiryPage):
    TITLE = "استعلام الشيكات المرفوضة"
    SEARCH_PLACEHOLDER = "رقم الحساب..."
    SEARCH_LABEL = "رقم الحساب:"
    EMPTY_MESSAGE = "🔍 لا توجد شيكات مرفوضة لهذا الحساب في هذا الفرع"
    LOADING_TEXT = "جاري البحث في قاعدة البيانات…"

    def build(self):
        self.ent_rej_acc = self.search_entry
        self.cmb_rej_branch = self.branch_combo
        self.rej_results_scroll = self.results_scroll
        self._current_df = pd.DataFrame()
        self._cust_name = "—"

    def on_search(self):
        acc_num = self.search_entry.get().strip()
        if not acc_num:
            messagebox.showwarning("تنبيه", "يرجى إدخال رقم الحساب أولاً")
            self.search_entry.focus()
            return

        branch = self.require_branch()
        if branch is None:
            return
        branch_code, _branch_name = branch

        table_name = getattr(self.app, "branch_table_mapping", {}).get(str(branch_code).strip())
        if not table_name:
            messagebox.showerror("خطأ", f"لا يوجد جدول مربوط بالفرع (BranchCode={branch_code})")
            return

        # اسم الجدول جاي من الداتابيز: بنتحقق منه قبل ما يدخل في نص الاستعلام
        try:
            table_name = safe_table(table_name)
        except ValueError as tbl_err:
            messagebox.showerror("خطأ", f"اسم جدول غير صالح لهذا الفرع: {tbl_err}")
            return

        self.show_loading()

        def work():
            engine = self.get_engine()
            if not engine:
                raise Exception(DB_UNAVAILABLE_MESSAGE)

            # 1️⃣ اسم العميل من المسار المشترك اللي كل الشاشات بتستخدمه: البيانات
            # الأساسية المركزية بالفرع ورقم الحساب، بعدين جدول الفرع، بعدين
            # الملغاة (والاسم الجاي من الملغاة بياخد «(حساب ملغي)»).
            # كان هنا استعلام على جدول الفرع لوحده بـBCLNT من غير الفرع، فاسم
            # موجود في البيانات الأساسية كان بيطلع «غير مدرج».
            def read_named(sql_text, params):
                return query_cap.read_sql(text(sql_text), engine, params=params)

            try:
                cust_name = statement_balance.client_display_name(
                    read_named, table_name, acc_num, str(branch_code).strip(),
                    fix=self.fix_arabic_name,
                    client_variants=statement_balance.client_number_variants(acc_num),
                    branch_variants=statement_balance.branch_number_variants(branch_code),
                )
            except Exception as cl_err:
                logging.warning("تعذر جلب اسم العميل: %s", cl_err)
                cust_name = statement_balance.CLIENT_UNKNOWN

            # 2️⃣ استخدام الـ Index الجديد MCLNT_Idx للسرعة القصوى
            sql_cheques = """
                          SELECT MCHNO, MAMT1, MDAT1, MDAT2, MCOD, MBAL
                          FROM [dbo].[TBL_cheques] \
                          WHERE MCLNT_Idx = ? AND MBR_Idx = ? \
                          """
            df_cheques = query_cap.read_sql(sql_cheques, engine, params=(str(acc_num), str(branch_code)))
            return cust_name, df_cheques

        self.run_async(work, self._on_data_loaded)

    def _on_data_loaded(self, result):
        self._cust_name, self._current_df = result
        self._render_page()

    def _render_page(self):
        self.clear_results()

        if self._current_df.empty:
            self.show_empty()
            return

        header = ctk.CTkFrame(self.results_scroll, fg_color=CARD_BG, corner_radius=10,
                              border_width=1, border_color="#CBD5E1")
        header.pack(fill="x", padx=10, pady=(0, 8))
        ctk.CTkLabel(header, text=f"العميل: {self._cust_name}", font=("Segoe UI", 14, "bold"),
                     text_color=FIB_GREEN).pack(side="right", padx=15, pady=10)

        # قبل كده كان كل شيك بيتبني كارت من 22 عنصر واجهة، والشاشة بتعرض 30 شيك
        # في الصفحة، فالشيكات كلها كانت بتتقلّب صفحة صفحة. دلوقتي الجدول بياخد
        # كل الصفوف مرة واحدة.
        rows = []
        for _, row in self._current_df.iterrows():
            chq_no = str(row['MCHNO']).replace('.0', '') if pd.notna(row['MCHNO']) else "غير معروف"
            reject_code = str(row['MCOD']).replace('.0', '') if pd.notna(row['MCOD']) else "—"

            try:
                amount = float(row['MAMT1']) if pd.notna(row['MAMT1']) else 0.0
            except (TypeError, ValueError):
                amount = 0.0
            try:
                balance = float(row['MBAL']) if pd.notna(row['MBAL']) else 0.0
            except (TypeError, ValueError):
                balance = 0.0

            rej_date = str(row['MDAT1']).split()[0] if pd.notna(row['MDAT1']) else "—"
            due_date = str(row['MDAT2']).split()[0] if pd.notna(row['MDAT2']) else "—"

            rows.append({
                "cheque": chq_no,
                "reject_code": reject_code,
                "amount": amount,
                "balance": balance,
                "reject_date": rej_date,
                "due_date": due_date,
            })

        self.rejected_table = DataTable(
            self.results_scroll,
            [
                column("cheque", "رقم الشيك", TEXT, 140),
                column("reject_code", "كود الرفض", TEXT, 130),
                column("amount", "مبلغ الشيك", MONEY, 140),
                column("balance", "رصيد الحساب", MONEY, 140),
                column("reject_date", "تاريخ الرفض", DATE, 130),
                column("due_date", "تاريخ الاستحقاق", DATE, 130),
            ],
            height=14,
            empty_text="لا توجد شيكات مرفوضة لهذا الحساب",
            row_style=balance_row_style,
            row_styles=BALANCE_ROW_STYLES,
        )
        self.rejected_table.pack(fill="x", padx=10, pady=(0, 10))
        self.rejected_table.set_rows(rows, more=query_cap.LAST_RESULT_MORE["more"])
        self._timing_rows = len(rows)
