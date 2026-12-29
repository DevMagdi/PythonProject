# -*- coding: utf-8 -*-
"""
شاشة «تسجيل شركات الأوراق المالية» — إضافة شركة جديدة أو تعديل شركة موجودة.

الشاشة بتفتح على زرارين (طلب محمد في الفويس، 29 ديسمبر):

1. «إضافة شركة جديدة» — فورم بالحقول العشرة، والحفظ في جدول الشركات
   (``screen_queries.BROKERAGE_COMPANIES_TABLE``).
2. «تعديل بيانات شركة أوراق مالية موجودة» — نافذة كود الشركة، وبمجرد ما الكود
   يتكتب الشاشة بتقرا سجلات الشركة وتحمّل **آخر سجل** ليها (الأحدث في تاريخ
   السعر) في نفس الفورم، والموظف يعدّل ويحفظ.

القراءة والكتابة كلها في ``screen_queries`` (منطق نقي ومختبر)، والتحقق كله في
``screen_queries.brokerage_company_clean``. الشاشة دي واجهة وتنسيق بس.

ملاحظات على القرارات اللي في الكود:
- مفيش حقل فرع: الجدول مفيهوش عمود فرع، والكود هو المفتاح.
- القراءة بكود الشركة بترجع كل سجلاتها (الكود مش فريد)، والاختيار لآخر سجل
  بيحصل في ``screen_queries.brokerage_latest_row``.
- التعديل بيطابق السجل الأصلي بكل أعمدته، لأن الجدول مفيهوش مفتاح أساسي معروف
  والكود مش فريد — أي مطابقة أوسع كانت هتعدّل سجل تاني بالغلط.
"""
import logging

import customtkinter as ctk
from sqlalchemy import text
from tkinter import messagebox

import screen_queries

from gui.base_inquiry_page import BaseInquiryPage
from gui.brokerage_company_form import (
    ADD_TITLE, EDIT_TITLE, CompanyForm, CompanyLookup, form_values_from_row, record_note,
)
from gui.constants import (
    BG_MAIN, CARD_BG, FIB_GOLD, FIB_GOLD_TEXT, FIB_GREEN, FIB_GREEN_DARK, TEXT_DARK, TEXT_MUTED,
)

RADIUS_CARD = 16
RADIUS_FIELD = 10
BORDER_SOFT = "#E2E8F0"


