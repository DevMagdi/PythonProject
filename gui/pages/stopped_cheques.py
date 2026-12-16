# -*- coding: utf-8 -*-
import customtkinter as ctk
import pandas as pd
from utils import safe_table
from tkinter import messagebox

from gui import query_cap
from gui.base_inquiry_page import BaseInquiryPage
from gui.components import DataTable
from gui.table_model import DATE, TEXT, column
from gui.constants import CARD_BG, FIB_GREEN, DB_UNAVAILABLE_MESSAGE


class StoppedChequesPage(BaseInquiryPage):
    TITLE = "استعلام الشيكات الموقوفة"
    SEARCH_PLACEHOLDER = "رقم الحساب..."
    SEARCH_LABEL = "رقم الحساب:"
    EMPTY_MESSAGE = "🔍 لا توجد شيكات موقوفة لهذا الحساب في هذا الفرع"
    LOADING_TEXT = "جاري البحث في قاعدة البيانات…"

    def build(self):
        self.ent_stopped_acc = self.search_entry
        self.cmb_stopped_branch = self.branch_combo
        self.stopped_results_scroll = self.results_scroll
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
        branch_code, _ = branch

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

            # 1️⃣ جلب اسم العميل مرة واحدة فقط
            sql_client = f"""
                SELECT TOP 1 BNAME
                FROM {table_name}
                WHERE BCLNT = ? AND BNAME IS NOT NULL AND BNAME <> ''
            """
            df_client = query_cap.read_sql(sql_client, engine, params=(acc_num,))
            cust_name = self.fix_arabic_name(df_client.iloc[0]['BNAME']) if not df_client.empty else "غير مدرج"

            # 2️⃣ استخدام الـ Index الجديد BCLNT_Idx للسرعة القصوى
            sql_cheques = """
                SELECT BCHNO, BDAT, BDAT1, BCOD
                FROM [dbo].[TBL_cheques]
                WHERE BCLNT_Idx = ? AND MBR_Idx = ?
            """
            df_cheques = query_cap.read_sql(sql_cheques, engine, params=(str(acc_num), str(branch_code)))
            return cust_name, df_cheques

        self.run_async(work, self._on_data_loaded)

    def _on_data_loaded(self, result):
        self._cust_name, self._current_df = result
        self._render_page()

    def _render_page(self):
        """
        جدول واحد بدل كارت لكل شيك.

        قبل كده كان كل شيك بيتبني كارت من 16 عنصر واجهة، والشاشة بتعرض 30 شيك
        في الصفحة بترقيم. دلوقتي كل شيكاته بتتعرض في جدول واحد بسكرول:
        ترتيب بالنقر، نسخ، وصف إجماليات.
        """
        self.clear_results()

        if self._current_df.empty:
            self.show_empty()
            return

        # اسم العميل مرة واحدة فوق الجدول بدل ما يتكرر في كل كارت
        header = ctk.CTkFrame(self.results_scroll, fg_color=CARD_BG, corner_radius=10,
                              border_width=1, border_color="#CBD5E1")
        header.pack(fill="x", padx=10, pady=(0, 8))
        ctk.CTkLabel(header, text=f"العميل: {self._cust_name}", font=("Segoe UI", 14, "bold"),
                     text_color=FIB_GREEN).pack(side="right", padx=15, pady=10)

        rows = []
        for _, row in self._current_df.iterrows():
            chq_no = str(row['BCHNO']).replace('.0', '') if pd.notna(row['BCHNO']) else "غير معروف"
            stop_code = str(row['BCOD']).replace('.0', '') if pd.notna(row['BCOD']) else "—"
            stop_date = str(row['BDAT']).split()[0] if pd.notna(row['BDAT']) and str(row['BDAT']).strip() else "—"
            cancel_date = str(row['BDAT1']).split()[0] if pd.notna(row['BDAT1']) and str(row['BDAT1']).strip() else "—"

            rows.append({
                "cheque": chq_no,
                "code": stop_code,
                "stop_date": stop_date,
                "cancel_date": cancel_date,
            })

        self.cheques_table = DataTable(
            self.results_scroll,
            [
                column("cheque", "رقم الشيك", TEXT, 150),
                column("code", "كود الإيقاف/الإلغاء", TEXT, 150),
                column("stop_date", "تاريخ الإيقاف", DATE, 140),
                column("cancel_date", "تاريخ الإلغاء", DATE, 140),
            ],
            height=14,
            empty_text="لا توجد شيكات موقوفة لهذا الحساب في هذا الفرع",
        )
        self.cheques_table.pack(fill="x", padx=10, pady=(0, 10))
        self.cheques_table.set_rows(rows, more=query_cap.LAST_RESULT_MORE["more"])
        self._timing_rows = len(rows)
