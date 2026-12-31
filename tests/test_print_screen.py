# -*- coding: utf-8 -*-
"""
زرار «طباعة»: صورة الشاشة جوّه نفس مستند كشف الحساب.

الاختبارات دي بتشتغل من غير Tk ومن غير ويندوز: الويدجت والتصوير والحفظ
كلهم بدائل (fakes). اللي بتثبته:

- الهيدر والفوتر ومقاس الورقة من ``gui/statement_pdf`` — نفس كود كشف الحساب،
  مش قالب تاني (الاختبار بيثبت إن الدالة بتنادي القالب المشترك فعلاً).
- الصورة بتتقص من **الويدجت نفسه** (bbox) مش من الشاشة كلها.
- لو إحداثيات Tk مش بكسل الشاشة (تكبير ويندوز 125%/150%)، القص بيتظبط بالنسبة.
- آخر مساحة فاضية لونها خلفية بتتقص قبل الصفحة.
- الصورة بتتحط بنسبة أبعادها في مساحة المحتوى، والمحتوى الأطول من صفحة بيتقسم.
- اسم الملف: اسم الشاشة + التاريخ والوقت.
- أي فشل بيطلع رسالة عربية، والبرنامج مايقعش، ومفيش ملف نص-نص.

اللي مش بيثبت هنا: شكل الخط العربي على ويندوز، والتصوير الحقيقي من سطح مكتب
ويندوز (محتاج ويندوز + شاشة).
"""
import os
import re
import sys
from datetime import datetime

import pytest
from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from gui import print_screen as ps  # noqa: E402
from gui import statement_pdf  # noqa: E402

LONG_TITLE = "الاستفسار عن أرباح كوبونات أسهم بنك فيصل لعميل معين اصحاب ملفات أوراق ماليه"
WHEN = datetime(2026, 12, 31, 20, 50, 7)


# =========================================================
# 🔤 اسم الملف
# =========================================================
def test_default_file_name_has_screen_name_and_timestamp():
    assert ps.default_file_name("أرباح كوبونات الأسهم", WHEN) == \
        "أرباح_كوبونات_الأسهم_20261231_2050.pdf"


def test_default_file_name_strips_characters_windows_refuses():
    name = ps.default_file_name('شاشة: "الكوبونات" / 2026', WHEN)
    assert "/" not in name and '"' not in name and ":" not in name
    assert name.endswith("_20261231_2050.pdf")


def test_default_file_name_never_empty():
    assert ps.default_file_name("", WHEN).endswith(".pdf")
    assert ps.default_file_name(None, WHEN).startswith("شاشة_")


# =========================================================
# 🖼️ التقاط الصورة: الويدجت نفسه، مش الشاشة كلها
# =========================================================
class FakeWidget:
    """ويدجت Tk بالحد الأدنى اللي التصوير محتاجه."""

    def __init__(self, x=300, y=120, width=1400, height=600, screen=(1920, 1080)):
        self.box = (x, y, width, height)
        self.screen = screen
        self.updated = 0

    def update_idletasks(self):
        self.updated += 1

    def winfo_rootx(self):
        return self.box[0]

    def winfo_rooty(self):
        return self.box[1]

    def winfo_width(self):
        return self.box[2]

    def winfo_height(self):
        return self.box[3]

    def winfo_screenwidth(self):
        return self.screen[0]

    def winfo_screenheight(self):
        return self.screen[1]


class FakeGrab:
    """بديل ImageGrab: بيسجّل المقاس المطلوب ويرجّع صورة بلونه."""

    def __init__(self, size=None, scale=1.0, fail=False):
        self.calls = []
        self.size = size
        self.scale = scale
        self.fail = fail

    def __call__(self, box=None):
        self.calls.append(box)
        if self.fail:
            raise OSError("لا يوجد سطح مكتب")
        if box is None:
            width, height = self.size or (1920, 1080)
            return Image.new("RGB", (width, height), (10, 20, 30))
        width = max(1, int(round((box[2] - box[0]) * self.scale)))
        height = max(1, int(round((box[3] - box[1]) * self.scale)))
        return Image.new("RGB", (width, height), (200, 30, 40))


def test_capture_uses_widget_box_not_whole_screen():
    widget = FakeWidget(x=300, y=120, width=1400, height=600)
    grab = FakeGrab()
    image = ps.capture_widget(widget, grabber=grab)
    assert grab.calls == [(300, 120, 1700, 720)]
    assert image.size == (1400, 600)
    assert widget.updated == 1