def _is_sql_server(engine):
    """المحرك على SQL Server؟ (الاختبارات بتشغّل SQLite)."""
    dialect = getattr(engine, "dialect", None)
    return str(getattr(dialect, "name", "")).lower() == "mssql"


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
                                on_submit=self._submit_new_company)
        return self.form

    def _submit_new_company(self, clean, _original=None, _unchanged=None):
        """حفظ شركة جديدة — الإدخال في الخلفية، والفورم هو اللي بيعرض النتيجة."""
        form = self.form

        def work():
            engine = None
            connection = None
            transaction = None
            try:
                engine = self.get_engine()
                connection = engine.connect()
                transaction = connection.begin()
                if _is_sql_server(engine):
                    # من غيرها أي trigger في الجدول بيرجّع rowcount = -1
                    connection.exec_driver_sql("SET NOCOUNT ON")

                sql, params = screen_queries.brokerage_company_insert(clean)
                inserted = connection.execute(text(sql), params).rowcount

                # التأكيد الحقيقي: السجل موجود في الجدول؟ (rowcount لوحده مش دليل)
                count_sql, count_params = screen_queries.brokerage_company_record_count(clean)
                matches = connection.execute(text(count_sql), count_params).scalar()

                if inserted == 0:
                    # الجملة نفسها رفضت الإدخال: السجل موجود بالفعل
                    transaction.rollback()
                    return ("duplicate",)
                if int(matches or 0) < 1:
                    transaction.rollback()
                    return ("unverified",
                            "السيرفر قال إن السجل اتكتب، لكن السجل مش موجود في الجدول. "
                            "مفيش حاجة اتسجلت — كلّم الأدمن.")
                transaction.commit()
                return ("inserted", int(matches or 0))
            except Exception as error:  # noqa: BLE001 - الرسالة بتوصل للموظف
                if transaction is not None:
                    try:
                        transaction.rollback()
                    except Exception:
                        pass
                logging.exception("فشل تسجيل شركة أوراق مالية: %s", error)
                return ("error", str(error))
            finally:
                if connection is not None:
                    try:
                        connection.close()
                    except Exception:
                        pass

        self.run_async(work, lambda result: self._on_insert_done(form, clean, result))

    def _on_insert_done(self, form, clean, result):
        kind = result[0] if result else "error"
        if kind == "error":
            self._form_failed(form, result[1])
            return
        if kind == "duplicate":
            # الجملة نفسها اللي رفضت الإدخال: نفس الكود والاسم والكوبون وتاريخ السعر
            self._form_failed(
                form,
                "السجل ده مسجل بالفعل لنفس الشركة بنفس رقم الكوبون ونفس تاريخ السعر. "
                "لو عايز تغيّر بياناته استخدم «تعديل بيانات شركة أوراق مالية موجودة».")
            self._log_step("إضافة مرفوضة: السجل مكرر", clean.get("company_code", ""))
            return
        if kind == "unverified":
            self._form_failed(form, result[1])
            self._log_step("إضافة غير مؤكدة", clean.get("company_code", ""))
            return
        if kind != "inserted":
            return
        if result[1] == 0:
            # الجملة نفسها اللي رفضت الإدخال: نفس الكود ونفس الاسم موجودين
            self._form_failed(
                form,
                "السجل ده مسجل بالفعل لنفس الشركة بنفس رقم الكوبون ونفس تاريخ السعر. "
                "لو عايز تغيّر بياناته استخدم «تعديل بيانات شركة أوراق مالية موجودة».")
            self._log_step("إضافة مرفوضة: الشركة مكررة", clean.get("company_code", ""))
            return

        self._log_step("تم تسجيل شركة أوراق مالية",
                       f"{clean.get('company_code', '')} — {clean.get('company_name', '')}")
        if form is not None:
            form.saved()
        self.form = None
        messagebox.showinfo("تم", f"تم تسجيل شركة «{clean.get('company_name', '')}».")

    # =========================================================
    # ✏️ تعديل شركة موجودة
    # =========================================================
    def open_edit_lookup(self):
        self.lookup = CompanyLookup(self.winfo_toplevel(), on_lookup=self._lookup_company)
        return self.lookup

    def _lookup_company(self, code):
        """قراءة سجلات الشركة بكودها — القراءة في الخلفية، والنافذة بتستنى."""
        lookup = self.lookup
        self._last_lookup_code = code

        def work():
            try:
                engine = self.get_engine()
                # سقف الصفوف (query_cap) مش مستخدم هنا بقصد: القراءة بكود شركة
                # واحدة وبترجّع سجلات الشركة نفسها (عشرات، مش حركة ملايين)،
                # والشاشة محتاجة **كل** السجلات عشان تختار الأحدث — أي TOP كان
                # ممكن يخفي أحدث سجل بصمت، وده أسوأ من السقف اللي بيمنعه.
                sql, params = screen_queries.brokerage_company_records(code)
                with engine.connect() as connection:
                    rows = [dict(row) for row in
                            connection.execute(text(sql), params).mappings().all()]
                return ("rows", rows)
            except Exception as error:  # noqa: BLE001 - الرسالة بتوصل للموظف
                logging.exception("فشل قراءة شركة أوراق مالية بالكود %s: %s", code, error)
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

        latest = screen_queries.brokerage_latest_row(rows)
        if lookup is not None:
            try:
                lookup.destroy()
            except Exception:
                pass
        self.lookup = None
        self._log_step("تحميل آخر سجل شركة للتعديل",
                       f"{code} — {len(rows)} سجل")
        self._open_edit_form(latest, total=len(rows))

    def _open_edit_form(self, row, total=1):
        note = f"آخر سجل: {record_note(row)}"
        if total > 1:
            note = f"{note} — الكود ده ليه {total} سجلات، وده آخرهم"
        self.form = CompanyForm(
            self.winfo_toplevel(), mode="edit",
            values=form_values_from_row(row),
            original=dict(row or {}),
            note=note,
            on_submit=self._submit_company_edit,
        )
        return self.form

    def _submit_company_edit(self, clean, original, unchanged=()):
        """تعديل السجل المحمّل — كله في ترانزاكشن واحدة، والكوميت بعد التأكيد بس."""
        form = self.form
        values = dict(clean)

        # خانة تاريخ ما اتلمستش بتتكتب زي ما كانت بالظبط: "20261201 13:20"
        # مايتبدّلش بـ"20261201" لمجرد إن الموظف عدّل خانة تانية.
        for field in screen_queries.BROKERAGE_DATE_FIELDS:
            if field in (unchanged or ()):
                column = dict(screen_queries.BROKERAGE_FORM_FIELDS)[field]
                raw = screen_queries.brokerage_row_value(original, column)
                if raw is not None:
                    values[field] = raw

        def work():
            engine = None
            connection = None
            transaction = None
            try:
                engine = self.get_engine()
                connection = engine.connect()
                transaction = connection.begin()
                if _is_sql_server(engine):
                    connection.exec_driver_sql("SET NOCOUNT ON")

                update_sql, update_params = screen_queries.brokerage_company_update(
                    values, original)
                updated = connection.execute(text(update_sql), update_params).rowcount

                count_sql, count_params = screen_queries.brokerage_company_record_count(values)
                matches = int(connection.execute(text(count_sql), count_params).scalar() or 0)

                if updated not in (1, -1) or matches < 1:
                    # مش صف واحد بالظبط، أو السجل مش موجود بعد التعديل: مفيش كوميت
                    transaction.rollback()
                    if updated == 0:
                        if matches >= 1:
                            return ("conflict", matches)
                        return ("stale", updated)
                    return ("ambiguous", updated)

                transaction.commit()
                return ("updated", matches)
            except Exception as error:  # noqa: BLE001 - الرسالة بتوصل للموظف
                if transaction is not None:
                    try:
                        transaction.rollback()
                    except Exception:
                        pass
                logging.exception("فشل تعديل شركة أوراق مالية: %s", error)
                return ("error", str(error))
            finally:
                if connection is not None:
                    try:
                        connection.close()
                    except Exception:
                        pass

        self.run_async(work, lambda result: self._on_edit_done(form, values, result))

    def _on_edit_done(self, form, clean, result):
        kind = result[0] if result else "error"
        if kind == "error":
            self._form_failed(form, result[1])
            return
        if kind == "conflict":
            self._form_failed(
                form,
                "فيه سجل تاني لنفس الشركة بنفس رقم الكوبون ونفس تاريخ السعر، "
                "فالتعديل كان هيعمل تكرار. غيّر رقم الكوبون أو تاريخ السعر.")
            return
        if kind == "stale":
            self._form_failed(
                form,
                "مفيش سجل مطابق للبيانات اللي اتقرت — يبدو إن حد عدّل السجل أو مسحه "
                "في نفس الوقت. مفيش حاجة اتعدلت، ابحث بالكود تاني.")
            return
        if kind == "ambiguous":
            self._form_failed(
                form,
                f"السيرفر قال إن {result[1]} سجل اتأثروا، والصح صف واحد بس. "
                "اترجع كل حاجة والتعديل ماحصلش — كلّم الأدمن (فيه سجلات مكررة في الجدول).")
            return
        if kind != "updated":
            return

        self._log_step("تم تعديل بيانات شركة أوراق مالية",
                       f"{clean.get('company_code', '')} — {clean.get('company_name', '')}")
        if form is not None:
            form.saved()
        self.form = None
        messagebox.showinfo("تم", f"تم تعديل بيانات شركة «{clean.get('company_name', '')}».")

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
