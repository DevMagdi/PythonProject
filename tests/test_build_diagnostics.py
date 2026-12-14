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
