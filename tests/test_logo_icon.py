# -*- coding: utf-8 -*-
"""
أيقونة البرنامج: لازم تكون لوجو البنك، ولازم تحمل المقاسات الصغيرة.

الويندوز بيطلب 16 و32 و48 من الـ ico في Explorer وشريط المهام. لو الملف فيه
مقاس 256 بس، الويندوز بيصغّره بنفسه والنتيجة بتبان مهزوزة. الاختبارات دي
بتمنع الرجوع لملف بمقاس واحد.
"""
import importlib.util
import pathlib
import struct

ROOT = pathlib.Path(__file__).resolve().parents[1]
ICON = ROOT / "logo.ico"


def _load_build_module():
    spec = importlib.util.spec_from_file_location("fgs_build_script", ROOT / "build" / "build.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _icon_sizes(path):
    """مقاسات الصور جوه الـ ico من دليل الملف نفسه."""
    data = path.read_bytes()
    reserved, kind, count = struct.unpack("<HHH", data[:6])
    assert reserved == 0 and kind == 1, "الملف مش ico سليم"
    sizes = []
    for index in range(count):
        offset = 6 + index * 16
        width, height = struct.unpack("<BB", data[offset:offset + 2])
        sizes.append((width or 256, height or 256))
    return sizes


def test_the_icon_has_the_sizes_windows_asks_for():
    sizes = set(_icon_sizes(ICON))
    missing = {(16, 16), (32, 32), (48, 48), (256, 256)} - sizes
    assert not missing, f"مقاسات ناقصة في logo.ico: {sorted(missing)} — الموجود {sorted(sizes)}"


def test_every_frame_is_square_and_not_tiny():
    for width, height in _icon_sizes(ICON):
        assert width == height, f"إطار مش مربع: {width}x{height}"
        assert 16 <= width <= 256, f"مقاس غريب: {width}"


def test_the_build_and_the_window_use_this_icon():
    """نفس الملف للـ exe وللنافذة، عشان شريط المهام وشريط العنوان يتطابقوا."""
    build = _load_build_module()
    argv = build.nuitka_argv()
    assert "--windows-icon-from-ico=logo.ico" in argv
    assert "--include-data-files=logo.ico=logo.ico" in argv

    window = (ROOT / "gui" / "main_window.py").read_text(encoding="utf-8")
    assert 'iconbitmap(resource_path("logo.ico"))' in window
