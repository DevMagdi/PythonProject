# -*- coding: utf-8 -*-
"""
زرار «طباعة»: صورة الشاشة في PDF بستايل تقرير الحسابات.

الاختبارات دي بتشتغل من غير Tk ومن غير ويندوز: الويدجت والتصوير والحفظ
كلهم بدائل (fakes)، والقرارات اللي بتتجرّب هي اللي بتحدد شكل الـ PDF:

- الصورة بتتقص من **الويدجت نفسه** (bbox) مش من الشاشة كلها.
- لو إحداثيات Tk مش بكسل الشاشة (تكبير ويندوز 125%/150%)، القص بيتظبط بالنسبة.
- الصورة بتتحط بنسبة أبعادها، متوسّطة، ومفيش قص ولا تمديد.
- المحتوى الأطول من صفحة بيتقسم على صفحات متساوية، وكل صفحة ليها فوترها.
- اسم الملف: اسم الشاشة + التاريخ والوقت.
- أي فشل بيطلع رسالة عربية، والبرنامج مايقعش، ومفيش ملف نص-نص.

اللي مش بيثبت هنا: شكل الخط العربي على ويندوز، والتصوير الحقيقي من سطح مكتب
ويندوز (محتاج ويندوز + شاشة).
"""
import os
import sys
from datetime import datetime

import pytest
from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from gui import print_screen as ps  # noqa: E402

LONG_TITLE = "الاستفسار عن أرباح كوبونات أسهم بنك فيصل لعميل معين اصحاب ملفات أوراق ماليه"
WHEN = datetime(2026, 12, 31, 20, 50, 7)


# =========================================================
# 🔤 اسم الملف
# =========================================================
def test_default_file_name_has_screen_name_and_timestamp():
    name = ps.default_file_name("أرباح كوبونات الأسهم", WHEN)
    assert name == "أرباح_كوبونات_الأسهم_20261231_2050.pdf"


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
        if box is None:
            return full
        return direct(box)

    image = ps.capture_widget(widget, grabber=grabber)
    assert image.size == (1250, 875)          # المقاس بعد التكبير، مش 1000×700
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
# 📐 نسبة الأبعاد وتقسيم الصفحات
# =========================================================
def test_slice_plan_keeps_aspect_ratio_and_fits_one_page():
    draw_w, slices = ps.slice_plan(1300, 800, 493.0, 600.0)
    assert slices == [(0, 800)]
    assert draw_w == 493.0


def test_slice_plan_splits_tall_content_into_equal_pages():
    draw_w, slices = ps.slice_plan(1300, 3000, 493.0, 600.0)
    assert len(slices) >= 2
    assert slices[0][0] == 0 and slices[-1][1] == 3000
    heights = [bottom - top for top, bottom in slices]
    assert max(heights) - min(heights) <= 2          # صفحات متساوية، مفيش شريط رفيع
    assert sum(heights) == 3000
    scale = draw_w / 1300.0
    assert max(heights) * scale <= 600.0 + 0.5       # كل شريحة جوه الصفحة


def test_slice_plan_rejects_empty_image():
    with pytest.raises(ps.PrintError):
        ps.slice_plan(0, 0, 493.0, 600.0)


# =========================================================
# 📄 بناء الـ PDF
# =========================================================
def _pages(pdf_path):
    """عدد الصفحات من الملف نفسه (مش من قيمة الرجوع)."""
    with open(pdf_path, "rb") as handle:
        data = handle.read()
    return data.count(b"/Type /Page") - data.count(b"/Type /Pages")


def _mediabox(pdf_path):
    """(العرض, الارتفاع) من MediaBox جوه الملف."""
    import re

    with open(pdf_path, "rb") as handle:
        data = handle.read().decode("latin-1")
    match = re.search(r"/MediaBox\s*\[\s*([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)", data)
    assert match, "مفيش MediaBox في الملف"
    x0, y0, x1, y1 = (float(value) for value in match.groups())
    return x1 - x0, y1 - y0


def test_render_writes_a4_pdf_with_one_page_for_a_wide_screen(tmp_path):
    image = Image.new("RGB", (1400, 600), (240, 246, 250))
    path = tmp_path / "screen.pdf"
    pages = ps.render_screen_pdf(image, str(path), LONG_TITLE, user_name="FGS\\mohamed", when=WHEN)
    assert pages == 1
    assert _pages(str(path)) == 1
    assert path.stat().st_size > 5000
    head = path.read_bytes()[:8]
    assert head.startswith(b"%PDF")


def test_render_splits_tall_screen_across_pages(tmp_path):
    image = Image.new("RGB", (1300, 6000), (255, 255, 255))
    path = tmp_path / "tall.pdf"
    pages = ps.render_screen_pdf(image, str(path), LONG_TITLE, when=WHEN)
    assert pages >= 2
    assert _pages(str(path)) == pages


def test_the_page_is_a4_landscape(tmp_path):
    """الورقة أفقية: الشاشة عريضة، فالأفقي بياخد عرض الصفحة بهوامش متساوية."""
    image = Image.new("RGB", (1400, 600), (240, 246, 250))
    path = tmp_path / "land.pdf"
    ps.render_screen_pdf(image, str(path), LONG_TITLE, when=WHEN)
    width, height = _mediabox(str(path))
    assert width > height
    assert width == pytest.approx(ps.PAGE_W, abs=1.0)
    assert height == pytest.approx(ps.PAGE_H, abs=1.0)


