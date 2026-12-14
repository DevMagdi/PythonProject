# -*- coding: utf-8 -*-
"""
رسائل البناء: الفشل لازم يقول سببه، وإصدار Nuitka لازم يطابق المثبت.

اللي بيتحرَس هنا: رسالة verify_output القديمة كانت بتقول «زوّد
--include-package» حتى لما الراية كانت موجودة وواصلة، والبناء كان بيكمّل
بإصدار Nuitka مختلف عن المثبت من غير ما يقف.
"""
import importlib.util
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _build():
    spec = importlib.util.spec_from_file_location("fgs_build_script", ROOT / "build" / "build.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_failure_message_names_the_flags_and_what_it_saw(tmp_path):
    output = tmp_path / "main.dist"
    output.mkdir()
    (output / "main.exe").write_bytes(b"")
    (output / "python3.dll").write_bytes(b"")

    message = _build().missing_packages_message(output, ["openpyxl"])

    assert "openpyxl" in message
    assert "--include-package=openpyxl" in message, "الرسالة لازم تقول الراية اللي اتبعتت"
    assert "main.exe" in message, "الرسالة لازم تقول اللي موجود في المخرجات فعلاً"


def test_dist_top_level_limits_a_long_listing(tmp_path):
    build = _build()
    output = tmp_path / "main.dist"
    output.mkdir()
    for index in range(60):
        (output / f"module_{index:02d}.pyd").write_bytes(b"")

    names = build.dist_top_level(output, limit=10)

    assert len(names) == 11
    assert names[-1].startswith("... و50")


def test_a_different_nuitka_version_refuses_to_build(monkeypatch):
    build = _build()
    monkeypatch.setattr(build, "pinned_nuitka_version", lambda *args, **kwargs: "4.4.3")
    monkeypatch.setattr(build, "installed_nuitka_version", lambda: "4.5.0")

    with pytest.raises(build.BuildError) as caught:
        build.require_pinned_nuitka_version()

    text = str(caught.value)
    assert "4.5.0" in text and "4.4.3" in text
    assert "nuitka==4.4.3" in text


def test_the_pinned_version_passes(monkeypatch):
    build = _build()
    monkeypatch.setattr(build, "pinned_nuitka_version", lambda *args, **kwargs: "4.4.3")
    monkeypatch.setattr(build, "installed_nuitka_version", lambda: "4.4.3")

    build.require_pinned_nuitka_version()


def test_an_unknown_version_does_not_block_the_build(monkeypatch):
    """لو مفيش pin أو الإصدار مش معروف، منقفلش البناء على العميل."""
    build = _build()
    monkeypatch.setattr(build, "pinned_nuitka_version", lambda *args, **kwargs: None)
    monkeypatch.setattr(build, "installed_nuitka_version", lambda: "4.5.0")

    build.require_pinned_nuitka_version()


def _report(tmp_path, module_names, name="build-report.xml"):
    """تقرير Nuitka مصغّر بنفس شكل اللي بيتكتب فعلاً."""
    entries = "".join(
        f'<module name="{module}" kind="CompiledPythonModule" />' for module in module_names
    )
    path = tmp_path / name
    path.write_text(
        '<?xml version="1.0" encoding="utf8"?>'
        f'<nuitka-compilation-report mode="standalone">{entries}</nuitka-compilation-report>',
        encoding="utf-8",
    )
    return path


def test_modules_inside_the_exe_count_as_present(tmp_path):
    """
    الحزم الصافية بتتجمّع جوه الـ exe مش كملفات في main.dist — التقرير هو المرجع.
    """
    build = _build()
    output = tmp_path / "main.dist"
    output.mkdir()
    (output / "main.exe").write_bytes(b"")
    report = _report(tmp_path, ["openpyxl", "openpyxl.cell", "pyodbc", "sqlalchemy.orm"])

    assert build.verify_output(output, report) == []


def test_a_package_missing_from_the_report_is_reported(tmp_path):
    build = _build()
    output = tmp_path / "main.dist"
    output.mkdir()
    (output / "main.exe").write_bytes(b"")
    report = _report(tmp_path, ["pyodbc", "sqlalchemy"])

    assert build.verify_output(output, report) == ["openpyxl"]


def test_a_broken_report_falls_back_to_the_file_scan(tmp_path):
    build = _build()
    output = tmp_path / "main.dist"
    output.mkdir()
    (output / "openpyxl.pyd").write_bytes(b"")
    (output / "pyodbc.pyd").write_bytes(b"")
    (output / "sqlalchemy").mkdir()
    broken = tmp_path / "build-report.xml"
    broken.write_text("not xml", encoding="utf-8")

    assert build.verify_output(output, broken) == []


def _build_dir_with(tmp_path, module_names, name="main.build"):
    """مجلد بناء مصغّر: كل موديول عنده module.<name>.c و.o زي Nuitka."""
    build_dir = tmp_path / name
    build_dir.mkdir()
    for module in module_names:
        (build_dir / f"module.{module}.c").write_bytes(b"")
        (build_dir / f"module.{module}.o").write_bytes(b"")
    return build_dir


def test_a_pure_python_package_compiled_into_the_exe_is_present(tmp_path):
    """
    الحالة اللي ضيّعت أربع بيلدات: openpyxl متكمّلة في main.build وجوه الـ exe،
    ومفيش أي ملف باسمها في main.dist.
    """
    build = _build()
    output = tmp_path / "main.dist"
    output.mkdir()
    (output / "main.exe").write_bytes(b"")
    (output / "pyodbc.pyd").write_bytes(b"")
    build_dir = _build_dir_with(tmp_path, ["openpyxl", "openpyxl.cell", "openpyxl.cell.cell",
                                           "sqlalchemy", "sqlalchemy.orm", "pyodbc"])

    assert build.verify_output(output, None, build_dir) == []


def test_a_package_that_was_never_compiled_is_still_reported(tmp_path):
    build = _build()
    output = tmp_path / "main.dist"
    output.mkdir()
    (output / "main.exe").write_bytes(b"")
    (output / "pyodbc.pyd").write_bytes(b"")
    build_dir = _build_dir_with(tmp_path, ["pyodbc", "sqlalchemy"])

    assert build.verify_output(output, None, build_dir) == ["openpyxl"]


def test_the_three_evidence_sources_agree(tmp_path):
    """أي مصدر من التلاتة كفاية، والمصادر كلها بتتفحص."""
    build = _build()
    output = tmp_path / "main.dist"
    output.mkdir()
    (output / "main.exe").write_bytes(b"")
    (output / "openpyxl.pyd").write_bytes(b"")
    report = _report(tmp_path, ["pyodbc", "sqlalchemy"])
    build_dir = _build_dir_with(tmp_path, ["pyodbc", "sqlalchemy"])

    assert build.verify_output(output, report, build_dir) == []
