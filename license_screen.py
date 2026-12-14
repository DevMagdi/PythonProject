# -*- coding: utf-8 -*-
"""
license_screen — الشاشة الوحيدة اللي بتفتح لما الترخيص مش سليم.

مفيش أي شاشة تانية بتتبني: لا نافذة رئيسية ولا صفحة ولا اتصال بالداتابيز.
النافذة دي بتتبني بـ tkinter العادي (مش customtkinter) عشان تفتح حتى لو
حزمة الواجهة نفسها فيها مشكلة.
"""
import tkinter as tk

import license_verify

WINDOW_TITLE = "Faisal Islamic Bank | الترخيص"
HEADLINE = "الترخيص غير صالح — البرنامج لن يفتح"
UNREACHABLE_HEADLINE = "مش قادر أوصل لملف الترخيص — البرنامج لن يفتح"
MISSING_HEADLINE = "ملف الترخيص مش موجود — البرنامج لن يفتح"
CLOCK_HEADLINE = "تاريخ الجهاز مش مظبوط — البرنامج لن يفتح"
HINT = "برجاء التواصل مع مسؤول النظام لتجديد الترخيص، وبعدها افتح البرنامج تاني."

BACKGROUND = "#0B1220"
CARD = "#111C2E"
TEXT = "#F5F7FA"
MUTED = "#9AA5B1"
ACCENT = "#C5A059"

FONT = "Segoe UI"


def headline_for(status):
    """العنوان اللي بيتعرض — كل سبب وليه كلامه، ومفيش «منتهي» على مشكلة شبكة."""
    if status.reason == "expired":
        return "الترخيص انتهت صلاحيته — البرنامج لن يفتح"
    if status.reason == "unreachable":
        return UNREACHABLE_HEADLINE
    if status.reason == "missing":
        return MISSING_HEADLINE
    if status.reason == "clock_rollback":
        return CLOCK_HEADLINE
    return HEADLINE


def build_window(status, master=None):
    """يبني نافذة واحدة بس ويرجّعها (من غير ما يشغّل الـ mainloop)."""
    root = tk.Tk() if master is None else tk.Toplevel(master)
    root.title(WINDOW_TITLE)
    root.geometry("760x360")
    root.minsize(620, 320)
    root.configure(bg=BACKGROUND)
    try:
        root.resizable(False, False)
    except Exception:
        pass

    card = tk.Frame(root, bg=CARD)
    card.pack(fill="both", expand=True, padx=18, pady=18)

    tk.Label(
        card, text=headline_for(status), bg=CARD, fg=TEXT, font=(FONT, 18, "bold"),
        anchor="e", justify="right", wraplength=680,
    ).pack(fill="x", padx=20, pady=(22, 10))

    tk.Frame(card, bg=ACCENT, height=2).pack(fill="x", padx=20, pady=(0, 12))

    body = tk.Label(
        card, text="\n".join(license_verify.describe(status)), bg=CARD, fg=MUTED,
        font=(FONT, 12), anchor="e", justify="right", wraplength=680,
    )
    body.pack(fill="x", padx=20)

    tk.Label(
        card, text=HINT, bg=CARD, fg=MUTED, font=(FONT, 11),
        anchor="e", justify="right", wraplength=680,
    ).pack(fill="x", padx=20, pady=(14, 0))

    button = tk.Button(
        card, text="إغلاق", command=root.destroy, bg=ACCENT, fg="#0B1220",
        activebackground=ACCENT, activeforeground="#0B1220",
        font=(FONT, 12, "bold"), relief="flat", padx=26, pady=6, cursor="hand2",
    )
    button.pack(pady=18)

    try:
        root.update_idletasks()
        width = root.winfo_width()
        height = root.winfo_height()
        x = max(0, (root.winfo_screenwidth() - width) // 2)
        y = max(0, (root.winfo_screenheight() - height) // 3)
        root.geometry(f"{width}x{height}+{x}+{y}")
    except Exception:
        pass
    return root


def show_blocking(status, master=None):
    """يعرض الشاشة ويستنى المستخدم يقفلها. بيرجّع كود الخروج."""
    root = build_window(status, master=master)
    try:
        root.mainloop()
    except Exception:
        try:
            root.destroy()
        except Exception:
            pass
    return 0
