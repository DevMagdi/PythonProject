# -*- coding: utf-8 -*-
"""
شاشة «حركة أوراق مالية» — تسجيل الحركة المحاسبية لعملاء البنك (أوراق مالية).

مبنية بنفس شكل شاشة «الشيكات والكمبيالات»: ``BaseInquiryPage`` + ``DataTable``
والاستعلامات في ``screen_queries`` بقيم مربوطة (parameters) مش f-string.

المدخلات الخمسة (زي ما محمد طلبهم): الفرع (قائمة)، اسم الحساب، رقم الملف،
كود الشركة، كود العملة (قائمة).

قواعد الشاشة:
- رقم الملف بيتحقق منه في ``FSPCOMPM`` واسمه بيظهر فوق الجدول؛ لو الكود مش
  مسجل، الشاشة بتقول «غير مسجل» وبتكمل تعرض الحركة (الحركة مش مربوطة بنجاح
  التحقق).
- اسم العميل بيتجاب من جدول الفرع اللي المستخدم اختاره (البيانات الأساسية)،
  ولو مش موجود فيه بيرجع للبيانات الأساسية الملغاة بنفس مسار باقي الشاشات
  (``statement_balance.client_display_name``) والاسم بيطلع معلّم «حساب ملغي».
- الحركة من ``FSPFTRPT`` والتحديث من ``FSPFIWPM`` عن طريق رقم الحركة
  (``NSHR`` = ``FSHR``). الحركة اللي ملهاش تحديث بتظهر بملاحظة صريحة، مش
  بتتشال من النتيجة.
- نوع العملية بيتقري زي ما المستخدم كاتبه: (٢) إضافة، (٤) خصم.
- الملف اللي اتسجل أكتر من مرة في نفس اليوم بيتعلّم في خانة الملاحظات.
- أسماء الجداول والأعمدة كلها في ``screen_queries`` — مفيش اسم جدول هنا.
"""
import logging

import customtkinter as ctk
import pandas as pd
from sqlalchemy import text
from tkinter import messagebox

import screen_queries
import statement_balance
from utils import safe_table

from gui import query_cap
from gui.base_inquiry_page import BaseInquiryPage
from gui.components import DataTable
from gui.constants import CARD_BG, DB_UNAVAILABLE_MESSAGE, FIB_GOLD, FIB_GREEN, TEXT_DARK
from gui.table_model import DATE, TEXT, column


