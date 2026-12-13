# -*- coding: utf-8 -*-
"""
DataTable — جدول بيانات عربي مشترك بدل كارت لكل صف.

الشاشات كانت بتبني كارت لكل صف: عشرات العناصر لكل صف، مفيش ترتيب، مفيش نسخ،
ومفيش صف إجماليات. المكوّن ده بيحوّل الصفوف لبيانات في جدول واحد:

- الأعمدة بتتعرض من اليمين لليسار (أول عمود منطقي على اليمين).
- النقر على عنوان العمود بيرتب، والنقر تاني بيقلب الاتجاه.
- زرار «نسخ» بينسخ المعروض كـ TSV (يفتح في Excel على طول).
- صف إجماليات في آخر الجدول لأعمدة المبالغ والأرقام.
- سطر عدد الصفوف تحت الجدول، وحالة فاضية واضحة.
- الجداول الكبيرة بتتحط على دفعات عشان الواجهة تفضل مستجيبة.

المنطق كله (ترتيب، فلترة، إجماليات، نسخ) في ``gui.table_model`` ومختبر
من غير شاشة. الملف ده طبقة العرض بس.
"""
import tkinter as tk
from tkinter import ttk

import customtkinter as ctk

from gui.constants import BOX_BG, CARD_BG, TEXT_DARK, TEXT_MUTED
from gui.query_cap import count_line
from gui.table_model import (
    DATE, MONEY, TEXT, SortState, cell_text, copy_text, filter_rows,
    rtl_columns, row_tags, totals_display,
)

STYLE_NAME = "Shared.Treeview"
HEADING_STYLE = "Shared.Treeview.Heading"
CHUNK_SIZE = 500


def ensure_style():
    """ستايل الجدول المشترك — أبيض، صفوف مخططة، نص على اليمين."""
    style = ttk.Style()
    try:
        style.theme_use("clam")
    except Exception:
        pass
    style.configure(
        STYLE_NAME,
        background=CARD_BG,
        fieldbackground=CARD_BG,
        foreground=TEXT_DARK,
        rowheight=32,
        font=("Segoe UI", 11),
        borderwidth=0,
    )
    style.configure(
        HEADING_STYLE,
        background=BOX_BG,
        foreground=TEXT_DARK,
        font=("Segoe UI", 11, "bold"),
        relief="flat",
        anchor="e",
    )
    style.map(STYLE_NAME, background=[("selected", "#DDEFE8")], foreground=[("selected", TEXT_DARK)])
    return style


