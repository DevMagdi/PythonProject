# -*- coding: utf-8 -*-
"""
build/build.py — يبني exe البرنامج بـ Nuitka بنفس أمر البناء اللي بيستخدمه دلوقتي.

الأمر الأصلي (سطر واحد طويل في cmd) هو ده بالظبط، وكل راية هنا في نفس ترتيبه:

    python -m nuitka
        --standalone
        --windows-console-mode=disable
        --windows-icon-from-ico=logo.ico
        --enable-plugin=tk-inter
        --include-package=customtkinter
        --include-package-data=customtkinter
        --include-package=gui
        --include-data-files=Amiri-Regular.ttf=Amiri-Regular.ttf
        --include-data-files=logo.png=logo.png
        --include-data-files=logo.ico=logo.ico
        main.py

الفرق الوحيد: راية ``--include-data-files=config.json=config.json`` اتشالت.
السبب إن البرنامج بقى بياخد الإعدادات من الكونفج المشترك على الشير عن طريق
``fgs_config_location.json`` جنب الـ exe، ومفيش نسخة محلية بديلة مقصودة. بناء
بيحمل ``config.json`` جواه بيرجّع الاعتماد على ملف محلي في كل سيرفر من غير ما
حد ياخد باله، والملف المحلي ده بيبقى قديم وبيتشعب مع الوقت.

التشغيل:
    build\\build.cmd                      (دبل كليك على ويندوز)
    python build\\build.py                (من جذر المستودع)
    python build\\build.py --dry-run      (يطبع الأمر ويتأكد من المتطلبات من غير بناء)
"""
import argparse
import ast
import importlib.metadata
import importlib.util
import os
import pathlib
import subprocess
import xml.etree.ElementTree as ET
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
VERSION_FILE = "version.py"
ENTRY_SCRIPT = "main.py"
# Nuitka --standalone بيعمل مجلد <اسم السكربت>.dist جنب مكان التشغيل
OUTPUT_DIR_NAME = pathlib.Path(ENTRY_SCRIPT).stem + ".dist"
# مجلد البناء اللي Nuitka بتكمّل فيه كل موديول (module.<name>.c/.o).
# ده الدليل إن الحزمة اتجمّعت، حتى لو مالهاش أي ملف في main.dist.
BUILD_DIR_NAME = pathlib.Path(ENTRY_SCRIPT).stem + ".build"
REQUIREMENTS_FILE = "requirements-build.txt"
REQUIREMENTS_FILE_MAIN = "requirements.txt"
# تقرير Nuitka: بيقول كل موديول اتضم للبناء فعلاً، وهو المرجع الوحيد
# للمكتبات اللي بتتحوّل كود جوه الـ exe (مش ملفات في main.dist).
REPORT_FILE = "build-report.xml"
REQUIRED_INPUTS = ("Amiri-Regular.ttf", "logo.png", "logo.ico")


class BuildError(Exception):
    """فشل قبل البناء أو فيه — الرسالة بتوصل للمستخدم زي ما هي."""


def read_version(root=REPO_ROOT):
    """
    يقرا ``__version__`` من ``version.py`` من غير ما يستورده.

    الاستيراد بيشغّل الملف، وملف الإصدار مالوش لازمة يتشغّل عشان ناخد منه نص.
    """
    path = pathlib.Path(root) / VERSION_FILE
    if not path.is_file():
        raise BuildError(f"مش لاقي {VERSION_FILE} في {root} — الإصدار لازم ييجي منه.")
    try:
        source = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise BuildError(f"تعذر قراءة {VERSION_FILE} [{path}]: {exc}")
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        raise BuildError(f"{VERSION_FILE} فيه خطأ صياغة (سطر {exc.lineno}): {exc.msg}")
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if isinstance(target, ast.Name) and target.id == "__version__":
                value = node.value
                if isinstance(value, ast.Constant) and isinstance(value.value, str) and value.value.strip():
                    return value.value.strip()
                raise BuildError(f"__version__ في {VERSION_FILE} مش نص ثابت.")
    raise BuildError(f"مش لاقي __version__ في {VERSION_FILE}.")


