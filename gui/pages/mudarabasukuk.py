# -*- coding: utf-8 -*-
"""
شاشة «صكوك المضاربة الشرعية» — تحت قائمة المضاربات.

زي ما محمد طلبها (29 ديسمبر): العميل بيختار الفرع ورقم الحساب زي باقي شاشات
البنك، والقراءة من ``tbl_mudarabasukuk`` — الفرع اللي اتختار هو ``SBR``،
ورقم العميل اللي من الشاشة هو ``SCLNT``.

الشاشة ليها وضعين، وكل واحد له شكله:

1. **رقم حساب مكتوب** — عرض عميل واحد: كارت باسمه وعنوانه، وتحته أرقامه
   (عدد الصكوك في كل فئة والإجمالي)، وجدول بصكوكه هو بس.
2. **من غير رقم حساب** — كل صكوك الفرع في جدول واحد، بصفحات من السيرفر.

قواعد ثابتة في الشاشة دي:
- الترقيم والفلترة على السيرفر. الفرع ممكن يكون فيه ١٠٠ ألف صك، فمفيش أي
  قراءة للفرع كله في الذاكرة: الشاشة بتجيب صفحة واحدة (١٠٠ سجل) في المرة.
- الأعمدة المعروضة هي اللي محمد سمّاها بالحرف: الاسم، مقاطع العنوان الأربعة،
  تاريخ الشراء، فئة ٥ الاف، فئة ١٠ الاف، فئة ١٠٠ الف، والمبلغ.
- اسم العميل بيمر على تقسيم الأسماء المشترك (``fix_arabic_name``) زي باقي
  الشاشات، والتاريخ بيتعرض ``YYYY-MM-DD``.
- الاستعلامات في ``screen_queries`` بقيم مربوطة — مفيش اسم جدول ولا عمود هنا.
"""
import logging

import customtkinter as ctk
import pandas as pd
from sqlalchemy import text
from tkinter import messagebox

import screen_queries

from gui import query_cap
from gui.base_inquiry_page import BaseInquiryPage
from gui.components import DataTable
from gui.constants import (
    BOX_BG, CARD_BG, DB_UNAVAILABLE_MESSAGE, ERROR_RED, FIB_GOLD, FIB_GREEN,
    FIB_GREEN_DARK, TEXT_DARK, TEXT_MUTED,
)
from gui.table_model import DATE, MONEY, NUMBER, TEXT, column

# =========================================================
# 🎨 مقياس التصميم: نفس مقياس شاشة «حركة أوراق مالية»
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


