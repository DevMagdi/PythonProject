# -*- coding: utf-8 -*-
"""
ويندوز فقط: بيفتح فورم إضافة/تعديل شركة أوراق مالية وبيصوّر كل نافذة
بشريط العنوان بتاعها، عشان أيقونة النافذة تتحقق على ويندوز 11 الحقيقي.

بيتشاف من GitHub Actions (workflow_dispatch فقط) على windows-latest:

    python tools/windows_form_shot.py

الصور بتطلع في shots/ وبتترفع كـartifact.
"""
import ctypes
import os
import sys
import time
from ctypes import wintypes

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import customtkinter as ctk  # noqa: E402
from PIL import Image  # noqa: E402

from gui.brokerage_company_form import CompanyForm, CompanyLookup  # noqa: E402

SHOTS = os.path.join(ROOT, "shots")
PW_RENDERFULLCONTENT = 0x00000002

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32

FILLED = {
    "company_name": "شركة النيل الدولية للأوراق المالية والاستثمار وإدارة المحافظ والصناديق",
    "company_code": "1001",
    "nominal_usd": "10.50",
    "nominal_egp": "480.00",
    "market_usd": "12.75",
    "market_egp": "600.00",
    "price_date": "20261231",
    "coupon_no": "3",
    "last_coupon_date": "20260630",
    "coupon_net": "7.25",
}


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 3)]


def toplevel_hwnd(window):
    """مقبض الإطار (اللي فيه شريط العنوان) مش الكلاينت."""
    hwnd = int(window.winfo_id())
    parent = user32.GetParent(hwnd)
    return parent or hwnd


def grab(hwnd, path):
    """صورة للنافذة كلها — شريط العنوان داخل الصورة."""
    rect = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    width = rect.right - rect.left
    height = rect.bottom - rect.top
    if width <= 0 or height <= 0:
        raise RuntimeError("نافذة بدون مقاس: %s" % hwnd)

    hdc = user32.GetWindowDC(hwnd)
    mem = gdi32.CreateCompatibleDC(hdc)
    bitmap = gdi32.CreateCompatibleBitmap(hdc, width, height)
    gdi32.SelectObject(mem, bitmap)
    user32.PrintWindow(hwnd, mem, PW_RENDERFULLCONTENT)

    header = BITMAPINFOHEADER()
    header.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    header.biWidth = width
    header.biHeight = -height          # من فوق لتحت
    header.biPlanes = 1
    header.biBitCount = 32
    header.biCompression = 0           # BI_RGB
    info = BITMAPINFO()
    info.bmiHeader = header

    buffer = ctypes.create_string_buffer(width * height * 4)
    gdi32.GetDIBits(mem, bitmap, 0, height, buffer, ctypes.byref(info), 0)
    image = Image.frombuffer("RGB", (width, height), buffer, "raw", "BGRX", 0, 1)
    image.save(path)

    gdi32.DeleteObject(bitmap)
    gdi32.DeleteDC(mem)
    user32.ReleaseDC(hwnd, hdc)
    return path


def pump(window, seconds=1.2):
    end = time.time() + seconds
    while time.time() < end:
        window.update()
        time.sleep(0.02)


def main():
    os.makedirs(SHOTS, exist_ok=True)
    root = ctk.CTk()
    root.title("FIB ETL")
    root.geometry("900x700+60+60")
    pump(root, 0.8)

    form = CompanyForm(root, mode="add", values=FILLED)
    pump(root, 1.5)
    grab(toplevel_hwnd(form), os.path.join(SHOTS, "windows-add.png"))
    form.destroy()
    pump(root, 0.4)

    edit = CompanyForm(
        root, mode="edit", values=FILLED, original={"company_code": "1001"},
        note="حركة 20261215 101500 — سجل محفوظ للكود 1001",
    )
    pump(root, 1.5)
    grab(toplevel_hwnd(edit), os.path.join(SHOTS, "windows-edit.png"))
    edit.destroy()
    pump(root, 0.4)

    lookup = CompanyLookup(root)
    pump(root, 1.2)
    grab(toplevel_hwnd(lookup), os.path.join(SHOTS, "windows-lookup.png"))
    lookup.destroy()
    pump(root, 0.3)

    grab(toplevel_hwnd(root), os.path.join(SHOTS, "windows-root.png"))
    root.destroy()
    print("shots written to", SHOTS)


if __name__ == "__main__":
    main()