def test_capture_falls_back_to_screen_ratio_when_dpi_scaling():
    # ويندوز مكبّر 125%: Tk بيقول 1000×700، والشاشة الفعلية 2400×1350
    widget = FakeWidget(x=300, y=120, width=1000, height=700, screen=(1920, 1080))
    direct = FakeGrab(scale=1.25)
    full = Image.new("RGB", (2400, 1350), (10, 20, 30))

    def grabber(box=None):
        return full if box is None else direct(box)

    image = ps.capture_widget(widget, grabber=grabber)
    assert image.size == (1250, 875)
    assert image.size[0] / image.size[1] == pytest.approx(1000 / 700, rel=0.01)


def test_capture_refuses_widget_that_is_not_drawn():
    widget = FakeWidget(width=1, height=1)
    with pytest.raises(ps.PrintError) as error:
        ps.capture_widget(widget, grabber=FakeGrab())
    assert str(error.value) == ps.NOT_READY


def test_capture_reports_arabic_error_when_grab_fails():
    widget = FakeWidget()
    with pytest.raises(ps.PrintError) as error:
        ps.capture_widget(widget, grabber=FakeGrab(fail=True))
    assert str(error.value) == ps.CAPTURE_FAILED
    assert "صورة الشاشة" in str(error.value)


# =========================================================
# ✂️ قصّ المساحة الفاضية
# =========================================================
def test_empty_area_at_the_bottom_is_trimmed_before_the_page():
    image = Image.new("RGB", (1200, 1000), (248, 250, 252))
    ImageDraw.Draw(image).rectangle([40, 40, 1160, 300], fill=(0, 92, 52))

    trimmed = ps.trim_empty_bottom(image)
    assert trimmed.height < image.height
    assert trimmed.height == pytest.approx(300 + ps.TRIM_PADDING, abs=2)
    assert trimmed.width == image.width


def test_trim_leaves_the_image_alone_when_content_reaches_the_bottom():
    image = Image.new("RGB", (1200, 1000), (248, 250, 252))
    ImageDraw.Draw(image).rectangle([40, 700, 1160, 999], fill=(0, 92, 52))
    assert ps.trim_empty_bottom(image).size == image.size


def test_trim_leaves_a_blank_image_alone():
    image = Image.new("RGB", (1200, 1000), (248, 250, 252))
    assert ps.trim_empty_bottom(image).size == image.size


def test_prepare_image_trims_by_default_and_can_be_switched_off():
    image = Image.new("RGB", (1200, 1000), (248, 250, 252))
    ImageDraw.Draw(image).rectangle([40, 40, 1160, 300], fill=(0, 92, 52))
    assert ps.prepare_image(image).height < image.height
    assert ps.prepare_image(image, trim=False).height == image.height


# =========================================================
# 📐 نسبة الأبعاد وتقسيم الصفحات
# =========================================================
def test_slice_plan_keeps_aspect_ratio_and_fits_one_page():
    draw_w, slices = ps.slice_plan(1300, 500, 515.9, 671.8)
    assert slices == [(0, 500)]
    assert draw_w == 515.9


def test_slice_plan_splits_tall_content_into_equal_pages():
    draw_w, slices = ps.slice_plan(1300, 3000, 515.9, 671.8)
    assert len(slices) >= 2
    assert slices[0][0] == 0 and slices[-1][1] == 3000
    heights = [bottom - top for top, bottom in slices]
    assert max(heights) - min(heights) <= 2          # صفحات متساوية، مفيش شريط رفيع
    assert sum(heights) == 3000
    scale = draw_w / 1300.0
    assert max(heights) * scale <= 671.8 + 0.5       # كل شريحة جوه الصفحة


def test_slice_plan_rejects_empty_image():
    with pytest.raises(ps.PrintError):
        ps.slice_plan(0, 0, 515.9, 671.8)


# =========================================================
# 📄 نفس قالب كشف الحساب
# =========================================================
def _pages(pdf_path):
    with open(pdf_path, "rb") as handle:
        data = handle.read()
    return data.count(b"/Type /Page") - data.count(b"/Type /Pages")


def _mediabox(pdf_path):
    with open(pdf_path, "rb") as handle:
        data = handle.read().decode("latin-1")
    match = re.search(r"/MediaBox\s*\[\s*([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)", data)
    assert match, "مفيش MediaBox في الملف"
    x0, y0, x1, y1 = (float(value) for value in match.groups())
    return x1 - x0, y1 - y0


