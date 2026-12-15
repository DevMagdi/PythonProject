# -*- coding: utf-8 -*-
"""يجمع صفحات الدليل في PDF واحد. كل صفحة PNG بنفس مقاس A4 (1240x1754).

ترتيب الصفحات من pages.txt (سطر لكل صورة)، ولو الملف مش موجود بياخد cover.png
وبعده page_*.png بالترتيب الأبجدي.

أرقام الصفحات بتتحط هنا وقت التجميع، مش في الصفحة نفسها: الغلاف بلا رقم،
وكل صفحة بعده بتاخد "صفحة N" في تذييلها الشمال، بالترتيب في الملف.
"""
import sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
OUT = HERE / "FIB-ETL-playbook.pdf"

PAGE_SIZE = (1240, 1754)
NUMBER_XY = (47, 1628)
NUMBER_COLOR = (107, 114, 128)
FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/noto/NotoSansArabic-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
)


def page_list():
    order = HERE / "pages.txt"
    if order.exists():
        names = [line.strip() for line in order.read_text(encoding="utf-8").splitlines()
                 if line.strip() and not line.strip().startswith("#")]
        return [HERE / n for n in names]
    pages = [HERE / "cover.png"] + sorted(HERE.glob("page_*.png"))
    return pages


def _font():
    for path in FONT_CANDIDATES:
        if Path(path).exists():
            return ImageFont.truetype(path, 19)
    return ImageFont.load_default()


def _shaped(text):
    """
    النص زي ما هو لو PIL عنده Raqm (بيشكّل ويعكس بنفسه)، وإلا نشكّله بنفسنا.
    التشكيل المزدوج بيرجّع الحروف معكوسة، فبنختار مسار واحد بس.
    """
    from PIL import features
    if features.check("raqm"):
        return text
    try:
        import arabic_reshaper
        from bidi.algorithm import get_display
        return get_display(arabic_reshaper.reshape(text))
    except Exception:
        return text


def stamp_number(image, number):
    """يكتب "صفحة N" في تذييل الصفحة (الشمال، مكانه فاضي في القالب)."""
    draw = ImageDraw.Draw(image)
    draw.text(NUMBER_XY, _shaped(f"صفحة {number}"), font=_font(), fill=NUMBER_COLOR)
    return image


def main():
    pages = [p for p in page_list() if p.exists()]
    if not pages:
        sys.exit("مفيش صفحات")
    images = []
    for index, path in enumerate(pages):
        image = Image.open(path).convert("RGB")
        if image.size != PAGE_SIZE:
            image = image.resize(PAGE_SIZE, Image.LANCZOS)
        if index > 0:                      # الغلاف بلا رقم
            stamp_number(image, index + 1)
        images.append(image)
    first, rest = images[0], images[1:]
    first.save(OUT, "PDF", resolution=150.0, save_all=True, append_images=rest)
    print(f"{OUT} | {len(pages)} صفحة | " + ", ".join(p.name for p in pages))


if __name__ == "__main__":
    main()
