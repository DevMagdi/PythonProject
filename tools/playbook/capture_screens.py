# -*- coding: utf-8 -*-
"""
capture_screens — تصوير شاشات البرنامج اللي في الدليل، أمر واحد.

بيشغّل البرنامج الحقيقي على قاعدة بيانات وهمية (tools/playbook/fake_bank.py)،
وبيدخل بيانات بحث مناسبة لكل شاشة، وبيصوّر النتيجة في مجلد ``playbook_shots``.

    python tools\\playbook\\capture_screens.py

قاعدة بيانات البنك مابتتلمسش: الاتصال بيتحوّل لمحرك SQLite مؤقت قبل ما
البرنامج يفتح، والإعدادات بتتقرا من مجلد مؤقت.
"""
import json
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "playbook_shots"
DEMO_DATA = OUTPUT / "_demo_db"

# ترتيب الأقسام زي ما هو في القائمة الجانبية، وكل قسم بشاشته.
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

# القيمة اللي بتتكتب في خانة البحث لكل شاشة. الافتراضي رقم عميل موجود في الوهمي.
PAGE_INPUTS = {
    "local_recruitment": "1001",
    "alphabetical_employees_families": "1001",
    "medical_balances_inquiry": "1001",
    "medical_bills_movement": "1001",
    "previous_leaves_inquiry": "1001",
    "leaves_movement": "1001",
    "entitlements_basic_data": "1001",
}
DEFAULT_INPUT = "10001"
DATE_FROM, DATE_TO = "2024-01-01", "2026-12-31"


def main():
    sys.path.insert(0, str(ROOT / "tools" / "playbook"))
    import harness

    OUTPUT.mkdir(parents=True, exist_ok=True)
    harness.prepare_environment(OUTPUT / "_profile")
    for stale in OUTPUT.glob("*.png"):
        stale.unlink()

    log = []
    manifest = []
    app, _engine = harness.build_app(DEMO_DATA, log)

    index = 0
    for section, keys in SECTIONS:
        for key in keys:
            index += 1
            name = f"{index:02d}_{key}.png"
            try:
                app.show_page(key)
                harness.pump(app, 1.2)
                page = app.pages[key]
                harness.attach_branch(page)
                _fill_dates(page)
                _run_search(app, page, key)
                harness.pump(app, 2.5)
                harness.grab(OUTPUT / name, root=app)
                title = getattr(page, "TITLE", "") or key
                manifest.append({
                    "key": key,
                    "file": name,
                    "section": section,
                    "title": title,
                    "search_label": getattr(page, "SEARCH_LABEL", ""),
                    "placeholder": getattr(page, "SEARCH_PLACEHOLDER", ""),
                    "rows": len(getattr(page, "_sheet_rows", []) or []),
                    "input": _input_for(key),
                })
                log.append(f"{name} ← {section} / {title}")
            except Exception as exc:
                log.append(f"!! {key}: {type(exc).__name__}: {exc}")
                traceback.print_exc()

    (OUTPUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUTPUT / "README.txt").write_text(_readme(log), encoding="utf-8")
    print("\n".join(log))
    print(f"\nخلص. الصور في: {OUTPUT}")
    app.destroy()


def _fill_dates(page):
    """تاريخ واسع عشان الشبكة تطلع مليانة بحركات الوهمي."""
    for attribute, value in (("ent_date_from", DATE_FROM), ("ent_date_to", DATE_TO)):
        entry = getattr(page, attribute, None)
        if entry is not None and hasattr(entry, "delete"):
            try:
                entry.delete(0, "end")
                entry.insert(0, value)
            except Exception:
                pass


def _input_for(key):
    return PAGE_INPUTS.get(key, DEFAULT_INPUT)


def _run_search(app, page, key):
    """بيدخل القيمة المناسبة للشاشة وينفّذ البحث الحقيقي."""
    if key == "nuwairy":
        page.ent_client_no.delete(0, "end")
        page.ent_client_no.insert(0, DEFAULT_INPUT)
        page.nuwairy_fetch_accounts()
        page.nuwairy_fetch_transactions()
        return

    entry = getattr(page, "search_entry", None)
    if entry is None:
        return
    value = PAGE_INPUTS.get(key, DEFAULT_INPUT)
    entry.delete(0, "end")
    entry.insert(0, value)
    on_search = getattr(page, "on_search", None)
    if callable(on_search):
        on_search()


def _readme(log):
    return (
        "صور شاشات برنامج FGS Smart ETL — لبناء دليل الاستخدام\n"
        "=====================================================\n\n"
        "كل البيانات في الصور وهمية ومؤلّفة (أسماء عملاء، أرقام حسابات، مبالغ،"
        " تواريخ). مفيش أي بيانات عميل حقيقي، وقاعدة بيانات البنك مالمستش خالص.\n\n"
        f"عدد الصور: {len(list(OUTPUT.glob('*.png')))}\n\n"
        "الملفات:\n" + "\n".join(f"  {line}" for line in log) + "\n"
    )


if __name__ == "__main__":
    main()
