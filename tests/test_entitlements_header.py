# -*- coding: utf-8 -*-
"""
هيدر شاشة «الاستحقاقات»: العنوان واسم الموظف لازم يظهروا على أي مقاس شاشة.

اللي اتكسر عند محمد على ويندوز ١١: النصوص كانت بتترسم بـ``place`` بإحداثيات
محسوبة من عرض الكانفس، ولما العرض ميكونش معروف بعد النص بيطلع بره الشاشة.
الاختبارات دي بتتأكد إن مكان النص مالوش علاقة بأي مقاس: العنوان والاسم
والشرائح مرصوصة بـ``pack``، وبتفضل ظاهرة حتى لو التدرّج نفسه ماترسمش.

كمان: اسم الشاشة في السايدبار «الاستحقاقات» بس، ومفيش سطر طويل تحت العنوان.

الشاشة على نافذة Tk حقيقية. اللي مش بيثبت هنا: شكل الخط العربي على ويندوز.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ui_display  # noqa: E402

pytest.importorskip("tkinter", reason="tkinter مش متاح على الجهاز ده")
ctk = pytest.importorskip("customtkinter", reason="customtkinter مش متاح على الجهاز ده")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import gui.main_window as main_window  # noqa: E402
from gui.pages.entitlements_basic_data import (  # noqa: E402
    HEADER_TITLE, EntitlementsBasicDataPage,
)

EMP = {
    'name': 'محمد مجدي إبراهيم',
    'branch': 'فرع القاهرة الرئيسي',
    'PADM': 'إدارة الموارد البشرية',
}

OLD_SUBTITLE = "البيانات الأساسية للموظفين"
OLD_SIDEBAR = "الاستخقاقات - تسجيل البيانات الاساسية للموظفين"

# 1080×600 و1366×768 هما المقاسين اللي اتاختبر عليهم الإصلاح
SIZES = ((1080, 600), (1366, 768))


def _open_page(width, height):
    """نافذة بمقاس معيّن، وجواها منطقة محتوى زي اللي في النافذة الرئيسية."""
    ui_display.require_display()
    with ui_display.display_guard():
        root = ctk.CTk()
    root.geometry(f"{width}x{height}+0+0")
    content = ctk.CTkFrame(root, fg_color="white", corner_radius=0)
    content.pack(fill="both", expand=True, padx=30, pady=30)
    page = EntitlementsBasicDataPage(content, app=None)
    page.pack(fill="both", expand=True)
    root.update()
    return root, page


@pytest.mark.parametrize("width,height", SIZES)
def test_title_and_name_are_visible_at_any_size(width, height):
    """العنوان واسم الموظف بيظهروا فعلاً — مش بس موجودين كـwidgets."""
    root, page = _open_page(width, height)
    try:
        with ui_display.display_guard():
            page._render_header_info(EMP, "123456")
            root.update()

            title = page.hdr_title_label
            assert title.cget("text") == HEADER_TITLE
            assert title.winfo_ismapped(), "العنوان مش ظاهر"
            assert title.winfo_width() > 1, "العنوان عرضه صفر"

            name = page.hdr_name_label
            assert EMP['name'] in name.cget("text")
            assert name.winfo_ismapped(), "اسم الموظف مش ظاهر"
            assert name.winfo_width() > 1, "اسم الموظف عرضه صفر"

            # العنوان والاسم الاتنين جوه حدود الهيدر — مش بره الشاشة
            canvas_w = page.hdr_canvas.winfo_width()
            assert canvas_w > 1
            assert 0 <= title.winfo_x() and title.winfo_x() + title.winfo_width() <= canvas_w
            plate_x = page.hdr_plate.winfo_x()
            assert 0 <= plate_x and plate_x + page.hdr_plate.winfo_width() <= canvas_w
    finally:
        root.destroy()


@pytest.mark.parametrize("width,height", SIZES)
def test_header_does_not_overlap_itself(width, height):
    """الشرائح ما تدخلش في لوحة الموظف — المساحة بينهم موجبة أو صفر مش سالب."""
    root, page = _open_page(width, height)
    try:
        with ui_display.display_guard():
            page._render_header_info(EMP, "123456")
            root.update()
            chips_right = page.hdr_chips.winfo_x() + page.hdr_chips.winfo_width()
            assert chips_right <= page.hdr_plate.winfo_x() + 1
    finally:
        root.destroy()


def test_text_is_packed_not_placed_by_pixel_math():
    """
    حارس ضد الرجوع لنفس العيب: النصوص بتترص بـpack، مش place بإحداثيات
    محسوبة من عرض الكانفس.
    """
    root, page = _open_page(1366, 768)
    try:
        with ui_display.display_guard():
            page._render_header_info(EMP, "123456")
            root.update()
            for widget in (page.hdr_title_label, page.hdr_name_label, page.hdr_line_label):
                assert widget.winfo_manager() == "pack"
    finally:
        root.destroy()


def test_text_shows_even_when_gradient_never_painted():
    """لو التدرّج ماترسمش خالص (عرض مش معروف)، النص بيفضل في مكانه."""
    root, page = _open_page(1366, 768)
    try:
        with ui_display.display_guard():
            page._render_header_info(EMP, "123456")
            page.hdr_canvas.delete("gradient")   # نمسح الخلفية المرسومة
            root.update()
            assert page.hdr_title_label.winfo_ismapped()
            assert page.hdr_name_label.winfo_ismapped()
    finally:
        root.destroy()


def test_no_long_subtitle_under_the_title():
    """العنوان «الاستحقاقات» وبس — مفيش سطر طويل تحته."""
    root, page = _open_page(1366, 768)
    try:
        with ui_display.display_guard():
            texts = [page.hdr_title_label.cget("text")]
            for child in page.hdr_canvas.winfo_children():
                try:
                    texts.append(str(child.cget("text")))
                except Exception:
                    pass
            assert OLD_SUBTITLE not in texts
    finally:
        root.destroy()


def test_long_name_shows_fully_without_ellipsis():
    """
    الاسم كامل — مفيش «…»: لو مش داخل بعرض اللوحة ينزل بالخط درجة أو يتقسم
    على سطرين، مش يتقص.
    """
    root, page = _open_page(1080, 600)
    try:
        with ui_display.display_guard():
            long_name = "عبد الرحمن محمد مجدي إبراهيم السيد عبد العاطي الطويل"
            page._render_header_info(dict(EMP, name=long_name), "123456")
            root.update()
            shown = page.hdr_name_label.cget("text")
            assert "…" not in shown, f"الاسم اتقص: {shown!r}"
            assert " ".join(shown.split()) == long_name
            assert page.hdr_name_label.winfo_ismapped()
            assert page.hdr_name_label.winfo_width() > 1
            assert page.hdr_plate.winfo_x() >= 0
    finally:
        root.destroy()


def test_short_name_stays_one_line():
    """الاسم القصير في سطر واحد بالخط الكبير — مفيش تصغير على الفاضي."""
    root, page = _open_page(1366, 768)
    try:
        with ui_display.display_guard():
            page._render_header_info(EMP, "123456")
            root.update()
            shown = page.hdr_name_label.cget("text")
            assert "\n" not in shown
            assert page.hdr_name_label.cget("font")[1] >= 13
    finally:
        root.destroy()


def test_sidebar_entry_is_short_name():
    """اسم الشاشة في السايدبار «الاستحقاقات» بس، وباقي الأسماء زي ما هي."""
    labels = {key: label for _group, items in main_window.MENU_STRUCTURE
              for label, key in items}
    assert labels["entitlements_basic_data"] == HEADER_TITLE
    assert OLD_SIDEBAR not in labels.values()
    # الجيران في نفس القسم ما اتغيّروش
    assert labels["previous_leaves_inquiry"] == "الاستفسار عن إجازات الموظف السابقة"
    assert labels["leaves_movement"] == "الاستفسار عن اجمالي إجازات الموظف السابقة"


def test_no_scroll_by_default():
    """في الحالة العادية المحتوى في الفريم العادي — مفيش سكرول ولا شريط ظاهر."""
    root, page = _open_page(1366, 768)
    try:
        with ui_display.display_guard():
            assert page.basic_data_results_frame is page.basic_data_results_outer
            assert not isinstance(page.basic_data_results_frame, ctk.CTkScrollableFrame)
    finally:
        root.destroy()


def test_scroll_fallback_then_back_to_plain():
    """
    الخطة الاحتياطية: لو المحتوى أطول من المساحة بنبدّل لمنطقة سكرول، وأول
    بحث جديد بيرجّع المنطقة عادية تاني.
    """
    root, page = _open_page(1080, 420)
    try:
        with ui_display.display_guard():
            page._enable_results_scroll()
            assert isinstance(page.basic_data_results_frame, ctk.CTkScrollableFrame)
            page._reset_results_host()
            assert page.basic_data_results_frame is page.basic_data_results_outer
    finally:
        root.destroy()
