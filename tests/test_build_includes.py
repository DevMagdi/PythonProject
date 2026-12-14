# -*- coding: utf-8 -*-
"""
حارس البناء: كل مكتبة بيطلبها runtime_check لازم تكون جوه الـ exe.

الباج اللي بيتحرَس: النسخة المبنية كانت بتفتح وتقول «مكتبات ناقصة:
python-dotenv» وتقفل. السبب إن `dotenv` مستوردة في `config.py` بس — و`config.py`
مش على مسار التشغيل، فNuitka ماحمّلهاش — بينما `runtime_check` بيطلبها في أول
تشغيل. المكتبة كانت مطلوبة في الفحص ومش موجودة في البناء.

القاعدة اللي بيفرضها الاختبار: كل مكتبة في `REQUIRED_MODULES` لازم تكون إما
مستوردة استيراد ثابت في كود التطبيق (فساعتها Nuitka بتلقطها لوحدها)، أو
مذكورة في `--include-package` في build/build.py. أي مكتبة مش في الاتنين =
البناء هيطلع ناقص، والاختبار بيفشل هنا قبل ما يوصل للمستخدم.
"""
import ast
import importlib.util
import pathlib
import sys
import types

import runtime_check

ROOT = pathlib.Path(__file__).resolve().parents[1]
SKIP_PARTS = {".git", "__pycache__", "tests", "build", "tools", ".venv"}


def _load_build_module():
    path = ROOT / "build" / "build.py"
    spec = importlib.util.spec_from_file_location("fgs_build_script", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _included_packages():
    """الحزم المذكورة في --include-package (بأسمائها العليا)."""
    build = _load_build_module()
    included = set()
    for argument in build.nuitka_argv():
        if argument.startswith("--include-package="):
            included.add(argument.split("=", 1)[1].split(".")[0])
    return included


def _static_imports():
    """كل موديول خارجي مستورد استيراد ثابت في كود التطبيق."""
    standard = set(sys.stdlib_module_names)
    local = {path.stem for path in ROOT.glob("*.py")}
    local |= {path.name for path in ROOT.iterdir() if path.is_dir()}
    found = set()
    for path in ROOT.rglob("*.py"):
        if SKIP_PARTS & set(path.parts):
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (OSError, SyntaxError):
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                names = [node.module]
            else:
                continue
            for name in names:
                top = name.split(".")[0]
                if top and top not in standard and top not in local:
                    found.add(top)
    return found


def test_every_required_module_is_inside_the_build():
    included = _included_packages()
    static = _static_imports()
    problems = []
    for module_name, package_name in runtime_check.REQUIRED_MODULES:
        top = module_name.split(".")[0]
        if top in static or top in included:
            continue
        problems.append(
            f"{package_name} (import name: {module_name}) — مش مستوردة استيراد "
            "ثابت في كود التطبيق ومش في --include-package، فالـ exe هيطلع ناقصها"
        )
    assert not problems, "مكتبات مطلوبة في runtime_check ومش داخلة البناء:\n" + "\n".join(problems)


def test_the_include_list_covers_packages_loaded_by_name():
    """
    الحزم اللي بتتحمّل بالاسم وقت التشغيل (SQLAlchemy → pyodbc، pandas →
    openpyxl) لازم تكون مذكورة صريح: التحليل الساكن مش شايفها.
    """
    included = _included_packages()
    for package in ("pyodbc", "sqlalchemy", "openpyxl"):
        assert package in included, f"{package} مش في --include-package"


def test_the_build_refuses_to_start_when_an_include_is_not_installed():
    """
    Nuitka بتتخطى `--include-package` لحزمة مش متثبتة بهدوء. الفحص المسبق
    بيوقف البناء ويقول اسم الحزمة، بدل نسخة ناقصة تطلع «ناجحة».
    """
    build = _load_build_module()
    assert callable(build.missing_include_packages)
    original = build.INCLUDE_PACKAGES
    build.INCLUDE_PACKAGES = ("no_such_package_xyz",)
    try:
        assert build.missing_include_packages() == ["no_such_package_xyz"]
    finally:
        build.INCLUDE_PACKAGES = original


def test_the_build_verifies_its_own_output():
    """build.py بيفحص المخرجات بعد البناء — الفحص نفسه موجود ومربوط بالبناء."""
    build = _load_build_module()
    assert callable(getattr(build, "verify_output", None))
    missing = build.verify_output(ROOT / "no-such-dist")
    assert missing, "verify_output لازم يقول إن مجلد مش موجود مش يعدّي بصمت"


def test_required_in_build_is_a_subset_of_the_includes():
    """
    اللي بنتحقق منه في المخرجات ممنوع يطلب حزمة مش في --include-package.

    دي القايمة الوحيدة اللي الفحص المسبق بيضمن إنها متثبتة عند اللي بيبني،
    فأي حزمة برّاها ممكن Nuitka تسيبها بره الـ exe بصمت — وطلبها هنا بيحوّل
    ده لفشل بناء على جهاز سليم.
    """
    build = _load_build_module()
    included = _included_packages()
    extra = sorted(set(build.REQUIRED_IN_BUILD) - included)
    assert not extra, (
        "حزم متطلوبة في verify_output ومش في --include-package: " + ", ".join(extra)
    )


def test_required_in_build_keys_are_import_names():
    """مفتاح القايمة هو اسم الاستيراد اللي Nuitka بتسمّي بيه الملف."""
    build = _load_build_module()
    wrong = {package: expected for package, expected in build.REQUIRED_IN_BUILD.items()
             if package != expected}
    assert not wrong, f"اسم الحزمة لازم يطابق اسم الاستيراد: {wrong}"


def test_a_build_python_without_dotenv_passes_both_checks(tmp_path, monkeypatch):
    """
    بايثون البناء من غير python-dotenv: الفحص المسبق بيعدّي، وverify_output
    بيعدّي كمان — لأن dotenv مش داخلة البناء، وruntime_check بيعتبرها اختيارية.
    """
    build = _load_build_module()
    real_find_spec = importlib.util.find_spec

    def find_spec(name, *args, **kwargs):
        if str(name).split(".")[0] == "dotenv":
            return None
        return real_find_spec(name, *args, **kwargs)

    monkeypatch.setattr(
        build, "importlib",
        types.SimpleNamespace(util=types.SimpleNamespace(find_spec=find_spec)),
    )
    assert "dotenv" not in build.missing_include_packages()

    # شجرة مخرجات زي اللي Nuitka بتعملها في الحالة دي: الحزم اللي في
    # --include-package بس، ومفيش dotenv لأنها مش متثبتة عند اللي بيبني.
    output = tmp_path / "main.dist"
    output.mkdir()
    for expected in _included_packages():
        (output / f"{expected}.pyd").write_bytes(b"")
    assert build.verify_output(output) == [], "verify_output لسه بيطلب dotenv"
