# -*- coding: utf-8 -*-
"""
ممنوع كولباك بيقرا استثناء بعد ما بلوك الـexcept يقفل.

`except Exception as exc:` بيمسح `exc` بعد نهاية البلوك، فأي `lambda` أو `def`
جوّه البلوك بيقرا `exc` من غير ما ياخده كباراميتر بيقع بـ NameError وقت
التنفيذ، مش وقت البناء — يعني الاختبارات الساكنة كلها بتعدي والمستخدم بيشوف
شاشة فاضية بدل رسالة الخطأ.

الصيغة الآمنة: `lambda exc=exc: ...` (الافتراضي بيتحسب جوّه البلوك) أو
`page_errors.show_failure(...)`.

الفحص بـ ast على كل ملفات gui/ (من غير استيراد ولا تشغيل).
"""
import ast
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FUNCTION_NODES = (ast.Lambda, ast.FunctionDef, ast.AsyncFunctionDef)


def _gui_files():
    for folder, _dirs, names in os.walk(os.path.join(ROOT, "gui")):
        for name in sorted(names):
            if name.endswith(".py"):
                yield os.path.join(folder, name)


def _loaded(node):
    return {child.id for child in ast.walk(node)
            if isinstance(child, ast.Name) and isinstance(child.ctx, ast.Load)}


def _bound(node):
    """الأسماء اللي الكولباك بيعرّفها بنفسه: باراميترات ومتغيرات محلية."""
    names = set()
    if isinstance(node, FUNCTION_NODES):
        args = node.args
        for arg in (list(getattr(args, "posonlyargs", [])) + list(args.args)
                    + list(args.kwonlyargs)):
            names.add(arg.arg)
        if args.vararg:
            names.add(args.vararg.arg)
        if args.kwarg:
            names.add(args.kwarg.arg)
    for child in ast.walk(node):
        if isinstance(child, ast.Name) and isinstance(child.ctx, (ast.Store, ast.Del)):
            names.add(child.id)
    return names


def _deferred(handler):
    """(نطاق الكولباك، الجسم اللي بيتنفّذ بعد كده) لكل كولباك جوّه البلوك."""
    for node in ast.walk(handler):
        if isinstance(node, ast.Lambda):
            yield node, node.body
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for statement in node.body:
                yield node, statement


def test_no_callback_reads_an_exception_after_its_except_block():
    problems = []
    for path in _gui_files():
        with open(path, encoding="utf-8") as handle:
            tree = ast.parse(handle.read())
        for handler in (node for node in ast.walk(tree) if isinstance(node, ast.ExceptHandler)):
            bound_name = getattr(handler, "name", None)
            if not bound_name:
                continue
            for scope, body in _deferred(handler):
                if bound_name in (_loaded(body) - _bound(scope)):
                    problems.append(f"{os.path.relpath(path, ROOT)}:{body.lineno} → {bound_name}")

    assert not problems, (
        "كولباكات بتقرا الاستثناء بعد نهاية بلوك الـexcept "
        "(استخدم page_errors.show_failure أو lambda exc=exc: ...):\n"
        + "\n".join(sorted(problems))
    )
