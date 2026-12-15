# -*- coding: utf-8 -*-
"""تصوير شاشة الأستاذ العام بحالة بحث حقيقية."""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "playbook"))
import traceback, threading
threading.excepthook = lambda a: print("THREAD_ERR", a.exc_type.__name__, a.exc_value, "".join(traceback.format_tb(a.exc_traceback))[-900:])
OUT = ROOT / "playbook_shots"
import harness, arabic_render
harness.WINDOW_SIZE = (1900, 1180)
arabic_render.install()
harness.prepare_environment(OUT / "_profile")
log = []
app, _ = harness.build_app(OUT / "_demo_db", log)
app.show_page("gl_inquiry")
harness.pump(app, 1.2)
page = app.pages["gl_inquiry"]
harness.attach_branch(page)
page.on_show()
harness.pump(app, 1.0)
print("BRANCH_VALS", getattr(page.combo_gl_branch, "_values_list", None))
print("CURR_VALS", getattr(page.combo_gl_currency, "_values_list", None))
print("ACC_VALS", getattr(page.combo_gl_acc, "values", None), getattr(page, "selected_gl_acc", None))
page.combo_gl_branch.configure(values=["القاهرة", "الجيزة", "زيزينيا"])
page.combo_gl_currency.configure(values=["جنيه مصري", "دولار أمريكي"])
harness.pump(app, 0.4)
branch = "القاهرة"
if branch:
    arabic_render.style_premium_select(page.combo_gl_branch, branch)
    try:
        page.combo_gl_branch.set(arabic_render.shape(branch))
    except Exception as exc:
        print("branch set", exc)
cur = "جنيه مصري"
if cur:
    arabic_render.style_premium_select(page.combo_gl_currency, cur)
    try:
        page.combo_gl_currency.set(arabic_render.shape(cur))
    except Exception as exc:
        print("curr set", exc)
page.selected_gl_acc = "حساب رئيسي 1"
try:
    page.btn_gl_acc_select.configure(text="حساب رئيسي 1 ▾")
except Exception as exc:
    print("btn", exc)
for attribute, value in (("ent_gl_date_from", "2024-01-01"), ("ent_gl_date_to", "2026-12-31")):
    entry = getattr(page, attribute, None)
    if entry is not None:
        entry.delete(0, "end"); entry.insert(0, value)
page.gl_search()
import time as _t
_deadline = _t.time() + 25
while _t.time() < _deadline:
    harness.pump(app, 0.5)
    _rows = page.gl_sheet.get_total_rows() if getattr(page, "gl_sheet", None) else 0
    if _rows > 1:
        break
harness.pump(app, 1.5)
sheet = getattr(page, "gl_sheet", None)
print("ROWS", sheet.get_total_rows() if sheet is not None else "no sheet")
print("ROW0", sheet.get_row_data(0) if sheet is not None and sheet.get_total_rows() else None)
print("LOG", log)
harness.grab(Path("/downloads/playbook/shot_gl_full.png"), root=app)
import json
from capture_all import walk
_found = []
walk(page, app, _found)
widgets = [w for w in _found if w]
json.dump({"key": "gl_inquiry", "file": "/downloads/playbook/shot_gl_full.png",
           "log": log, "widgets": widgets},
          open(OUT / "one_gl_inquiry.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("shot saved widgets", len(widgets))
