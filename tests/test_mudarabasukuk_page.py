# -*- coding: utf-8 -*-
"""
شاشة «صكوك المضاربة الشرعية» على نافذة Tk حقيقية وقاعدة بيانات حقيقية.

قاعدة البيانات هنا SQLite بنفس الجدول ونفس الأعمدة ونفس نص الاستعلامات
(الفرق الوحيد: صيغة الترقيم — ``LIMIT/OFFSET`` بدل ``OFFSET/FETCH``، والكود
بيختارها من لهجة المحرك نفسه). مفيش قارئ وهمي ولا صفوف مزيّفة.

اللي بيتثبت:
- الوضعين مختلفين فعلاً: رقم حساب = عميل واحد بس (بكارت اسمه وأرقامه)، ومن
  غيره = جدول الفرع كله.
- الفلترة على الفرع والعميل مع بعض: نفس رقم العميل في فرع تاني مايظهرش.
- الترقيم من السيرفر: الصفحة الأولى ١٠٠ سجل، والصفحة الأخيرة الباقي، ومفيش
  صف بيتكرر بين صفحتين.
- الأرقام اللي متخزنة نص في النظام القديم بتتعرض أرقام، والاسم العربي زي ما
  هو مش معكوس، والتاريخ بصيغة YYYY-MM-DD.
"""
import os
import sys
import time
from types import SimpleNamespace

import pytest
import sqlalchemy as sa
from sqlalchemy import text

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ui_display  # noqa: E402

pytest.importorskip("tkinter", reason="tkinter مش متاح على الجهاز ده")
ctk = pytest.importorskip("customtkinter", reason="customtkinter مش متاح على الجهاز ده")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import screen_queries  # noqa: E402
import gui.pages.mudarabasukuk as page_module  # noqa: E402
from gui.pages.mudarabasukuk import MudarabasukukPage  # noqa: E402
from utils import strip_qualified_name  # noqa: E402

BRANCH = "001"
OTHER_BRANCH = "002"
BRANCH_NAME = "فرع القاهرة"
EMPTY_BRANCH = "009"

# الأعمدة زي ما هي في جدول البنك: الأرقام والتاريخ متخزنين نص في النظام القديم
COLUMNS = (
    "SBR NVARCHAR(10), SCLNT NVARCHAR(10), SNAME NVARCHAR(200),"
    " SADRS1 NVARCHAR(100), SADRS2 NVARCHAR(100), SADRS3 NVARCHAR(100),"
    " SADRS4 NVARCHAR(100), SDATE NVARCHAR(8),"
    " SNO1 NVARCHAR(10), SNO2 NVARCHAR(10), SNO3 NVARCHAR(10), SAMT NUMERIC"
)

INSERT = (
    "INSERT INTO [tbl_mudarabasukuk] (SBR, SCLNT, SNAME, SADRS1, SADRS2, SADRS3,"
    " SADRS4, SDATE, SNO1, SNO2, SNO3, SAMT)"
    " VALUES (:sbr, :sclnt, :sname, :a1, :a2, :a3, :a4, :sdate, :n1, :n2, :n3, :amt)"
)

CLIENT = "000010"
CLIENT_NAME = "محمد أحمد علي"
CLIENT_ROWS = [
    {"sbr": BRANCH, "sclnt": CLIENT, "sname": CLIENT_NAME, "a1": "١٢ شارع القصر العيني",
     "a2": "", "a3": "القاهرة", "a4": "", "sdate": "20260615",
     "n1": "2", "n2": "1", "n3": "0", "amt": 15000},
    {"sbr": BRANCH, "sclnt": CLIENT, "sname": CLIENT_NAME, "a1": "١٢ شارع القصر العيني",
     "a2": "", "a3": "القاهرة", "a4": "", "sdate": "20260103",
     "n1": "0", "n2": "3", "n3": "1", "amt": 130000},
    {"sbr": BRANCH, "sclnt": CLIENT, "sname": CLIENT_NAME, "a1": "١٢ شارع القصر العيني",
     "a2": "", "a3": "القاهرة", "a4": "", "sdate": "20251120",
     "n1": "5", "n2": "0", "n3": "0", "amt": 25000},
]

# نفس رقم العميل في فرع تاني: مايظهرش في نتايج فرع القاهرة
OTHER_BRANCH_ROW = {
    "sbr": OTHER_BRANCH, "sclnt": CLIENT, "sname": "عميل فرع تاني", "a1": "الجيزة",
    "a2": "", "a3": "", "a4": "", "sdate": "20260401",
    "n1": "9", "n2": "9", "n3": "9", "amt": 999999,
}

