# -*- coding: utf-8 -*-
"""
اختبارات سكربت البناء (build/build.py).

بنتأكد من أمر Nuitka اللي السكربت بيجمعه ومن الفحوصات اللي بيوقف عليها، من غير
أي بناء حقيقي: Nuitka نفسها مش متثبتة هنا ولا على CI، ومحاولة بناء بتاخد دقايق
وبتحتاج مترجم C على ويندوز.
"""
import importlib.util
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]

# الأمر اللي بيتبني بيه البرنامج، راية راية وبالترتيب. مقصود إن الاختبار ده
# يفشل لو حد زوّد راية أو شالها أو غيّر ترتيبها، لأن ده تغيير في شكل البناء.
EXPECTED_ARGV = [
    "--standalone",
    "--report=build-report.xml",
    "--windows-console-mode=disable",
    "--windows-icon-from-ico=logo.ico",
    "--enable-plugin=tk-inter",
    "--include-package=customtkinter",
    "--include-package-data=customtkinter",
    "--include-package=gui",
    # حزم بتتحمّل بالاسم وقت التشغيل: Nuitka مش شايفاها بالتحليل الساكن.
    # python-dotenv كانت ناقصة والنسخة المبنية كانت بتقفل عند أول تشغيل.
    "--include-package=pyodbc",
    "--include-package=sqlalchemy",
    "--include-package=openpyxl",
    "--include-package=xlrd",
    "--include-package=python_calamine",
    "--include-data-files=Amiri-Regular.ttf=Amiri-Regular.ttf",
    "--include-data-files=logo.png=logo.png",
    "--include-data-files=logo.ico=logo.ico",
    "main.py",
]


@pytest.fixture(scope="module")
def build_script():
    """تحميل build/build.py كوحدة من غير ما تتشغّل."""
    path = ROOT / "build" / "build.py"
    spec = importlib.util.spec_from_file_location("fgs_build_script", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_argv_is_exactly_the_shipping_command(build_script):
    """نفس الرايات ونفس الترتيب — مفيش زيادة ولا نقصان."""
    assert build_script.nuitka_argv() == EXPECTED_ARGV


def test_no_config_json_anywhere_in_the_build(build_script):
    """البناء ممنوع يحمل config.json: الإعدادات بتيجي من الشير."""
    entries = [arg for arg in build_script.nuitka_argv() if "config.json" in arg]
    assert entries == []


def test_the_build_carries_the_icon_font_logo_and_packages(build_script):
    argv = build_script.nuitka_argv()
    for required in (
        "--windows-icon-from-ico=logo.ico",
        "--include-data-files=Amiri-Regular.ttf=Amiri-Regular.ttf",
        "--include-data-files=logo.png=logo.png",
        "--include-data-files=logo.ico=logo.ico",
        "--include-package=customtkinter",
        "--include-package-data=customtkinter",
        "--include-package=gui",
    ):
        assert required in argv, f"راية ناقصة من البناء: {required}"


def test_entry_script_is_the_last_argument(build_script):
    assert build_script.nuitka_argv()[-1] == "main.py"


def test_version_is_read_from_version_py(build_script):
    import version

    assert build_script.read_version() == version.__version__


def test_version_read_fails_loudly_when_version_py_is_missing(build_script, tmp_path):
    with pytest.raises(build_script.BuildError) as exc:
        build_script.read_version(tmp_path)
    assert "version.py" in str(exc.value)


def test_version_read_fails_when_version_is_not_a_literal(build_script, tmp_path):
    (tmp_path / "version.py").write_text("__version__ = compute()\n", encoding="utf-8")
    with pytest.raises(build_script.BuildError) as exc:
        build_script.read_version(tmp_path)
    assert "نص ثابت" in str(exc.value)


def test_the_three_runtime_files_are_in_the_repo(build_script):
    """الأيقونة والخط والشعار لازم يكونوا موجودين، وإلا البناء بيقف."""
    assert build_script.missing_inputs() == []


def test_missing_inputs_are_named(build_script, tmp_path):
    assert set(build_script.missing_inputs(tmp_path)) == {
        "Amiri-Regular.ttf",
        "logo.png",
        "logo.ico",
    }


def test_the_nuitka_version_pin_is_recorded(build_script):
    pinned = build_script.pinned_nuitka_version()
    assert pinned and pinned[0].isdigit(), "requirements-build.txt لازم يثبت إصدار Nuitka"
