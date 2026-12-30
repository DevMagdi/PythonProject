# -*- coding: utf-8 -*-
"""
شاشة «حركة أوراق مالية» — تسجيل الحركة المحاسبية لعملاء البنك (أوراق مالية).

مبنية بنفس شكل شاشة «الشيكات والكمبيالات»: ``BaseInquiryPage`` + ``DataTable``
والاستعلامات في ``screen_queries`` بقيم مربوطة (parameters) مش f-string.

المدخلات الخمسة (زي ما محمد طلبهم): الفرع (قائمة)، اسم الحساب، رقم الملف،
كود الشركة، كود العملة (قائمة).

قواعد الشاشة:
- الجداول تلاتة بس: سجل الحركات (القائمة)، الرصيد (FSHR)، وشركات الأوراق
  المالية (الاسم). مفيش جدول حركة مستورد ولا جدول ملفات.
- الحركة من ``tbl_companiestransactionsHistory`` على المفتاح الخمسة
  (NBR، NCLNT، NDOC، NCOM، NCUR)، والرصيد من ``tbl_companiestransactionUpdate``
  بنفس المفتاح. الرصيد بيتقرا مرتين وبطريقتين مختلفتين: **قراءة عادية من غير
  قفل** مرة واحدة لكل بحث بتتعرض كخانة «عدد الأسهم» (FSHR) في كارت المفتاح
  بعد «العملة»، و**قراءة مقفولة** جوه ترانزاكشن الحفظ (فحص الخصم والتحديث
  المشروط). جدول الحركات مافيهوش عمود رصيد: عمود «عدد الأسهم» في الجدول
  (NSHR) رقم الحركة نفسها، وخانة الكارت رقم رصيد المفتاح.
- اسم العميل من المسار المشترك (``statement_balance.client_display_name`` ←
  ``load_client_identity``): البيانات الأساسية بالفرع، وبعدها الملغاة بعلامتها.
- اسم الشركة من ``Tbl_companiesBrokerage`` بكود الشركة (ccom ← cname).
- نوع العملية بيتقري زي ما المستخدم كاتبه: (٢) إضافة، (٤) خصم.
- الملف اللي اتسجل أكتر من مرة في نفس اليوم بيتعلّم في خانة الملاحظات.
- أسماء الجداول والأعمدة كلها في ``screen_queries`` — مفيش اسم جدول هنا.
"""
import datetime
import logging

import customtkinter as ctk
import pandas as pd
from sqlalchemy import text
from tkinter import messagebox

import identity
import screen_queries
from gui.securities_movement_form import MovementForm, MovementRejected
import statement_balance
from utils import safe_table

from gui import query_cap
from gui.base_inquiry_page import BaseInquiryPage
from gui.components import DataTable
from gui.constants import (
    CARD_BG, DB_UNAVAILABLE_MESSAGE, ERROR_RED, FIB_GOLD, FIB_GOLD_TEXT, FIB_GREEN,
    FIB_GREEN_DARK, TEXT_DARK, TEXT_MUTED,
)
from gui.table_model import DATE, TEXT, column


logger = logging.getLogger(__name__)

# =========================================================
# 🎨 مقياس التصميم: نص ومسافات وحواف — أرقام قليلة ومستخدمة في كل حتة
# =========================================================
RADIUS_CARD = 16
RADIUS_FIELD = 10
BORDER_SOFT = "#E2E8F0"
BORDER_FIELD = "#CBD5E1"
ZEBRA_ROW = "#F8FAFC"
PAGE_PAD = 20
TEXT_FAINT = "#94A3B8"
DANGER_BG = "#FEF2F2"


def _font(size, weight="normal"):
    """خط واحد لكل الشاشة: Segoe UI اللي بييجي مع ويندوز."""
    return ("Segoe UI", size, weight)



# مستوى العزل اللي الحفظ بيثبّته على الاتصال بنفسه، مش بيورثه من السيرفر.
# تلميحات القفل (UPDLOCK, HOLDLOCK) في ``securities_balance_row`` و
# ``securities_next_serial_query`` بتشتغل تحت READ COMMITTED (أو RCSI) بس:
# تحت SNAPSHOT القفل بيتجاهَل والقراءة بتاخد نسخة من قبل التعديل، فضياع
# التحديث بيرجع من غير ما حد ياخد باله. عشان كده بنثبّت المستوى هنا صريح بدل
# ما نعتمد على إعداد السيرفر أو على محرك مبني في مكان تاني.
SAVE_ISOLATION_LEVEL = "READ COMMITTED"

# محاولة واحدة زيادة لو السيرفر اختار الترانزاكشن ضحية deadlock (خطأ 1205).
SAVE_ATTEMPTS = 2


def _is_sql_server(engine):
    """المحرك على SQL Server؟ (SQLite في الاختبارات مالهاش مستوى عزل بالاسم ده)."""
    dialect = getattr(engine, "dialect", None)
    return str(getattr(dialect, "name", "")).lower() == "mssql"


def _save_connection(engine):
    """
    اتصال الحفظ، بمستوى عزل مثبّت على SQL Server.

    ``execution_options`` قبل بداية الترانزاكشن: SQL Server بياخد الأمر
    ``SET TRANSACTION ISOLATION LEVEL READ COMMITTED`` على الاتصال، فحتى لو
    الداتابيز أو الجلسة متظبطة على SNAPSHOT، الحفظ ده بيمشي بـREAD COMMITTED
    وتلميحات القفل بتبقى فعّالة.
    """
    connection = engine.connect()
    if _is_sql_server(engine):
        connection = connection.execution_options(isolation_level=SAVE_ISOLATION_LEVEL)
    return connection


