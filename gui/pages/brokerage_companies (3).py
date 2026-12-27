# -*- coding: utf-8 -*-
"""
شاشة «تسجيل شركات الأوراق المالية» — شركات الأوراق المالية المسجلة بكود الشركة.

مبنية بنفس شكل شاشة «الشيكات والكمبيالات»: ``BaseInquiryPage`` + ``DataTable``
والاستعلام في ``screen_queries`` بقيم مربوطة (parameters) مش f-string.

قواعد الشاشة:
- المستخدم بيكتب كود الشركة (``ccom``) بس، والفلترة على الكود لوحده.
- الكود **مش فريد**: الشركة الواحدة ليها أكتر من سجل بأسماء مختلفة، فالشاشة
  بتعرض كل الصفوف اللي بالكود ده — مفيش TOP 1 ولا اختيار صف واحد.
- الأعمدة التسعة اللي بتتعرض هي اللي بتتقرأ من السيرفر بس، واسم الجدول في مكان
  واحد: ``screen_queries.BROKERAGE_COMPANIES_TABLE``.
- مفيش فرع في الشاشة: الجدول مفيهوش عمود فرع، والكود هو المفتاح الوحيد.
"""
import customtkinter as ctk
import pandas as pd
from sqlalchemy import text
from tkinter import messagebox

import screen_queries

from gui import query_cap
from gui.base_inquiry_page import BaseInquiryPage
from gui.components import DataTable
from gui.constants import (
    BG_MAIN, CARD_BG, COLOR_WHITE, DB_UNAVAILABLE_MESSAGE, FIB_GOLD, FIB_GREEN, TEXT_DARK,
)
from gui.table_model import DATE, MONEY, TEXT, column


