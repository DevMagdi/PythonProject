# -*- coding: utf-8 -*-
"""يجمع صفحات الدليل في PDF واحد. كل صفحة PNG بنفس مقاس A4 (1240x1754).

ترتيب الصفحات من pages.txt (سطر لكل صورة)، ولو الملف مش موجود بياخد cover.png
وبعده page_*.png بالترتيب الأبجدي.
"""
import io, sys
from pathlib import Path
from PIL import Image

HERE = Path(__file__).resolve().parent
OUT = HERE / "FIB-ETL-playbook.pdf"


def page_list():
    order = HERE / "pages.txt"
    if order.exists():
        names = [line.strip() for line in order.read_text(encoding="utf-8").splitlines()
                 if line.strip() and not line.strip().startswith("#")]
        return [HERE / n for n in names]
    pages = [HERE / "cover.png"] + sorted(HERE.glob("page_*.png"))
    return pages


def main():
    pages = [p for p in page_list() if p.exists()]
    if not pages:
        sys.exit("مفيش صفحات")
    images = []
    for path in pages:
        image = Image.open(path).convert("RGB")
        if image.size != (1240, 1754):
            image = image.resize((1240, 1754), Image.LANCZOS)
        images.append(image)
    first, rest = images[0], images[1:]
    first.save(OUT, "PDF", resolution=150.0, save_all=True, append_images=rest)
    print(f"{OUT} | {len(pages)} صفحة | " + ", ".join(p.name for p in pages))


if __name__ == "__main__":
    main()
