# -*- coding: utf-8 -*-
"""فحص سريع: هل الشيت فيه صفوف وأعراض أعمدة بعد البحث؟"""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "playbook"))
OUT = ROOT / "playbook_shots"
import harness, arabic_render
harness.WINDOW_SIZE = (1900, 1180)
arabic_render.install()
harness.prepare_environment(OUT / "_profile")
log = []
app, _ = harness.build_app(OUT / "_demo_db", log)
app.show_page("nuwairy")
harness.pump(app, 1.2)
page = app.pages["nuwairy"]
harness.attach_branch(page)
page.ent_client_no.insert(0, "10001")
page.nuwairy_fetch_accounts()
harness.pump(app, 1.8)
combo = getattr(page, "cmb_acc_type", None)
if combo is not None and getattr(combo, "_values_list", None):
    arabic_render.style_dropdown(combo, combo._values_list[0])
cur = getattr(page, "cmb_currency", None)
if cur is not None and getattr(cur, "_values_list", None):
    arabic_render.style_dropdown(cur, cur._values_list[0])
for attribute, value in (("ent_date_from", "2024-01-01"), ("ent_date_to", "2026-12-31")):
    entry = getattr(page, attribute, None)
    if entry is not None:
        entry.delete(0, "end"); entry.insert(0, value)
page.nuwairy_fetch_transactions()
harness.pump(app, 3.0)
sheet = page.sheet
print("TOTAL_ROWS", sheet.get_total_rows())
print("WIDTHS", sheet.get_column_widths())
print("DATA0", sheet.get_row_data(0) if sheet.get_total_rows() else None)
print("CANVAS_YVIEW", sheet.yview(), "XVIEW", sheet.xview())
print("SHEET_SIZE", sheet.winfo_width(), sheet.winfo_height())
print("LOG", log)
