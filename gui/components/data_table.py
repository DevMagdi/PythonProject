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

الوضع الافتراضي هو اللي كل الشاشات القديمة بتستخدمه: عناوين ttk بسطر واحد
وعروض ثابتة. وفيه وضع تاني (``wrap_headers`` و``fit_width``) للشاشات اللي
عناوينها عربية طويلة وأعمدتها كتير:

- ``wrap_headers``: شريط عنوان مرسوم على Canvas، فالعنوان بيلف على سطرين أو
  تلاتة بدل ما يتقص. لون الشريط وخطه من إعدادات الشاشة.
- ``fit_width``: عروض الأعمدة بتتحسب من عرض الجدول الفعلي — تتمدد لما الشاشة
  تتوسّع، وتتقلّص لحد أقل عرض لكل عمود، وبعد كده بس يظهر سكرول أفقي.

المنطق كله (ترتيب، فلترة، إجماليات، نسخ، توزيع العروض، لف العناوين) في
``gui.table_model`` ومختبر من غير شاشة. الملف ده طبقة العرض بس.
"""
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

import customtkinter as ctk

from gui.constants import BOX_BG, CARD_BG, TEXT_DARK, TEXT_MUTED
from gui.query_cap import count_line
from gui.table_model import (
    DATE, MONEY, TEXT, SortState, cell_text, copy_text, filter_rows, fit_widths,
    rtl_columns, row_tags, totals_display, wrap_label,
)

STYLE_NAME = "Shared.Treeview"
HEADING_STYLE = "Shared.Treeview.Heading"
CHUNK_SIZE = 500

# شريط العنوان المرسوم: حشو داخلي، وأقصى عدد سطور للعنوان
HEADER_PAD_X = 8
HEADER_PAD_Y = 8
HEADER_MAX_LINES = None   # مفيش حد لعدد السطور: الطول بيزيد والكلام ما بيتقصّش
HEADER_MIN_HEIGHT = 40
ARROW_WIDTH = 12        # مساحة سهم الترتيب جوّا العنوان
CELL_PAD_X = 16         # حشو الخلية في ttk قبل النص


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


def blend(color_a, color_b, ratio):
    """
    لون بين لونين بنسبة ``ratio`` (0 = الأول، 1 = التاني).

    بيستخدم للفاصل الرفيع جوه شريط العنوان: يبان من غير ما نضيف لون جديد
    بره ألوان البرنامج.
    """
    def channels(value):
        value = value.lstrip("#")
        return [int(value[index:index + 2], 16) for index in (0, 2, 4)]

    first, second = channels(color_a), channels(color_b)
    mixed = [round(a + (b - a) * ratio) for a, b in zip(first, second)]
    return "#%02X%02X%02X" % tuple(mixed)


class DataTable(ctk.CTkFrame):
    """جدول بيانات مشترك: أعمدة، ترتيب، نسخ، إجماليات."""

    def __init__(self, master, columns, height=12, show_totals=True, show_copy=True,
                 empty_text="لا توجد نتائج", row_style=None, row_styles=None,
                 fit_width=False, wrap_headers=False, row_height=None, stripe=None,
                 header_bg=None, header_fg=None, header_accent=None,
                 header_max_lines=HEADER_MAX_LINES, header_font_size=10, **kwargs):
        super().__init__(master, fg_color="transparent", **kwargs)
        if not columns:
            raise ValueError("الجدول محتاج عمود واحد على الأقل")

        self.columns = list(columns)
        self.display_columns = rtl_columns(self.columns)
        self.show_totals = show_totals
        self.empty_text = empty_text
        self.row_style = row_style
        self.fit_width = bool(fit_width)
        self.wrap_headers = bool(wrap_headers)
        self.stripe = stripe
        self.header_max_lines = int(header_max_lines) if header_max_lines else None
        self._header_bg = header_bg or BOX_BG
        self._header_fg = header_fg or TEXT_DARK
        self._header_accent = header_accent
        self._header_divider = blend(self._header_bg, self._header_fg, 0.22)
        self._row_styles = row_styles or {}

        self._rows = []
        self._sort = SortState()
        self._insert_token = 0
        self._widths = [int(col.width) for col in self.display_columns]
        self._header_font = None
        self._fonts = {}
        self._header_size = int(header_font_size)
        self._body_font = tkfont.Font(family="Segoe UI", size=11)
        self._value_floors = {}
        self._xfirst = 0.0
        self._last_layout = None
        self.header = None

        ensure_style()
        self.style_name = self._style_for(row_height)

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

        if self.fit_width or self.wrap_headers:
            self._build_fitted_body(body, height)
        else:
            self._build_plain_body(body, height)

    # ------------------------------------------------------------------
    # البناء
    # ------------------------------------------------------------------
    def _style_for(self, row_height):
        """ستايل الجدول: المشترك، أو نسخة بنفس الشكل بارتفاع صف مختلف."""
        if not row_height:
            return STYLE_NAME
        name = f"DataTable{id(self)}.Treeview"
        style = ttk.Style()
        style.configure(
            name,
            background=CARD_BG,
            fieldbackground=CARD_BG,
            foreground=TEXT_DARK,
            rowheight=int(row_height),
            font=("Segoe UI", 11),
            borderwidth=0,
        )
        style.map(name, background=[("selected", "#DDEFE8")], foreground=[("selected", TEXT_DARK)])
        return name

    def _configure_tags(self):
        for style_name, style_options in self._row_styles.items():
            self.tree.tag_configure(style_name, **style_options)
        self.tree.tag_configure("odd", background=self.stripe or "#FAFBFC")
        self.tree.tag_configure("totals", background=BOX_BG, font=("Segoe UI", 11, "bold"))

    def _build_plain_body(self, body, height):
        """الوضع الافتراضي: نفس الجدول القديم بالحرف — عناوين ttk وعروض ثابتة."""
        self.tree = ttk.Treeview(
            body,
            columns=[col.key for col in self.display_columns],
            show="headings",
            height=height,
            style=self.style_name,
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

        self._configure_tags()

        self.scroll = ttk.Scrollbar(body, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=self.scroll.set)
        self.scroll.pack(side="left", fill="y")
        self.tree.pack(side="right", fill="both", expand=True)

    def _build_fitted_body(self, body, height):
        """الوضع المرن: شريط عنوان بيلف، وعروض بتتوزع على عرض الجدول."""
        grid = tk.Frame(body, bg=CARD_BG)
        grid.pack(fill="both", expand=True)
        grid.grid_rowconfigure(0, weight=1)
        grid.grid_columnconfigure(1, weight=1)

        self.tree = ttk.Treeview(
            grid,
            columns=[col.key for col in self.display_columns],
            show="" if self.wrap_headers else "headings",
            height=height,
            style=self.style_name,
            selectmode="browse",
        )
        for col in self.display_columns:
            if not self.wrap_headers:
                self.tree.heading(
                    col.key,
                    text=col.label,
                    anchor="e",
                    command=lambda key=col.key: self.sort_by(key),
                )
            self.tree.column(col.key, width=col.width, anchor="e", stretch=False)

        self._configure_tags()

        self.scroll = ttk.Scrollbar(grid, orient="vertical", command=self.tree.yview)
        self.hscroll = ttk.Scrollbar(grid, orient="horizontal", command=self._xview)
        self.tree.configure(yscrollcommand=self.scroll.set, xscrollcommand=self._on_tree_xscroll)
        self.scroll.grid(row=0, column=0, sticky="ns")
        self.tree.grid(row=0, column=1, sticky="nsew")
        self.hscroll.grid(row=1, column=0, columnspan=2, sticky="ew")
        self.hscroll.grid_remove()

        if self.wrap_headers:
            # شريط العنوان فوق الجدول بالظبط: نفس عرض شجرة الأعمدة (بعد شريط
            # السكرول الرأسي)، عشان الأعمدة تفضل متطابقة مع عناوينها وقت السكرول.
            header_row = tk.Frame(body, bg=self._header_bg)
            header_row.pack(side="top", fill="x", before=grid)
            spacer = tk.Frame(header_row, width=self.scroll.winfo_reqwidth(), bg=self._header_bg)
            spacer.pack(side="left", fill="y")
            spacer.pack_propagate(False)
            self.header = tk.Canvas(
                header_row, height=HEADER_MIN_HEIGHT, bg=self._header_bg,
                highlightthickness=0, bd=0, takefocus=0,
            )
            self.header.pack(side="left", fill="x", expand=True)
            self.header.bind("<Button-1>", self._on_header_click)
            self._header_font = self._font(self._header_size)

        grid.bind("<Configure>", self._on_resize)
        self._grid = grid

    # ------------------------------------------------------------------
    # توزيع العروض
    # ------------------------------------------------------------------
    def _on_resize(self, event):
        self._layout(event.width)

    def _layout(self, available):
        """يحسب المساحة المتاحة من عرض الجدول، ويوزّع العروض عليها."""
        if available <= 1:
            return
        scroll_width = self.scroll.winfo_reqwidth() if self.scroll.winfo_ismapped() else 16
        usable = max(120, int(available) - int(scroll_width) - 2)
        self._apply_widths(usable)

    def _apply_widths(self, usable):
        """
        يوزّع عروض الأعمدة على ``usable`` بكسل، ويظهر السكرول الأفقي عند الحاجة.

        مفصولة عن قياس الشاشة عشان الاختبارات تتحقق من التوزيع على عرض معروف
        من غير ما تعتمد على مقاس شاشة جهاز البناء (شاشة runner ويندوز 1024x768،
        فأي نافذة أكبر بتتقصّر عند مقاس الشاشة).
        """
        usable = max(120, int(usable))

        if self.fit_width:
            if not self._value_floors and self._rows:
                # الضمان: التوزيع بيشوف قياس القيم دايمًا، حتى لو الـConfigure
                # وصل قبل ما البيانات تتحط في الجدول.
                self._value_floors = self._compute_value_floors(self._rows)
            columns = self._fit_columns(usable)
            widths = fit_widths(columns, usable)
        else:
            widths = [int(col.width) for col in self.display_columns]

        signature = (usable, tuple(widths))
        if signature == self._last_layout:
            return
        self._last_layout = signature

        for col, width in zip(self.display_columns, widths):
            self.tree.column(col.key, width=int(width))
        self._widths = [int(width) for width in widths]

        total = sum(self._widths)
        if total > usable:
            self.hscroll.grid()
        else:
            self.hscroll.grid_remove()
            if self._xfirst:
                self._xfirst = 0.0
                if self.header is not None:
                    self.header.xview_moveto(0)

        if self.header is not None:
            self.header.configure(scrollregion=(0, 0, max(total, usable), 1))
            if self._xfirst:
                self.header.xview_moveto(self._xfirst)
        self._draw_header()

    def _header_floor(self, col, font):
        """أقل عرض يضمن إن أطول كلمة في العنوان تبان كاملة."""
        longest = max((font.measure(word) for word in str(col.label).split()), default=0)
        floor = longest + 2 * HEADER_PAD_X + ARROW_WIDTH
        declared = col.min_width or int(round(int(col.width) * 0.6))
        value_floor = self._value_floors.get(col.key, 0)
        return max(int(declared), int(value_floor), min(int(floor), int(col.width)))

    def _minimum_widths(self):
        """
        أقل عرض لكل عمود: الحد المعلن في الشاشة، أو أوسع قيمة في العمود.

        العنوان مش داخل الحساب: بيلف وبيكبر، والقيمة (اسم الشركة، الرقم،
        التاريخ) هي اللي لازم تبان كاملة.
        """
        return [
            max(int(col.min_width or int(round(int(col.width) * 0.6))),
                int(self._value_floors.get(col.key, 0)))
            for col in self.display_columns
        ]

    def _fit_columns(self, usable):
        """
        الأقل عرض المسموح لكل عمود: أوسع قيمة فيه، أو الحد المعلن في الشاشة.

        العرض ما بيتحسبش من خط العنوان — العنوان بيلف وبيكبر، لكن القيمة
        (اسم الشركة، الرقم، التاريخ) لازم تبان كاملة. كده توزيع العروض ثابت
        ومش بيعتمد على حجم خط العنوان.
        """
        if not self.wrap_headers:
            return self.display_columns

        floors = self._minimum_widths()
        out = [col._replace(min_width=floor)
               for col, floor in zip(self.display_columns, floors)]
        return out

    def _xview(self, *args):
        self.tree.xview(*args)

    def _on_tree_xscroll(self, first, last):
        self.hscroll.set(first, last)
        first = float(first)
        if abs(first - self._xfirst) > 1e-4:
            self._xfirst = first
            if self.header is not None:
                self.header.xview_moveto(first)

    # ------------------------------------------------------------------
    # شريط العنوان
    # ------------------------------------------------------------------
    def _font(self, size):
        """خط العنوان بحجم معين — مخزّن عشان ما نعملوش كل مرة."""
        if size not in self._fonts:
            self._fonts[size] = tkfont.Font(family="Segoe UI", size=int(size), weight="bold")
        return self._fonts[size]

    def _header_font_for(self, col, width):
        """
        أكبر حجم خط عنوان تدخل فيه أطول كلمة في العمود.

        العنوان بيلف على سطور، لكن الكلمة الواحدة ما بتتقصّش: لو العمود ضيق
        على كلمة «الأمريكي» بنصغّر خط العنوان درجات لحد ما تدخل.
        """
        text_width = int(width) - 2 * HEADER_PAD_X - ARROW_WIDTH
        words = str(col.label).split() or [""]
        for size in (self._header_size, self._header_size - 1, self._header_size - 2):
            font = self._font(size)
            if max(font.measure(word) for word in words) <= text_width:
                return font
        return self._font(self._header_size - 2)

    def _header_layout(self):
        """[(سطور العنوان، خطه)] لكل عمود على عرضه الحالي."""
        out = []
        for col, width in zip(self.display_columns, self._widths):
            font = self._header_font_for(col, width)
            arrow = ARROW_WIDTH if self._sort.key == col.key else 0
            text_width = int(width) - 2 * HEADER_PAD_X - arrow
            lines = wrap_label(col.label, text_width, font.measure,
                               max_lines=self.header_max_lines) or [""]
            out.append((lines, font))
        return out

    def _header_lines(self):
        """سطور كل عنوان بعد اللف على عرض عموده."""
        return [lines for lines, _font in self._header_layout()]

    def _line_height(self):
        return max((font.metrics("linespace") for _lines, font in self._header_layout()),
                   default=18)

    def _draw_header(self):
        """يرسم شريط العنوان: خلفية، فواصل، وعناوين ملفوفة على سطور."""
        if self.header is None:
            return
        self.header.delete("all")
        layout = self._header_layout()
        line_height = max((font.metrics("linespace") for _lines, font in layout), default=18)
        max_lines = max((len(lines) for lines, _font in layout), default=1)
        height = max(HEADER_MIN_HEIGHT, max_lines * line_height + 2 * HEADER_PAD_Y)
        if int(self.header.cget("height")) != height:
            self.header.configure(height=height)

        total = sum(self._widths)
        x = 0
        for col, width, (lines, font) in zip(self.display_columns, self._widths, layout):
            self.header.create_rectangle(x, 0, x + width, height, fill=self._header_bg, outline="")
            if x:
                self.header.create_line(
                    x, HEADER_PAD_Y, x, height - HEADER_PAD_Y, fill=self._header_divider,
                )
            right = x + width - HEADER_PAD_X
            if self._sort.key == col.key:
                self.header.create_text(
                    right, height / 2, text="▲" if self._sort.ascending else "▼",
                    anchor="e", fill=self._header_fg, font=font,
                )
                right -= ARROW_WIDTH
            self.header.create_text(
                right, height / 2, text="\n".join(lines), anchor="e", justify="right",
                fill=self._header_fg, font=font,
                width=max(10, int(width) - 2 * HEADER_PAD_X),
            )
            x += width

        if self._header_accent:
            self.header.create_rectangle(0, height - 3, max(total, 1), height,
                                         fill=self._header_accent, outline="")

    def _on_header_click(self, event):
        """النقر على عنوان في الشريط المرسوم بيرتب بنفس منطق ttk."""
        x = self.header.canvasx(event.x)
        offset = 0
        for col, width in zip(self.display_columns, self._widths):
            if offset <= x < offset + width:
                self.sort_by(col.key)
                return
            offset += width

    # ------------------------------------------------------------------
    # البيانات
    # ------------------------------------------------------------------
    def set_rows(self, rows, total=None, more=False):
        """بيستقبل قائمة dicts بمفاتيح الأعمدة، ويعرضها بالترتيب الحالي."""
        self._rows = list(rows or [])
        self._total = total
        self._more = more
        self._measure_values(self._rows)
        self.refresh()

    def _compute_value_floors(self, rows):
        """أقل عرض لكل عمود عشان أوسع قيمة فيه تبان كاملة."""
        floors = {}
        for col in self.display_columns:
            widest = 0
            for row in rows[:200]:
                text = cell_text(row.get(col.key), col.kind)
                if text:
                    widest = max(widest, self._body_font.measure(text))
            # أوسع قيمة لازم تبان كاملة — ده قياس الخط الفعلي مش تقدير.
            # السقف حماية من عمود واحد فيه نص شاذ طويل أوي.
            cap = int(col.width * 1.6)
            floors[col.key] = min(widest + CELL_PAD_X, cap) if widest else 0
        return floors

    def _measure_values(self, rows):
        """
        يقيس أوسع قيمة في كل عمود، ويطلب إعادة توزيع العروض عليها.

        من غير ده الأرقام والتواريخ وأسماء الشركات بتتقص لما العمود يضيق،
        والقص في عمود بيعرّف الصف أخطر من القص في عنوان.
        """
        if not self.fit_width:
            return
        floors = self._compute_value_floors(rows)
        if floors != self._value_floors:
            self._value_floors = floors
            self._last_layout = None
            self._relayout()
            # الجدول ممكن يكون لسه مش مظبوط على الشاشة وقت وصول البيانات،
            # فبنعيد التوزيع بعد ما tkinter يخلص الرسم كمان.
            self.after_idle(self._relayout)

    def _relayout(self):
        """يعيد توزيع العروض على آخر عرض معروف للجدول."""
        width = getattr(self, "_grid", None)
        available = width.winfo_width() if width is not None else 0
        if available > 1:
            self._layout(available)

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
        if self.header is not None:
            self._draw_header()
        else:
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
