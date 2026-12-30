# -*- coding: utf-8 -*-
"""
شاشة «تسجيل شركات الأوراق المالية» — إضافة شركة جديدة أو تعديل شركة موجودة.

الشاشة بتفتح على زرارين (طلب محمد، 29 ديسمبر):

1. «إضافة شركة جديدة» — فورم بالحقول العشرة، والحفظ **بيضيف صف جديد** في
   ``screen_queries.SAVED_COMPANIES_TABLE`` (tbl_Savedcompaniesbrokerage).
   لو الكود مسجل بالفعل في ``Tbl_companiesBrokerage`` الشاشة مابتكتبش حاجة،
   وبتقول للموظف إن الشركة مسجلة والتعديل بيتم من الزرار التاني.
2. «تعديل بيانات شركة أوراق مالية موجودة» — نافذة كود الشركة، وبمجرد ما الكود
   يتكتب الشاشة بتقرا **أحدث** سجل للشركة من ``Tbl_companiesBrokerage``
   (الأكبر في CDATE ثم CTIM) وتحطه في نفس الفورم، والحفظ **بيضيف صف جديد**
   في نفس الجدول بتاريخ ووقت الحركة.

القراءة والكتابة كلها في ``screen_queries`` (منطق نقي ومختبر)، والتحقق كله في
``screen_queries.brokerage_company_clean``. الشاشة دي واجهة وتنسيق بس.

ملاحظات على القرارات اللي في الكود:
- مفيش حقل فرع: الجدولين مفيهمش عمود فرع، والكود هو المفتاح.
- مفيش UPDATE ومفيش DELETE في الشاشة دي خالص: كل حفظ بيسجل سجل جديد،
  والتاريخ بيتحفظ كله، والأحدث هو اللي بيظهر لما تفتح التعديل.
- تاريخ ووقت الحركة (CDATE/CTIM) بنفس صيغة شاشة الحركة (``%Y%m%d`` و
  ``%H%M%S``)، وكود الموظف (CMCOD) من هوية البرنامج أو NULL.
- أعمدة الجدولين بتتحقق من metadata الداتابيز قبل أي كتابة، فعمود ناقص بيطلع
  رسالة عربية واضحة بدل خطأ SQL.
- التحقق بعد الحفظ من عدد صفوف الـINSERT نفسه (rowcount)، **مفيش تشيك على وقت
  الحركة (CTIM)**: نفس الشركة ممكن تتسجل أكتر من مرة في نفس اليوم، والقراءة
  بالوقت كانت بتخلي الحفظ السليم يبان فاشل.
"""
import logging

import datetime

import customtkinter as ctk
from sqlalchemy import inspect, text
from tkinter import messagebox

import identity
import screen_queries

from gui.base_inquiry_page import BaseInquiryPage
from gui.brokerage_company_form import (
    ADD_TITLE, EDIT_TITLE, CompanyForm, CompanyLookup, form_values_from_row,
    saved_record_note,
)
from gui.constants import (
    BG_MAIN, CARD_BG, FIB_GOLD, FIB_GOLD_TEXT, FIB_GREEN, FIB_GREEN_DARK, TEXT_DARK, TEXT_MUTED,
)

RADIUS_CARD = 16
RADIUS_FIELD = 10
BORDER_SOFT = "#E2E8F0"


def _font(size, weight="normal"):
    """خط واحد لكل الشاشة: Segoe UI اللي بييجي مع ويندوز."""
    return ("Segoe UI", size, weight)


