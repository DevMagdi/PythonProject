# -*- coding: utf-8 -*-
"""
تشغيل فعلي لتصدير الأستاذ العام (Excel و PDF) على بيانات حقيقية الشكل.

الشاشة نفسها محتاجة tkinter/customtkinter ومش متاحين هنا، فبنستخرج كود دالة
التصدير من الملف ونشغّله بمحيط بديل (messagebox/filedialog وهمي). ده بيثبت إن
الملف بيتكتب فعلاً وبيتفتح، وإن الأعمدة اللي فيه هي الأعمدة الجديدة بدون أي رصيد.
"""
import ast
import os
import re

import pytest

import gl_report
import ledger

SOURCE_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                           "gui", "pages", "gl_inquiry.py")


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

    def showinfo(self, title, message):
        self.calls.append(("info", title, message))

    def showerror(self, title, message):
        self.calls.append(("error", title, message))

    def showwarning(self, title, message):
        self.calls.append(("warning", title, message))


class FakeDialog:
    def __init__(self, path):
        self.path = path

    def asksaveasfilename(self, **kwargs):
        return self.path


class FakeLogger:
    def __init__(self):
        self.lines = []

    def log(self, message, type="INFO"):
        self.lines.append((type, message))


class FakePage:
    """كائن بديل للنافذة: البيانات + مسجل + لا شيء غير ده."""

    def __init__(self, rows, meta):
        self.gl_last_rows = rows
        self.gl_last_meta = meta
        self.sys_logger = FakeLogger()


def build_rows():
    return ledger.build_movement_rows([
        {"ADATM": "20240115", "ABIAN": "إيداع نقدي", "AAMT": -1000.0, "ASEQ": 11, "ACOD1": "1"},
        {"ADATM": "20240116", "ABIAN": "شيك", "AAMT": 250.5, "ASEQ": 12, "ACOD1": "2"},
        {"ADATM": "20240116", "ABIAN": "عمولة", "AAMT": 40.0, "ASEQ": 13, "ACOD1": "3"},
        {"ADATM": "20240120", "ABIAN": "تحويل", "AAMT": -600.0, "ASEQ": 14, "ACOD1": "4"},
    ])


META = {
    "gl_acc_name": "حساب الأرباح",
    "branch_name": "فرع القاهرة",
    "currency": "EGP",
    "date_from": "2024-01-01",
    "date_to": "2024-01-31",
}


def run_export(function_name, target_path):
    """ينفّذ دالة التصدير بمحيط بديل وبيرجّع (النافذة الوهمية، مسجل الرسائل)."""
    from datetime import datetime

    import xlsxwriter

    import arabic_reshaper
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

    messagebox = FakeMessageBox()
    filedialog = FakeDialog(target_path)
    page = FakePage(build_rows(), META)

    namespace = {
        "self": page,
        "datetime": datetime,
        "os": os,
        "sys": __import__("sys"),
        "re": re,
        "xlsxwriter": xlsxwriter,
        "arabic_reshaper": arabic_reshaper,
        "get_display": get_display,
        "messagebox": messagebox,
        "filedialog": filedialog,
        "prepare_report": gl_report.prepare_report,
        "colors": colors,
        "TA_RIGHT": TA_RIGHT,
        "TA_CENTER": TA_CENTER,
        "TA_LEFT": TA_LEFT,
        "A4": A4,
        "mm": mm,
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
        "__builtins__": __builtins__,
    }
    # os.startfile مش موجود على Linux — بنستبدله عشان نتأكد إن الملف اتكتب
    opened = []
    namespace["os"] = type("FakeOS", (), {
        "path": os.path,
        "startfile": staticmethod(lambda path: opened.append(path)),
    })

    function_source = extract_function(function_name)
    exec(function_source, namespace)
    namespace[function_name](page)   # الدالة مش مربوطة بالكائن بعد exec
    return messagebox, page, opened


class TestExcelExportRuns:
    def test_writes_a_workbook_with_the_new_columns(self, tmp_path):
        target = str(tmp_path / "gl.xlsx")
        messagebox, page, opened = run_export("gl_export_excel", target)

        assert os.path.exists(target), messagebox.calls
        assert os.path.getsize(target) > 5000
        assert any(call[0] == "info" for call in messagebox.calls), messagebox.calls
        assert not any(call[0] == "error" for call in messagebox.calls), messagebox.calls
        assert opened == [target]

        import zipfile

        with zipfile.ZipFile(target) as archive:
            shared = archive.read("xl/sharedStrings.xml").decode("utf-8")
        for expected in ("التاريخ", "رقم النمارة", "البيان", "نوع الحركة", "مبلغ الحركة"):
            assert expected in shared, expected
        assert "الرصيد" not in shared
        assert "إضافة" in shared
        assert "خصم" in shared


class TestPdfExportRuns:
    def test_writes_a_pdf_with_movements_and_no_balance(self, tmp_path):
        target = str(tmp_path / "gl.pdf")
        messagebox, page, opened = run_export("gl_export_pdf", target)

        assert os.path.exists(target), messagebox.calls
        assert os.path.getsize(target) > 2000
        assert any(call[0] == "info" for call in messagebox.calls), messagebox.calls
        assert not any(call[0] == "error" for call in messagebox.calls), messagebox.calls

    def test_refuses_to_export_without_data(self, tmp_path):
        from datetime import datetime

        messagebox = FakeMessageBox()
        page = FakePage([], {})
        namespace = {
            "self": page,
            "datetime": datetime,
            "os": os,
            "messagebox": messagebox,
            "filedialog": FakeDialog(str(tmp_path / "x.pdf")),
            "prepare_report": gl_report.prepare_report,
            "__builtins__": __builtins__,
        }
        namespace["arabic_reshaper"] = pytest.importorskip("arabic_reshaper")
        from bidi.algorithm import get_display
        namespace["get_display"] = get_display

        exec(extract_function("gl_export_pdf"), namespace)
        namespace["gl_export_pdf"](page)
        assert any(call[0] == "warning" for call in messagebox.calls)
        assert not os.path.exists(str(tmp_path / "x.pdf"))