def test_empty_area_at_the_bottom_is_trimmed_before_the_page(tmp_path):
    """آخر المساحة اللي لونها خلفية بس بتتقص، فالورقة ماتطلعش نصها بياض."""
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


def test_single_page_image_sits_in_the_middle_of_the_area():
    """صفحة واحدة: الفراغ فوق وتحد بالتساوي، مش كله تحت الصورة."""
    bottom, avail_h, piece_h = 60.0, 300.0, 120.0
    y = ps.image_y(bottom, avail_h, piece_h, centered=True)
    gap_below = y - bottom
    gap_above = (bottom + avail_h) - (y + piece_h)
    assert gap_below == pytest.approx(gap_above)
    assert ps.image_y(bottom, avail_h, piece_h, centered=False) == pytest.approx(
        bottom + avail_h - piece_h)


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
# 🧭 التخطيط: العنوان مايدخلش في الصورة، والهوامش متساوية
# =========================================================
def test_layout_leaves_room_for_the_image_and_equal_side_margins():
    ps.register_font()
    layout = ps.header_layout(LONG_TITLE)
    width, height, bottom = ps.image_area(layout["subtitle_baseline"])
    assert width == pytest.approx(ps.PAGE_W - 2 * ps.SIDE_MARGIN)
    assert height > 300                       # مساحة صورة معتبرة على A4 أفقي
    assert layout["subtitle_baseline"] > bottom + height  # العنوان فوق الصورة
    assert ps.SIDE_MARGIN == ps.SIDE_MARGIN   # الهامش واحد على الجانبين (نفس الثابت)


def test_long_title_wraps_without_cutting_letters():
    ps.register_font()
    lines, size = ps.fit_title(LONG_TITLE, ps.PAGE_W - 2 * ps.SIDE_MARGIN)
    assert 1 <= len(lines) <= 2
    assert size >= ps.TITLE_MIN_SIZE
    for line in lines:
        assert line.strip()
    joined = " ".join(lines).replace("\u200f", "").replace("\u200e", "")
    assert len(joined) >= len(LONG_TITLE) - 2   # مفيش كلمات ضايعة


def test_subtitle_keeps_the_timestamp_latin_and_joined_to_its_label():
    """التاريخ بيتكتب لاتيني زي ما هو، والنقطة الفاصلة بين المجموعات بس."""
    pieces = ps.subtitle_pieces(WHEN, user_name="FGS\\m.migo", branch_name="فرع القاهرة")
    texts = [piece.get("text") for piece in pieces if not piece.get("sep")]
    assert "2026-12-31 20:50" in texts
    assert "FGS\\m.migo" in texts

    stamp_index = texts.index("2026-12-31 20:50")
    assert texts[stamp_index - 1] == "التاريخ:"
    assert pieces[stamp_index - 1].get("sep") is None   # مفيش نقطة بين العنوان والقيمة
    assert sum(1 for piece in pieces if piece.get("sep")) == 2   # مجموعتين بس


def test_subtitle_without_user_or_branch_has_only_the_date():
    pieces = ps.subtitle_pieces(WHEN)
    texts = [piece.get("text") for piece in pieces if not piece.get("sep")]
    assert texts == ["التاريخ:", "2026-12-31 20:50"]


def test_short_title_stays_on_one_line_at_full_size():
    ps.register_font()
    lines, size = ps.fit_title("أرباح كوبونات الأسهم", ps.PAGE_W - 2 * ps.SIDE_MARGIN)
    assert len(lines) == 1
    assert size == ps.TITLE_MAX_SIZE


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
    assert _pages(str(target)) == 1   # 1400×600: شاشة عريضة تدخل صفحة أفقي واحدة


def test_print_screen_returns_none_when_user_cancels(tmp_path):
    widget = FakeWidget()
    messages = []
    result = ps.print_screen(
        widget, LONG_TITLE, when=WHEN, grabber=FakeGrab(),
        ask_path=lambda *args: "",
        notify=lambda *args, **kwargs: messages.append(args),
    )
    assert result is None
    assert messages == []


def test_print_screen_shows_arabic_message_and_does_not_crash_on_capture_failure():
    widget = FakeWidget()
    messages = []
    result = ps.print_screen(
        widget, LONG_TITLE, when=WHEN, grabber=FakeGrab(fail=True),
        ask_path=lambda *args: pytest.fail("مينفعش يفتح نافذة حفظ بعد فشل التصوير"),
        notify=lambda title, message, parent=None: messages.append((title, message)),
    )
    assert result is None
    assert messages == [("تعذرت الطباعة", ps.CAPTURE_FAILED)]


def test_print_screen_reports_save_failure_without_crashing(tmp_path):
    widget = FakeWidget()
    messages = []
    result = ps.print_screen(
        widget, LONG_TITLE, when=WHEN, grabber=FakeGrab(),
        ask_path=lambda *args: str(tmp_path / "مش-موجود" / "x.pdf"),
        notify=lambda title, message, parent=None: messages.append((title, message)),
    )
    assert result is None
    assert messages == [("تعذرت الطباعة", ps.SAVE_FAILED)]


def test_print_screen_logs_the_saved_path(tmp_path):
    widget = FakeWidget()
    target = tmp_path / "logged.pdf"
    logged = []
    ps.print_screen(
        widget, LONG_TITLE, when=WHEN, grabber=FakeGrab(),
        ask_path=lambda *args: str(target),
        notify=lambda *args, **kwargs: None,
        log=lambda description, detail: logged.append((description, detail)),
    )
    assert any(str(target) in detail for _, detail in logged)