def missing_inputs(root=REPO_ROOT):
    """الملفات اللي البناء بيحطها جنب الـ exe والناقصة من جذر المستودع."""
    root = pathlib.Path(root)
    return [name for name in REQUIRED_INPUTS if not (root / name).is_file()]


PUBLIC_KEY_MODULE = "license_public_key.py"


def public_key_configured(root=REPO_ROOT):
    """
    (متظبط؟, السبب) — المفتاح العام اللي بيتشحن جوه البرنامج.

    بناء من غير مفتاح معناه كل عميل بيفتح البرنامج هيتقفل، فبنرفض البناء.
    """
    path = pathlib.Path(root) / PUBLIC_KEY_MODULE
    if not path.is_file():
        return False, f"{PUBLIC_KEY_MODULE} مش موجود"
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError) as exc:
        return False, f"مش قادر أقرا {PUBLIC_KEY_MODULE}: {exc}"
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        if not any(getattr(target, "id", None) == "PUBLIC_KEY_HEX" for target in node.targets):
            continue
        value = node.value
        text = value.value.strip() if isinstance(value, ast.Constant) and isinstance(value.value, str) else ""
        if len(text) == 64:
            try:
                bytes.fromhex(text)
            except ValueError:
                return False, "PUBLIC_KEY_HEX مش hex سليم"
            return True, ""
        if not text:
            return False, "PUBLIC_KEY_HEX فاضي"
        return False, f"PUBLIC_KEY_HEX طوله {len(text)} حرف بدل 64"
    return False, "PUBLIC_KEY_HEX مش موجود"


# حزم بتتحمّل بالاسم وقت التشغيل (مش import ثابت)، فNuitka لازم تتحط صريح.
# دي كمان اللي بيتأكد إنها متثبتة في نسخة بايثون اللي بتبني — لأن Nuitka
# بتتخطى أي --include-package مش موجودة عندها بهدوء، والنتيجة نسخة ناقصة.
INCLUDE_PACKAGES = (
    "pyodbc",          # SQLAlchemy بتستوردها بالاسم عند أول اتصال
    "sqlalchemy",      # اللهجات (dialects) بتتحمّل بالاسم
    "openpyxl",        # pandas بتستوردها في read_excel/to_excel
    "xlrd",            # محرّك .xls اختياري لـpandas
    "python_calamine", # محرّك إكسل سريع اختياري لـpandas
)


def nuitka_argv():
    """
    رايات Nuitka بنفس ترتيب الأمر اللي بيتبني بيه البرنامج، من غير config.json.

    الترتيب متسيب زي ما هو مقصوداً: أي تغيير هنا تغيير في شكل البناء.
    """
    return [
        # نسخة مستقلة فيها بايثون والمكتبات — السيرفر مش محتاج بايثون متثبت
        "--standalone",
        # تقرير كامل بالموديولات اللي اتضمت — الفحص بعد البناء بيقراه
        f"--report={REPORT_FILE}",
        # برنامج واجهة: مفيش كونسول أسود بيظهر ورا الشاشة
        "--windows-console-mode=disable",
        # أيقونة الـ exe نفسها
        "--windows-icon-from-ico=logo.ico",
        # بلجن tkinter — من غيره Nuitka مش بتلقط Tk
        "--enable-plugin=tk-inter",
        # customtkinter بتحمّل الثيمات والخطوط من ملفات جوه الحزمة وقت التشغيل
        "--include-package=customtkinter",
        "--include-package-data=customtkinter",
        # الشاشات بتتحمّل بالاسم من PAGE_REGISTRY بـ importlib، فمش مستوردين
        # استيراد ثابت وNuitka مش شايفاهم — الحزمة كلها لازم تتضمن
        "--include-package=gui",
        # ===== حزم بتتحمّل بالاسم وقت التشغيل (القايمة فوق) =====
        *[f"--include-package={package}" for package in INCLUDE_PACKAGES],
        # خط عربي بيستخدمه تصدير PDF وشاشات التقارير وقت التشغيل
        "--include-data-files=Amiri-Regular.ttf=Amiri-Regular.ttf",
        # الشعار اللي بيتحط في التقارير
        "--include-data-files=logo.png=logo.png",
        # أيقونة النافذة وقت التشغيل (غير أيقونة الـ exe)
        "--include-data-files=logo.ico=logo.ico",
        # ملف التشغيل — آخر راية دايماً
        ENTRY_SCRIPT,
    ]


