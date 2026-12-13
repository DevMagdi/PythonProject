# -*- coding: utf-8 -*-
"""
اختبارات نظافة معالجة الأخطاء.

- مفيش `except:` عريان في موديولات التشغيل: العريان بيمسك حتى Ctrl+C و SystemExit،
  وأي فشل بيفضل صامت (وده اللي خلّى مشاكل الترخيص تفضل مستخبية).
- شاشات الواجهة مبتطبعش في الكونسول: المخرجات بتروح للوج، لأن المستخدم مش شايف
  الكونسول على سيتركس.

`license_guard.py` خارج النطاق (ملف الترخيص — ممنوع يتعدل في الشغل ده).
"""
from pathlib import Path

ROOT = Path(__file__).parents[1]
SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", ".idea", ".venv", "venv", "build", "dist", "tests"}
# ملفات مسموح لها بالطبع: أدوات سطر أوامر ومخرجها المقصود
CLI_MODULES = {"main.py", "install_migration.py"}


def _production_files():
    for path in ROOT.rglob("*.py"):
        if any(part in SKIP_DIRS for part in path.relative_to(ROOT).parts):
            continue
        if path.name == "license_guard.py":
            continue
        yield path


def test_no_bare_except_in_production_modules():
    problems = []
    for path in _production_files():
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if line.strip() == "except:":
                problems.append(f"{path.relative_to(ROOT)}:{number}")
    assert not problems, "استثناءات عريانة:\n" + "\n".join(problems)


def test_gui_modules_do_not_print_to_console():
    problems = []
    for path in _production_files():
        relative = path.relative_to(ROOT)
        if relative.parts[0] != "gui":
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            stripped = line.strip()
            if stripped.startswith("#"):
                continue  # الكومنتات مش تنفيذ
            if stripped.startswith("print(") or " print(" in stripped:
                problems.append(f"{relative}:{number}: {stripped[:80]}")
    assert not problems, "طباعة في شاشات الواجهة:\n" + "\n".join(problems)


def test_the_security_monitor_reports_its_own_failure():
    source = (ROOT / "gui" / "main_window.py").read_text(encoding="utf-8")
    monitor = source.split("def start_security_monitor", 1)[1].split("\n    def ", 1)[0]
    assert "except Exception as exc:" in monitor
    assert "المراقب الأمني متوقف" in monitor
