# -*- coding: utf-8 -*-
"""
harness — تشغيل البرنامج الحقيقي على قاعدة بيانات وهمية، لالتقاط صور الدليل.

البرنامج مكتوب لـSQL Server، والنسخة الوهمية SQLite. الطبقة اللي هنا بتسد
الفرق في حاجات صغيرة ومحدودة، وكلها للتصوير بس:

- ``SELECT TOP n`` → ``LIMIT n``
- ``ISNULL(...)``  → ``IFNULL(...)``
- أسماء الأعمدة في SQLite بترجع بحروفها الأصلية، فبيرجع DataFrame بيقرا
  بأي حالة حروف (البرنامج بيكتب FCUR/Bname/ncod1 بأشكال مختلفة).
- استعلام جدول الحسابات المحظورة بيرجع ALLOWED، لأن الجدول فاضي في الوهمي.

وكمان ``run_async`` بيشتغل متزامن، عشان التصوير مايعتمدش على توقيت خيوط.
"""
import os
import re
import subprocess
import sys
import time
import traceback
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
SCALE = float(os.environ.get("PLAYBOOK_SCALE", "1"))
WINDOW_SIZE = (int(1600 * SCALE), int(1000 * SCALE))


class CaseInsensitiveSeries(pd.Series):
    """Series بيسمح بقراءة العنصر بأي حالة حروف (df.iloc[0]["FCUR"])."""

    def __getitem__(self, key):
        try:
            return super().__getitem__(key)
        except KeyError:
            if isinstance(key, str):
                for index in self.index:
                    if str(index).lower() == key.lower():
                        return super().__getitem__(index)
            raise


class CaseInsensitiveFrame(pd.DataFrame):
    """DataFrame بيسمح بقراءة العمود بأي حالة حروف."""

    @property
    def _constructor_sliced(self):
        return CaseInsensitiveSeries

    def __getitem__(self, key):
        try:
            return super().__getitem__(key)
        except KeyError:
            if isinstance(key, str):
                for column in self.columns:
                    if str(column).lower() == key.lower():
                        return super().__getitem__(column)
            raise


def prepare_environment(workdir: Path) -> None:
    """متغيرات البيئة قبل أي import للبرنامج، عشان مايقراش إعدادات حقيقية."""
    workdir.mkdir(parents=True, exist_ok=True)
    os.environ["FGS_USER_DATA_DIR"] = str(workdir / "userdata")
    config = workdir / "shared_config.json"
    config.write_text(
        '{"database": {"server": "DEMO", "db_name": "DEMO", "user": "demo", "password": "demo"},'
        ' "app_settings": {"root_folder": "' + str(workdir / "inbox").replace("\\", "\\\\") + '"}}',
        encoding="utf-8",
    )
    os.environ["FGS_CONFIG_PATH"] = str(config)
    for path in (ROOT, ROOT / "tools" / "playbook"):
        if str(path) not in sys.path:
            sys.path.insert(0, str(path))


def install_sqlite_compat(query_cap) -> None:
    """يخلّي استعلامات SQL Server تشتغل على SQLite."""
    query_cap.capped = lambda sql, cap=query_cap.CAP_ROWS: (sql, False)
    original_read_sql = query_cap.read_sql

    def read_sql(sql, con, *args, **kwargs):
        text = str(sql)
        if "TBL_RESTRICTED_NUWAIRY" in text:
            return pd.DataFrame({"Status": ["ALLOWED"]})
        adapted = re.sub(r"(?i)\bISNULL\s*\(", "IFNULL(", text)
        match = re.match(r"(?is)\s*select\s+(distinct\s+)?top\s+(\d+)\s+", adapted)
        if match:
            distinct = "DISTINCT " if match.group(1) else ""
            adapted = ("SELECT " + distinct + adapted[match.end():].rstrip().rstrip(";")
                       + " LIMIT " + match.group(2))
        frame = original_read_sql(adapted, con, *args, **kwargs)
        return CaseInsensitiveFrame(frame)

    query_cap.read_sql = read_sql


def install_sync_threads() -> None:
    """خيوط صفحات البحث بتتنفذ في نفس الخيط.

    الشاشات بتعمل ``threading.Thread(..., daemon=True).start()`` وبعدها
    ``self.after(...)``. تحت التصوير مفيش main loop حقيقي في الخيط التاني،
    فـ``after`` بيرمي "main thread is not in main loop" والنتيجة بتضيع.
    الخيوط التانية (زي StepLogger اللي بيلف في حلقة) بتفضل شغالة عادي.
    التنفيذ المتزامن بيخلي التصوير حتمي وبيوصل الاستثناء الحقيقي.
    """
    import threading

    if getattr(threading.Thread, "_capture_sync", False):
        return
    original_start = threading.Thread.start

    def start(self):
        target = getattr(self, "_target", None)
        module = str(getattr(target, "__module__", ""))
        if self.daemon and module.startswith("gui.pages"):
            try:
                self.run()
            except Exception:
                traceback.print_exc()
            return
        return original_start(self)

    threading.Thread.start = start
    threading.Thread._capture_sync = True


def install_sync_async() -> None:
    """run_async في خيط منفصل بيحتاج mainloop؛ التصوير بيشغّله في نفس الخيط."""
    import gui.base_inquiry_page as base_page

    def run_async(self, work, on_success):
        try:
            result = work()
        except Exception as exc:  # نفس سلوك النسخة الأصلية: الخطأ يظهر في الشاشة
            traceback.print_exc()
            self.show_error(str(exc))
            return
        on_success(result)

    base_page.BaseInquiryPage.run_async = run_async