# الملفات/المجلدات اللي لازم تبقى موجودة في main.dist بعد البناء.
# دي الحزم اللي بتتحمّل بالاسم وقت التشغيل؛ لو واحدة ناقصة البرنامج بيفتح
# ويقع عند أول استخدام ليها.
#
# القاعدة: مفيش اسم هنا إلا وله `--include-package` في INCLUDE_PACKAGES.
# السبب إن دي القايمة الوحيدة اللي الفحص المسبق بيضمن وجودها في نسخة بايثون
# اللي بتبني. أي حزمة برّه القايمة دي (زي dotenv اللي config.py بيستوردها
# جوه try/except) ممكن تكون مش متثبتة عند اللي بيبني، فNuitka بتسيبها بره
# الـ exe من غير ما تقول — ولو طلبناها هنا البناء هيفشل على جهاز سليم
# والبرنامج شغال عادي من غيرها. الاختبار في tests/test_build_includes.py
# بيمنع القايمتين إنهم يبعدوا عن بعض تاني.
REQUIRED_IN_BUILD = {
    "pyodbc": "pyodbc",
    "sqlalchemy": "sqlalchemy",
    "openpyxl": "openpyxl",
}


def missing_include_packages():
    """
    الحزم اللي في INCLUDE_PACKAGES ومش متثبتة في نسخة بايثون اللي بتبني.

    Nuitka بتتخطى `--include-package` لحزمة مش موجودة **بهدوء** وتكمّل البناء
    بنجاح، فالنسخة تطلع ناقصة من غير ما حد ياخد باله. الفحص ده بيوقف البناء
    قبل ما يبدأ ويقول اسم الحزمة وأمر التثبيت.
    """
    missing = []
    for package in INCLUDE_PACKAGES:
        try:
            spec = importlib.util.find_spec(package)
        except Exception:
            spec = None
        if spec is None:
            missing.append(package)
    return missing


def packages_in_report(report_path):
    """
    أسماء الحزم العليا اللي Nuitka ضمّها فعلاً، من تقرير البناء.

    ده المرجع الصح: Nuitka بتخزّن موديولات البايثون الصافية **جوه الـ exe**،
    فمش بتبان كملفات في main.dist خالص — والبحث في المجلد كان بيقول «ناقصة»
    وهي موجودة. ``None`` معناها إن التقرير مش موجود أو مش مقروء.
    """
    path = pathlib.Path(report_path)
    try:
        tree = ET.parse(path)
    except (OSError, ET.ParseError):
        return None
    packages = set()
    for module in tree.getroot().iter("module"):
        name = module.get("name") or ""
        if name:
            packages.add(name.split(".")[0])
    return packages


def build_module_packages(build_dir):
    """
    الحزم اللي Nuitka كمّلت موديولاتها في مجلد البناء (module.<name>.c/.o).

    ده اللي بيثبت إن الحزمة اتجمّعت جوه الـ exe. ``None`` معناها إن المجلد
    مش موجود.
    """
    directory = pathlib.Path(build_dir)
    try:
        entries = list(directory.iterdir())
    except OSError:
        return None
    packages = set()
    for item in entries:
        name = item.name
        if not name.startswith("module."):
            continue
        stem = name[len("module."):]
        if "." not in stem:
            continue
        stem = stem.rsplit(".", 1)[0] if stem.rsplit(".", 1)[1] in ("c", "o", "const") else stem
        packages.add(stem.split(".")[0])
    return packages or None


