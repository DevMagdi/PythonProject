# -*- coding: utf-8 -*-
"""
اختبارات رقم الإصدار — رقم واحد ومصدر واحد.

قبل كده كان فيه ثلاثة أرقام مختلفة في نفس النسخة: `v2.1` في السايد بار،
و`3.5.0` في `config.py`، و`3.6` في `INSTALL.md`. الاختبارات دي بتمنع رجوعهم.
"""
import re
from pathlib import Path

import config
import gui
import version

ROOT = Path(__file__).parents[1]
SEMVER = re.compile(r"^\d+\.\d+\.\d+$")


def test_version_is_a_plain_semver():
    assert SEMVER.match(version.__version__)


def test_label_uses_the_same_number():
    assert version.version_label() == f"v{version.__version__}"


def test_gui_package_reports_the_same_version():
    assert gui.__version__ == version.__version__


def test_config_reports_the_same_version():
    assert config.SystemConfig.VERSION == version.__version__


def test_install_doc_mentions_the_same_version():
    text = (ROOT / "INSTALL.md").read_text(encoding="utf-8")
    assert version.__version__ in text


def test_sidebar_label_is_built_from_the_version_module():
    source = (ROOT / "gui" / "main_window.py").read_text(encoding="utf-8")
    assert "version_label()" in source
    assert "v2.1" not in source


def test_no_source_file_hardcodes_an_old_version_number():
    old = {"2.1.0", "3.5.0", "v2.1"}
    skip = {"version.py", "test_version.py", "config.json"}
    problems = []
    for path in ROOT.rglob("*.py"):
        if any(part in {".git", "__pycache__", ".venv", "venv"} for part in path.parts):
            continue
        if path.name in skip:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        for token in old:
            if token in text:
                problems.append(f"{path.relative_to(ROOT)}: {token}")
    assert not problems, "أرقام إصدار قديمة متكررة:\n" + "\n".join(problems)