def build_app(demo_db: Path, log: list):
    """يبني قاعدة البيانات الوهمية ويفتح النافذة الحقيقية."""
    import fake_bank
    import gui.query_cap as query_cap

    install_sqlite_compat(query_cap)
    install_sync_threads()
    engine = fake_bank.build(demo_db)

    import tkinter.messagebox as messagebox

    def record(name):
        original = getattr(messagebox, name)

        def show(*args, **kwargs):
            title = str(args[0]) if args else name
            body = str(args[1])[:120] if len(args) > 1 else ""
            log.append(f"dialog {name}: {title} | {body}")
            return "ok"

        return show

    for name in ("showerror", "showwarning", "showinfo"):
        setattr(messagebox, name, record(name))

    import gui.main_window as main_window

    main_window.MainWindow._get_db_connection = lambda self: engine
    main_window.MainWindow.start_security_monitor = lambda self: None
    install_sync_async()

    if SCALE != 1:
        # تصوير بدقة أعلى: CustomTkinter بيرسم الودجات والخطوط بمقياس أكبر،
        # فاللقطة بتبقى 2x حقيقية مش مكبّرة بعد التصوير
        import customtkinter as ctk
        ctk.set_widget_scaling(SCALE)
        ctk.set_window_scaling(SCALE)
    app = main_window.MainWindow(license_data={"active": False, "expiry": "N/A"})
    app.geometry(f"{WINDOW_SIZE[0]}x{WINDOW_SIZE[1]}+0+0")
    app.deiconify()
    app.branch_mapping = {name: code for code, name, _table in fake_bank.BRANCHES}
    app.branch_table_mapping = {code: table for code, _name, table in fake_bank.BRANCHES}
    pump(app, 1.0)
    return app, engine


def pump(root, seconds: float = 1.2) -> None:
    """يخلي الواجهة تتنفس لحد ما الشاشة تستقر."""
    end = time.time() + seconds
    while time.time() < end:
        try:
            root.update()
            root.update_idletasks()
        except Exception:
            return
        time.sleep(0.05)



# رموز الإيموجي بتطلع مربعات فاضية في التصوير (مفيش خط إيموجي).
# بنشيلها من النص المعروض وقت التصوير بس؛ نص البرنامج نفسه مايتغيرش.
EMOJI_RANGES = (
    (0x1F000, 0x1FAFF), (0x2600, 0x27BF), (0x2B00, 0x2BFF),
    (0x25A0, 0x25FF), (0xFE00, 0xFE0F), (0x200D, 0x200D),
)
STRIPPED = set()


def strip_emoji(text):
    """يشيل الإيموجي من نص العرض، ويسجّل اللي اتشال."""
    if not isinstance(text, str) or not text:
        return text
    kept = []
    for char in text:
        code = ord(char)
        if any(low <= code <= high for low, high in EMOJI_RANGES):
            STRIPPED.add(char)
            continue
        kept.append(char)
    cleaned = "".join(kept)
    return " ".join(cleaned.split()) if cleaned != text else text


def strip_emoji_tree(root):
    """بيلف على ويدجت النافذة ويشيل الإيموجي من كل نص معروض."""
    def clean_widget(widget):
        try:
            text = widget.cget("text")
        except Exception:
            text = None
        if isinstance(text, str):
            cleaned = strip_emoji(text)
            if cleaned != text:
                try:
                    widget.configure(text=cleaned)
                except Exception:
                    pass
        try:
            variable = widget.cget("textvariable")
        except Exception:
            variable = ""
        if variable:
            try:
                value = widget.tk.globalgetvar(variable)
                cleaned = strip_emoji(value)
                if cleaned != value:
                    widget.tk.globalsetvar(variable, cleaned)
            except Exception:
                pass
        for child in widget.winfo_children():
            clean_widget(child)

    clean_widget(root)
    return sorted(STRIPPED)


def grab(path: Path, root=None) -> Path:
    """صورة للنافذة الحالية. ويندوز بـPIL، ولينكس بـscrot.

    لو اتبعت ``root`` بيتشال الإيموجي من النصوص المعروضة قبل التصوير.
    """
    if root is not None:
        stripped = strip_emoji_tree(root)
        if stripped:
            # لازم نرسم الويدجت من جديد بعد ما النص اتغير، وإلا الصورة تطلع بالنص القديم
            try:
                root.update_idletasks()
                root.update()
            except Exception:
                pass
            print("STRIPPED_EMOJI", " ".join(f"U+{ord(c):04X}" for c in stripped))
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        from PIL import ImageGrab

        ImageGrab.grab().save(path)
        return path
    except Exception:
        subprocess.run(["scrot", "-o", str(path)], check=False)
        return path


def attach_branch(page, branch_name: str = "القاهرة") -> None:
    """بيوصل خرائط الفروع للشاشة ويختار الفرع الأول."""
    mapping = {name: code for code, name, _table in _branches()}
    tables = {code: table for code, _name, table in _branches()}
    for attribute in ("branch_mapping", "branch_table_mapping"):
        try:
            setattr(page, attribute, mapping if attribute == "branch_mapping" else tables)
        except Exception:
            pass
    for attribute in ("branch_combo", "cmb_branch"):
        combo = getattr(page, attribute, None)
        if combo is not None and hasattr(combo, "set"):
            combo.set(branch_name)
            return


def _branches():
    import fake_bank

    return fake_bank.BRANCHES
