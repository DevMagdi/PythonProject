# -*- coding: utf-8 -*-
"""
حراسة أعمدة الشاشتين — اختبارات ثابتة على الكود.

الشاشتين دول مبنيين على tkinter/customtkinter، ومش ممكن نفتحهم في بيئة الاختبار،
فالاختبارات دي بتحرس القرارات اللي اتأكدت من العميل:

1. شاشة الأستاذ العام: مفيش أي رصيد (لا افتتاحي ولا ختامي ولا جاري) في الشاشة
   ولا في تصدير Excel ولا في PDF، وكل صف حركة بنوعها (إضافة/خصم) ومبلغها.
2. شاشة استعلام الحسابات: كود المستند (ncod2) ظاهر جنب رقم النمارة، وبالعربي
   والإنجليزي في الـ PDF.
"""
import os
import re

PAGES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "gui", "pages")


def read(name):
    with open(os.path.join(PAGES, name), encoding="utf-8") as handle:
        return handle.read()


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def statement_headers():
    """
    عناوين أعمدة الكشف من مصدرها الوحيد: `gui/statement_table.py`.

    العناوين اتقالت من `nuwairy` لملف `statement_table` عشان العروض والمحاذاة
    والقص كلهم يبقوا على نفس القايمة. الاختبار بيتابع نفس القايمة، مش نص قديم.
    """
    import ast

    with open(os.path.join(ROOT, "gui", "statement_table.py"), encoding="utf-8") as handle:
        tree = ast.parse(handle.read())
    titles = []
    for node in ast.walk(tree):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id == "Column" and node.args
                and isinstance(node.args[0], ast.Constant)):
            titles.append(node.args[0].value)
    return titles


class TestGeneralAccountsHasNoBalance:
    source = read("gl_inquiry.py")

    def test_sheet_headers_have_no_balance(self):
        headers_block = self.source.split("headers = [", 1)[1].split("]", 1)[0]
        assert "الرصيد" not in headers_block
        for expected in ("التاريخ", "رقم النمارة", "البيان", "نوع الحركة", "مبلغ الحركة"):
            assert expected in headers_block

    def test_no_balance_state_or_labels(self):
        for forbidden in ("running_balance", "opening_balance", "closing_balance",
                          "balance_2017", "opening_by_currency", "hide_columns"):
            assert forbidden not in self.source, forbidden

    def test_no_balance_columns_in_exports(self):
        excel = self.source.split("def gl_export_excel", 1)[1].split("def gl_export_pdf", 1)[0]
        pdf = self.source.split("def gl_export_pdf", 1)[1].split('ALL_CURRENCIES = "الكل (All)"', 1)[0]
        for block, name in ((excel, "excel"), (pdf, "pdf")):
            assert "الرصيد" not in block, name
            assert "balance" not in block, name
        assert "نوع الحركة" in excel
        assert "نوع الحركة" in pdf

    def test_movement_type_comes_from_the_shared_rule(self):
        assert "from ledger import" in self.source
        assert "build_movement_rows(" in self.source

    def test_exports_read_the_structured_rows(self):
        assert "gl_last_rows" in self.source
        assert self.source.count("gl_last_rows") >= 2

    def test_search_still_resolves_currency_and_table(self):
        # الحاجات اللي مش رصيد ولسه الشاشة محتاجاها
        assert "_resolve_currency_code" in self.source
        assert "GL_TableName" in self.source
        assert "TBL_GL_Codes" in self.source


class TestStatementShowsDocumentCode:
    source = read("nuwairy.py")

    def test_sheet_has_a_document_code_column(self):
        headers = statement_headers()
        assert "كود المستند" in headers
        assert "رقم النمارة" in headers
        # والعمود موجود فعلاً في هيدر الشيت (الشيت بياخد العناوين من نفس القايمة)
        assert "self.sheet.headers([column.title for column in statement_table.COLUMNS])" in self.source

    def test_row_carries_the_code_next_to_the_document_number(self):
        row_block = self.source.split("item['nseq'],", 1)[1].split("])", 1)[0]
        assert "doc_code" in row_block
        assert row_block.index("doc_code") < row_block.index("doc_name")

    def test_pdf_label_exists_in_both_languages(self):
        assert '"كود المستند:": {"ar": "كود المستند:", "en": "Doc Code:"}' in self.source

    def test_pdf_prints_the_code_next_to_the_document_number(self):
        assert 'nseq_line.append(f"{t(\'رقم النمارة:\')} {nseq}")' in self.source
        assert 'nseq_line.append(f"{t(\'كود المستند:\')} {doc_code}")' in self.source

    def test_excel_export_has_the_code_column(self):
        excel = self.source.split("def export_excel", 1)[-1]
        assert "كود المستند" in excel
        assert "doc_code" in excel


class TestNoStrayReferences:
    def test_pages_compile(self):
        import py_compile

        for name in ("gl_inquiry.py", "nuwairy.py"):
            py_compile.compile(os.path.join(PAGES, name), doraise=True)

    def test_removed_balance_label_is_not_referenced(self):
        source = read("gl_inquiry.py")
        assert "lbl_gl_balance_2017" not in source
        assert not re.search(r"\bRصيد", source)


class TestStatementColumnsAreAligned:
    """الهيدر وعدد الأعمدة وعدد قيم كل صف لازم يبقوا نفس العدد — وإلا الشيت بيلخبط."""

    def _parts(self):
        import ast

        headers = statement_headers()
        tree = ast.parse(read("nuwairy.py"))
        row = None
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "append" and isinstance(node.func.value, ast.Name)
                    and node.func.value.id == "rows" and node.args and isinstance(node.args[0], ast.List)):
                row = node.args[0].elts
        return headers, row

    def test_header_row_and_width_counts_match(self):
        headers, row = self._parts()
        assert headers and row
        # عدد الأعمدة = عدد العناوين = عدد قيم كل صف، والعروض بتتحسب من نفس القايمة
        assert len(headers) == len(row)

    def test_document_code_sits_right_after_the_document_number(self):
        headers, row = self._parts()
        assert headers.index("كود المستند") == headers.index("رقم النمارة") + 1
        import ast

        names = [ast.unparse(element) for element in row]
        assert names.index("item['doc_code']") == names.index("item['nseq']") + 1