def verify_output(output_dir, report_path=None, build_dir=None):
    """
    يفحص البناء ويتأكد إن الحزم المطلوبة اتجمّعت فعلاً.

    Nuitka بتحوّل موديولات البايثون الصافية كود جوه الـ exe، وبتكتب في
    main.dist ملفات للامتدادات المترجمة (‎.pyd/.so) والبيانات بس. يعني حزمة
    صافية زي openpyxl مالهاش أي أثر باسمها في main.dist وهي موجودة في البرنامج.
    عشان كده بنعتبر الحزمة موجودة لو ظهرت في أي دليل من التلاتة:

    - ``main.build``: موديولات اتكمّلت (module.<name>.c/.o) — الدليل المباشر.
    - تقرير Nuitka (``report_path``) لو موجود.
    - شجرة main.dist: للامتدادات والملفات المتنقولة.

    وبس لما التلاتة ميبانش فيهم حاجة، بنقول إنها ناقصة.
    """
    output_dir = pathlib.Path(output_dir)
    if not output_dir.is_dir():
        return [f"مجلد المخرجات مش موجود: {output_dir}"]

    from_report = packages_in_report(report_path) if report_path else None
    from_build = build_module_packages(build_dir) if build_dir else None

    names = set()
    for item in output_dir.rglob("*"):
        names.add(item.name)
        names.add(item.stem)

    missing = []
    for package, expected in REQUIRED_IN_BUILD.items():
        if from_build and package in from_build:
            continue
        if from_report and package in from_report:
            continue
        candidates = {expected, expected + ".pyd", expected + ".so", expected + ".dll", expected + ".py"}
        if names & candidates:
            continue
        missing.append(package)
    return missing


def dist_top_level(output_dir, limit=40):
    """أسماء أول مستوى في مجلد المخرجات — عشان رسالة الفشل تقول هي شافت إيه."""
    try:
        names = sorted(item.name for item in pathlib.Path(output_dir).iterdir())
    except OSError as exc:
        return [f"مش قادر أقرا {output_dir}: {exc}"]
    if len(names) > limit:
        names = names[:limit] + [f"... و{len(names) - limit} غيرهم"]
    return names


def missing_packages_message(output_dir, missing_packages):
    """
    رسالة فشل verify_output: الناقص، والرايات اللي اتبعتت، واللي موجود فعلاً.

    من غير التلاتة دول الرسالة القديمة كانت بتقول «زوّد --include-package»
    حتى لما الراية كانت موجودة وواصلة — وده اللي ضيّع وقت في تشخيص البناء.
    """
    flags = " ".join(f"--include-package={package}" for package in INCLUDE_PACKAGES)
    return (
        "البناء طلع ناقص — الحزم دي مش موجودة في "
        f"{pathlib.Path(output_dir).name}: " + ", ".join(missing_packages) +
        "\n  دي حزم بتتحمّل بالاسم وقت التشغيل، فمن غيرها البرنامج بيفتح "
        "وبيقول «مكتبات ناقصة»." +
        f"\n  الرايات اللي اتبعتت لNuitka: {flags}" +
        f"\n  اللي موجود في {pathlib.Path(output_dir).name} (أول مستوى): "
        + ", ".join(dist_top_level(output_dir)) +
        "\n  اللي اتفحص: مجلد البناء (موديولات متكمّلة)، وتقرير Nuitka، وشجرة "
        f"{pathlib.Path(output_dir).name}" +
        "\n  قارن ده بلوج Nuitka فوق: لو فيه سطر Included للحزمة الناقصة "
        "يبقى Nuitka ضمّها وضاعت بعد كده، ولو مفيش سطر خالص يبقى الراية "
        "موصلتش أو الإصدار مختلف."
    )


def require_nuitka():
    """Nuitka لازم تكون متثبتة في نفس نسخة بايثون اللي بتشغّل السكربت."""
    if importlib.util.find_spec("nuitka") is None:
        raise BuildError(
            "Nuitka مش متثبتة في نسخة بايثون دي.\n"
            "ثبّتها بنفس الإصدار اللي البناء بيستخدمه:\n"
            f"  {sys.executable} -m pip install -r {REQUIREMENTS_FILE}"
        )


def pinned_nuitka_version(root=REPO_ROOT):
    """الإصدار المثبت في requirements-build.txt (أو None لو مش موجود)."""
    path = pathlib.Path(root) / REQUIREMENTS_FILE
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.lower().startswith("nuitka=="):
                return line.split("==", 1)[1].strip()
    except OSError:
        return None
    return None


def installed_nuitka_version():
    try:
        return importlib.metadata.version("nuitka")
    except Exception:
        return None


