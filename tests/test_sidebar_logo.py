# -*- coding: utf-8 -*-
"""
لوجو السايدبار: بيتعرض بنسبة أبعاده الأصلية، مش مضغوط ولا ممدود.

محمد شاف اللوجو «مضغوط» (31 ديسمبر) لأن الكود كان بيحط مقاس ثابت 132×38 على
صورة 400×349 (نسبة 1.15) — يعني ضغط طولي بأكتر من ٧٠٪.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
pytest.importorskip("customtkinter", reason="customtkinter مش متاح على الجهاز ده")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import gui.main_window as main_window  # noqa: E402


def test_the_logo_keeps_the_source_aspect_ratio():
    width, height = main_window.logo_display_size((400, 349))

    assert width == main_window.SIDEBAR_LOGO_WIDTH
    assert height == round(main_window.SIDEBAR_LOGO_WIDTH * 349 / 400)
    assert abs((width / height) - (400 / 349)) < 0.02


def test_the_logo_is_wide_enough_to_read_but_inside_the_sidebar():
    width, height = main_window.logo_display_size((400, 349))

    assert 120 <= width <= 200, width
    assert height < 200, height


def test_a_square_logo_is_not_stretched():
    width, height = main_window.logo_display_size((256, 256))

    assert width == height == main_window.SIDEBAR_LOGO_WIDTH


def test_a_broken_size_is_refused_instead_of_drawn():
    with pytest.raises(ValueError):
        main_window.logo_display_size((0, 349))
