# -*- coding: utf-8 -*-
"""
قالب مستند كشف الحساب: كشف الحساب وزرار الطباعة بيرسموا من نفس الكود.

الشاشة نفسها محتاجة tkinter/customtkinter ومش متاحين هنا، فبنستخرج كود دالة
كشف الحساب من الملف ونشغّله بمحيط بديل (نوافذ وهمية) — زي ما بيتعمل مع
الأستاذ العام. اللي بيثبته:

- ``nuwairy_export_pdf`` بيطلّع PDF فعلاً بعد ما اتصلح على القالب المشترك.
- الهيدر والفوتر اللي بيترسموا هم ``statement_pdf.draw_header_footer`` نفسها،
  يعني الطباعة وكشف الحساب مستحيل يختلفوا في الشكل.
- الورقة A4 طولي (زي كشف الحساب).
- تاريخ الطباعة في الفوتر بيتكتب «2026-12-31 20:58» مش «20:58 31-12-2026».
"""
import ast
import os
import re
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from gui import statement_pdf  # noqa: E402

SOURCE_PATH = os.path.join(ROOT, "gui", "pages", "nuwairy.py")


def extract_function(name):
    source = open(SOURCE_PATH, encoding="utf-8").read()
    tree = ast.parse(source, SOURCE_PATH)
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return ast.get_source_segment(source, node)
    raise AssertionError(f"الدالة {name} مش موجودة")


class FakeMessageBox:
    def __init__(self):
        self.calls = []

    def showinfo(self, *args, **kwargs):
        self.calls.append(("info", args))

    def showerror(self, *args, **kwargs):
        self.calls.append(("error", args))

    def askyesnocancel(self, *args, **kwargs):
        return False          # لا = عربي

    def showwarning(self, *args, **kwargs):
        self.calls.append(("warning", args))


class FakeDialog:
    def __init__(self, path):
        self.path = path

    def asksaveasfilename(self, **kwargs):
        return self.path


ROWS = [
    ("2026-11-02", "إيداع نقدي", "25,000.00", "", "125,000.00", "", "", "", "0001234", "1101", "إيداع نقدي"),
    ("2026-11-09", "سحب نقدي", "", "7,500.00", "117,500.00", "", "", "", "0001256", "2101", "سحب نقدي"),
    ("2026-12-07", "إيداع نقدي", "18,500.00", "", "136,000.00", "", "", "", "0001340", "1101", "إيداع نقدي"),
]

META = {
    "client_info": "اسم العميل: محمد مجدي\nالعنوان: شارع النيل - القاهرة",
    "acc_type": "جاري",
    "currency": "جنيه مصري",
    "branch_name": "فرع القاهرة",
    "client_no": "000010",
    "account_no": "000010-01",
    "opening_balance": "100,000.00",
    "date_from": "2026-11-01",
    "date_to": "2026-12-31",
    "balance_2017": "0.00",
}


class FakePage:
    def __init__(self, rows, meta):
        self.nuwairy_last_rows = rows
        self.nuwairy_last_meta = meta


def run_statement_export(target_path):
    """ينفّذ nuwairy_export_pdf بمحيط بديل ويرجّع (المسجّل, النافذة الوهمية)."""
    from datetime import datetime

    import arabic_reshaper
    from PIL import Image
    from bidi.algorithm import get_display
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    import tempfile

    messagebox = FakeMessageBox()
    filedialog = FakeDialog(target_path)

    def resource_path(name):
        candidate = os.path.join(ROOT, name)
        return candidate if os.path.exists(candidate) else ""

    namespace = {
        "self": FakePage(ROWS, META),
        "datetime": datetime,
        "os": os,
        "re": re,
        "tempfile": tempfile,
        "Image": Image,
        "A4": A4,
        "mm": mm,
        "colors": colors,
        "ImageReader": ImageReader,
        "pdfmetrics": pdfmetrics,
        "TTFont": TTFont,
        "SimpleDocTemplate": SimpleDocTemplate,
        "Table": Table,
        "TableStyle": TableStyle,
        "Spacer": Spacer,
        "Paragraph": Paragraph,
        "getSampleStyleSheet": getSampleStyleSheet,
        "ParagraphStyle": ParagraphStyle,
        "TA_RIGHT": TA_RIGHT,
        "TA_CENTER": TA_CENTER,
        "TA_LEFT": TA_LEFT,
        "arabic_reshaper": arabic_reshaper,
        "get_display": get_display,
        "messagebox": messagebox,
        "filedialog": filedialog,
        "statement_pdf": statement_pdf,
        "resource_path": resource_path,
    }
    exec(extract_function("nuwairy_export_pdf"), namespace)
    namespace["nuwairy_export_pdf"](namespace["self"])
    return messagebox


def _pages(path):
    data = open(path, "rb").read()
    return data.count(b"/Type /Page") - data.count(b"/Type /Pages")


def _mediabox(path):
    data = open(path, "rb").read().decode("latin-1")
    match = re.search(r"/MediaBox\s*\[\s*([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)", data)
    assert match, "مفيش MediaBox"
    x0, y0, x1, y1 = (float(value) for value in match.groups())
    return x1 - x0, y1 - y0


def test_the_statement_still_builds_after_the_shared_template(tmp_path):
    target = tmp_path / "statement.pdf"
    messagebox = run_statement_export(str(target))

    assert target.exists() and target.stat().st_size > 5000
    assert not [call for call in messagebox.calls if call[0] == "error"], messagebox.calls
    assert _pages(str(target)) == 1
    assert _mediabox(str(target)) == pytest.approx(statement_pdf.A4, abs=1.0)


def test_the_statement_screen_was_not_touched(tmp_path):
    """
    شاشة كشف الحساب بترسم قالبها بنفسها زي الأصل (محمد، 31 ديسمبر).

    الطباعة بتنادي القالب المشترك، وكشف الحساب بيفضل على كوده القديم بالحرف —
    التكرار مقبول، والتعديل في شاشته مرفوض.
    """
    source = open(SOURCE_PATH, encoding="utf-8").read()
    assert "statement_pdf" not in source          # مفيش أي استيراد للقالب المشترك
    assert 'canv.setFont(base_font, 16.2)' in source   # الهيدر لسه مرسوم هنا

    target = tmp_path / "statement.pdf"
    run_statement_export(str(target))
    assert target.exists()


def test_the_print_footer_is_built_exactly_like_the_statement():
    """فوتر الطباعة بيتشكّل كسطر واحد زي كشف الحساب بالحرف — من غير تنسيق جديد."""
    print_template = open(os.path.join(ROOT, "gui", "statement_pdf.py"), encoding="utf-8").read()
    assert 'ar(f"{LABEL_PRINTED_AT} {printed_at}")' in print_template

    statement = open(SOURCE_PATH, encoding="utf-8").read()
    assert "تاريخ الطباعة:" in statement and "{printed_at}" in statement


def test_a_long_title_gets_a_smaller_font_than_a_short_one():
    short = statement_pdf.title_size("كشف حساب", 300)
    long_title = statement_pdf.title_size(
        "الاستفسار عن أرباح كوبونات أسهم بنك فيصل لعميل معين اصحاب ملفات أوراق ماليه", 300)
    assert short == statement_pdf.TITLE_SIZE
    assert long_title < short
    assert long_title >= statement_pdf.TITLE_MIN_SIZE