class BrokerageCompaniesPage(BaseInquiryPage):
    """تسجيل شركات الأوراق المالية — بحث بكود الشركة، وكل سجلاته تتعرض."""

    TITLE = "تسجيل شركات الأوراق المالية"
    SEARCH_PLACEHOLDER = "كود الشركة..."
    SEARCH_LABEL = "كود الشركة:"
    EMPTY_MESSAGE = "🔍 لا توجد شركات أوراق مالية مسجلة بهذا الكود"
    LOADING_TEXT = "جاري البحث في قاعدة البيانات…"
    # مفيش فرع في الجدول ولا في الطلب: الكود هو المفتاح الوحيد
    SHOW_BRANCH = False

    # =========================================================
    # 🧩 البناء
    # =========================================================
    def build(self):
        self._current_df = pd.DataFrame()
        self._company_code = "—"

    def _build_results_area(self):
        """
        منطقة النتائج هنا إطار عادي مش صفحة بتسكرول.

        الجدول نفسه هو اللي بيسكرول رأسيًا (ttk Treeview)، فلو حطيناه جوّا
        صفحة بتسكرول كان بيتاخد عرضه الطبيعي (مجموع عروض الأعمدة) وبيطلع برّه
        الشاشة — ده اللي كان بيقص عمود اسم الشركة. الإطار العادي بيدّي الجدول
        عرض الشاشة الحقيقي، والجدول بيوزّع الأعمدة عليه.
        """
        self.results_scroll = ctk.CTkFrame(self.main_container, fg_color="transparent")
        self.results_scroll.pack(fill="both", expand=True, padx=12, pady=(0, 12))

    # =========================================================
    # 🔍 البحث
    # =========================================================
    def on_search(self):
        company_code = self.search_entry.get().strip()
        if not company_code:
            messagebox.showwarning("تنبيه", "يرجى إدخال كود الشركة أولاً")
            self.search_entry.focus()
            return

        self._company_code = company_code
        self.show_loading()

        def work():
            engine = self.get_engine()
            if not engine:
                raise Exception(DB_UNAVAILABLE_MESSAGE)
            sql, params = screen_queries.brokerage_company_rows(company_code)
            return query_cap.read_sql(text(sql), engine, params=params)

        self.run_async(work, self._on_data_loaded)

    def _on_data_loaded(self, df):
        self._current_df = df
        self._render_page()

    # =========================================================
    # 📋 العرض
    # =========================================================
    def _render_page(self):
        self.clear_results()

        if self._current_df.empty:
            self.show_empty()
            return

        self._render_header()

        rows = []
        for _, row in self._current_df.iterrows():
            rows.append({
                "company_name": self._company_name(row.get("cname")),
                "nominal_usd": self._money(row.get("CAMT1D")),
                "nominal_egp": self._money(row.get("CAMT1P")),
                "market_usd": self._money(row.get("CAMT2D")),
                "market_egp": self._money(row.get("CAMT2P")),
                "price_date": self.format_date_str(row.get("CDAT")),
                "coupon_no": self._cell(row, "CNO"),
                "last_coupon_date": self.format_date_str(row.get("CDATL")),
                "coupon_net": self._money(row.get("CAMT")),
            })

        self.companies_table = DataTable(
            self.results_scroll,
            [
                # اسم الشركة هو اللي بيثبّت الصف: أعرض عمود وأكبر وزن في التمدد،
                # وأقل عرض ليه بيسيب اسم كامل يبان من غير قص.
                # قرار محمد: الاسم 340 والباقي 110. الأعمدة التانية بتقدر
                # تنزل لأقل عرض يسع أوسع قيمة فيها لما الشاشة تضيق، عشان
                # الجدول كله يدخل من غير سكرول — والاسم عمره ما بينزل عن 340.
                column("company_name", "اسم الشركة", TEXT, 340, min_width=340, weight=1),
                column("nominal_usd", "القيمة الاسمية للسهم بالدولار الأمريكي", MONEY, 110, weight=1),
                column("nominal_egp", "القيمة الاسمية للسهم بالجنيه المصري", MONEY, 110, weight=1),
                column("market_usd", "القيمة السوقية للسهم بالدولار الأمريكي", MONEY, 110, weight=1),
                column("market_egp", "القيمة السوقية للسهم بالجنيه المصري", MONEY, 110, weight=1),
                column("price_date", "تاريخ السعر", DATE, 110, weight=1),
                column("coupon_no", "رقم الكوبون المرفق", TEXT, 110, weight=1),
                column("last_coupon_date", "تاريخ صرف آخر كوبون", DATE, 110, weight=1),
                column("coupon_net", "صافي قيمة الكوبون", MONEY, 110, weight=1),
            ],
            height=12,
            # صف الإجماليات مالوش معنى هنا: جمع «القيمة الاسمية للسهم» بين سجلات
            # شركات مختلفة مش رقم بيتصرف.
            show_totals=False,
            empty_text=self.EMPTY_MESSAGE,
            # عرض الشاشة: العناوين العربية الطويلة بتلف على سطور بدل ما تتقص،
            # والعروض بتتوزّع على عرض الشاشة الفعلي.
            wrap_headers=True,
            fit_width=True,
            row_height=36,
            stripe=BG_MAIN,
            header_bg=FIB_GREEN,
            header_fg=COLOR_WHITE,
            header_accent=FIB_GOLD,
        )
        self.companies_table.pack(fill="both", expand=True, padx=6, pady=(0, 6))
        self.companies_table.set_rows(rows, more=query_cap.LAST_RESULT_MORE["more"])
        self._timing_rows = len(rows)

    def _render_header(self):
        """سطر الكود: الكود اللي المستخدم كتبه وعدد السجلات اللي رجعت له."""
        header = ctk.CTkFrame(self.results_scroll, fg_color=CARD_BG, corner_radius=10,
                              border_width=1, border_color="#CBD5E1")
        header.pack(fill="x", padx=10, pady=(0, 8))

        ctk.CTkLabel(header, text="شركات الأوراق المالية المسجلة بالكود",
                     font=("Segoe UI", 15, "bold"),
                     text_color=FIB_GREEN).pack(anchor="e", padx=15, pady=(10, 0))

        grid = ctk.CTkFrame(header, fg_color="transparent")
        grid.pack(fill="x", padx=10, pady=(6, 10))
        for col in range(2):
            grid.grid_columnconfigure(col, weight=1)

        boxes = (
            ("عدد السجلات", str(len(self._current_df)), TEXT_DARK),
            ("كود الشركة", self._company_code, FIB_GREEN),
        )
        for index, (title, value, color) in enumerate(boxes):
            self.create_info_box(grid, 0, index, title, value, val_color=color)

    # =========================================================
    # 🔢 أدوات القيم
    # =========================================================
    def _company_name(self, value):
        """
        اسم الشركة زي ما هو بعد فصل الكلمات المُلزوقة من استيراد الـETL.

        نفس القاعدة اللي بتطبق على كل عمود اسم في البرنامج (``fix_arabic_name``).
        الاسم مش ``_name``: ده اسم الويدجت في tkinter نفسه، وكان بيغطي الدالة.
        """
        if pd.isna(value):
            return "—"
        text_value = str(value).strip()
        if not text_value:
            return "—"
        return self.fix_arabic_name(text_value)

    @staticmethod
    def _cell(row, key, default="—"):
        """قيمة نصية للخلية: من غير أصفار عشرية زايدة، والفاضي «—»."""
        try:
            value = row[key]
        except (KeyError, IndexError):
            return default
        if pd.isna(value):
            return default
        text_value = str(value).strip()
        if text_value.endswith(".0"):
            text_value = text_value[:-2]
        return text_value or default

    @staticmethod
    def _money(value):
        """مبلغ للعرض: رقم، أو None لو القيمة فاضية أو مش رقم — الجدول بيسيبها فاضية."""
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        if pd.isna(number):
            return None
        return number
