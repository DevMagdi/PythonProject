# -*- coding: utf-8 -*-
"""
يرسم شاشة كشف الحساب ويحفظ صورة PNG — **للتشغيل تحت xvfb في الـCI فقط**.

ليه الملف ده موجود: الشاشة بتتبني بـTk، ومفيش أي طريقة تشوفها أو تقيس زمن
رسمها من غير شاشة. الفكرة إن اللي بيراجع الشكل يشوف الحقيقة بدل الوصف، وإن
القياس يتاخد على نفس المكنة قبل وبعد أي تغيير.

اللي بيعمله بالظبط:
  1. يبني `MainWindow` الحقيقية بمقاس 1280×800 — يعني السايد بار (244px)
     موجود، ومنطقة المحتوى هي نفسها اللي عند المستخدم مش كانفس صناعي.
  2. يبني شاشة `nuwairy` الحقيقية من `PAGE_REGISTRY` زي التطبيق.
  3. يحط صفوف بنفس شكل الصفوف اللي الشاشة بتبنيها بالحرف (نفس الترتيب ونفس
     تنسيق الأرقام من `statement_balance`)، من غير قاعدة بيانات — الشكل
     والزمن هما اللي بنقيسهم، مش الاستعلام.
  4. يحفظ صورة للنافذة كلها، أو يقيس الزمن لو اتطلب.

الاستخدام:
    python tools/render_statement_table.py --rows 117 --out /tmp/before.png
    python tools/render_statement_table.py --bench 100,1000,10000
"""
import argparse
import os
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

# إعدادات معزولة: مفيش لمس لملفات المستخدم ولا للوج بتاعه
os.environ.setdefault("FGS_USER_DATA_DIR", tempfile.mkdtemp(prefix="fgs-render-"))
os.environ.setdefault("FGS_CONFIG_PATH", os.path.join(tempfile.mkdtemp(prefix="fgs-cfg-"), "config.json"))

import statement_balance  # noqa: E402

WINDOW = (1280, 800)

_DESCRIPTIONS = [
    "شيك / 7/1 قسط 7",
    "إيداع نقدي",
    "تحويل من حساب جاري",
    "قسط تأمين شهر 3",
    "شيك / 7/1 قسط 8",
    "سداد قرض حسن",
    "عمولة إدارة حساب",
    "تحويل داخلي",
    "إيداع شيكات مقاصة",
    "خصم مصاريف إدارية",
]


def sample_rows(count):
    """
    صفوف بنفس شكل مخرجات الشاشة (nuwairy.py:816-832) بالحرف.

    الأرقام بتتولد بزيادة بسيطة عشان الأعمدة الرقمية تبان بمحاذاة حقيقية،
    وفيها صفوف بعلامة سالبة وصفوف بفاصلة ألاف.
    """
    rows = []
    balance = 3912.84
    for index in range(count):
        credit = 57348.50 if index % 3 == 0 else 0.0
        debit = 1250.75 + (index % 11) * 137.5
        balance += credit - debit
        rows.append([
            f"20{10 + index % 8}-{1 + index % 12:02d}-{1 + index % 28:02d}",
            _DESCRIPTIONS[index % len(_DESCRIPTIONS)],
            f"{credit:,.2f}" if credit else "",
            f"{debit:,.2f}",
            f"{balance:,.2f}",
            "إضافة" if index % 2 else "خصم",
            f"حساب رئيسي {index % 9 + 1}",
            f"فرعي {index % 4 + 1}",
            str(100000 + index),
            f"{index % 30 + 1}",
            "شيك" if index % 2 else "إيداع",
        ])
    return rows


def build_window():
    """MainWindow حقيقية بمقاسه، وشاشة nuwairy حقيقية من السجل."""
    import gui.main_window as main_window

    app = main_window.MainWindow(license_data={"active": False, "expiry": "N/A"})
    app.geometry("%dx%d+0+0" % WINDOW)
    app.update_idletasks()
    app.update()

    page = app._create_page("nuwairy")
    if page is None:
        raise SystemExit("شاشة nuwairy ماتعملتش — شوف المودال اللي ظهر")
    app.pages["nuwairy"] = page
    page.pack(fill="both", expand=True)
    app.update_idletasks()
    app.update()
    return app, page