def _is_deadlock_error(error):
    """خطأ 1205 (deadlock victim) من SQL Server، أو نص رسالته."""
    original = getattr(error, "orig", error)
    args = getattr(original, "args", ()) or ()
    if args and str(args[0]).strip() == "1205":
        return True
    message = str(original).lower()
    return "deadlock" in message or "1205" in message


class SecuritiesMovementPage(BaseInquiryPage):
    """حركة أوراق مالية — فرع + حساب + ملف + شركة + عملة."""

    TITLE = "تسجيل الحركة المحاسبية لعملاء البنك (أوراق مالية)"
    SEARCH_PLACEHOLDER = "رقم الملف..."
    SEARCH_LABEL = "رقم الملف:"
    EMPTY_MESSAGE = "🔍 لا توجد حركة أوراق مالية بالبيانات المحددة"
    LOADING_TEXT = "جاري البحث في قاعدة البيانات…"
    START_HINT = ("اكتب رقم الملف واسم الحساب وكود الشركة، واختار العملة والفرع، "
                  "وبعدين اضغط بحث")
    CLIENT_MISSING = "مش موجود في البيانات الأساسية"
    CLIENT_FAILED = "تعذر الجلب"
    COMPANY_MISSING = "مش موجودة في جدول الشركات"
    COMPANY_FAILED = "تعذر الجلب"
    BALANCE_FAILED = "تعذر الجلب"
    BALANCE_MISSING = "—"
    # أعمدة الجدول في مكان واحد: الجدول بيتبني بيها، والـDataFrame الفاضي وقت
    # الانتظار بيتعمل بنفس المفاتيح، فمفيش قايمة أعمدة تانية تتفرّع عنها.
    MOVEMENT_COLUMNS = (
        column("op_type", "نوع العملية", TEXT, 110),
        column("serial", "رقم الحركة", TEXT, 110),
        column("move_date", "تاريخ الحركة", DATE, 120),
        column("move_time", "وقت الحركة", TEXT, 100),
        column("op_code2", "كود الحركة (٢)", TEXT, 120),
        column("shares", "عدد الأسهم", TEXT, 110),
        column("employee", "كود الموظف", TEXT, 110),
        # الملاحظات هي العمود اللي بيثبّت الصف: أوسع عمود وأكبر وزن تمدد
        column("note", "ملاحظات", TEXT, 300, min_width=240, weight=2),
    )

    # =========================================================
    # 🧩 البناء
    # =========================================================
    def build(self):
        self._current_df = pd.DataFrame()
        self._file_no = "—"
        self._account = "—"
        self._client_no = "—"
        self._client_name = "—"
        self._company = "—"
        self._company_name = "—"
        self._branch_label = "—"
        self._currency_name = "—"
        self._more = False
        self._balance_shares = self.BALANCE_MISSING
        self._duplicated_days = set()
        self._key_context = None
        self._client_error = ""
        self._log_lines = []
        self._build_movement_bar()
        self._show_start_hint()
        # الاسم -> الكود، من نفس القائمة اللي في القائمة: مفيش استعلام وقت البحث
        self._currency_by_name = {}
        self._currencies_loaded = False

    # =========================================================
    # 🎨 الهيدر: أخضر المؤسسة + خط ذهبي رفيع + العنوان على اليمين
    # =========================================================
    def _build_header(self):
        """
        نفس هوية باقي الشاشات، بمقاس أريح: 72 بكسل و22 نقطة للعنوان.

        الخط الذهبي هو الأكسنت الوحيد في الصفحة، فمش بيتكرر في أي مكان تاني.
        """
        header = ctk.CTkFrame(self.main_container, fg_color=FIB_GREEN, height=64,
                              corner_radius=0)
        header.pack(fill="x")
        header.pack_propagate(False)
        ctk.CTkFrame(self.main_container, fg_color=FIB_GOLD, height=3,
                     corner_radius=0).pack(fill="x")
        ctk.CTkLabel(header, text=self.TITLE, font=_font(20, "bold"),
                     text_color=CARD_BG).pack(side="right", padx=28, pady=14)

    # =========================================================
    # 🔍 كارت البحث
    # =========================================================
    def _build_search_area(self):
        """
        كارت واحد أبيض: عنوان صغير، وتحته الحقول بعناوينها فوقها.

        الترتيب من اليمين: الفرع، العملة، اسم الحساب، كود الشركة، رقم الملف،
        وزر البحث الأساسي على الشمال. التخطيط بـ``grid`` مش ``pack`` عشان
        الأعمدة تفضل في مكانها على أي عرض شاشة.
        """
        card = ctk.CTkFrame(self.main_container, fg_color=CARD_BG, corner_radius=RADIUS_CARD,
                            border_width=1, border_color=BORDER_SOFT)
        card.pack(fill="x", padx=PAGE_PAD, pady=(14, 10))

        ctk.CTkLabel(card, text="بيانات البحث", font=_font(11, "bold"),
                     text_color=TEXT_MUTED).pack(anchor="e", padx=22, pady=(10, 0))

        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(fill="x", padx=16, pady=(2, 10))

        groups = []
        if self.SHOW_BRANCH:
            group = self._new_group(row, "الفرع")
            self.branch_box, self.branch_combo = self._create_branch_combo(group)
            self.branch_box.pack()
            groups.append(group)
            self._schedule_branch_load()

        group = self._new_group(row, "العملة")
        self.currency_box, self.currency_combo = self._create_currency_combo(group)
        self.currency_box.pack()
        groups.append(group)

        group = self._new_group(row, "اسم الحساب")
        self.account_entry = self._entry(group, "اسم الحساب...", 170)
        self.account_entry.pack()
        groups.append(group)

        group = self._new_group(row, "كود الشركة")
        self.company_entry = self._entry(group, "كود الشركة...", 130)
        self.company_entry.pack()
        groups.append(group)

        group = self._new_group(row, "رقم الملف")
        self.search_entry = self._entry(group, self.SEARCH_PLACEHOLDER, 150)
        self.search_entry.pack()
        self.search_entry.bind("<Return>", lambda _event: self.on_search())
        groups.append(group)

        self.btn_search = ctk.CTkButton(
            row, text="بحث", font=_font(14, "bold"),
            fg_color=FIB_GREEN, hover_color=FIB_GREEN_DARK, text_color="#FFFFFF",
            width=110, height=44, corner_radius=RADIUS_FIELD, command=self.on_search,
        )

        for index, group in enumerate(groups):
            group.grid(row=0, column=len(groups) - index, sticky="e", padx=6)
        self.btn_search.grid(row=0, column=0, sticky="w", padx=(2, 6), pady=(18, 0))
        # العمود الأول بيتوسّع: الزر يفضل على الشمال، والحقول على اليمين،
        # والمساحة الزايدة تقع بينهم مش بعد آخر حقل.
        row.grid_columnconfigure(0, weight=1)

    def _entry(self, parent, placeholder, width):
        """مربع إدخال بحد رفيع — العنوان بيتحط فوقه في ``_group``."""
        return ctk.CTkEntry(parent, font=_font(14, "bold"), justify="center",
                            placeholder_text=placeholder, width=width, height=44,
                            corner_radius=RADIUS_FIELD, border_color=BORDER_FIELD)

    def _new_group(self, parent, label):
        """عمود واحد: عنوان صغير فوق، والويدجت بيتحط جواه في السطر اللي بعده."""
        group = ctk.CTkFrame(parent, fg_color="transparent")
        ctk.CTkLabel(group, text=label, font=_font(11, "bold"),
                     text_color=TEXT_MUTED).pack(anchor="e", pady=(0, 4))
        return group

    def _create_currency_combo(self, parent):
        """قائمة العملات بالـ Premium Select لو متاح، وإلا CTkComboBox."""
        app = self.app
        if app is not None and hasattr(app, "_create_premium_select"):
            return app._create_premium_select(
                parent, values=["جاري التحميل..."], default="جاري التحميل...", title="اختر العملة"
            )
        combo = ctk.CTkComboBox(parent, font=_font(13, "bold"), justify="right",
                                width=180, height=44, corner_radius=RADIUS_FIELD,
                                border_color=BORDER_FIELD, values=["جاري التحميل..."])
        return combo, combo

    def _build_results_area(self):
        """
        منطقة النتائج إطار عادي مش صفحة بتسكرول.

        الجدول نفسه هو اللي بيسكرول رأسيًا، فلو حطيناه جوّا صفحة بتسكرول بياخد
        عرضه الطبيعي (مجموع عروض الأعمدة) وبيطلع برّه الشاشة.
        """
        self.results_scroll = ctk.CTkFrame(self.main_container, fg_color="transparent")
        self.results_scroll.pack(fill="both", expand=True, padx=PAGE_PAD, pady=(0, 8))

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

        # جدول الفرع اللي فيه البيانات الأساسية للعملاء — زي باقي الشاشات.
        # كود الفرع جاي من قائمة الفروع كنص، ولو العمود رقمي فيه NULL بيكوّن
        # float في باندس فيطلع «32.0» بدل «32»؛ التطبيع ده بيرجّعه «32» عشان
        # شرط BBR يطابق صف العميل بدل ما البحث يرجع فاضي من غير أي خطأ.
        branch_code = self._normalize_branch_code(branch_code)
        mapping = getattr(self.app, "branch_table_mapping", {}) or {}
        table_name = mapping.get(str(branch_code).strip())
        if not table_name:
            messagebox.showerror("خطأ", f"لا يوجد جدول مربوط بالفرع (BranchCode={branch_code})")
            return
        try:
            table_name = safe_table(table_name)
        except ValueError as tbl_err:
            messagebox.showerror("خطأ", f"اسم جدول غير صالح لهذا الفرع: {tbl_err}")
            return

        self._branch_label = branch_name
        self._branch_code = branch_code
        self._currency_code = currency_code
        self._file_no = file_no
        self._account = account
        self._company = company_code
        self._currency_name = currency_name
        self.show_loading()

        def work():
            engine = self.get_engine()
            if not engine:
                raise Exception(DB_UNAVAILABLE_MESSAGE)

            # كل خطوة بتتسجل بقيمها ونتيجتها: ده اللي بيتقرا في
            # FIB_ETL_logs_<user>.log لما العميل يقول «مفيش حاجة ظاهرة».
            self._log_step(
                "بداية البحث",
                f"فرع={branch_code} جدول الفرع={table_name} حساب={account} "
                f"ملف={file_no} شركة={company_code} عملة={currency_code}",
            )

            # خانة «اسم الحساب» ممكن تكون رقم أو اسم: الاسم بيتحوّل لرقم الأول
            client_error = ""
            try:
                client_no = self._resolve_account(engine, account, branch_code)
                self._log_step("رقم العميل", f"اتحدد={client_no}")
            except ValueError as resolve_error:
                # السبب بيتقال للموظف زي ما هو (اسم مطابق لأكتر من عميل، أو
                # مفيش عميل بالاسم) — السجل لوحده مش كفاية.
                client_no = ""
                client_error = str(resolve_error)
                self._log_step("رقم العميل", f"مرفوض: {client_error}")

            client_name = self.CLIENT_MISSING
            if client_no:
                def read_named(sql_text, params):
                    return query_cap.read_sql(text(sql_text), engine, params=params)

                # اسم العميل: البيانات الأساسية بالفرع، وبعدها الملغاة بعلامتها —
                # نفس المسار المشترك اللي كل الشاشات بتستخدمه.
                try:
                    found = statement_balance.client_display_name(
                        read_named, table_name, client_no, str(branch_code).strip(),
                        fix=self.fix_arabic_name,
                        client_variants=statement_balance.client_number_variants(client_no),
                        branch_variants=statement_balance.branch_number_variants(branch_code),
                    )
                except Exception as cl_err:
                    logging.warning("تعذر جلب اسم العميل: %s", cl_err)
                    found = self.CLIENT_FAILED
                if found in ("", None, statement_balance.CLIENT_UNKNOWN):
                    client_name = self.CLIENT_MISSING
                elif found == statement_balance.CLIENT_NAME_TIMEOUT:
                    client_name = self.CLIENT_FAILED
                else:
                    client_name = found
                self._log_step("اسم العميل", f"النتيجة={client_name}")

            company_name = self._company_name_of(engine, company_code)
            self._log_step("اسم الشركة", f"كود={company_code} النتيجة={company_name}")

            duplicated_days = set()
            balance_shares = self.BALANCE_MISSING
            df = pd.DataFrame(columns=[col.key for col in self.MOVEMENT_COLUMNS])
            more = False
            if client_no:
                duplicated_days = self._duplicate_days(engine, file_no, branch_code)
                # الرصيد قراءة واحدة لكل بحث، قبل الحركة (الحركة آخر قراءة
                # في الشاشة لأن علامة «فيه أكتر» بتتقرا بعدها)
                balance_shares = self._read_balance_shares(
                    engine, branch_code, client_no, file_no, company_code, currency_code)
                sql, params = screen_queries.securities_movement_rows(
                    branch_code, client_no, file_no, company_code, currency_code
                )
                df = query_cap.read_sql(text(sql), engine, params=params)
                # علامة «فيه أكتر» بتتقرأ بعد قراءة الحركة نفسها (آخر قراءة في الشاشة)
                more = query_cap.LAST_RESULT_MORE["more"]
                self._log_step(
                    "حركات الملف",
                    f"عدد الصفوف={0 if df is None else len(df)} فيه_أكتر={more} "
                    f"أيام_متكررة={len(duplicated_days)}",
                )
            return (client_no, client_name, company_name, duplicated_days, df, more,
                    client_error, balance_shares)


        self.run_async(work, self._on_data_loaded)

    @staticmethod
    def _normalize_branch_code(branch_code):
        """
        كود الفرع زي ما هو في TBL_Branches: نص من غير كسور عشرية.

        القائمة بتبني الأكواد بـ``fillna("").astype(str)``، ولو العمود رقمي وفيه
        NULL واحد بيكوّن float فيطلع «32.0»؛ و«32.0» مايطابقش BBR = 32 في أي
        استعلام، فالنتيجة تبقى فاضية من غير رسالة. التطبيع هنا بيرجّعه «32».
        """
        text = "" if branch_code is None else str(branch_code).strip()
        if text.endswith(".0"):
            text = text[:-2]
        return text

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

    def _build_movement_bar(self):
        """
        شريط الحركة تحت خالص: «إضافة» أساسي أخضر، و«خصم» تانوي بحد ذهبي.

        بيتحجز مكانه **قبل** منطقة النتائج (``before=``) عشان مايتقصّش: منطقة
        النتائج بتتمدد، ولو اتحجزت الأول كانت هتاخد المساحة كلها وتسيب الشريط
        برّه الشاشة.

        الزرارين مايشتغلوش قبل بحث ناجح، لأن الحركة محتاجة المفتاح الخمسة.
        """
        bar = ctk.CTkFrame(self.main_container, fg_color=CARD_BG, corner_radius=0, height=64)
        bar.pack(side="bottom", fill="x", before=self.results_scroll)
        bar.pack_propagate(False)
        ctk.CTkFrame(bar, fg_color=BORDER_SOFT, height=1, corner_radius=0).pack(side="top", fill="x")
        self._movement_bar = bar

        buttons = ctk.CTkFrame(bar, fg_color="transparent")
        buttons.pack(side="right", padx=22, pady=10)

        self.add_button = ctk.CTkButton(
            buttons, text="إضافة", font=_font(15, "bold"),
            fg_color=FIB_GREEN, hover_color=FIB_GREEN_DARK, text_color="#FFFFFF",
            width=150, height=44, corner_radius=RADIUS_FIELD,
            command=lambda: self.open_movement_form(screen_queries.SECURITIES_ADD),
        )
        self.add_button.pack(side="right")

        self.deduct_button = ctk.CTkButton(
            buttons, text="خصم", font=_font(15, "bold"),
            fg_color=CARD_BG, hover_color="#FDF6E9", text_color=FIB_GOLD_TEXT,
            border_width=1, border_color=FIB_GOLD,
            width=150, height=44, corner_radius=RADIUS_FIELD,
            command=lambda: self.open_movement_form(screen_queries.SECURITIES_DEDUCT),
        )
        self.deduct_button.pack(side="right", padx=(0, 10))

        self._set_movement_buttons(enabled=False)

    def _set_movement_buttons(self, enabled):
        state = "normal" if enabled else "disabled"
        for button in (getattr(self, "add_button", None), getattr(self, "deduct_button", None)):
            if button is not None:
                try:
                    button.configure(state=state)
                except Exception as exc:  # الشاشة بتتقفل
                    logging.warning("تعذر تحديث زر الحركة: %s", exc)

    # =========================================================
    # 🧾 الفورم: عدد الأسهم + التاريخ والوقت + كود الموظف
    # =========================================================
    def open_movement_form(self, kind):
        if not self._key_context:
            messagebox.showwarning("تنبيه", "اعمل بحث الأول — الحركة محتاجة الفرع والحساب والملف والشركة والعملة")
            return None
        employee = identity.current_identity()["user"]
        form = MovementForm(self.winfo_toplevel(), kind=kind, employee=employee,
                            on_save=self._submit_movement)
        return form

    def _submit_movement(self, kind, shares):
        """حفظ الحركة: تحقق، بعدين شغل في الخلفية."""
        shares_number = screen_queries.securities_parse_shares(shares)
        if shares_number is None:
            messagebox.showwarning("تنبيه", "عدد الأسهم لازم يكون رقم صحيح أكبر من صفر")
            return False

        context = dict(self._key_context or {})
        if not context:
            messagebox.showwarning("تنبيه", "اعمل بحث الأول")
            return False

        moment = datetime.datetime.now()

        def work():
            engine = self.get_engine()
            if not engine:
                raise Exception(DB_UNAVAILABLE_MESSAGE)
            try:
                return self._apply_movement(engine, context, kind, shares_number, moment)
            except MovementRejected as rejection:
                return ("rejected", str(rejection), 0)

        self.run_async(work, self._on_movement_saved)
        return True

    def _apply_movement(self, engine, context, kind, shares, moment):
        """
        الحركة كلها جوه ترانزاكشن واحدة: قراءة مقفولة، فحص، إدخال الهيستوري،
        بعدين تحديث الرصيد نسبيًا. أي رفض أو فشل بيرمي، والترانزاكشن بترجع كلها.

        كل القراءات اللي بتقرر (الرصيد، التكرار، رقم النمارة) بتحصل على **نفس**
        الاتصال المقفول — مش على اتصال تاني بره الترانزاكشن.
        """
        operation = screen_queries.securities_operation_code(kind)
        day = moment.strftime("%Y%m%d")
        employee = identity.current_identity()["user"]

        for attempt in range(1, SAVE_ATTEMPTS + 1):
            try:
                return self._save_once(engine, context, kind, shares, moment,
                                       operation, day, employee)
            except MovementRejected:
                raise
            except Exception as error:
                if not _is_deadlock_error(error):
                    raise
                if attempt >= SAVE_ATTEMPTS:
                    # محاولة واحدة ما كفتش: الحركة ماحصلتش، والموظف بيشوف سبب
                    # مفهوم بدل رسالة السيرفر الخام
                    raise MovementRejected(
                        "السيرفر رفض الحفظ مرتين بسبب تعارض لحظي (deadlock) — "
                        "مفيش حاجة اتسجلت، جرّب تحفظ تاني"
                    ) from error
                logger.warning("الحفظ ارتطم بـdeadlock (محاولة %s من %s): %s",
                               attempt, SAVE_ATTEMPTS, error)

    def _save_once(self, engine, context, kind, shares, moment, operation, day, employee):
        """محاولة حفظ واحدة: اتصال بعزل مثبّت، وترانزاكشن واحدة جواه."""
        connection = _save_connection(engine)
        try:
            with connection.begin():
                return self._apply_in_transaction(
                    connection, context, kind, shares, moment, operation, day, employee)
        finally:
            connection.close()

    def _apply_in_transaction(self, connection, context, kind, shares, moment,
                              operation, day, employee):
        def run(sql_text, params):
            return connection.execute(text(sql_text), params)

        keys = (context["branch_code"], context["account"], context["file_no"],
                context["company"], context["currency"])

        # ١) الرصيد — قراءة مقفولة (UPDLOCK, HOLDLOCK) جوه الترانزاكشن
        balance_sql, balance_params = screen_queries.securities_balance_row(*keys)
        row = run(balance_sql, balance_params).mappings().first()
        if row is None:
            raise MovementRejected("مش موجود — مفيش صف رصيد للمفتاح ده في جدول التحديث")

        # المفاتيح بالشكل المخزّن نفسه — الهيستوري بيتكتب بنفس القيم دي
        stored = (row["branch"], row["account"], row["file_no"], row["company"], row["currency"])
        balance = int(row["shares"] or 0)

        # ٢) نفس الحركة بالظبط في نفس اليوم ممنوعة (على الهيستوري، بالشكل المخزّن)
        duplicate_sql, duplicate_params = screen_queries.securities_history_duplicate_count(
            *stored, day, operation, shares)
        matches = run(duplicate_sql, duplicate_params).scalar()
        if int(matches or 0) > 0:
            raise MovementRejected(
                "الحركة دي مسجلة قبل كده النهاردة بنفس الأرقام — ممنوع تسجيل نفس الحركة مرتين في نفس اليوم"
            )

        # ٣) الخصم: صفر أو أكبر من الرصيد ممنوع — قبل أي كتابة
        if kind == screen_queries.SECURITIES_DEDUCT:
            allowed, message = screen_queries.securities_deduction_check(balance, shares)
            if not allowed:
                raise MovementRejected(message)

        # ٤) رقم النمارة (nseq) — جوه نفس الترانزاكشن وبقفل على المفتاح واليوم
        serial_sql, serial_params = screen_queries.securities_next_serial_query(*stored, day)
        serial_value = run(serial_sql, serial_params).scalar()
        try:
            serial = str(int(float(serial_value or 1)))
        except (TypeError, ValueError):
            serial = "1"

        # ٥) الهيستوري الأول: هو الحركة نفسها، ولو مااتكتبش الرصيد مايتلمسش
        insert_sql, insert_params = screen_queries.securities_history_insert(
            *stored, shares, operation, day, moment.strftime("%H%M%S"), serial, employee)
        inserted = run(insert_sql, insert_params)
        if inserted.rowcount != 1:
            raise MovementRejected(
                f"الهيستوري ماتكتبش (عدد الصفوف {inserted.rowcount}) — مفيش حاجة اتسجلت"
            )

        # ٦) الرصيد نسبيًا وبشرط، ولازم صف واحد بس يتعدل
        update_sql, update_params = screen_queries.securities_balance_delta_update(
            shares, kind, *stored, employee, moment.strftime("%Y-%m-%d %H:%M:%S"))
        updated = run(update_sql, update_params)
        if updated.rowcount != 1:
            raise MovementRejected(
                "الرصيد اتغير أثناء الحفظ، أو مابقاش يكفي، أو فيه أكتر من صف رصيد "
                "لنفس المفتاح — مفيش حاجة اتسجلت، راجع المفتاح أو جرّب تاني"
            )

        new_balance = screen_queries.securities_new_balance(balance, shares, kind)
        return ("saved", kind, new_balance)

    def _on_movement_saved(self, result):
        if result and result[0] == "rejected":
            messagebox.showwarning("ممنوع", result[1])
            return
        if not result or result[0] != "saved":
            return
        kind, new_balance = result[1], result[2]
        action = "الإضافة" if kind == screen_queries.SECURITIES_ADD else "الخصم"
        messagebox.showinfo("تم", f"تم تسجيل {action}. رصيد الأسهم بقى {new_balance:,}")
        # نعيد البحث عشان الرصيد والحركة الجديدة يبانوا على طول
        self.on_search()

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

    def _read_balance_shares(self, engine, branch_code, client_no, file_no,
                             company_code, currency_code):
        """
        رصيد الأسهم (FSHR) من جدول التحديث — قراءة واحدة لكل بحث، من غير قفل.

        ``UPDLOCK``/``HOLDLOCK`` بتوع الحفظ بس (``securities_balance_row``)؛
        العرض بيستخدم ``securities_balance_read`` بنفس المفاتيح الخمسة ونفس
        الشكل المخزّن، فالصف اللي بيتعرض هو اللي الحركة الجديدة هتتكتب عليه.

        فشل القراءة مايوقفش عرض الحركة: العمود بيقول «تعذر الجلب» بدل ما يعرض
        رقم مش متأكدين منه. مفيش صف رصيد = «—» (مش صفر).
        """
        try:
            sql, params = screen_queries.securities_balance_read(
                branch_code, client_no, file_no, company_code, currency_code)
            frame = query_cap.read_sql(text(sql), engine, params=params)
        except Exception as exc:  # noqa: BLE001 - الرصيد مش شرط لعرض الحركة
            logging.warning("تعذر قراءة رصيد الأسهم للملف %s: %s", file_no, exc)
            self._log_step("رصيد الأسهم", f"تعذر الجلب: {exc}")
            return self.BALANCE_FAILED

        value = screen_queries.securities_balance_text(frame, self.BALANCE_MISSING)
        self._log_step("رصيد الأسهم", f"النتيجة={value}")
        return value

    def _company_name_of(self, engine, company_code):
        """
        اسم شركة الأوراق المالية من كود الشركة — نفس جدول الشركات اللي شاشة
        «تسجيل شركات الأوراق المالية» بتقرا منه (``Tbl_companiesBrokerage``).

        الكود ممكن يقابل أكتر من صف (طبيعي في الجدول ده)، فبناخد الأول بالاسم.
        فشل القراءة غير «الكود مش مسجل»: الأول «تعذر جلب اسم الشركة»، والتاني
        «غير مسجلة» — الاتنين بيتقالوا صريح مش بيتسابوا فاضي.
        """
        try:
            sql, params = screen_queries.securities_company_row(company_code)
            frame = query_cap.read_sql(text(sql), engine, params=params)
        except Exception as exc:  # noqa: BLE001 - الاسم مش شرط لعرض الحركة
            logging.warning("تعذر جلب اسم الشركة %s: %s", company_code, exc)
            return self.COMPANY_FAILED

        if frame is None or frame.empty:
            return self.COMPANY_MISSING

        for value in frame["company_name"].tolist():
            if pd.isna(value):
                continue
            name = str(value).strip()
            if name:
                return self.fix_arabic_name(name)
        return self.COMPANY_MISSING

    def _on_data_loaded(self, result):
        (client_no, client_name, company_name, duplicated_days, self._current_df,
         self._more, self._client_error, self._balance_shares) = result
        self._client_no = client_no
        self._client_name = client_name
        self._company_name = company_name
        self._duplicated_days = duplicated_days
        # المفتاح اللي الحركة هتتسجل عليه — من البحث الناجح بس
        self._key_context = {
            "branch_code": getattr(self, "_branch_code", ""),
            "account": client_no,
            "file_no": self._file_no,
            "company": self._company,
            "currency": getattr(self, "_currency_code", ""),
        }
        self._render_page()

    # =========================================================
    # 📋 العرض
    # =========================================================
    def _render_page(self):
        self.clear_results()

        # الكارت بيتعرض في كل الأحوال: اسم العميل والشركة مشروعين على البحث
        # نفسه، وفشل قائمة الحركة مايخبّيهمش.
        self._render_header()
        self._set_movement_buttons(enabled=bool(self._key_context))

        if self._current_df.empty:
            # سبب فشل تحديد رقم العميل أهم من «مفيش حركة»: الموظف محتاج يعرف
            # إن الاسم مطابق لأكتر من عميل، أو إن مفيش عميل بالاسم ده.
            self._notice(getattr(self, "_client_error", "") or self.EMPTY_MESSAGE)
            return

        duplicated_days = self._duplicated_days

        rows = []
        for _, row in self._current_df.iterrows():
            day = screen_queries.securities_day_key(row.get("move_date"))
            rows.append({
                "op_type": screen_queries.securities_operation_label(row.get("op_code")),
                "serial": self._cell(row, "serial"),
                "move_date": self.format_date_str(row.get("move_date")),
                "move_time": self._time_text(row.get("move_time")),
                "op_code2": self._cell(row, "op_code2"),
                "shares": self._cell(row, "shares"),
                "employee": self._cell(row, "employee"),
                "note": screen_queries.securities_row_note(
                    duplicated=bool(day) and day in duplicated_days
                ),
            })

        card = ctk.CTkFrame(self.results_scroll, fg_color=CARD_BG, corner_radius=RADIUS_CARD,
                            border_width=1, border_color=BORDER_SOFT)
        card.pack(fill="both", expand=True, pady=(0, 2))

        title_row = ctk.CTkFrame(card, fg_color="transparent", height=24)
        title_row.pack(fill="x", padx=18, pady=(10, 0))
        ctk.CTkLabel(title_row, text="الحركات", font=_font(13, "bold"),
                     text_color=TEXT_DARK).pack(side="right")

        self.movement_table = DataTable(
            card,
            list(self.MOVEMENT_COLUMNS),
            height=7,
            # مفيش مبالغ في الشاشة، فصف الإجماليات مالوش معنى هنا
            show_totals=False,
            empty_text=self.EMPTY_MESSAGE,
            wrap_headers=True,
            fit_width=True,
            row_height=38,
            stripe=ZEBRA_ROW,
            header_bg=FIB_GREEN,
            header_fg="#FFFFFF",
            header_accent=FIB_GOLD,
            header_font_size=11,
        )
        self.movement_table.pack(fill="both", expand=True, padx=12, pady=(6, 10))
        self.movement_table.set_rows(rows, more=self._more)
        self._timing_rows = len(rows)
        self._timing_rows = len(rows)

    def _key_facts(self):
        """
        خانات كارت المفتاح السبع، بترتيبها من اليمين.

        خانة «عدد الأسهم» (FSHR) بعد «العملة» مباشرة: رقم واحد للمفتاح الخمسة
        كله، فمكانه مع مفاتيح البحث مش مع صفوف الحركة — جدول الحركات بيفضل زي
        ما هو 8 أعمدة، وعمود «عدد الأسهم» اللي فيه رقم الحركة نفسها (NSHR).
        """
        return (
            ("الفرع", self._branch_label),
            ("رقم الحساب", self._account),
            ("رقم العميل", self._client_no),
            ("رقم الملف", self._file_no),
            ("كود الشركة", self._company),
            ("العملة", self._currency_name),
            ("عدد الأسهم", self._balance_shares),
        )

    def _render_header(self):
        """
        كارت المفتاح اللي الحركة بتتسجل عليه.

        سطر واحد قوي (اسم العميل، وجنبه اسم الملف واسم الشركة)، وخط رفيع،
        وتحته الأرقام الستة بحجم أصغر. العنوان نفسه في الهيدر الأخضر فوق، فمفيش
        عنوان تاني مكرر هنا.
        """
        card = ctk.CTkFrame(self.results_scroll, fg_color=CARD_BG, corner_radius=RADIUS_CARD,
                            border_width=1, border_color=BORDER_SOFT)
        card.pack(fill="x", pady=(0, 12))

        hero = ctk.CTkFrame(card, fg_color="transparent", height=30)
        hero.pack(fill="x", padx=22, pady=(12, 8))
        ctk.CTkLabel(hero, text=self._client_name, font=_font(19, "bold"),
                     text_color=TEXT_DARK).pack(side="right")
        ctk.CTkLabel(hero, text=self._company_name, font=_font(12),
                     text_color=TEXT_MUTED).pack(side="right", padx=(14, 0))

        ctk.CTkFrame(card, fg_color=BORDER_SOFT, height=1, corner_radius=0).pack(
            fill="x", padx=22)

        facts = ctk.CTkFrame(card, fg_color="transparent", height=42)
        facts.pack(fill="x", padx=16, pady=(6, 10))
        boxes = self._key_facts()
        # ``pack`` مش ``grid``: إطار CTk بارتفاع افتراضي 200 ما بيصغرش مع
        # ``grid``، فكارت المفتاح كان بياخد مساحة الجدول من غير ما يبان فيه حاجة.
        for title, value in boxes:
            cell = ctk.CTkFrame(facts, fg_color="transparent")
            cell.pack(side="right", expand=True, fill="x", padx=6)
            ctk.CTkLabel(cell, text=title, font=_font(11, "bold"),
                         text_color=TEXT_MUTED).pack(anchor="e")
            ctk.CTkLabel(cell, text=value, font=_font(14, "bold"),
                         text_color=TEXT_DARK).pack(anchor="e")

    # =========================================================
    # ⏳ حالات الشاشة: تحميل، مفيش نتيجة، خطأ
    # =========================================================
    def _notice(self, text):
        """رسالة تحت كارت المفتاح من غير ما تمسحه (مفيش حركة، أو تعذر حاجة)."""
        ctk.CTkLabel(self.results_scroll, text=text, font=_font(13, "bold"),
                     text_color=TEXT_MUTED, justify="right", fg_color=CARD_BG,
                     corner_radius=RADIUS_CARD).pack(fill="x", ipadx=20, ipady=18, pady=(0, 8))

    def _log_step(self, description, detail=""):
        """
        سطر في سجل البرنامج: ``audit_log`` بيكتب في FIB_ETL_logs_<user>.log،
        و``logging`` بيكتب في سجل بايثون — الاتنين بنفس النص.
        """
        message = f"أوراق مالية: {description} — {detail}"
        logging.info(message)
        self._log_lines.append(message)
        try:
            from audit_log import get_step_logger
            get_step_logger().step(screen=type(self).__name__, step="securities_search",
                                   description=description, detail=detail)
        except Exception as log_error:  # السجل مش شرط لعرض الشاشة
            logging.debug("تعذر الكتابة في سجل الخطوات: %s", log_error)

    def _show_start_hint(self):
        """قبل أول بحث: سطر واحد هادي يقول للموظف يبدأ منين، مش شاشة فاضية."""
        self.clear_results()
        ctk.CTkLabel(self.results_scroll, text=self.START_HINT, font=_font(13, "bold"),
                     text_color=TEXT_MUTED, justify="right", fg_color=CARD_BG,
                     corner_radius=RADIUS_CARD).pack(fill="x", ipadx=20, ipady=24, pady=36)

    def show_loading(self, text=None):
        """رسالة تحميل في كارت هادي، بنفس النص القديم."""
        self.clear_results()
        ctk.CTkLabel(self.results_scroll, text=text or self.LOADING_TEXT,
                     font=_font(14, "bold"), text_color=TEXT_MUTED, justify="right",
                     fg_color=CARD_BG, corner_radius=RADIUS_CARD).pack(
            fill="x", ipadx=20, ipady=22, pady=36)

    def show_empty(self, message=None):
        """مفيش حركة: الرسالة في كارت فاضي، واضحة ومش في وش الجدول."""
        self.clear_results()
        ctk.CTkLabel(self.results_scroll, text=message or self.EMPTY_MESSAGE,
                     font=_font(14, "bold"), text_color=TEXT_MUTED, justify="right",
                     fg_color=CARD_BG, corner_radius=RADIUS_CARD).pack(
            fill="x", ipadx=20, ipady=26, pady=40)

    def show_error(self, error):
        """الخطأ بلون واحد هادي (أحمر التطبيق) على خلفية فاتحة، مش نص عريض في الفراغ."""
        self.clear_results()
        ctk.CTkLabel(self.results_scroll, text=f"{self.ERROR_TITLE}{error}",
                     font=_font(13, "bold"), text_color=ERROR_RED, justify="right",
                     fg_color=DANGER_BG, corner_radius=RADIUS_CARD).pack(
            fill="x", ipadx=20, ipady=20, pady=36)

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
        # الحركة في جدول الحركة بتتخزن HHMM، وفي سجل الحركات HHMMSS — الاتنين
        # بيتعرضوا بنفس الشكل المقروء
        if len(text_value) == 4 and text_value.isdigit():
            return f"{text_value[:2]}:{text_value[2:]}"
        if len(text_value) == 6 and text_value.isdigit():
            return f"{text_value[:2]}:{text_value[2:4]}:{text_value[4:]}"
        return text_value or default