class DataTable(ctk.CTkFrame):
    """جدول بيانات مشترك: أعمدة، ترتيب، نسخ، إجماليات."""

    def __init__(self, master, columns, height=12, show_totals=True, show_copy=True,
                 empty_text="لا توجد نتائج", row_style=None, row_styles=None, **kwargs):
        super().__init__(master, fg_color="transparent", **kwargs)
        if not columns:
            raise ValueError("الجدول محتاج عمود واحد على الأقل")

        self.columns = list(columns)
        self.display_columns = rtl_columns(self.columns)
        self.show_totals = show_totals
        self.empty_text = empty_text
        self.row_style = row_style

        self._rows = []
        self._sort = SortState()
        self._insert_token = 0

        ensure_style()

        toolbar = ctk.CTkFrame(self, fg_color="transparent")
        toolbar.pack(fill="x", pady=(0, 6))

        self.lbl_count = ctk.CTkLabel(
            toolbar, text="", font=("Segoe UI", 12, "bold"), text_color=TEXT_MUTED, anchor="e",
        )
        self.lbl_count.pack(side="right")

        if show_copy:
            self.btn_copy = ctk.CTkButton(
                toolbar, text="نسخ", width=70, height=28, corner_radius=8,
                fg_color=BOX_BG, text_color=TEXT_DARK, hover_color="#E2E8F0",
                font=("Segoe UI", 11, "bold"), command=self.copy_to_clipboard,
            )
            self.btn_copy.pack(side="left")

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True)

        self.tree = ttk.Treeview(
            body,
            columns=[col.key for col in self.display_columns],
            show="headings",
            height=height,
            style=STYLE_NAME,
            selectmode="browse",
        )
        for col in self.display_columns:
            self.tree.heading(
                col.key,
                text=col.label,
                anchor="e",
                command=lambda key=col.key: self.sort_by(key),
            )
            self.tree.column(col.key, width=col.width, anchor="e", stretch=True)

        for style_name, style_options in (row_styles or {}).items():
            self.tree.tag_configure(style_name, **style_options)

        self.tree.tag_configure("odd", background="#FAFBFC")
        self.tree.tag_configure("totals", background=BOX_BG, font=("Segoe UI", 11, "bold"))

        self.scroll = ttk.Scrollbar(body, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=self.scroll.set)
        self.scroll.pack(side="left", fill="y")
        self.tree.pack(side="right", fill="both", expand=True)

    # ------------------------------------------------------------------
    # البيانات
    # ------------------------------------------------------------------
    def set_rows(self, rows, total=None, more=False):
        """بيستقبل قائمة dicts بمفاتيح الأعمدة، ويعرضها بالترتيب الحالي."""
        self._rows = list(rows or [])
        self._total = total
        self._more = more
        self.refresh()

    def sort_by(self, key):
        """النقر على عنوان عمود: يرتب أو يقلب الاتجاه."""
        self._sort = self._sort.toggle(key)
        self.refresh()

    def filter(self, query):
        """فلترة على المعروض (بدون أي استعلام جديد)."""
        rows = filter_rows(self._rows, query, self.columns)
        self._render(rows, filtered=bool((query or "").strip()))

    def refresh(self):
        self._render(self._sort.apply(self._rows, self.columns))

    @property
    def rows(self):
        return list(self._rows)

    def visible_rows(self):
        """الصفوف المعروضة فعلاً (بعد الترتيب)."""
        return self._sort.apply(self._rows, self.columns)

    # ------------------------------------------------------------------
    # العرض
    # ------------------------------------------------------------------
    def _render(self, rows, filtered=False):
        for col in self.display_columns:
            self.tree.heading(col.key, text=self._sort.heading(col.label, col.key), anchor="e")

        self._insert_token += 1
        token = self._insert_token
        self.tree.delete(*self.tree.get_children())

        if not rows:
            self.lbl_count.configure(text=self.empty_text)
            return

        # الجداول الكبيرة بتتحط على دفعات (كل دفعة في دورة أحداث لوحدها)
        self._insert_chunk(rows, 0, token)

        text = count_line(len(rows), total=self._total, more=self._more)
        if filtered:
            text += " (فلتر)"
        self.lbl_count.configure(text=text)

        if self.show_totals:
            self._append_totals(rows)

    def _insert_chunk(self, rows, start, token):
        if token != self._insert_token:
            return  # اتغيّر العرض تحت إيدينا
        end = min(start + CHUNK_SIZE, len(rows))
        for index in range(start, end):
            row = rows[index]
            self.tree.insert(
                "", "end",
                values=tuple(cell_text(row.get(col.key), col.kind) for col in self.display_columns),
                tags=row_tags(row, self.row_style, index),
            )
        if end < len(rows):
            self.after(1, lambda: self._insert_chunk(rows, end, token))

    def _append_totals(self, rows):
        cells, count = totals_display(rows, self.columns)
        values = tuple(cells.get(col.key, "") for col in self.display_columns)
        if any(values):
            self.tree.insert("", "end", values=values, tags=("totals",))

    # ------------------------------------------------------------------
    # النسخ
    # ------------------------------------------------------------------
    def copy_to_clipboard(self):
        """ينسخ المعروض كـ TSV — يفتح في Excel على طول."""
        rows = self.visible_rows()
        text = copy_text(rows, self.columns)
        try:
            self.clipboard_clear()
            self.clipboard_append(text)
        except tk.TclError:
            return False
        if hasattr(self, "btn_copy"):
            self.btn_copy.configure(text="تم النسخ")
            self.after(1500, lambda: self.btn_copy.configure(text="نسخ"))
        return True


def cheque_columns():
    """أعمدة شاشة الشيكات المرتدة — مثال حقيقي للمكوّن."""
    from gui.table_model import column

    return [
        column("cchno", "رقم الشيك", TEXT, 130),
        column("currency", "العملة", TEXT, 110),
        column("amount", "قيمة الشيك", MONEY, 140),
        column("overdue", "المتأخرات", MONEY, 140),
        column("due_date", "تاريخ الاستحقاق", DATE, 130),
        column("gl", "أستاذ عام", TEXT, 110),
        column("sub", "أستاذ فرعي", TEXT, 110),
    ]