class BrokerageCompaniesPage(BaseInquiryPage):
    """تسجيل شركات الأوراق المالية — زرارين، فورم إضافة، وفورم تعديل."""

    TITLE = "تسجيل شركات الأوراق المالية"
    # الشاشة مالهاش شكل (فرع + حقل بحث + جدول نتائج): هيكلها بيتبني هنا
    USE_STANDARD_CHROME = False
    SHOW_BRANCH = False
    LOADING_TEXT = "جاري البحث في قاعدة البيانات…"
    ERROR_TITLE = "تعذر إكمال العملية:\n"
    START_HINT = "اختار «إضافة شركة جديدة» أو «تعديل بيانات شركة أوراق مالية موجودة»."

    # =========================================================
    # 🧩 البناء
    # =========================================================
    def build(self):
        self.main_container = ctk.CTkFrame(self, fg_color=BG_MAIN)
        self.main_container.pack(fill="both", expand=True)
        self._build_header()

        self.body = ctk.CTkFrame(self.main_container, fg_color=BG_MAIN)
        self.body.pack(fill="both", expand=True)

        self.form = None
        self.lookup = None
        self._last_lookup_code = ""
        self.show_landing()

    def _build_header(self):
        """نفس هيدر باقي الشاشات: شريط أخضر، خط ذهبي، والعنوان على اليمين."""
        header = ctk.CTkFrame(self.main_container, fg_color=FIB_GREEN, height=65, corner_radius=0)
        header.pack(fill="x")
        header.pack_propagate(False)
        ctk.CTkFrame(self.main_container, fg_color=FIB_GOLD, height=4, corner_radius=0).pack(fill="x")
        ctk.CTkLabel(header, text=self.TITLE, font=_font(22, "bold"),
                     text_color=CARD_BG).pack(side="right", padx=30, pady=15)

    def _clear_body(self):
        for widget in self.body.winfo_children():
            widget.destroy()

    # =========================================================
    # 🏠 الحالة الأولى: زرارين
    # =========================================================
    def show_landing(self):
        """شاشة البداية: زرار الإضافة وزرار التعديل، ومفيش حقل بحث."""
        self._clear_body()

        wrap = ctk.CTkFrame(self.body, fg_color="transparent")
        wrap.pack(fill="both", expand=True, padx=30, pady=(22, 26))

        heading = ctk.CTkFrame(wrap, fg_color="transparent")
        heading.pack(fill="x", pady=(0, 4))
        ctk.CTkLabel(heading, text="اختار العملية اللي عايز تعملها", font=_font(17, "bold"),
                     text_color=TEXT_DARK).pack(side="right")
        ctk.CTkLabel(heading, text="اسم الشركة وكودها مطلوبين، وباقي الحقول اختيارية.",
                     font=_font(12, "bold"), text_color=TEXT_MUTED).pack(side="left")

        cards = ctk.CTkFrame(wrap, fg_color="transparent")
        cards.pack(expand=True)
        cards.grid_columnconfigure(0, weight=1, uniform="action")
        cards.grid_columnconfigure(1, weight=1, uniform="action")
        cards.grid_rowconfigure(0, weight=1)

        self.add_button = self._action_card(
            cards, 0, "＋", ADD_TITLE,
            "سجّل شركة أوراق مالية جديدة: كودها، قيمة السهم، والسعر والكوبون.",
            FIB_GREEN, "#FFFFFF", self.open_add_form,
        )
        self.edit_button = self._action_card(
            cards, 1, "✎", EDIT_TITLE,
            "اكتب كود الشركة، وهنجيب آخر سجل ليها ونفتحه تعدّل بياناته وتحفظ.",
            CARD_BG, FIB_GOLD_TEXT, self.open_edit_lookup,
        )

    def _action_card(self, parent, index, icon, label, subtitle, fill, text_color, command):
        """كارت العملية: أيقونة، سطر توضيحي، وزرار بالنص اللي محمد قاله."""
        card = ctk.CTkFrame(parent, fg_color=CARD_BG, corner_radius=RADIUS_CARD,
                            border_width=1, border_color=BORDER_SOFT)
        # RTL: أول كارت على اليمين
        card.grid(row=0, column=1 - index, padx=16, pady=6, sticky="nsew")
        card.grid_propagate(False)
        card.configure(width=430, height=350)

        inner = ctk.CTkFrame(card, fg_color="transparent")
        inner.pack(expand=True, fill="both", padx=28, pady=26)

        accent = FIB_GREEN if fill == FIB_GREEN else FIB_GOLD
        ctk.CTkLabel(inner, text=icon, font=_font(30, "bold"), width=74, height=74,
                     fg_color=accent, text_color="#FFFFFF",
                     corner_radius=999).pack(pady=(6, 20))

        ctk.CTkLabel(inner, text=subtitle, font=_font(14), text_color=TEXT_MUTED,
                     justify="center", wraplength=350).pack()

        button = ctk.CTkButton(
            inner, text=label, font=_font(15, "bold"),
            fg_color=fill, hover_color=FIB_GREEN_DARK if fill == FIB_GREEN else "#FBF6EC",
            text_color=text_color,
            border_width=0 if fill == FIB_GREEN else 1,
            border_color=FIB_GOLD,
            width=370, height=56, corner_radius=RADIUS_FIELD, command=command,
        )
        button.pack(side="bottom", pady=(18, 0))

        # الكارت كله بيتضغط، مش الزرار بس
        for widget in (card, inner):
            widget.bind("<Button-1>", lambda _event, action=command: action())
        return button

    # =========================================================
    # ➕ إضافة شركة جديدة
    # =========================================================
    def open_add_form(self):
        self.form = CompanyForm(self.winfo_toplevel(), mode="add",
                                on_submit=self._submit_new_company,
                                on_code_check=self._check_company_code)
        return self.form

    def _check_company_code(self, code):
        """
        الكود مسجل في جدول الشركات عند البنك؟

        قراءة بس من ``Tbl_companiesBrokerage``: لو موجود بنجيب الاسم منه
        ونعرضه في الفورم، ولو مش موجود بنقول إنها هتتضاف. الحفظ في الحالتين
        بيفضل في جدول السجلات.
        """
        form = self.form

        def work():
            try:
                engine = self.get_engine()
                exists_sql, exists_params = screen_queries.company_code_exists(code)
                name_sql, name_params = screen_queries.company_name_rows(code)
                with engine.connect() as connection:
                    exists = int(connection.execute(
                        text(exists_sql), exists_params).scalar() or 0)
                    rows = [dict(row) for row in
                            connection.execute(text(name_sql), name_params).mappings().all()]
                name = ""
                for row in rows:
                    candidate = screen_queries.brokerage_row_value(row, "CNAME")
                    if candidate and str(candidate).strip():
                        name = self.fix_arabic_name(str(candidate).strip())
                        break
                return ("checked", bool(exists or rows), name)
            except Exception as error:  # noqa: BLE001 - التحقق مش شرط للحفظ
                logging.exception("فشل التحقق من كود الشركة %s: %s", code, error)
                return ("error", str(error))

        self.run_async(work, lambda result: self._on_code_checked(form, code, result))

    def _on_code_checked(self, form, code, result):
        if form is None or result is None:
            return
        kind = result[0]
        if kind == "error":
            form.code_check_failed()
            return
        if kind != "checked":
            return
        exists, name = result[1], result[2]
        form.code_checked(exists=exists, name=name)

    def _submit_new_company(self, clean, _original=None, _unchanged=None):
        """
        إضافة شركة: صف جديد في جدول السجلات (tbl_Savedcompaniesbrokerage).

        لو الكود مسجل بالفعل في جدول الشركات مفيش أي كتابة — الشركة موجودة،
        والتعديل بيتم من «تعديل بيانات شركة أوراق مالية موجودة».
        """
        self._save_new_record(clean, self.form, screen_queries.SAVED_COMPANIES_TABLE,
                              refuse_existing=True)

    # =========================================================
    # 💾 الحفظ: إضافة صف جديد دايمًا (مفيش UPDATE ولا DELETE)
    # =========================================================
    def _save_new_record(self, values, form, table, refuse_existing=False):
        moment = datetime.datetime.now()
        try:
            user_code = identity.current_identity().get("user") or ""
        except Exception:
            user_code = ""
        if user_code in ("", "Unknown_User"):
            user_code = None

        def work():
            connection = None
            transaction = None
            try:
                engine = self.get_engine()

                missing = self._missing_columns(engine, table)
                if missing is None:
                    return ("missing_table", table)
                if missing:
                    return ("missing_columns", missing)

                connection = engine.connect()
                transaction = connection.begin()

                if refuse_existing:
                    exists_sql, exists_params = screen_queries.company_code_exists(
                        values.get("company_code"))
                    exists = int(connection.execute(
                        text(exists_sql), exists_params).scalar() or 0)
                    if exists:
                        transaction.rollback()
                        return ("exists", exists)

                sql, params = screen_queries.saved_company_insert(
                    values, moment, user_code, table)

                # عدد سجلات نفس الشركة النهارده قبل الكتابة — للاحتياطي بس
                # (سيرفر مابيبلغش بعدد الصفوف). العدّ بالكود والتاريخ، **من
                # غير CTIM**: الشركة ممكن تتسجل أكتر من مرة في نفس اليوم.
                count_sql, count_params = screen_queries.saved_company_day_count(
                    params, table)
                rows_before = int(connection.execute(
                    text(count_sql), count_params).scalar() or 0)

                result = connection.execute(text(sql), params)

                # التأكيد: عدد الصفوف اللي الـINSERT نفسه كتبها (rowcount).
                # مفيش قراءة تانية بـCTIM: نفس الشركة ممكن تتسجل أكتر من مرة
                # في نفس اليوم، والعدد مش هيساوي ١ — والقراءة كانت بتخلي
                # الشاشة تعتبر الحفظ فاشل وهو نجح.
                written = screen_queries.inserted_row_count(result)
                if written < 0:
                    # السيرفر مابلغش بالعدد: لازم يكون اتضاف صف جديد فعلًا،
                    # مش مجرد وجود سجلات للشركة النهارده.
                    rows_after = int(connection.execute(
                        text(count_sql), count_params).scalar() or 0)
                    written = 1 if rows_after > rows_before else 0
                if written < 1:
                    transaction.rollback()
                    return ("unverified", written)

                transaction.commit()
                return ("saved", written)
            except Exception as error:  # noqa: BLE001 - الرسالة بتوصل للموظف
                if transaction is not None:
                    try:
                        transaction.rollback()
                    except Exception:
                        pass
                logging.exception("فشل حفظ سجل شركة أوراق مالية: %s", error)
                return ("error", str(error))
            finally:
                if connection is not None:
                    try:
                        connection.close()
                    except Exception:
                        pass

        self.run_async(work, lambda result: self._on_save_done(form, values, result))

    @staticmethod
    def _missing_columns(engine, table):
        """
        أعمدة جدول السجلات الحقيقية من metadata الداتابيز.

        على SQL Server دي بتتقرا من ``sys.columns`` عن طريق الـinspector.
        بترجع None لو الجدول نفسه مش موجود، وقايمة الأعمدة الناقصة لو موجود.
        """
        try:
            present = [column["name"] for column in inspect(engine).get_columns(table)]
        except Exception:
            return None
        return screen_queries.saved_company_missing_columns(present)

    def _on_save_done(self, form, values, result):
        kind = result[0] if result else "error"
        if kind == "exists":
            self._form_failed(
                form,
                "الشركة دي مسجلة بالفعل في جدول الشركات. مفيش حاجة اتسجلت — "
                "أي تعديل على بياناتها بيتم من «تعديل بيانات شركة أوراق مالية موجودة».")
            self._log_step("إضافة مرفوضة: الشركة مسجلة بالفعل", values.get("company_code", ""))
            return
        if kind == "missing_table":
            self._form_failed(
                form,
                f"الجدول {result[1]} مش موجود في قاعدة البيانات. "
                "مفيش حاجة اتسجلت — راجع اسم الجدول مع الأدمن.")
            return
        if kind == "missing_columns":
            self._form_failed(
                form,
                "الجدول ناقص أعمدة لازم للحفظ: " + "، ".join(result[1]) +
                ". مفيش حاجة اتسجلت — الأعمدة دي لازم تتضاف في الداتابيز الأول.")
            return
        if kind == "unverified":
            self._form_failed(
                form,
                f"السجل مش موجود في الجدول بعد الحفظ (عدد الصفوف {result[1]}). "
                "مفيش حاجة اتسجلت — كلّم الأدمن.")
            return
        if kind != "saved":
            self._form_failed(form, result[1] if len(result) > 1 else "خطأ غير معروف")
            return

        name = values.get("company_name", "")
        self._log_step("تم حفظ سجل شركة أوراق مالية",
                       f"{values.get('company_code', '')} — {name}")
        if form is not None:
            form.saved()
        self.form = None
        messagebox.showinfo("تم", f"تم حفظ بيانات شركة «{name}» كسجل جديد.")

    # =========================================================
    # ✏️ تعديل شركة موجودة: بنحمّل أحدث سجل ونحفظ سجل جديد
    # =========================================================
    def open_edit_lookup(self):
        self.lookup = CompanyLookup(self.winfo_toplevel(), on_lookup=self._lookup_company)
        return self.lookup

    def _lookup_company(self, code):
        lookup = self.lookup
        self._last_lookup_code = code

        def work():
            try:
                engine = self.get_engine()
                sql, params = screen_queries.company_records(
                    screen_queries.COMPANIES_BROKERAGE_TABLE, code)
                with engine.connect() as connection:
                    rows = [dict(row) for row in
                            connection.execute(text(sql), params).mappings().all()]

                return ("rows", rows)
            except Exception as error:  # noqa: BLE001 - الرسالة بتوصل للموظف
                logging.exception("فشل قراءة سجلات الشركة %s: %s", code, error)
                return ("error", str(error))

        self.run_async(work, lambda result: self._on_lookup_done(lookup, code, result))

    def _on_lookup_done(self, lookup, code, result):
        kind = result[0] if result else "error"
        if kind == "error":
            if lookup is not None:
                lookup.failed(result[1])
            return
        if kind != "rows":
            return

        rows = result[1]
        if not rows:
            if lookup is not None:
                lookup.not_found(code)
            return

        newest = screen_queries.saved_company_newest(rows)
        if lookup is not None:
            try:
                lookup.destroy()
            except Exception:
                pass
        self.lookup = None
        self._log_step("تحميل أحدث سجل شركة للتعديل", f"{code} — {len(rows)} سجل")
        self._open_edit_form(newest, total=len(rows))

    def _open_edit_form(self, row, total=1):
        note = saved_record_note(row)
        if total > 1:
            note = f"{note} — الكود ده ليه {total} سجل محفوظ، وده أحدثهم"
        self.form = CompanyForm(
            self.winfo_toplevel(), mode="edit",
            values=form_values_from_row(row),
            original=dict(row or {}),
            note=note,
            on_submit=self._submit_company_edit,
        )
        return self.form

    def _submit_company_edit(self, clean, original, unchanged=()):
        values = dict(clean)
        # خانة تاريخ ما اتلمستش بتتنقل زي ما كانت بالظبط (مش بصيغة مُعاد تحويلها)
        for field in screen_queries.BROKERAGE_DATE_FIELDS:
            if field in (unchanged or ()):
                column = dict(screen_queries.BROKERAGE_FORM_FIELDS)[field]
                raw = screen_queries.brokerage_row_value(original, column)
                if raw is not None:
                    values[field] = raw
        self._save_new_record(values, self.form, screen_queries.COMPANIES_BROKERAGE_TABLE)

    # =========================================================
    # ⚠️ الأخطاء والسجل
    # =========================================================
    def _form_failed(self, form, message):
        """الفورم بيفضل مفتوح والرسالة جواه — مفيش فقدان للبيانات المكتوبة."""
        if form is not None:
            form.show_message(message)
            return
        messagebox.showerror("خطأ", message)

    def show_error(self, error):
        """خطأ عام (مفيش فورم مفتوح): رسالة واحدة مفهومة، والسجل فيه التفاصيل."""
        logging.error("خطأ في شاشة شركات الأوراق المالية: %s", error)
        messagebox.showerror("خطأ", f"{self.ERROR_TITLE}{error}")

    # الشاشة مالهاش منطقة نتايج (مفيش جدول): الحالات دي مش موجودة أصلًا،
    # والتحميل والخطأ بيظهروا في نافذة الكود أو في الفورم نفسه.
    def show_loading(self, text=None):
        return None

    def show_empty(self, message=None):
        return None

    def clear_results(self):
        return None

    def _log_step(self, description, detail=""):
        """سطر في سجل البرنامج: ``audit_log`` بيكتب في ملف اللوج بتاع المستخدم."""
        message = f"شركات الأوراق المالية: {description} — {detail}"
        logging.info(message)
        try:
            from audit_log import get_step_logger
            get_step_logger().step(screen=type(self).__name__, step="brokerage_company_save",
                                   description=description, detail=detail)
        except Exception as log_error:  # السجل مش شرط لنجاح الحفظ
            logging.debug("تعذر الكتابة في سجل الخطوات: %s", log_error)
