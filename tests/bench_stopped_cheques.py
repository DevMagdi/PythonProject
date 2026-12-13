# -*- coding: utf-8 -*-
"""
قياس شاشة الشيكات الموقوفة قبل وبعد الجدول المشترك.

    python tests/bench_stopped_cheques.py

بيستخدم البديل بتاع النافذة الرئيسية اللي في `tests/test_pages_smoke.py`،
فشغّله من جذر المشروع.

اللي بيقيسه: زمن أول رسم، وإجمالي الزمن، وعدد عناصر الواجهة اللي بتتعمل،
عند 100 و1000 و10000 صف.

اللي مابيقيسهوش: زمن رسم Tk الحقيقي على شاشة المستخدم (هارنس gui/timing.py
هو اللي بيقيسه على جهازه).
"""
import os, sys, time
REPO = os.path.abspath(os.getcwd())
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, "tests"))

import pandas as pd
import customtkinter as ctk

import test_pages_smoke as smoke
import gui.pages.stopped_cheques as mod

COUNTER = {"n": 0}
def _wrap(cls):
    def f(*a, **k):
        COUNTER["n"] += 1
        return cls(*a, **k)
    return f
for _name in ("CTkFrame", "CTkLabel", "CTkButton", "CTkScrollableFrame"):
    setattr(ctk, _name, _wrap(getattr(ctk, _name)))

def make_df(n):
    return pd.DataFrame([{
        "BCHNO": 100000 + i, "BCOD": 5 + (i % 3),
        "BDAT": pd.Timestamp("2024-01-01") , "BDAT1": pd.NaT,
    } for i in range(n)])

def build():
    root = smoke.FakeMainWindow()
    page = mod.StoppedChequesPage(root, app=smoke.StubApp())
    page._cust_name = "عميل تجريبي"
    return root, page

print("REPO:", REPO)
for n in (100, 1000, 10000):
    root, page = build()
    page._current_df = make_df(n)
    page._current_page = 0
    COUNTER["n"] = 0
    t0 = time.perf_counter()
    page._render_page()
    first = (time.perf_counter() - t0) * 1000
    widgets_first = COUNTER["n"]
    # نخلّي دفعات الجدول تخلص
    t1 = time.perf_counter()
    for _ in range(200):
        root.update()
        if COUNTER["n"] == widgets_first and (time.perf_counter() - t1) > 0.3:
            break
    total = (time.perf_counter() - t0) * 1000
    rows_shown = len(getattr(page, "_current_df", [])[:30]) if hasattr(page, "PAGE_SIZE") else n
    print(f"{n:>6} rows: first paint {first:7.1f} ms | total {total:7.1f} ms | widgets {COUNTER['n']:>6} | page_size {getattr(page,'PAGE_SIZE','-')}")
    root.destroy()