# ٢٤٥ سجل تانيين في نفس الفرع عشان الفرع يبقى ٢٤٨ سجل = ٣ صفحات
FILLER = [
    {
        "sbr": BRANCH,
        "sclnt": str(100000 + index),
        "sname": "عميل رقم %d" % index,
        "a1": "شارع %d" % index,
        "a2": "", "a3": "القاهرة", "a4": "",
        "sdate": "2026%02d%02d" % (1 + index % 12, 1 + index % 28),
        "n1": str(index % 5), "n2": str(index % 3), "n3": "0",
        "amt": 5000 * (index % 20),
    }
    for index in range(245)
]

TOTAL_BRANCH_ROWS = len(CLIENT_ROWS) + len(FILLER)


def bracket_table(value):
    """اقتباس المعرّف في SQLite (أقواس مربعة زي SQL Server، من غير dbo)."""
    return "[" + strip_qualified_name(value) + "]"


class FakeApp:
    branch_mapping = {BRANCH_NAME: (BRANCH, BRANCH_NAME)}

    def __init__(self, engine):
        self.engine = engine

    def _get_db_connection(self):
        return self.engine


class Dialogs:
    def __init__(self):
        self.messages = []

    def showinfo(self, title, message, *args, **kwargs):
        self.messages.append(("info", message))
        return "ok"

    def showwarning(self, title, message, *args, **kwargs):
        self.messages.append(("warning", message))
        return "ok"

    def showerror(self, title, message, *args, **kwargs):
        self.messages.append(("error", message))
        return "ok"


def labels_of(widget):
    """كل النصوص الظاهرة تحت ويدجت — بتمشي على الشجرة كلها."""
    found = []
    for child in widget.winfo_children():
        try:
            if child.__class__.__name__ == "CTkLabel":
                found.append(child.cget("text"))
        except Exception:
            pass
        found.extend(labels_of(child))
    return found


def pump(root, condition, timeout=10.0):
    """بيشغّل حلقة Tk الحقيقية لحد ما الشرط يتحقق (القراءة في خيط)."""
    deadline = time.time() + timeout

    def poll():
        try:
            done = bool(condition())
        except Exception:
            done = False
        if done or time.time() > deadline:
            root.quit()
            return
        root.after(20, poll)

    root.after(20, poll)
    root.mainloop()
    return condition()


def make_engine(tmp_path):
    engine = sa.create_engine(f"sqlite:///{tmp_path / 'mudarabasukuk.db'}")
    with engine.begin() as connection:
        connection.execute(text(f"CREATE TABLE [tbl_mudarabasukuk] ({COLUMNS})"))
        for row in CLIENT_ROWS + [OTHER_BRANCH_ROW] + FILLER:
            connection.execute(text(INSERT), row)
    return engine


@pytest.fixture()
def screen(tmp_path, monkeypatch):
    ui_display.require_display()
    monkeypatch.setattr(screen_queries, "safe_table", bracket_table)

    engine = make_engine(tmp_path)
    dialogs = Dialogs()
    monkeypatch.setattr(page_module, "messagebox", dialogs)

    root = None
    try:
        root = ctk.CTk()
        root.withdraw()
    except Exception as exc:  # noqa: BLE001
        if ui_display.is_display_error(exc):
            pytest.skip(f"مفيش Tcl/Tk صالح: {exc}")
        raise

    # مفيش pack: الشاشة بتتبني وتشتغل من غير ما تتحط في النافذة، فمفيش دورة
    # <Configure> بتلف على توزيع عروض الجدول. اللي بنختبره هنا هو البيانات
    # والأوضاع والترقيم، مش مقاسات البكسل.
    page = MudarabasukukPage(root, app=FakeApp(engine))
    root.update()
    yield SimpleNamespace(page=page, root=root, engine=engine, dialogs=dialogs)
    try:
        root.destroy()
    except Exception:
        pass


def search(screen, account=""):
    """بحث حقيقي: الفرع من القايمة، ورقم الحساب لو مكتوب."""
    page, root = screen.page, screen.root
    page.branch_combo.set(BRANCH_NAME)
    page.search_entry.delete(0, "end")
    if account:
        page.search_entry.insert(0, account)
    page.on_search()
    pump(root, lambda: page._busy is False and page._df is not None
         and (page._rows_total > 0 or page._df.empty))
    root.update()