class MudarabasukukPage(BaseInquiryPage):
    """صكوك المضاربة الشرعية — فرع + رقم حساب (اختياري)."""

    TITLE = "صكوك المضاربة الشرعية"
    # الشكل مش «فرع + حقل + نتايج» بس: الشاشة ليها كارت عميل وجدول بصفحات،
    # فبنبنيها هنا بدل الشكل القياسي.
    USE_STANDARD_CHROME = False
    SHOW_BRANCH = True
    SEARCH_PLACEHOLDER = "رقم الحساب..."
    SEARCH_LABEL = "رقم الحساب:"
    EMPTY_MESSAGE = "لا توجد صكوك مضاربة شرعية بالبيانات المحددة"
    EMPTY_CLIENT = "لا توجد صكوك مضاربة شرعية لهذا الحساب في الفرع المحدد"
    LOADING_TEXT = "جاري البحث في قاعدة البيانات…"
    START_HINT = ("اختار الفرع واضغط بحث لعرض كل صكوك الفرع، "
                  "أو اكتب رقم الحساب لعرض صكوك عميل واحد.")

    # أعمدة جدول العميل: تاريخ الشراء والفئات والمبلغ
    CLIENT_COLUMNS = (
        column("purchase_date", "تاريخ الشراء", DATE, 130),
        column("count_5k", "فئة ٥ الاف", NUMBER, 120),
        column("count_10k", "فئة ١٠ الاف", NUMBER, 120),
        column("count_100k", "فئة ١٠٠ الف", NUMBER, 120),
        column("amount", "المبلغ", MONEY, 150),
    )

    # أعمدة جدول الفرع: الاسم والعنوان معاهم لأن ده عرض «كل عملاء الفرع»
    BRANCH_COLUMNS = (
        column("name", "الاسم", TEXT, 240, min_width=190, weight=3),
        column("account", "رقم الحساب", TEXT, 130, min_width=110, weight=1),
        column("address", "العنوان", TEXT, 280, min_width=190, weight=3),
        column("purchase_date", "تاريخ الشراء", DATE, 120, min_width=100, weight=1),
        column("count_5k", "فئة ٥ الاف", NUMBER, 110, min_width=90, weight=1),
        column("count_10k", "فئة ١٠ الاف", NUMBER, 110, min_width=90, weight=1),
        column("count_100k", "فئة ١٠٠ الف", NUMBER, 110, min_width=90, weight=1),
        column("amount", "المبلغ", MONEY, 140, min_width=110, weight=1),
    )

    # =========================================================
    # 🧩 البناء
    # =========================================================
    def build(self):
        self._df = pd.DataFrame()
        self._totals = {}
        self._mode = "branch"
        self._account = ""
        self._branch_code = ""
        self._branch_name = ""
        self._page = 0
        self._pages = 1
        self._rows_total = 0
        self._busy = False
        self._client_name = ""
        self._client_address = ""
        self._build_header()
        self._build_search_area()
        self._build_results_area()
        self._show_start_hint()

    def _build_header(self):
        """نفس هوية باقي الشاشات: شريط أخضر، خط ذهبي رفيع، والعنوان على اليمين."""
        header = ctk.CTkFrame(self, fg_color=FIB_GREEN, height=64, corner_radius=0)
        header.pack(fill="x")
        header.pack_propagate(False)
        ctk.CTkFrame(self, fg_color=FIB_GOLD, height=3, corner_radius=0).pack(fill="x")
        ctk.CTkLabel(header, text=self.TITLE, font=_font(20, "bold"),
                     text_color=CARD_BG).pack(side="right", padx=28, pady=14)

    def _build_search_area(self):
        """
        كارت بحث واحد أبيض: الفرع، رقم الحساب، وزر البحث — من اليمين للشمال.

        رقم الحساب اختياري عن قصد: من غيره الشاشة بتعرض كل صكوك الفرع.
        """
        card = ctk.CTkFrame(self, fg_color=CARD_BG, corner_radius=RADIUS_CARD,
                            border_width=1, border_color=BORDER_SOFT)
        card.pack(fill="x", padx=PAGE_PAD, pady=(14, 10))

        ctk.CTkLabel(card, text="بيانات البحث", font=_font(11, "bold"),
                     text_color=TEXT_MUTED).pack(anchor="e", padx=22, pady=(10, 0))

        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(fill="x", padx=16, pady=(2, 10))

        groups = []
        group = self._new_group(row, "الفرع")
        self.branch_box, self.branch_combo = self._create_branch_combo(group)
        self.branch_box.pack()
        groups.append(group)

        group = self._new_group(row, self.SEARCH_LABEL)
        self.search_entry = ctk.CTkEntry(
            group, font=_font(14, "bold"), justify="center",
            placeholder_text=self.SEARCH_PLACEHOLDER, width=190, height=44,
            corner_radius=RADIUS_FIELD, border_color=BORDER_FIELD,
        )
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
        row.grid_columnconfigure(0, weight=1)

        self._schedule_branch_load()

    def _new_group(self, parent, label):
        """عمود واحد: عنوان صغير فوق، والويدجت بيتحط جواه في السطر اللي بعده."""
        group = ctk.CTkFrame(parent, fg_color="transparent")
        ctk.CTkLabel(group, text=label, font=_font(11, "bold"),
                     text_color=TEXT_MUTED).pack(anchor="e", pady=(0, 4))
        return group

    def _build_results_area(self):
        """
        منطقة النتائج إطار عادي مش صفحة بتسكرول: الجدول نفسه هو اللي بيسكرول،
        ولو حطيناه جوّا صفحة بتسكرول بياخد عرضه الطبيعي ويطلع برّه الشاشة.
        """
        self.results_scroll = ctk.CTkFrame(self, fg_color="transparent")
        self.results_scroll.pack(fill="both", expand=True, padx=PAGE_PAD, pady=(0, 8))

    # =========================================================
    # 🔍 البحث والتحميل
    # =========================================================
    def on_search(self):
        """
        البحث: الفرع مطلوب دايمًا، ورقم الحساب هو اللي بيحدد الوضع.

        رقم حساب مكتوب = عميل واحد. من غيره = كل صكوك الفرع بصفحات.
        """
        branch = self.require_branch()
        if branch is None:
            return

        self._branch_code = str(branch[0]).strip()
        self._branch_name = branch[1]
        self._account = self.search_entry.get().strip()
        self._mode = "client" if self._account else "branch"
        self._page = 0
        self._totals = {}
        self._client_name = ""
        self._client_address = ""
        self.show_loading()
        self._load(0, first=True)

    @staticmethod
    def _dialect(engine):
        """اسم لهجة قاعدة البيانات (``mssql`` على SQL Server)."""
        dialect = getattr(engine, "dialect", None)
        return str(getattr(dialect, "name", "") or "mssql").lower()

    def _load(self, page, first=False):
        """
        قراءة صفحة واحدة من السيرفر (والإجماليات مع أول قراءة بس).

        الترقيم بيتحسب من الصفحة المطلوبة، والسقف في وضع العميل الواحد
        ``MUDARABASUKUK_CLIENT_LIMIT`` — الشاشة مابتسحبش الفرع كله أبدًا.
        """
        if self._busy:
            return
        self._busy = True
        mode = self._mode
        branch_code = self._branch_code
        account = self._account
        page_size = screen_queries.MUDARABASUKUK_PAGE_SIZE

        def work():
            engine = self.get_engine()
            if not engine:
                raise RuntimeError(DB_UNAVAILABLE_MESSAGE)

            if mode == "client":
                offset, limit = 0, screen_queries.MUDARABASUKUK_CLIENT_LIMIT
            else:
                offset = screen_queries.mudarabasukuk_page_offset(page, page_size)
                limit = page_size

            sql, params = screen_queries.mudarabasukuk_rows(
                branch_code, account or None, offset=offset, limit=limit,
                dialect=self._dialect(engine),
            )
            totals = {}
            with engine.connect() as connection:
                frame = query_cap.read_page(text(sql), connection, params=params)
                if first:
                    totals_sql, totals_params = screen_queries.mudarabasukuk_totals(
                        branch_code, account or None)
                    row = connection.execute(
                        text(totals_sql), totals_params).mappings().first()
                    totals = dict(row) if row else {}
            return frame, totals

        self.run_async(work, lambda result: self._on_loaded(result, page))

    def _on_loaded(self, result, page):
        self._busy = False
        frame, totals = result
        self._df = frame if frame is not None else pd.DataFrame()
        if totals:
            self._totals = totals
        self._page = max(0, int(page or 0))
        self._pages = screen_queries.mudarabasukuk_page_count(
            self._totals.get("row_count"), screen_queries.MUDARABASUKUK_PAGE_SIZE)
        self._rows_total = int(self._totals.get("row_count") or len(self._df))
        self._render()

    def _go_page(self, page):
        """التنقل بين الصفحات: بيقرا الصفحة الجديدة من السيرفر، مش من الذاكرة."""
        if self._busy or self._mode != "branch":
            return
        target = max(0, min(int(page), self._pages - 1))
        if target == self._page:
            return
        self._set_pager_text("جاري تحميل الصفحة…")
        self._load(target)

    # =========================================================
    # 📋 العرض — وضعين مختلفين
    # =========================================================
    def _render(self):
        self.clear_results()
        if self._mode == "client":
            self._render_client()
        else:
            self._render_branch()

    def _rows(self, with_name=False):
        """
        صفوف الجدول من الـDataFrame اللي رجعت من السيرفر.

        الأرقام بتتحوّل هنا (``mudarabasukuk_number``) لأن الأعمدة دي ممكن تكون
        نص في قاعدة البيانات — والجدول بيعرض NUMBER/MONEY فبيتنسّق لوحده.
        """
        columns = screen_queries.MUDARABASUKUK_COLUMNS
        rows = []
        for record in self._df.to_dict("records"):
            row = {
                "purchase_date": self.format_date_str(record.get(columns["date"])),
                "count_5k": screen_queries.mudarabasukuk_number(record.get(columns["count_5k"])),
                "count_10k": screen_queries.mudarabasukuk_number(record.get(columns["count_10k"])),
                "count_100k": screen_queries.mudarabasukuk_number(record.get(columns["count_100k"])),
                "amount": screen_queries.mudarabasukuk_number(record.get(columns["amount"]), 0),
            }
            if with_name:
                row["name"] = self.fix_arabic_name(
                    screen_queries.mudarabasukuk_client_name(record)) or "—"
                row["account"] = self._account_text(record.get(columns["account"]))
                row["address"] = screen_queries.mudarabasukuk_address(record) or "—"
            rows.append(row)
        return rows

    def _render_client(self):
        """عميل واحد: كارت الاسم والعنوان، أرقامه، وجدول بصكوكه."""
        rows = self._rows()
        if not rows or self._df.empty:
            self.show_empty(self.EMPTY_CLIENT)
            return

        first = self._df.iloc[0].to_dict()
        self._client_name = self.fix_arabic_name(
            screen_queries.mudarabasukuk_client_name(first)) or "—"
        self._client_address = screen_queries.mudarabasukuk_address(first)

        card = self._card()
        hero = ctk.CTkFrame(card, fg_color="transparent")
        hero.pack(fill="x", padx=22, pady=(14, 8))
        ctk.CTkLabel(hero, text=self._client_name, font=_font(19, "bold"),
                     text_color=TEXT_DARK).pack(side="right")
        ctk.CTkLabel(hero, text=f"{self._branch_name} · حساب {self._account}",
                     font=_font(12, "bold"), text_color=TEXT_MUTED).pack(
            side="right", padx=(14, 0))

        if self._client_address:
            ctk.CTkLabel(card, text=self._client_address, font=_font(12),
                         text_color=TEXT_MUTED, justify="right",
                         anchor="e", wraplength=900).pack(fill="x", padx=22, pady=(0, 8))

        ctk.CTkFrame(card, fg_color=BORDER_SOFT, height=1, corner_radius=0).pack(
            fill="x", padx=22)

        facts = ctk.CTkFrame(card, fg_color="transparent")
        facts.pack(fill="x", padx=16, pady=(8, 12))
        boxes = (
            ("إجمالي المبلغ", self._money(self._totals.get("amount_total"))),
            ("فئة ١٠٠ الف", self._count_text(self._totals.get("count_100k"))),
            ("فئة ١٠ الاف", self._count_text(self._totals.get("count_10k"))),
            ("فئة ٥ الاف", self._count_text(self._totals.get("count_5k"))),
            ("عدد الصكوك المسجلة", f"{len(rows):,}"),
            ("رقم الحساب", self._account_text(first.get(screen_queries.MUDARABASUKUK_COLUMNS["account"]))),
        )
        for title, value in boxes:
            cell = ctk.CTkFrame(facts, fg_color="transparent")
            cell.pack(side="right", expand=True, fill="x", padx=6)
            ctk.CTkLabel(cell, text=title, font=_font(11, "bold"),
                         text_color=TEXT_MUTED).pack(anchor="e")
            ctk.CTkLabel(cell, text=value, font=_font(15, "bold"),
                         text_color=TEXT_DARK).pack(anchor="e")

        table_card = self._card(pady=(0, 4), expand=True)
        ctk.CTkLabel(table_card, text="صكوك العميل", font=_font(13, "bold"),
                     text_color=TEXT_DARK).pack(anchor="e", padx=18, pady=(10, 0))
        self.client_table = DataTable(
            table_card, list(self.CLIENT_COLUMNS), height=8,
            empty_text=self.EMPTY_CLIENT, wrap_headers=True, fit_width=True,
            row_height=36, stripe=ZEBRA_ROW, header_bg=FIB_GREEN, header_fg="#FFFFFF",
            header_accent=FIB_GOLD, header_font_size=11,
        )
        self.client_table.pack(fill="both", expand=True, padx=12, pady=(6, 12))
        self.client_table.set_rows(rows)
        self._timing_rows = len(rows)

    def _render_branch(self):
        """كل صكوك الفرع: كارت صغير بالأرقام، جدول بصفحات، وشريط تنقل."""
        rows = self._rows(with_name=True)
        if not rows:
            self.show_empty(self.EMPTY_MESSAGE)
            return

        card = self._card()
        hero = ctk.CTkFrame(card, fg_color="transparent")
        hero.pack(fill="x", padx=22, pady=(12, 6))
        ctk.CTkLabel(hero, text=f"صكوك فرع {self._branch_name}", font=_font(17, "bold"),
                     text_color=TEXT_DARK).pack(side="right")
        ctk.CTkLabel(hero, text="كل العملاء، مرتّبين برقم العميل",
                     font=_font(11, "bold"), text_color=TEXT_MUTED).pack(
            side="right", padx=(14, 0))

        facts = ctk.CTkFrame(card, fg_color="transparent")
        facts.pack(fill="x", padx=16, pady=(0, 10))
        boxes = (
            ("إجمالي المبلغ", self._money(self._totals.get("amount_total"))),
            ("عدد العملاء", f"{int(self._totals.get('client_count') or 0):,}"),
            ("عدد السجلات", f"{self._rows_total:,}"),
            ("الفرع", self._branch_name),
        )
        for title, value in boxes:
            cell = ctk.CTkFrame(facts, fg_color="transparent")
            cell.pack(side="right", expand=True, fill="x", padx=6)
            ctk.CTkLabel(cell, text=title, font=_font(11, "bold"),
                         text_color=TEXT_MUTED).pack(anchor="e")
            ctk.CTkLabel(cell, text=value, font=_font(14, "bold"),
                         text_color=TEXT_DARK).pack(anchor="e")

        table_card = self._card(pady=(0, 4), expand=True)
        self.branch_table = DataTable(
            table_card, list(self.BRANCH_COLUMNS), height=8,
            empty_text=self.EMPTY_MESSAGE, wrap_headers=True, fit_width=True,
            row_height=36, stripe=ZEBRA_ROW, header_bg=FIB_GREEN, header_fg="#FFFFFF",
            header_accent=FIB_GOLD, header_font_size=11,
        )
        self.branch_table.pack(fill="both", expand=True, padx=12, pady=(8, 4))
        self.branch_table.set_rows(rows, total=self._rows_total)
        self._timing_rows = len(rows)

        self._build_pager(table_card)

    def _build_pager(self, parent):
        """شريط التنقل: الأولى/السابق، «صفحة س من ص»، التالي/الأخيرة."""
        bar = ctk.CTkFrame(parent, fg_color="transparent")
        bar.pack(fill="x", padx=14, pady=(0, 10))

        first_page, last_page = self._page <= 0, self._page >= self._pages - 1
        self.btn_last = self._pager_button(bar, "الأخيرة ⏮", lambda: self._go_page(self._pages - 1), first_page)
        self.btn_next = self._pager_button(bar, "التالي ›", lambda: self._go_page(self._page + 1), last_page)
        self.lbl_pager = ctk.CTkLabel(
            bar, text=self._pager_text(), font=_font(12, "bold"), text_color=TEXT_DARK)
        self.lbl_pager.pack(side="right", padx=10)
        self.btn_prev = self._pager_button(bar, "‹ السابق", lambda: self._go_page(self._page - 1), first_page)
        self.btn_first = self._pager_button(bar, "⏭ الأولى", lambda: self._go_page(0), first_page)
        ctk.CTkLabel(
            bar, text=f"{screen_queries.MUDARABASUKUK_PAGE_SIZE} سجل في الصفحة",
            font=_font(11), text_color=TEXT_FAINT).pack(side="left", padx=8)

    def _pager_button(self, parent, text, command, disabled):
        button = ctk.CTkButton(
            parent, text=text, font=_font(12, "bold"), width=92, height=32,
            corner_radius=8, fg_color=BOX_BG, text_color=TEXT_DARK,
            hover_color="#E2E8F0", command=command,
        )
        button.pack(side="left", padx=4)
        if disabled:
            button.configure(state="disabled")
        return button

    def _pager_text(self):
        return f"صفحة {self._page + 1:,} من {self._pages:,}"

    def _set_pager_text(self, text):
        try:
            self.lbl_pager.configure(text=text)
        except Exception:
            pass

    # =========================================================
    # 🧱 كروت وحالات
    # =========================================================
    def _card(self, pady=(0, 12), expand=False):
        card = ctk.CTkFrame(self.results_scroll, fg_color=CARD_BG, corner_radius=RADIUS_CARD,
                            border_width=1, border_color=BORDER_SOFT)
        card.pack(fill="both" if expand else "x", expand=expand, pady=pady)
        return card

    @staticmethod
    def _money(value):
        try:
            return f"{float(value or 0):,.2f}"
        except (TypeError, ValueError):
            return "0.00"

    @staticmethod
    def _count_text(value):
        """عدد الصكوك في الفئة — رقم بس، من غير أي كلمة حواليه."""
        number = screen_queries.mudarabasukuk_number(value, 0)
        return f"{int(number):,}"

    @staticmethod
    def _account_text(value, default="—"):
        """رقم الحساب زي ما هو في الجدول (SCLNT)، والفاضي «—»."""
        if value is None:
            return default
        text_value = str(value).strip()
        if text_value.endswith(".0"):
            text_value = text_value[:-2]
        return text_value or default

    def clear_results(self):
        for widget in self.results_scroll.winfo_children():
            widget.destroy()

    def _show_start_hint(self):
        """قبل أول بحث: سطر واحد هادي يقول للموظف يبدأ منين."""
        self.clear_results()
        ctk.CTkLabel(self.results_scroll, text=self.START_HINT, font=_font(13, "bold"),
                     text_color=TEXT_MUTED, justify="right", fg_color=CARD_BG,
                     corner_radius=RADIUS_CARD).pack(fill="x", ipadx=20, ipady=24, pady=36)

    def show_loading(self, text=None):
        self.clear_results()
        ctk.CTkLabel(self.results_scroll, text=text or self.LOADING_TEXT,
                     font=_font(14, "bold"), text_color=TEXT_MUTED, justify="right",
                     fg_color=CARD_BG, corner_radius=RADIUS_CARD).pack(
            fill="x", ipadx=20, ipady=22, pady=36)

    def show_empty(self, message=None):
        self.clear_results()
        ctk.CTkLabel(self.results_scroll, text=message or self.EMPTY_MESSAGE,
                     font=_font(14, "bold"), text_color=TEXT_MUTED, justify="right",
                     fg_color=CARD_BG, corner_radius=RADIUS_CARD).pack(
            fill="x", ipadx=20, ipady=26, pady=40)

    def show_error(self, error):
        self._busy = False
        self.clear_results()
        ctk.CTkLabel(self.results_scroll, text=f"{self.ERROR_TITLE}{error}",
                     font=_font(13, "bold"), text_color=ERROR_RED, justify="right",
                     fg_color=DANGER_BG, corner_radius=RADIUS_CARD).pack(
            fill="x", ipadx=20, ipady=20, pady=36)