class SecuritiesMovementPage(BaseInquiryPage):
    """حركة أوراق مالية — فرع + حساب + ملف + شركة + عملة."""

    TITLE = "تسجيل الحركة المحاسبية لعملاء البنك (أوراق مالية)"
    SEARCH_PLACEHOLDER = "رقم الملف..."
    SEARCH_LABEL = "رقم الملف:"
    EMPTY_MESSAGE = "🔍 لا توجد حركة أوراق مالية بالبيانات المحددة"
    LOADING_TEXT = "جاري البحث في قاعدة البيانات…"

    # =========================================================
    # 🧩 البناء
    # =========================================================
    def build(self):
        self._current_df = pd.DataFrame()
        self._file_no = "—"
        self._file_name = "—"
        self._account = "—"
        self._client_no = "—"
        self._client_name = "—"
        self._company = "—"
        self._company_name = "—"
        self._branch_label = "—"
        self._currency_name = "—"
        self._more = False
        self._duplicated_days = set()
        # الاسم -> الكود، من نفس القائمة اللي في القائمة: مفيش استعلام وقت البحث
        self._currency_by_name = {}
        self._currencies_loaded = False

    def build_search_fields(self, parent):
        """
        الحقول التلاتة الزيادة جنب رقم الملف: كود الشركة، اسم الحساب، العملة.

        الترتيب على الشاشة من اليمين: الفرع (بيضيفه الكلاس الأساسي بعده)،
        العملة، اسم الحساب، كود الشركة، رقم الملف، وزر البحث على الشمال.
        """
        self.company_entry = self._add_text_field(parent, "كود الشركة:", "كود الشركة...", 140)
        self.account_entry = self._add_text_field(parent, "اسم الحساب:", "اسم الحساب...", 180)

        self.currency_box, self.currency_combo = self._create_currency_combo(parent)
        self.currency_box.pack(side="left", padx=10)
        ctk.CTkLabel(parent, text="العملة:", font=("Segoe UI", 14, "bold"),
                     text_color=TEXT_DARK).pack(side="left", padx=(10, 2))

    def _add_text_field(self, parent, label, placeholder, width):
        """حقل نص + عنوانه على يمينه، ونفس سلوك Enter بتاع حقل البحث الأساسي."""
        entry = ctk.CTkEntry(parent, font=("Segoe UI", 15, "bold"), justify="center",
                             placeholder_text=placeholder, width=width, height=40,
                             border_color="#CBD5E1")
        entry.pack(side="left", padx=10)
        entry.bind("<Return>", lambda _event: self.on_search())
        ctk.CTkLabel(parent, text=label, font=("Segoe UI", 14, "bold"),
                     text_color=TEXT_DARK).pack(side="left", padx=(10, 2))
        return entry

    def _create_currency_combo(self, parent):
        """قائمة العملات بالـ Premium Select لو متاح، وإلا CTkComboBox."""
        app = self.app
        if app is not None and hasattr(app, "_create_premium_select"):
            return app._create_premium_select(
                parent, values=["جاري التحميل..."], default="جاري التحميل...", title="اختر العملة"
            )
        combo = ctk.CTkComboBox(parent, font=("Segoe UI", 14, "bold"), justify="right",
                                width=200, height=40, border_color="#CBD5E1",
                                values=["جاري التحميل..."])
        return combo, combo

    def _build_results_area(self):
        """
        منطقة النتائج إطار عادي مش صفحة بتسكرول.

        الجدول نفسه هو اللي بيسكرول رأسيًا، فلو حطيناه جوّا صفحة بتسكرول بياخد
        عرضه الطبيعي (مجموع عروض الأعمدة) وبيطلع برّه الشاشة — نفس السبب اللي
        في شاشة شركات الأوراق المالية.
        """
        self.results_scroll = ctk.CTkFrame(self.main_container, fg_color="transparent")
        self.results_scroll.pack(fill="both", expand=True, padx=12, pady=(0, 12))

    def on_show(self):
        """
        تحميل العملات عند أول عرض للشاشة.

        مش في build: النافذة الرئيسية بتلف run_async بأداة السجل في
        ``_instrument_page`` بعد الإنشاء، فالتحميل هنا بيقع جوه نطاق الخطوة
        (باسم الشاشة والخطوة) زي باقي قراءات الشاشة.
        """
        super().on_show()
        self._load_currencies()

    # =========================================================
    # 💰 قائمة العملات (مرة واحدة)
    # =========================================================
    def _load_currencies(self):
        if self._currencies_loaded:
            return

        def work():
            engine = self.get_engine()
            if not engine:
                raise RuntimeError(DB_UNAVAILABLE_MESSAGE)
            sql, params = screen_queries.currencies()
            return query_cap.read_sql(text(sql), engine, params=params)

        def apply(df):
            mapping = {}
            for _, row in df.iterrows():
                if pd.isna(row.get("FCUR")):
                    continue
                # FCUR رقمي في الداتابيز: str(0.0) بيطلع «0.0» ومايطابقش أي حركة
                code = str(row["FCUR"]).replace(".0", "").strip()
                name = "" if pd.isna(row.get("CNM")) else str(row["CNM"]).strip()
                if code and name:
                    mapping[name] = code
            self._currency_by_name = mapping
            self._currencies_loaded = True
            names = list(mapping)
            if not names:
                self._set_currency_combo(["- لا توجد عملات -"], "- لا توجد عملات -")
                return
            self._set_currency_combo(names, names[0])

        self.run_async(work, apply)

    def _set_currency_combo(self, values, current):
        try:
            self.currency_combo.configure(values=values)
            self.currency_combo.set(current)
        except Exception as exc:  # الشاشة بتتقفل أو القائمة اتغيرت
            logging.warning("تعذر تحديث قائمة العملات: %s", exc)

    # =========================================================
    # 🔍 البحث
    # =========================================================
    def on_search(self):
        file_no = self.search_entry.get().strip()
        if not file_no:
            messagebox.showwarning("تنبيه", "يرجى إدخال رقم الملف أولاً")
            self.search_entry.focus()
            return

        account = self.account_entry.get().strip()
        if not account:
            messagebox.showwarning("تنبيه", "يرجى إدخال اسم الحساب أولاً")
            self.account_entry.focus()
            return

        company_code = self.company_entry.get().strip()
        if not company_code:
            messagebox.showwarning("تنبيه", "يرجى إدخال كود الشركة أولاً")
            self.company_entry.focus()
            return

        branch = self.require_branch()
        if branch is None:
            return
        branch_code, branch_name = branch

        currency_name = self.currency_combo.get().strip()
        currency_code = self._currency_by_name.get(currency_name)
        if not currency_code:
            messagebox.showerror("خطأ", "برجاء اختيار عملة صحيحة")
            return

        # جدول الفرع اللي فيه البيانات الأساسية للعملاء — زي باقي الشاشات
        table_name = getattr(self.app, "branch_table_mapping", {}).get(str(branch_code).strip())
        if not table_name:
            messagebox.showerror("خطأ", f"لا يوجد جدول مربوط بالفرع (BranchCode={branch_code})")
            return
        try:
            table_name = safe_table(table_name)
        except ValueError as tbl_err:
            messagebox.showerror("خطأ", f"اسم جدول غير صالح لهذا الفرع: {tbl_err}")
            return

        self._branch_label = branch_name
        self._file_no = file_no
        self._account = account
        self._company = company_code
        self._currency_name = currency_name
        self.show_loading()

        def work():
            engine = self.get_engine()
            if not engine:
                raise Exception(DB_UNAVAILABLE_MESSAGE)

            # خانة «اسم الحساب» ممكن تكون رقم أو اسم: الاسم بيتحوّل لرقم الأول
            client_no = self._resolve_account(engine, account, branch_code)

            def read_named(sql_text, params):
                return query_cap.read_sql(text(sql_text), engine, params=params)

            # اسم العميل: البيانات الأساسية بالفرع، وبعدها الملغاة بعلامتها —
            # نفس المسار المشترك اللي كل الشاشات بتستخدمه.
            try:
                client_name = statement_balance.client_display_name(
                    read_named, table_name, client_no, str(branch_code).strip(),
                    fix=self.fix_arabic_name,
                    client_variants=statement_balance.client_number_variants(client_no),
                    branch_variants=statement_balance.branch_number_variants(branch_code),
                )
            except Exception as cl_err:
                logging.warning("تعذر جلب اسم العميل: %s", cl_err)
                client_name = statement_balance.CLIENT_UNKNOWN

            file_name = self._file_name_of(engine, file_no)
            company_name = self._company_name_of(engine, company_code)
            duplicated_days = self._duplicate_days(engine, file_no, branch_code)

            sql, params = screen_queries.securities_movement_rows(
                branch_code, client_no, file_no, company_code, currency_code
            )
            df = query_cap.read_sql(text(sql), engine, params=params)
            # علامة «فيه أكتر» بتتقرا بعد قراءة الحركة نفسها (آخر قراءة في الشاشة)
            more = query_cap.LAST_RESULT_MORE["more"]
            return client_no, client_name, company_name, file_name, duplicated_days, df, more

        self.run_async(work, self._on_data_loaded)

    def _resolve_account(self, engine, account, branch_code):
        """
        رقم العميل من خانة «اسم الحساب».

        المستخدم بيكتب رقم (بيتبعت زي ما هو)، أو اسم — والاسم بيتحوّل لرقم بنفس
        مسار شاشة «بحث عن عميل» (``securities_client_number_by_name``) مقيّد
        بالفرع المختار. الأرقام العربية الهندية (٠١٢...) بتتحوّل لأرقام عادية
        الأول، وإلا كانت هتتعامل كاسم.
        """
        digits = screen_queries.normalize_number_text(account)
        if digits:
            return digits

        sql, params = screen_queries.securities_client_numbers_by_name(account, branch_code)
        frame = query_cap.read_sql(text(sql), engine, params=params)
        numbers = []
        if frame is not None and not frame.empty:
            for value in frame["client_no"].tolist():
                number = screen_queries.normalize_number_text(value) or str(value).strip()
                if number and number not in numbers:
                    numbers.append(number)
        if not numbers:
            raise ValueError(
                "مفيش عميل بالاسم ده في الفرع المحدد — اكتب رقم الحساب أو راجع الفرع"
            )
        if len(numbers) > 1:
            # مفيش اختيار من دماغنا: الاسم المطابق لأكتر من عميل بيرجع للموظف
            raise ValueError(
                "الاسم مطابق لأكتر من عميل: " + "، ".join(numbers) + " — اكتب رقم الحساب"
            )
        return numbers[0]

    def _duplicate_days(self, engine, file_no, branch_code):
        """
        أيام الملف اللي اتسجلت فيها حركة أكتر من مرة — استعلام صغير على الملف
        في الفرع لوحده، مش محسوب من الصفحة المسقّفة ولا من صفوف الفلتر الحالي.
        """
        try:
            sql, params = screen_queries.securities_duplicate_day_query(file_no, branch_code)
            frame = query_cap.read_sql(text(sql), engine, params=params)
        except Exception as exc:  # noqa: BLE001 - العلامة مش شرط لعرض الحركة
            logging.warning("تعذر حساب تكرار الملف %s: %s", file_no, exc)
            return set()
        if frame is None or frame.empty:
            return set()
        return {screen_queries.securities_day_key(value) for value in frame["day_key"].tolist()} - {""}

    def _company_name_of(self, engine, company_code):
        """
        اسم شركة الأوراق المالية من كود الشركة — نفس جدول شاشة «تسجيل شركات
        الأوراق المالية» (``screen_queries.BROKERAGE_COMPANIES_TABLE``).

        الكود ممكن يقابل أكتر من صف (طبيعي في الجدول ده)، فبناخد الأول بالاسم.
        فشل القراءة غير «الكود مش مسجل»: الأول «تعذر جلب اسم الشركة»، والتاني
        «غير مسجلة» — الاتنين بيتقالوا صريح مش بيتسابوا فاضي.
        """
        try:
            sql, params = screen_queries.securities_company_row(company_code)
            frame = query_cap.read_sql(text(sql), engine, params=params)
        except Exception as exc:  # noqa: BLE001 - الاسم مش شرط لعرض الحركة
            logging.warning("تعذر جلب اسم الشركة %s: %s", company_code, exc)
            return "تعذر جلب اسم الشركة"

        if frame is None or frame.empty:
            return "غير مسجلة"

        for value in frame["company_name"].tolist():
            if pd.isna(value):
                continue
            name = str(value).strip()
            if name:
                return self.fix_arabic_name(name)
        return "غير مسجلة"

    def _file_name_of(self, engine, file_no):
        """
        اسم الملف من ``FSPCOMPM`` — تحقق من كود الملف زي ما الورقة بتقول.

        أي فشل في الاستعلام ده (جدول مش موجود، صلاحية، مهلة) مايوقفش الشاشة:
        الاسم يبقى «غير معروف» والحركة تتعرض زي ما هي.
        """
        try:
            sql, params = screen_queries.securities_file_row(file_no)
            frame = query_cap.read_sql(text(sql), engine, params=params)
        except Exception as exc:  # noqa: BLE001 - التحقق مش شرط لعرض الحركة
            logging.warning("تعذر جلب اسم الملف %s: %s", file_no, exc)
            return "تعذر جلب اسم الملف"

        if frame is None or frame.empty:
            return "غير مسجل"

        for value in frame["file_name"].tolist():
            if pd.isna(value):
                continue
            name = str(value).strip()
            if name:
                return self.fix_arabic_name(name)
        return "غير مسجل"

    def _on_data_loaded(self, result):
        (client_no, client_name, company_name, file_name,
         duplicated_days, self._current_df, self._more) = result
        self._client_no = client_no
        self._client_name = client_name
        self._company_name = company_name
        self._file_name = file_name
        self._duplicated_days = duplicated_days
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

        duplicated_days = self._duplicated_days

        rows = []
        for _, row in self._current_df.iterrows():
            day = screen_queries.securities_day_key(row.get("move_date"))
            has_update = not pd.isna(row.get("update_serial"))
            rows.append({
                "op_type": screen_queries.securities_operation_label(row.get("op_code")),
                "serial": self._cell(row, "serial"),
                "move_date": self.format_date_str(row.get("move_date")),
                "move_time": self._time_text(row.get("move_time")),
                "op_code2": self._cell(row, "op_code2"),
                "update_serial": self._cell(row, "update_serial"),
                "update_date": self.format_date_str(row.get("update_date")),
                "update_code2": self._cell(row, "update_code2"),
                "employee": self._cell(row, "employee"),
                "note": screen_queries.securities_row_note(
                    has_update=has_update, duplicated=bool(day) and day in duplicated_days
                ),
            })

        self.movement_table = DataTable(
            self.results_scroll,
            [
                column("op_type", "نوع العملية", TEXT, 110),
                column("serial", "رقم الحركة", TEXT, 110),
                column("move_date", "تاريخ الحركة", DATE, 120),
                column("move_time", "وقت الحركة", TEXT, 100),
                column("op_code2", "كود الحركة (٢)", TEXT, 120),
                column("update_serial", "رقم التحديث", TEXT, 120),
                column("update_date", "تاريخ التحديث", DATE, 120),
                column("update_code2", "كود التحديث (٢)", TEXT, 120),
                column("employee", "كود الموظف", TEXT, 110),
                # الملاحظات هي العمود اللي بيثبّت الصف: أوسع عمود وأكبر وزن تمدد
                column("note", "ملاحظات", TEXT, 300, min_width=240, weight=2),
            ],
            height=14,
            # مفيش مبالغ في الشاشة، فصف الإجماليات مالوش معنى هنا
            show_totals=False,
            empty_text=self.EMPTY_MESSAGE,
            wrap_headers=True,
            fit_width=True,
            row_height=36,
            stripe="#F6F8FB",
            header_bg=FIB_GREEN,
            header_fg="#FFFFFF",
            header_accent=FIB_GOLD,
        )
        self.movement_table.pack(fill="both", expand=True, padx=6, pady=(0, 6))
        self.movement_table.set_rows(rows, more=self._more)
        self._timing_rows = len(rows)

    def _render_header(self):
        """سطر البحث: الفرع والحساب والملف واسمه والشركة والعملة."""
        header = ctk.CTkFrame(self.results_scroll, fg_color=CARD_BG, corner_radius=10,
                              border_width=1, border_color="#CBD5E1")
        header.pack(fill="x", padx=10, pady=(0, 8))

        ctk.CTkLabel(header, text="حركة أوراق مالية للعميل",
                     font=("Segoe UI", 15, "bold"),
                     text_color=FIB_GREEN).pack(anchor="e", padx=15, pady=(10, 0))

        grid = ctk.CTkFrame(header, fg_color="transparent")
        grid.pack(fill="x", padx=10, pady=(6, 10))
        for col in range(9):
            grid.grid_columnconfigure(col, weight=1)

        boxes = (
            ("العملة", self._currency_name, TEXT_DARK),
            ("كود الشركة", self._company, TEXT_DARK),
            ("اسم الشركة", self._company_name, FIB_GREEN),
            ("اسم الملف", self._file_name, FIB_GREEN),
            ("رقم الملف", self._file_no, TEXT_DARK),
            ("اسم العميل", self._client_name, FIB_GREEN),
            ("رقم العميل", self._client_no, TEXT_DARK),
            ("اسم الحساب", self._account, TEXT_DARK),
            ("الفرع", self._branch_label, TEXT_DARK),
        )
        for index, (title, value, color) in enumerate(boxes):
            self.create_info_box(grid, 0, index, title, value, val_color=color)

    # =========================================================
    # 🔢 أدوات القيم
    # =========================================================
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
    def _time_text(value, default="—"):
        """
        وقت الحركة: النظام القديم بيخزنه 1320 أو 13:20 أو 132000.

        أربع خانات رقمية بتتعرض HH:MM، وأي شكل تاني بيتعرض زي ما هو.
        """
        try:
            if pd.isna(value):
                return default
        except (TypeError, ValueError):
            return default
        text_value = str(value).strip()
        if text_value.endswith(".0"):
            text_value = text_value[:-2]
        if len(text_value) == 4 and text_value.isdigit():
            return f"{text_value[:2]}:{text_value[2:]}"
        return text_value or default
