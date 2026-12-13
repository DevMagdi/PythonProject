# -*- coding: utf-8 -*-
"""
كل ثابت بيستخدم في الواجهة لازم يكون متاح في الملف اللي بيستخدمه.

ده اختبار انحدار لباج حقيقي: اتغيّر اسم ثابت اللون الذهبي في الشاشات
(`FIB_GOLD` ← `FIB_GOLD_TEXT`) من غير ما يتعرّف في `gui/constants.py`، فكل
شاشة كانت بتقع بـ NameError أول ما ترسم نص ذهبي. وكمان `base_inquiry_page`
بيستورد أسماء بعينها من constants، فحتى لو الثابت اتعرّف، الاسم لازم يتضاف
لقائمة الاستيراد بتاعته.

الفحص بيقرا الكود بـ ast (من غير استيراد ولا تشغيل)، عشان يشتغل على أي جهاز
من غير tkinter.
"""
import ast
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONSTANTS = os.path.join(ROOT, "gui", "constants.py")

# البادئات اللي بتيجي من gui/constants.py
PREFIXES = ("FIB_", "COLOR_", "TEXT_", "BOX_", "BG_", "CARD_", "STOP_", "ERROR_",
            "SECTION_", "DB_", "HAS_")


def _assigned_names(tree):
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                for child in ast.walk(target):
                    if isinstance(child, ast.Name):
                        names.add(child.id)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            args = getattr(node, "args", None)
            if args:
                for arg in (list(getattr(args, "posonlyargs", [])) + list(args.args)
                            + list(args.kwonlyargs)):
                    names.add(arg.arg)
    return names


def _constants_module():
    with open(CONSTANTS, encoding="utf-8") as handle:
        return ast.parse(handle.read())


def _defined_in_constants():
    return _assigned_names(_constants_module())


def _imported_from_constants(tree, defined):
    """الأسماء اللي الملف بياخدها من constants: قائمة صريحة أو * ."""
    names = set()
    star = False
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and (node.module or "").endswith("constants"):
            for alias in node.names:
                if alias.name == "*":
                    star = True
                else:
                    names.add(alias.asname or alias.name)
    if star:
        names |= defined
    return names


def _gui_files():
    for folder in ("gui", os.path.join("gui", "pages"), os.path.join("gui", "components")):
        base = os.path.join(ROOT, folder)
        if not os.path.isdir(base):
            continue
        for name in sorted(os.listdir(base)):
            if name.endswith(".py"):
                yield os.path.join(base, name)


def _missing_by_file():
    defined = _defined_in_constants()
    missing = {}
    for path in _gui_files():
        with open(path, encoding="utf-8") as handle:
            tree = ast.parse(handle.read())
        available = defined | _assigned_names(tree) | _imported_from_constants(tree, defined)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Name) or not isinstance(node.ctx, ast.Load):
                continue
            if not node.id.startswith(PREFIXES):
                continue
            if node.id in available:
                continue
            missing.setdefault(os.path.relpath(path, ROOT), set()).add(node.id)
    return missing


def test_every_constant_used_in_the_gui_is_available():
    missing = _missing_by_file()
    assert not missing, "ثوابت مستخدمة وغير متاحة:\n" + "\n".join(
        f"{path}: {', '.join(sorted(names))}" for path, names in sorted(missing.items())
    )


def test_gold_text_constant_exists_and_is_the_readable_one():
    import sys
    import types

    # constants بيستورد customtkinter، فبنحط بديل بسيط قبل الاستيراد
    if "customtkinter" not in sys.modules:
        stub = types.ModuleType("customtkinter")
        stub.set_appearance_mode = lambda *a, **k: None
        stub.set_default_color_theme = lambda *a, **k: None
        sys.modules["customtkinter"] = stub
    if ROOT not in sys.path:
        sys.path.insert(0, ROOT)
    import gui.constants as constants

    assert constants.FIB_GOLD_TEXT == constants.FIB_GOLD_DARK
    assert constants.FIB_GOLD_TEXT != constants.FIB_GOLD
