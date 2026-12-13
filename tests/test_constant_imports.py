# -*- coding: utf-8 -*-
"""
الثوابت اللي بتتستخدم في ملف لازم تكون مستوردة فيه.

الصفحات بتستورد من `gui/constants` بطريقتين: `import *` أو قائمة أسماء بعينها.
في الحالة التانية، لو حد استخدم ثابت مش في القائمة، الثابت بيبقى مش موجود في
الملف، والخطأ بيظهر وقت التشغيل بس (NameError) — الاختبارات الساكنة كلها بتعدي
والشاشة بتقع للمستخدم.

الباج الحقيقي اللي الاختبار ده بيحميه: `DB_UNAVAILABLE_MESSAGE` و`ERROR_RED`
كانوا مستخدمين في `base_inquiry_page` و`rejected_cheques` و`stopped_cheques`
و`mandates` من غير استيراد، فلما الاتصال بقاعدة البيانات يقع كانت الشاشة بترمي
NameError بدل ما تقول للمستخدم إن الاتصال مش موجود.
"""
import ast
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PREFIXES = ("FIB_", "COLOR_", "TEXT_", "BOX_", "BG_", "CARD_", "STOP_", "ERROR_",
            "SECTION_", "DB_", "HAS_")


def _gui_files():
    for folder, _dirs, names in os.walk(os.path.join(ROOT, "gui")):
        for name in sorted(names):
            if name.endswith(".py"):
                yield os.path.join(folder, name)


def _defined_in_constants():
    with open(os.path.join(ROOT, "gui", "constants.py"), encoding="utf-8") as handle:
        tree = ast.parse(handle.read())
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    names.add(target.id)
    return names


def _imported_and_assigned(tree, defined):
    imported, star = set(), False
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and (node.module or "").endswith("constants"):
            for alias in node.names:
                if alias.name == "*":
                    star = True
                else:
                    imported.add(alias.asname or alias.name)
        elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                for child in ast.walk(target):
                    if isinstance(child, ast.Name):
                        imported.add(child.id)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            args = node.args
            for arg in (list(getattr(args, "posonlyargs", [])) + list(args.args)
                        + list(args.kwonlyargs)):
                imported.add(arg.arg)
    if star:
        imported |= defined
    return imported


def test_every_constant_used_in_a_gui_file_is_available_in_it():
    defined = _defined_in_constants()
    problems = {}
    for path in _gui_files():
        with open(path, encoding="utf-8") as handle:
            tree = ast.parse(handle.read())
        available = _imported_and_assigned(tree, defined)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Name) or not isinstance(node.ctx, ast.Load):
                continue
            if node.id.startswith(PREFIXES) and node.id not in available:
                problems.setdefault(os.path.relpath(path, ROOT), set()).add(node.id)

    assert not problems, "ثوابت مستخدمة ومش متاحة في الملف:\n" + "\n".join(
        f"{path}: {', '.join(sorted(names))}" for path, names in sorted(problems.items())
    )
