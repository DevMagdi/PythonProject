# -*- coding: utf-8 -*-
"""
مودالات التصدير بتتنادى على خيط الواجهة، مش من خيط التصدير.

`_do_export` بيشتغل في thread، وكان بينادي messagebox من جواه. tkinter مش
آمن من خيوط تانية، فالصح إن النداء يترحّل بـ`after(0, ...)` على خيط الواجهة.
الاختبار بيعدّ المودالات اللي بتتنادى مباشرة (من غير ما تكون جوه lambda
بترحّل لـafter).
"""
import ast
import io
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(ROOT, "gui", "main_window.py")
MODALS = ("showinfo", "showerror", "showwarning", "askyesno")


class _Visitor(ast.NodeVisitor):
    def __init__(self):
        self.direct = []
        self.marshalled = 0
        self._in_lambda = 0

    def visit_Lambda(self, node):
        self._in_lambda += 1
        self.generic_visit(node)
        self._in_lambda -= 1

    def visit_Call(self, node):
        func = node.func
        if isinstance(func, ast.Attribute):
            if func.attr == "after":
                self.marshalled += 1
            elif func.attr in MODALS:
                if self._in_lambda:
                    self.marshalled += 1
                else:
                    self.direct.append((node.lineno, func.attr))
        self.generic_visit(node)


def _scan_export_worker():
    with io.open(PATH, encoding="utf-8") as handle:
        tree = ast.parse(handle.read())
    worker = next((n for n in ast.walk(tree)
                   if isinstance(n, ast.FunctionDef) and n.name == "_do_export"), None)
    assert worker is not None, "مفيش _do_export"
    visitor = _Visitor()
    visitor.visit(worker)
    return visitor


def test_the_export_worker_does_not_call_messagebox_directly():
    visitor = _scan_export_worker()
    assert not visitor.direct, f"messagebox بيتنادى من خيط التصدير في السطور {visitor.direct}"


def test_the_export_worker_marshals_its_modals_through_after():
    visitor = _scan_export_worker()
    assert visitor.marshalled >= 3, "المفروض 3 مودالات (اتصال، نجاح، فشل) تمر عبر after"
