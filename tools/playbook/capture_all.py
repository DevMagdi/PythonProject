# -*- coding: utf-8 -*-
"""
capture_all — تصوير الشاشات الخمسة والعشرين مع هندسة عناصرها.

لكل شاشة: يفتحها، يسجّل مكان كل زر وخانة وقائمة (إحداثيات حقيقية من الويدجت
نفسه، مش تخمين)، يجرب يشغّل البحث، ويصوّر النتيجة. الناتج صور + manifest.json
فيه الهندسة اللي صفحات الدليل بتحط عليها الأرقام.
"""
import json
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "playbook"))
OUTPUT = ROOT / "playbook_shots"
DEMO_DATA = OUTPUT / "_demo_db"

SECTIONS = [
    ("الحسابات العامة", ["nuwairy", "gl_inquiry"]),
    ("خدمة العملاء", ["customer", "customer_balance", "cancelled_certs", "mandates",
                      "instructions", "stopped_cheques", "rejected_cheques"]),
    ("التوظيف", ["local_recruitment", "returned_cheques", "defaulted_clients", "guarantees",
                 "creditworthiness", "total_liabilities_inquiry", "customer_collaterals_inquiry",
                 "sponsors_inquiry", "client_history"]),
    ("الأرباح والمساهمين", ["contributing_clients"]),
    ("العلاج الطبي", ["alphabetical_employees_families", "medical_balances_inquiry",
                      "medical_bills_movement"]),
    ("الإجازات والاستحقاقات", ["previous_leaves_inquiry", "leaves_movement",
                              "entitlements_basic_data"]),
]


def describe(widget, app):
    """نص الويدجت ومكانه بالنسبة للنافذة."""
    try:
        x = widget.winfo_rootx() - app.winfo_rootx()
        y = widget.winfo_rooty() - app.winfo_rooty()
        w, h = widget.winfo_width(), widget.winfo_height()
    except Exception:
        return None
    if w < 20 or h < 14:
        return None
    text = ""
    for key in ("text",):
        try:
            value = widget.cget(key)
            if isinstance(value, str) and value.strip():
                text = value.strip()
        except Exception:
            pass
    return {"class": type(widget).__name__, "text": text, "x": x, "y": y, "w": w, "h": h}


def walk(widget, app, found):
    found.append(describe(widget, app))
    for child in widget.winfo_children():
        walk(child, app, found)


def find_button(page, names):
    """زر البحث: بالكوماند اللي بيشغّل on_search أو بالاسم."""
    for widget in _all(page):
        if type(widget).__name__ == "CTkButton":
            try:
                command = str(widget.cget("command"))
            except Exception:
                command = ""
            text = str(widget.cget("text") or "")
            if any(name in text for name in names) or "search" in command or "fetch" in command:
                return widget
    return None


def _all(widget):
    yield widget
    for child in widget.winfo_children():
        yield from _all(child)


def main():
    import harness
    import arabic_render

    arabic_render.install()

    OUTPUT.mkdir(parents=True, exist_ok=True)
    harness.prepare_environment(OUTPUT / "_profile")
    log, manifest = [], []
    app, _engine = harness.build_app(DEMO_DATA, log)

    index = 0
    for section, keys in SECTIONS:
        for key in keys:
            index += 1
            name = f"{index:02d}_{key}.png"
            entry = {"key": key, "file": name, "section": section, "index": index,
                     "title": "", "widgets": [], "error": ""}
            try:
                app.show_page(key)
                harness.pump(app, 0.9)
                page = app.pages[key]
                harness.attach_branch(page)
                entry["title"] = getattr(page, "TITLE", "") or ""
                for attribute in ("branch_combo", "cmb_branch", "cmb_acc_type", "cmb_currency"):
                    combo = getattr(page, attribute, None)
                    if combo is not None and hasattr(combo, "get"):
                        try:
                            arabic_render.style_dropdown(combo, combo.get())
                        except Exception:
                            pass
                button = find_button(page, ("بحث", "استعلام", "عرض"))
                if button is not None:
                    try:
                        button.invoke()
                        harness.pump(app, 1.6)
                    except Exception as exc:
                        entry["error"] = f"search: {type(exc).__name__}: {exc}"
                harness.pump(app, 0.4)
                harness.grab(OUTPUT / name, root=app)
                widgets = []
                walk(page, app, widgets)
                entry["widgets"] = [w for w in widgets if w]
            except Exception as exc:
                entry["error"] = f"{type(exc).__name__}: {exc}"
                traceback.print_exc()
            manifest.append(entry)
            print(name, entry["title"][:40], entry["error"][:60], flush=True)

    (OUTPUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2),
                                          encoding="utf-8")
    print("done", len(manifest))


if __name__ == "__main__":
    main()