def test_a_client_number_gives_one_client_detail(screen):
    search(screen, CLIENT)
    page = screen.page

    assert page._mode == "client"
    assert page._rows_total == len(CLIENT_ROWS)
    rows = page.client_table.rows
    assert len(rows) == len(CLIENT_ROWS)

    # الأحدث الأول، والاسم العربي زي ما هو (مش معكوس)
    assert [row["purchase_date"] for row in rows] == ["2026-06-15", "2026-01-03", "2025-11-20"]
    assert page._client_name == CLIENT_NAME
    # الأرقام اللي متخزنة نص بتتعرض أرقام
    assert rows[0]["count_5k"] == 2
    assert rows[1]["count_100k"] == 1
    assert rows[0]["amount"] == 15000
    # إجماليات العميل من السيرفر: ١٥ ألف + ١٣٠ ألف + ٢٥ ألف
    assert page._totals["amount_total"] == pytest.approx(170000)
    assert page._totals["count_5k"] == pytest.approx(7)
    assert page._totals["client_count"] == 1
    # العنوان مجمّع من مقاطعه
    assert page._client_address == "١٢ شارع القصر العيني · القاهرة"
    # رقم الحساب اللي اتدوّر عليه ظاهر في تفاصيل العميل
    texts = labels_of(page.results_scroll)
    assert "رقم الحساب" in texts
    assert CLIENT in texts
    # عناوين الفئات زي ما هي، من غير أي كلمة زيادة
    for label in ("فئة ٥ الاف", "فئة ١٠ الاف", "فئة ١٠٠ الف"):
        assert label in texts
    # مفيش سجل من الفرع التاني ولا من عميل تاني
    assert all(row["amount"] != 999999 for row in rows)


def test_branch_only_gives_everyone_in_the_branch_in_pages(screen):
    search(screen, "")
    page = screen.page

    assert page._mode == "branch"
    assert page._rows_total == TOTAL_BRANCH_ROWS
    assert page._pages == 3
    assert len(page.branch_table.rows) == screen_queries.MUDARABASUKUK_PAGE_SIZE
    assert page._totals["client_count"] == len(FILLER) + 1

    first_page = page.branch_table.rows
    assert first_page[0]["name"]  # الاسم موجود في جدول الفرع
    # رقم الحساب عمود في جدول الفرع، ونفس القيمة اللي بنفلتر بيها
    assert all(row["account"] for row in first_page)
    assert CLIENT in {row["account"] for row in first_page}
    assert all(row["amount"] != 999999 for row in first_page)

    page._go_page(1)
    pump(screen.root, lambda: page._busy is False and page._page == 1)
    screen.root.update()
    second_page = page.branch_table.rows
    assert len(second_page) == screen_queries.MUDARABASUKUK_PAGE_SIZE
    assert not {row["name"] for row in first_page} & {row["name"] for row in second_page}

    page._go_page(2)
    pump(screen.root, lambda: page._busy is False and page._page == 2)
    screen.root.update()
    assert len(page.branch_table.rows) == TOTAL_BRANCH_ROWS - 2 * screen_queries.MUDARABASUKUK_PAGE_SIZE
    assert page._pager_text() == "صفحة 3 من 3"


def test_the_client_number_is_filtered_by_branch_too(screen):
    """نفس رقم العميل في فرع تاني: البحث في فرع القاهرة مايجيبش سجله."""
    screen.page.app.branch_mapping = {
        BRANCH_NAME: (BRANCH, BRANCH_NAME),
        "فرع الجيزة": (OTHER_BRANCH, "فرع الجيزة"),
    }
    search(screen, CLIENT)
    assert screen.page._rows_total == len(CLIENT_ROWS)

    page = screen.page
    page.branch_combo.set("فرع الجيزة")
    page.search_entry.delete(0, "end")
    page.search_entry.insert(0, CLIENT)
    page.on_search()
    pump(screen.root, lambda: page._busy is False and page._df is not None
         and not page._df.empty and page._branch_code == OTHER_BRANCH)
    screen.root.update()

    assert page._rows_total == 1
    assert page.client_table.rows[0]["amount"] == 999999
    assert page._client_name == "عميل فرع تاني"


def test_a_branch_with_no_rows_says_so(screen):
    screen.page.app.branch_mapping = {BRANCH_NAME: (EMPTY_BRANCH, BRANCH_NAME)}
    search(screen, "")
    page = screen.page

    assert page._df.empty
    assert page._rows_total == 0
    assert page._pages == 1
    assert page.EMPTY_MESSAGE in labels_of(page.results_scroll)