def fill_sheet(app, page, rows):
    """نفس اللي الشاشة بتعمله بعد ما تجيب الحركات، مع قياس الزمن."""
    started = time.perf_counter()
    page._sheet_rows = rows
    page._timing_rows = len(rows)
    page.sheet.set_sheet_data(rows, reset_col_positions=False, reset_row_positions=True)
    app.update_idletasks()
    app.update()
    return time.perf_counter() - started


def report_columns(app, page, rows):
    """
    لكل عمود: عرضه الفعلي مقابل أوسع نص فيه وأوسع عنوان — والفرق.

    ده اللي بيقول بالظبط أي عمود بيقص وكام، بدل التخمين من صورة مشكّلة.
    """
    measure = page._cell_font.measure
    try:
        actual = page._cell_font.actual()
        print(f"FONT family={actual.get('family')} size={actual.get('size')} "
              f"weight={actual.get('weight')}")
    except Exception:
        pass
    try:
        print("HEADERS " + " | ".join(str(item) for item in page.sheet.headers()))
    except Exception as exc:
        print(f"HEADERS (تعذر القراءة): {exc}")
    widths = list(getattr(page, "_sheet_widths", []))
    headers = [column.title for column in __import__("gui.statement_table", fromlist=["x"]).COLUMNS]
    for index, width in enumerate(widths):
        widest_cell = max((measure(str(row[index])) for row in rows if index < len(row)), default=0)
        header = measure(headers[index]) if index < len(headers) else 0
        print(
            f"COL {index:2d} {headers[index] if index < len(headers) else '?':<16} "
            f"width={width:4d} widest_cell={widest_cell:4d} header={header:4d} "
            f"slack_cell={width - widest_cell:+5d} slack_header={width - header:+5d}"
        )


def capture(app, path):
    """صورة للنافذة: Pillow لو عرفت، وإلا ImageMagick على الجذر."""
    app.update_idletasks()
    app.update()
    time.sleep(0.3)
    display = os.environ.get("DISPLAY", ":99")
    try:
        from PIL import ImageGrab

        image = ImageGrab.grab(xdisplay=display)
        image.save(path)
        return path
    except Exception as pillow_error:
        result = subprocess.run(
            ["import", "-window", "root", path], capture_output=True, text=True
        )
        if result.returncode != 0:
            raise SystemExit(
                f"مش قادر آخد صورة: Pillow ({pillow_error}) وImageMagick ({result.stderr.strip()})"
            )
        return path


def main(argv=None):
    parser = argparse.ArgumentParser(description="صورة وزمن لجدول كشف الحساب")
    parser.add_argument("--rows", type=int, default=117, help="عدد الصفوف في الصورة")
    parser.add_argument("--out", default=None, help="مسار PNG")
    parser.add_argument("--bench", default=None,
                        help="أعداد صفوف للقياس، مفصولة بفاصلة: 100,1000,10000")
    parser.add_argument("--label", default="", help="اسم يتحط في اسم الصورة واللوج")
    args = parser.parse_args(argv)

    app, page = build_window()
    try:
        if args.bench:
            for count in [int(part) for part in args.bench.split(",") if part.strip()]:
                rows = sample_rows(count)
                elapsed = fill_sheet(app, page, rows)
                print(f"BENCH rows={count} seconds={elapsed:.4f} label={args.label}")
            return 0

        rows = sample_rows(args.rows)
        elapsed = fill_sheet(app, page, rows)
        print(f"BENCH rows={len(rows)} seconds={elapsed:.4f} label={args.label}")
        report_columns(app, page, rows)
        out = args.out or os.path.join(tempfile.gettempdir(), f"statement-{args.label or 'now'}.png")
        capture(app, out)
        print(f"SHOT {out}")
        return 0
    finally:
        try:
            app.destroy()
        except Exception:
            pass


if __name__ == "__main__":
    sys.exit(main())