def require_pinned_nuitka_version():
    """
    إصدار Nuitka المثبت لازم يطابق المثبت في requirements-build.txt.

    إصدار مختلف معناه شكل مختلف لـmain.dist والـplugins، فالبناء مش زي البناء
    المعتاد ومش ينفع نقارنه بيه — وده بالظبط اللي بيخلي حزمة تختفي من غير
    سبب واضح. التنبيه مش كفاية، فبنوقف ونقول الإصدارين وأمر التثبيت.
    """
    pinned, installed = pinned_nuitka_version(), installed_nuitka_version()
    if not pinned or not installed:
        return
    if pinned != installed:
        raise BuildError(
            f"إصدار Nuitka المثبت ({installed}) مختلف عن المثبت في "
            f"{REQUIREMENTS_FILE} ({pinned}).\n"
            "  البناء بإصدار تاني بيطلع بشكل مختلف، فمش بنكمّل. ثبّت المطلوب:\n"
            f'  {sys.executable} -m pip install "nuitka=={pinned}"'
        )


def main(argv=None):
    parser = argparse.ArgumentParser(description="بناء exe البرنامج بـ Nuitka")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="اطبع أمر Nuitka واتأكد من المتطلبات من غير ما تبني",
    )
    args = parser.parse_args(argv)

    # السكربت بيشتغل من جذر المستودع مهما كان مكان التشغيل (دبل كليك مثلاً)
    os.chdir(REPO_ROOT)

    try:
        print(f"الإصدار: {read_version()} (من {VERSION_FILE})")

        missing = missing_inputs()
        if missing:
            raise BuildError(
                "ملفات مطلوبة مش موجودة في جذر المستودع:\n"
                + "\n".join(f"  - {name}  ({REPO_ROOT / name})" for name in missing)
            )

        configured, why = public_key_configured()
        if not configured:
            raise BuildError(
                "البناء مرفوض: مفيش مفتاح ترخيص متظبط (" + why + ").\n"
                "  شغّل مرة واحدة: python tools\\license.py keygen "
                "--private-key \"%USERPROFILE%\\.fgs\\license-private.json\" --write-public\n"
                "  نسخة تطلع للناس من غير مفتاح معناها كل عميل بيتقفل."
            )

        absent = missing_include_packages()
        if absent:
            raise BuildError(
                "البناء مرفوض: الحزم دي لازم تتحمّل بالاسم ومش متثبتة في نسخة "
                f"بايثون اللي بتبني ({sys.executable}): " + ", ".join(absent) +
                "\n  Nuitka بتتخطى أي --include-package مش موجودة بهدوء، فالنسخة "
                "تطلع ناقصة. ثبّتها في نفس النسخة دي:\n"
                f"  {sys.executable} -m pip install -r {REQUIREMENTS_FILE_MAIN}"
            )

        require_nuitka()
        require_pinned_nuitka_version()

        command = [sys.executable, "-m", "nuitka", *nuitka_argv()]
        print("هنشغّل الأمر ده:\n  " + " ".join(command))

        if args.dry_run:
            print("--dry-run: مفيش بناء اتعمل.")
            return 0

        completed = subprocess.run(command, cwd=str(REPO_ROOT))
        if completed.returncode != 0:
            raise BuildError(f"البناء فشل (كود الخروج {completed.returncode}).")

        output = REPO_ROOT / OUTPUT_DIR_NAME
        if not output.is_dir():
            print(f"⚠️ مجلد المخرجات مش موجود ({output}) — راجع لوج Nuitka.", file=sys.stderr)
            return 1
        print(f"المخرجات: {output}")

        missing_packages = verify_output(
            output, REPO_ROOT / REPORT_FILE, REPO_ROOT / BUILD_DIR_NAME
        )
        if missing_packages:
            raise BuildError(missing_packages_message(output, missing_packages))
        print("✅ الحزم اللي بتتحمّل بالاسم موجودة في المخرجات: "
              + ", ".join(sorted(REQUIRED_IN_BUILD)))
        print(
            "متنساش: جنب الـ exe لازم fgs_config_location.json بيشاور على "
            "config.json على الشير. البناء ده مش بيحمل config.json جواه بالتصميم."
        )
        return 0
    except BuildError as exc:
        print(f"❌ {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
