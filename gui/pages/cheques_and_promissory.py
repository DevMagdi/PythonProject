# -*- coding: utf-8 -*-
"""
شاشة «الشيكات والكمبيالات» — الاستفسار عن تعاملات العميل من الشيكات والكمبيالات.

مُرحّلة من `gui.py` القديم (`setup_Cheques_and_promissory_ui`) على أساس الشاشات
المشتركة: ``BaseInquiryPage`` + ``DataTable`` + ``screen_queries``.

اللي اتغير عن القديم:
- الاستعلام اتنقل لـ``screen_queries.cheques_and_promissory_rows`` بقيم مربوطة
  (parameters) بدل f-string فيه ``N'{value}'`` — القديم كان قابل لحقن SQL.
- اسم العميل المعروض يأتي من المسار المشترك المقيّد بالفرع (البيانات الأساسية
  المركزية ← جدول الفرع ← الملغاة)، ولا يعتمد على ``tbl_asher``. يُفحص الجدول
  الاختياري قبل تضمينه في الاستعلام حتى لا تفشل قواعد البيانات التي لا تحتويه.
- الفلترة على التلات مفاتيح (الفرع، العميل، العملة) والأعمدة اللي بتتعرض بس هي
  اللي بتتقرأ من السيرفر، والشاشة بتعرض الجدول المشترك بدل كارت لكل صف.
- اسم الجدول في مكان واحد: ``screen_queries.CHEQUES_AND_PROMISSORY_TABLE``
  (``tbl_cheques_and_promissory_notes``). الكود القديم كان بيكتبه
  ``TBL_Cheques_and_promissoryNotes``.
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
from gui.constants import CARD_BG, FIB_GREEN, TEXT_DARK, DB_UNAVAILABLE_MESSAGE
from gui.table_model import DATE, MONEY, TEXT, column


def cheques_and_promissory_query(branch_code, client_no, currency_code, include_client_names=True):
    """بناء استعلام الشيكات مع تضمين جدول الأسماء عند وجوده فقط."""
    if include_client_names:
        sql = f"""
            SELECT cp.CCHNO, cp.CCOD1, cp.CCLIENT, cp.CGl AS CGL, cp.CSUB,
                   cp.CDAT1, cp.CDAT4, cp.CAMT1, cp.CCOD5, cp.CSEQ, cp.CYYY,
                   a.BNAME
            FROM {safe_table(screen_queries.CHEQUES_AND_PROMISSORY_TABLE)} AS cp
            OUTER APPLY (
                SELECT MAX(n.BNAME) AS BNAME
                FROM {safe_table(screen_queries.CLIENT_NAMES_TABLE)} AS n
                WHERE n.BCLNT = cp.CCLNT
            ) AS a
            WHERE cp.CBR IN (:branch_0, :branch_1, :branch_2)
              AND cp.CCLNT IN (:client_0, :client_1, :client_2, :client_3)
              AND cp.CCUR = :currency
            ORDER BY cp.CDAT4, cp.CSEQ
        """
    else:
        sql = f"""
            SELECT cp.CCHNO, cp.CCOD1, cp.CCLIENT, cp.CGl AS CGL, cp.CSUB,
                   cp.CDAT1, cp.CDAT4, cp.CAMT1, cp.CCOD5, cp.CSEQ, cp.CYYY,
                   CAST(NULL AS NVARCHAR(200)) AS BNAME
            FROM {safe_table(screen_queries.CHEQUES_AND_PROMISSORY_TABLE)} AS cp
            WHERE cp.CBR IN (:branch_0, :branch_1, :branch_2)
              AND cp.CCLNT IN (:client_0, :client_1, :client_2, :client_3)
              AND cp.CCUR = :currency
            ORDER BY cp.CDAT4, cp.CSEQ
        """
    params = {}
    params.update(screen_queries._variant_params(
        "branch", statement_balance.branch_number_variants(branch_code),
        screen_queries.BRANCH_NUMBER_SLOTS))
    params.update(screen_queries._variant_params(
        "client", statement_balance.client_number_variants(client_no),
        screen_queries.CLIENT_NUMBER_SLOTS))
    params["currency"] = screen_queries._text(currency_code)
    return sql, params


class ChequesAndPromissoryPage(BaseInquiryPage):
    """الاستفسار عن تعاملات العميل من الشيكات والكمبيالات (فرع + عميل + عملة)."""

    TITLE = "الاستفسار عن تعاملات العميل من الشيكات والكمبيالات"
    SEARCH_PLACEHOLDER = "رقم الحساب..."
    SEARCH_LABEL = "رقم الحساب:"
    EMPTY_MESSAGE = "🔍 لا توجد شيكات أو كمبيالات لهذا الحساب في هذا الفرع والعملة المحددة"
    LOADING_TEXT = "جاري البحث في قاعدة البيانات…"

    # =========================================================
    # 🧩 البناء
    # =========================================================
    def build_search_fields(self, parent):
        """حقل العملة — الشاشة بتفلتر على الفرع والعميل والعملة مع بعض."""
        self.currency_box, self.currency_combo = self._create_currency_combo(parent)
        self.currency_box.pack(side="left", padx=10)

        ctk.CTkLabel(parent, text="العملة:", font=("Segoe UI", 14, "bold"),
                     text_color=TEXT_DARK).pack(side="left", padx=(10, 2))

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

    def build(self):
        self._current_df = pd.DataFrame()
        self._cust_name = "—"
        self._client_no = "—"
        self._branch_label = "—"
        self._currency_name = "—"
        # الاسم -> الكود، من نفس القايمة اللي في القائمة: مفيش استعلام وقت البحث
        self._currency_by_name = {}
        self._currencies_loaded = False
        self._table_exists_cache = {}

    def on_show(self):
        """
        تحميل العملات عند أول عرض للشاشة.

        مش في build: النافذة الرئيسية بتلف run_async بأداة السجل في
        _instrument_page بعد الإنشاء، فالتحميل هنا بيقع جوه نطاق الخطوة
        (باسم الشاشة والخطوة) زي باقي قراءات الشاشة.
        """
        super().on_show()
        self._load_currencies()

    # =========================================================
    # 💰 قائمة العملات (مرة واحدة عند بناء الشاشة)
    # =========================================================
    def _load_currencies(self):
        # العلامة بتتحط بعد نجاح التحميل (في apply) مش قبله: لو أول قراءة فشلت،
        # رجوع الموظف للشاشة بيحاول تاني بدل ما يفضل على «جاري التحميل...».
        if self._currencies_loaded:
            return

        def work():
            engine = self.get_engine()
            if not engine:
                raise RuntimeError(DB_UNAVAILABLE_MESSAGE)
            sql, params = screen_queries.currencies()
            try:
                return query_cap.read_sql(text(sql), engine, params=params)
            except Exception as exc:
                logging.exception("تعذر تحميل العملات: %s", exc)
                raise RuntimeError("تعذر تحميل قائمة العملات. حاول مرة أخرى.") from exc

        def apply(df):
            mapping = {}
            for _, row in df.iterrows():
                if pd.isna(row.get("FCUR")):
                    continue
                # FCUR رقمي في الداتابيز: str(0.0) بيطلع «0.0» ومايطابقش أي شيك،
                # فبنشيل الجزء العشري زي باقي الشاشات (customer_balance).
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

        # خطأ التحميل بيظهر في منطقة النتائج زي أي قراءة في الشاشة (run_async)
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
        acc_num = self.search_entry.get().strip()
        if not acc_num:
            messagebox.showwarning("تنبيه", "يرجى إدخال رقم الحساب أولاً")
            self.search_entry.focus()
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

        table_name = getattr(self.app, "branch_table_mapping", {}).get(str(branch_code).strip())
        if not table_name:
            messagebox.showerror("خطأ", f"لا يوجد جدول مربوط بالفرع (BranchCode={branch_code})")
            return

        # اسم الجدول جاي من الداتابيز: بنتحقق منه قبل ما يدخل في نص الاستعلام
        try:
            table_name = safe_table(table_name)
        except ValueError:
            messagebox.showerror("خطأ", "اسم جدول بيانات الفرع غير صالح.")
            return

        self._branch_label = branch_name
        self._client_no = acc_num
        self._currency_name = currency_name
        self.show_loading()

        def work():
            engine = self.get_engine()
            if not engine:
                raise RuntimeError(DB_UNAVAILABLE_MESSAGE)

            try:
                if not self._table_exists(engine, table_name):
                    raise RuntimeError(f"جدول بيانات فرع «{branch_name}» غير موجود.")
            except RuntimeError:
                raise
            except Exception as exc:
                logging.exception("تعذر التحقق من جدول الفرع: %s", exc)
                raise RuntimeError(f"تعذر التحقق من جدول بيانات فرع «{branch_name}».") from exc

            # اسم العميل من المسار المشترك: البيانات الأساسية المركزية بالفرع
            # ورقم الحساب، بعدين جدول الفرع، بعدين الملغاة («حساب ملغي»).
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

            try:
                has_asher = self._table_exists(engine, screen_queries.CLIENT_NAMES_TABLE)
            except Exception as exc:
                logging.warning("تعذر التحقق من جدول أسماء العملاء الاختياري: %s", exc)
                self._table_exists_cache[str(screen_queries.CLIENT_NAMES_TABLE).strip().lower()] = False
                has_asher = False

            sql, params = cheques_and_promissory_query(
                branch_code, acc_num, currency_code, include_client_names=has_asher
            )
            try:
                df = query_cap.read_sql(text(sql), engine, params=params)
            except Exception as exc:
                logging.exception("تعذر تحميل بيانات الشيكات والكمبيالات: %s", exc)
                raise RuntimeError("تعذر تحميل بيانات الشيكات والكمبيالات. حاول مرة أخرى.") from exc
            return cust_name, df

        self.run_async(work, self._on_data_loaded)

    def _table_exists(self, engine, table_name):
        """فحص وجود الجدول مرة واحدة لكل اسم طوال عمر الشاشة."""
        key = str(table_name).strip().lower()
        if key in self._table_exists_cache:
            return self._table_exists_cache[key]
        object_name = safe_table(table_name).replace("[", "").replace("]", "")
        sql = "SELECT CASE WHEN OBJECT_ID(:object_name, N'U') IS NULL THEN 0 ELSE 1 END AS table_exists"
        result = query_cap.read_sql(text(sql), engine, params={"object_name": object_name})
        value = None if result is None or result.empty else result.iloc[0].get("table_exists")
        try:
            exists = int(value) == 1
        except (TypeError, ValueError):
            exists = str(value).strip().lower() in ("true", "yes", "1")
        self._table_exists_cache[key] = exists
        return exists

    def _on_data_loaded(self, result):
        cust_name, self._current_df = result
        self._cust_name = self._display_name(cust_name, self._current_df)
        self._render_page()

    def _display_name(self, cust_name, df):
        """الاسم يأتي من المسار المشترك فقط، ويظهر شرطة عند عدم العثور عليه."""
        if cust_name is None or cust_name == statement_balance.CLIENT_UNKNOWN:
            return "—"
        name = str(cust_name).strip()
        if not name or name.lower() == "nan":
            return "—"
        return name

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
                "cheque_code": self._cell(row, "CYYY"),
                "cheque_no": self._cell(row, "CSEQ"),
                "doc_status": self._cell(row, "CCOD5"),
                "amount": self._amount(row.get("CAMT1")),
                "due_date": self.format_date_str(row.get("CDAT4")),
                "actual_date": self.format_date_str(row.get("CDAT1")),
                "sub_ledger": self._cell(row, "CSUB"),
                "gl_no": self._cell(row, "CGL"),
                "correspondent": self._cell(row, "CCLIENT"),
                "doc_type": self._cell(row, "CCOD1"),
                "doc_no": self._cell(row, "CCHNO"),
            })

        self.cheques_table = DataTable(
            self.results_scroll,
            [
                column("cheque_code", "كود النمارة", TEXT, 110),
                column("cheque_no", "رقم النمارة", TEXT, 110),
                column("doc_status", "كود حالة المستند", TEXT, 140),
                column("amount", "المبلغ", MONEY, 140),
                column("due_date", "تاريخ السداد", DATE, 120),
                column("actual_date", "التاريخ الفعلي", DATE, 120),
                column("sub_ledger", "رقم الأستاذ الفرعي", TEXT, 130),
                column("gl_no", "رقم الأستاذ العام", TEXT, 120),
                column("correspondent", "رقم المراسل", TEXT, 120),
                column("doc_type", "نوع المستند", TEXT, 110),
                column("doc_no", "رقم المستند", TEXT, 120),
            ],
            height=16,
            empty_text=self.EMPTY_MESSAGE,
        )
        self.cheques_table.pack(fill="x", padx=10, pady=(0, 10))
        self.cheques_table.set_rows(rows, more=query_cap.LAST_RESULT_MORE["more"])
        self._timing_rows = len(rows)

    def _render_header(self):
        """سطر العميل: اسمه، رقمه، الفرع، العملة، وإجمالي المبالغ المعروضة."""
        header = ctk.CTkFrame(self.results_scroll, fg_color=CARD_BG, corner_radius=10,
                              border_width=1, border_color="#CBD5E1")
        header.pack(fill="x", padx=10, pady=(0, 8))

        ctk.CTkLabel(header, text="استعلام تعاملات العميل", font=("Segoe UI", 15, "bold"),
                     text_color=FIB_GREEN).pack(anchor="e", padx=15, pady=(10, 0))

        grid = ctk.CTkFrame(header, fg_color="transparent")
        grid.pack(fill="x", padx=10, pady=(6, 10))
        for col in range(5):
            grid.grid_columnconfigure(col, weight=1)

        # نفس ترتيب القديم: العملة والإجمالي على الشمال، والاسم على اليمين
        boxes = (
            ("العملة", self._currency_name, TEXT_DARK),
            ("القيمة الإجمالية", self._total_text(), TEXT_DARK),
            ("الفرع", self._branch_label, TEXT_DARK),
            ("رقم العميل", self._client_no, TEXT_DARK),
            ("اسم العميل", self._cust_name, FIB_GREEN),
        )
        for index, (title, value, color) in enumerate(boxes):
            self.create_info_box(grid, 0, index, title, value, val_color=color)

    def _total_text(self):
        try:
            total = float(pd.to_numeric(self._current_df["CAMT1"], errors="coerce").fillna(0).sum())
        except Exception:
            total = 0.0
        return f"{total:,.2f}"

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
    def _amount(value):
        try:
            return float(value)
        except (TypeError, ValueError):
            return 0.0
