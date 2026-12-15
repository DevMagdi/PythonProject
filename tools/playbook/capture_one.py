# -*- coding: utf-8 -*-
"""تصوير شاشة واحدة بالنافذة كاملة (1900x1180) مع هندسة عناصرها."""
import json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "playbook"))
OUT = ROOT / "playbook_shots"
OUTPUT = Path("/downloads/playbook")

import harness, arabic_render
from capture_all import walk, find_button

key = sys.argv[1] if len(sys.argv) > 1 else "nuwairy"
shot = Path(sys.argv[2]) if len(sys.argv) > 2 else OUTPUT / "shot_statement_full.png"
geom = Path(sys.argv[3]) if len(sys.argv) > 3 else None

harness.WINDOW_SIZE = (1900, 1180)
arabic_render.install()
harness.prepare_environment(OUT / "_profile")
log = []
app, _engine = harness.build_app(OUT / "_demo_db", log)

app.show_page(key)
harness.pump(app, 1.2)
page = app.pages[key]
harness.attach_branch(page)

if key == "nuwairy":
    page.ent_client_no.delete(0, "end")
    page.ent_client_no.insert(0, "10001")
    for attribute in ("cmb_branch", "cmb_acc_type", "cmb_currency"):
        combo = getattr(page, attribute, None)
        if combo is not None:
            try:
                arabic_render.style_dropdown(combo, combo.get())
            except Exception:
                pass
    page.nuwairy_fetch_accounts()
    harness.pump(app, 1.8)
    for attribute in ("cmb_acc_type", "cmb_currency"):
        combo = getattr(page, attribute, None)
        if combo is not None:
            try:
                values = list(getattr(combo, "_values_list", None) or [])
                print("DEBUG", attribute, "values", values[:5], "get", repr(combo.get()))
                if values:
                    arabic_render.style_dropdown(combo, values[0])
                    print("DEBUG set to", repr(combo.get()))
            except Exception as exc:
                print("DEBUG fail", attribute, exc)
    for attribute, value in (("ent_date_from", "2024-01-01"), ("ent_date_to", "2026-12-31")):
        entry = getattr(page, attribute, None)
        if entry is not None:
            entry.delete(0, "end")
            entry.insert(0, value)
    page.nuwairy_fetch_transactions()
    harness.pump(app, 3.0)
else:
    button = find_button(page, ("بحث", "استعلام", "عرض"))
    if button is not None:
        button.invoke()
        harness.pump(app, 2.5)

harness.grab(shot, root=app)
_found = []
walk(page, app, _found)
widgets = [w for w in _found if w]
json.dump({"key": key, "file": str(shot), "log": log, "widgets": widgets},
          open(OUT / f"one_{key}.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("shot", shot, "widgets", len(widgets), "log", log[:3])