def test_the_page_is_as_tall_as_its_content(tmp_path):
    """الورقة على قد المحتوى: عرض A4، وطول = هيدر + مسافة + صورة + مسافة + فوتر."""
    image = Image.new("RGB", (1400, 600), (240, 246, 250))
    path = tmp_path / "page.pdf"
    ps.render_screen_pdf(image, str(path), LONG_TITLE, when=WHEN)

    width, height = _mediabox(str(path))
    expected_h = statement_pdf.fitted_page_height(
        statement_pdf.content_width() * 600 / 1400)
    assert width == pytest.approx(statement_pdf.A4[0], abs=1.0)
    assert height == pytest.approx(expected_h, abs=1.0)
    assert height < statement_pdf.A4[1]          # مفيش بياض زيادة تحت الصورة


def test_the_gaps_above_and_below_the_image_are_equal(tmp_path):
    """المسافة بين الصورة والهيدر = المسافة بينها وبين خط الفوتر = 14مم."""
    image = Image.new("RGB", (1400, 500), (240, 246, 250))
    path = tmp_path / "gaps.pdf"
    ps.render_screen_pdf(image, str(path), LONG_TITLE, when=WHEN)

    _, page_h = _mediabox(str(path))
    img_h = statement_pdf.content_width() * 500 / 1400
    # الطول = هيدر + مسافة + صورة + مسافة + فوتر (مفيش أي مساحة زيادة)
    assert page_h == pytest.approx(
        statement_pdf.HEADER_H + 2 * statement_pdf.IMAGE_GAP
        + img_h + statement_pdf.FOOTER_LINE_FROM_BOTTOM, abs=1.0)
    assert statement_pdf.IMAGE_GAP == statement_pdf.SIDE_MARGIN   # نفس الهامش الجانبي

    # الصورة بتقعد في الإطار بالظبط: فوقها وتحتـها نفس المسافة
    doc = statement_pdf.fitted_document(str(path), img_h)
    _, avail_h = statement_pdf.content_size(doc)
    assert avail_h == pytest.approx(img_h, abs=0.5)
    pad = statement_pdf.FRAME_PADDING
    assert doc.topMargin + pad == pytest.approx(
        statement_pdf.HEADER_H + statement_pdf.IMAGE_GAP, abs=0.5)      # المسافة فوق الصورة
    assert doc.bottomMargin + pad == pytest.approx(
        statement_pdf.FOOTER_LINE_FROM_BOTTOM + statement_pdf.IMAGE_GAP, abs=0.5)  # تحتها


def test_the_header_and_footer_come_from_the_statement_template(tmp_path, monkeypatch):
    """الطباعة بتنادي نفس دالة الهيدر/الفوتر اللي كشف الحساب بيستخدمها."""
    calls = {}
    original = statement_pdf.page_callbacks

    def spy(title, printed_at, logo_img, font_name=statement_pdf.FONT_NAME):
        calls["title"] = title
        calls["printed_at"] = printed_at
        calls["logo"] = logo_img
        calls["font"] = font_name
        return original(title, printed_at, logo_img, font_name)

    monkeypatch.setattr(statement_pdf, "page_callbacks", spy)
    image = Image.new("RGB", (1400, 600), (240, 246, 250))
    ps.render_screen_pdf(image, str(tmp_path / "h.pdf"), LONG_TITLE, when=WHEN)

    assert calls["title"] == LONG_TITLE
    assert calls["printed_at"] == "2026-12-31 20:50"
    assert calls["logo"] is not None          # لوجو البنك زي كشف الحساب
    assert calls["font"] == statement_pdf.FONT_NAME


def test_the_image_is_placed_inside_the_statement_content_area(tmp_path, monkeypatch):
    """الصورة بتاخد عرض مساحة المحتوى بالظبط (نفس مكان جدول الحركات)."""
    seen = {}
    original = ps.image_block

    def spy(piece_path, width, height):
        seen["width"] = width
        seen["height"] = height
        seen["exists"] = os.path.exists(piece_path)
        return original(piece_path, width, height)

    monkeypatch.setattr(ps, "image_block", spy)
    image = Image.new("RGB", (1000, 400), (240, 246, 250))
    ps.render_screen_pdf(image, str(tmp_path / "w.pdf"), LONG_TITLE, when=WHEN)

    assert seen["width"] == pytest.approx(statement_pdf.content_width())
    assert seen["height"] == pytest.approx(statement_pdf.content_width() * 400 / 1000)
    assert seen["exists"]


def test_a_tall_image_falls_back_to_full_a4_pages(tmp_path):
    """لو المحتوى أطول من A4، الصفحة ترجع A4 كاملة وتتقسم زي الأول."""
    image = Image.new("RGB", (1300, 9000), (255, 255, 255))
    path = tmp_path / "long.pdf"
    pages = ps.render_screen_pdf(image, str(path), LONG_TITLE, when=WHEN)

    assert pages >= 2
    width, height = _mediabox(str(path))
    assert (width, height) == pytest.approx(statement_pdf.A4, abs=1.0)
    assert _pages(str(path)) == pages


def test_render_writes_one_page_for_a_screen_that_fits(tmp_path):
    image = Image.new("RGB", (1400, 600), (240, 246, 250))
    path = tmp_path / "screen.pdf"
    pages = ps.render_screen_pdf(image, str(path), LONG_TITLE, when=WHEN)
    assert pages == 1
    assert _pages(str(path)) == 1
    assert path.stat().st_size > 5000
    assert path.read_bytes()[:8].startswith(b"%PDF")


def test_render_splits_tall_screen_across_pages(tmp_path):
    image = Image.new("RGB", (1300, 6000), (255, 255, 255))
    path = tmp_path / "tall.pdf"
    pages = ps.render_screen_pdf(image, str(path), LONG_TITLE, when=WHEN)
    assert pages >= 2
    assert _pages(str(path)) == pages


def test_render_refuses_missing_font(tmp_path):
    image = Image.new("RGB", (800, 600))
    with pytest.raises(ps.PrintError) as error:
        ps.render_screen_pdf(image, str(tmp_path / "x.pdf"), LONG_TITLE,
                             font_path=str(tmp_path / "مش-موجود.ttf"))
    assert str(error.value) == ps.FONT_MISSING


def test_render_reports_save_failure_in_arabic(tmp_path):
    image = Image.new("RGB", (800, 600))
    bad_path = str(tmp_path / "مجلد-مش-موجود" / "x.pdf")
    with pytest.raises(ps.PrintError) as error:
        ps.render_screen_pdf(image, bad_path, LONG_TITLE)
    assert str(error.value) == ps.SAVE_FAILED


# =========================================================
# 🖨️ الزرار من أوله لآخره (من غير Tk)
# =========================================================
def test_print_screen_end_to_end_writes_pdf(tmp_path):
    widget = FakeWidget()
    target = tmp_path / "screen.pdf"
    asked = {}

    def ask_path(default_name, default_dir, parent):
        asked["default_name"] = default_name
        asked["parent"] = parent
        return str(target)

    messages = []
    result = ps.print_screen(
        widget, LONG_TITLE, file_stem="أرباح كوبونات الأسهم", when=WHEN,
        grabber=FakeGrab(), ask_path=ask_path,
        notify=lambda *args, **kwargs: messages.append(args),
        user_name="FGS\\mohamed",
    )

    assert result == str(target)
    assert target.exists()
    assert asked["default_name"] == "أرباح_كوبونات_الأسهم_20261231_2050.pdf"
    assert messages == []
    assert _pages(str(target)) == 1


def test_print_screen_returns_none_when_user_cancels(tmp_path):
    messages = []
    result = ps.print_screen(
        FakeWidget(), LONG_TITLE, when=WHEN, grabber=FakeGrab(),
        ask_path=lambda *args: "",
        notify=lambda *args, **kwargs: messages.append(args),
    )
    assert result is None
    assert messages == []


def test_print_screen_shows_arabic_message_and_does_not_crash_on_capture_failure():
    messages = []
    result = ps.print_screen(
        FakeWidget(), LONG_TITLE, when=WHEN, grabber=FakeGrab(fail=True),
        ask_path=lambda *args: pytest.fail("مينفعش يفتح نافذة حفظ بعد فشل التصوير"),
        notify=lambda title, message, parent=None: messages.append((title, message)),
    )
    assert result is None
    assert messages == [("تعذرت الطباعة", ps.CAPTURE_FAILED)]


def test_print_screen_reports_save_failure_without_crashing(tmp_path):
    messages = []
    result = ps.print_screen(
        FakeWidget(), LONG_TITLE, when=WHEN, grabber=FakeGrab(),
        ask_path=lambda *args: str(tmp_path / "مش-موجود" / "x.pdf"),
        notify=lambda title, message, parent=None: messages.append((title, message)),
    )
    assert result is None
    assert messages == [("تعذرت الطباعة", ps.SAVE_FAILED)]


def test_print_screen_logs_the_saved_path(tmp_path):
    target = tmp_path / "logged.pdf"
    logged = []
    ps.print_screen(
        FakeWidget(), LONG_TITLE, when=WHEN, grabber=FakeGrab(),
        ask_path=lambda *args: str(target),
        notify=lambda *args, **kwargs: None,
        log=lambda description, detail: logged.append((description, detail)),
    )
    assert any(str(target) in detail for _, detail in logged)
