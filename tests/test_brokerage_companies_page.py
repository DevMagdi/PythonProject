# -*- coding: utf-8 -*-
"""
شاشة «تسجيل شركات الأوراق المالية»: جدولان — قراءة الشركات، وكتابة السجلات.

الشاشة الحقيقية على نافذة Tk حقيقية، وقاعدة البيانات **حقيقية** (SQLite) بنفس
الجداول والأعمدة ونفس نص الاستعلامات — مفيش قارئ وهمي ولا صفوف مزيّفة.

اللي بيتثبت:
- الشاشة بتفتح على زرارين بالنص اللي محمد قاله، ومفيش حقل بحث في وشها.
- الإضافة بتكتب صف جديد في ``tbl_Savedcompaniesbrokerage`` بتاريخ ووقت الحركة.
- الإضافة لكود موجود في ``Tbl_companiesBrokerage`` مش خطأ: بتتسجل برضه،
  والاسم بيتجاب من جدول الشركات.
- التعديل بيحمّل **أحدث** سجل للكود من ``Tbl_companiesBrokerage`` (بـCDATE ثم
  CTIM)، والحفظ **بيضيف صف جديد** في نفس الجدول — مفيش UPDATE ولا DELETE.
- عمود ناقص في الجدول بيطلع رسالة عربية واضحة قبل أي كتابة.
- مبلغ فيه حروف أو أكتر من أربع أرقام عشرية بيوقف الحفظ قبل أي كتابة.

اللي مش بيثبت: شكل الواجهة على ويندوز، وسلوك SQL Server نفسه (ده في
``tests/test_brokerage_companies_sqlserver.py``).
"""
import decimal
import datetime
import os
import sqlite3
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
import gui.pages.brokerage_companies as page_module  # noqa: E402
from gui.pages.brokerage_companies import BrokerageCompaniesPage  # noqa: E402
from utils import strip_qualified_name  # noqa: E402

sqlite3.register_adapter(decimal.Decimal, lambda value: float(value))

ADD_LABEL = "إضافة شركة جديدة"
EDIT_LABEL = "تعديل بيانات شركة أوراق مالية موجودة"

COLUMNS = (
    "CCOM TEXT, CDATE TEXT, CTIM TEXT, CNAME TEXT,"
    " CAMT1D NUMERIC, CAMT1P NUMERIC, CAMT2D NUMERIC, CAMT2P NUMERIC,"
    " CDAT TEXT, CNO TEXT, CDATL TEXT, CAMT NUMERIC, CMCOD TEXT"
)

CREATE_COMPANIES = f"CREATE TABLE [Tbl_companiesBrokerage] ({COLUMNS})"
CREATE_SAVED = f"CREATE TABLE [tbl_Savedcompaniesbrokerage] ({COLUMNS})"

INSERT_ROW = (
    "INSERT INTO [{table}] (CCOM, CDATE, CTIM, CNAME, CAMT1D, CAMT1P, CAMT2D, CAMT2P,"
    " CDAT, CNO, CDATL, CAMT, CMCOD)"
    " VALUES (:ccom, :cdate, :ctim, :cname, :c1d, :c1p, :c2d, :c2p, :cdat, :cno,"
    " :cdatl, :camt, :cmcod)"
)

SELECT_ROWS = (
    "SELECT CCOM, CDATE, CTIM, CNAME, CAMT1D, CAMT1P, CAMT2D, CAMT2P, CDAT, CNO,"
    " CDATL, CAMT, CMCOD FROM [{table}] ORDER BY CDATE, CTIM"
)

# شركة 1001 ليها سجلين في جدول الشركات — الأحدث هو 20261215/101500
COMPANY_ROWS = [
    {"ccom": "001001", "cdate": "20261101", "ctim": "090000", "cname": "شركة النيل للأوراق المالية",
     "c1d": 10, "c1p": 480, "c2d": 12.5, "c2p": 600, "cdat": "20261101", "cno": "1",
     "cdatl": "20261001", "camt": 7.25, "cmcod": "e01"},
    {"ccom": "001001", "cdate": "20261215", "ctim": "101500", "cname": "شركة النيل للأوراق المالية",
     "c1d": 10, "c1p": 480, "c2d": 13.75, "c2p": 660, "cdat": "20261215", "cno": "3",
     "cdatl": "20261201", "camt": 8.1, "cmcod": "e01"},
]


def bracket_table(value):
    """اقتباس المعرّف في SQLite (أقواس مربعة زي SQL Server، من غير dbo)."""
    return "[" + strip_qualified_name(value) + "]"


class FakeApp:
    branch_mapping = {}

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


def pump(root, condition, timeout=8.0):
    """بيشغّل حلقة Tk الحقيقية لحد ما الشرط يتحقق (شغل الداتابيز في خيط)."""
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


def make_engine(tmp_path, saved_columns=COLUMNS, with_companies=True):
    engine = sa.create_engine(f"sqlite:///{tmp_path / 'brokerage.db'}")
    with engine.begin() as connection:
        if with_companies:
            connection.execute(text(CREATE_COMPANIES))
            for row in COMPANY_ROWS:
                connection.execute(
                    text(INSERT_ROW.format(table="Tbl_companiesBrokerage")), row)
        connection.execute(text(f"CREATE TABLE [tbl_Savedcompaniesbrokerage] ({saved_columns})"))
    return engine


def read_rows(engine, table):
    with engine.connect() as connection:
        return [dict(row) for row in connection.execute(
            text(SELECT_ROWS.format(table=table))).mappings()]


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

    page = BrokerageCompaniesPage(root, app=FakeApp(engine))
    root.update()
    yield SimpleNamespace(page=page, root=root, engine=engine, dialogs=dialogs,
                          tmp_path=tmp_path)
    try:
        root.destroy()
    except Exception:
        pass


def fill(form, values):
    for field, value in values.items():
        entry = form.entries[field]
        entry.delete(0, "end")
        if value is not None:
            entry.insert(0, value)


NEW_COMPANY = {
    "company_name": "شركة الأمل للأوراق المالية",
    "company_code": "3003",
    "nominal_usd": "10.25",
    "nominal_egp": "492.00",
    "market_usd": "11.5",
    "market_egp": "552",
    "price_date": "2026-12-28",
    "coupon_no": "4",
    "last_coupon_date": "20261201",
    "coupon_net": "7.75",
}


# =========================================================
# 🏠 الشاشة الأولى
# =========================================================
def test_the_screen_opens_on_the_two_buttons_he_asked_for(screen):
    assert screen.page.add_button.cget("text") == ADD_LABEL
    assert screen.page.edit_button.cget("text") == EDIT_LABEL
    assert not hasattr(screen.page, "search_entry")


def test_the_add_form_has_the_ten_fields_he_listed(screen):
    screen.page.add_button.invoke()
    screen.root.update()
    assert list(screen.page.form.entries) == [
        "company_name", "company_code", "nominal_usd", "nominal_egp",
        "market_usd", "market_egp", "price_date", "coupon_no",
        "last_coupon_date", "coupon_net",
    ]


# =========================================================
# ➕ الإضافة
# =========================================================
def test_adding_a_company_writes_a_new_row_in_the_saved_table(screen):
    page = screen.page
    page.add_button.invoke()
    screen.root.update()
    fill(page.form, NEW_COMPANY)
    page.form._save()

    assert pump(screen.root, lambda: page.form is None), "الفورم ماتقفلش بعد الحفظ"
    rows = read_rows(screen.engine, "tbl_Savedcompaniesbrokerage")
    assert len(rows) == 1
    saved = rows[0]
    assert saved["CCOM"] == "3003"
    assert saved["CNAME"] == "شركة الأمل للأوراق المالية"
    assert float(saved["CAMT1D"]) == 10.25
    assert saved["CDAT"] == "20261228"
    assert saved["CNO"] == "4"
    assert len(str(saved["CDATE"])) == 8 and len(str(saved["CTIM"])) == 6, saved
    assert saved["CMCOD"], "كود الموظف ماتسجلش"
    assert screen.dialogs.messages[-1][0] == "info"


def test_saving_the_same_company_twice_in_the_same_day_works(screen, monkeypatch):
    """
    كلام محمد: ممنوع نفس الشركة تتعدل مرتين في نفس اليوم. يعني الحفظ التاني
    **لازم ينجح** كسجل جديد — قبل التعديل كان بيتقري بعدد الصفوف بالكود
    والتاريخ **والوقت**، فالعدد بيبقا ٢ والشاشة كانت بتقول إن الحفظ فشل.

    الوقت مثبت عشان الحالتين يبقوا في نفس الثانية بالظبط (أصعب حالة).
    """

    class FixedDatetime(datetime.datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 29, 16, 5, 9)

    monkeypatch.setattr(page_module, "datetime",
                        SimpleNamespace(datetime=FixedDatetime))

    page = screen.page
    for attempt in (1, 2):
        page.add_button.invoke()
        screen.root.update()
        fill(page.form, dict(NEW_COMPANY, company_code="5005"))
        page.form._save()
        assert pump(screen.root, lambda: page.form is None), \
            f"الحفظ رقم {attempt} فشل"
        assert screen.dialogs.messages[-1][0] == "info", \
            f"الحفظ رقم {attempt}: {screen.dialogs.messages[-1]}"

    rows = read_rows(screen.engine, "tbl_Savedcompaniesbrokerage")
    assert len(rows) == 2, "الحفظ التاني ماضافش سجل جديد"
    assert [row["CCOM"] for row in rows] == ["5005", "5005"]
    assert all(row["CDATE"] == "20261229" for row in rows)
    assert all(row["CTIM"] == "160509" for row in rows)


def test_adding_a_company_that_already_exists_writes_nothing(screen):
    """
    كلامه: «لو مش موجودة هنضيف ريكورد جديد». يعني الكود الموجود مابيتكتبش
    تاني، والشاشة بترشد الموظف لزرار التعديل.
    """
    page = screen.page
    page.add_button.invoke()
    screen.root.update()
    fill(page.form, dict(NEW_COMPANY, company_code="1001",
                         company_name="شركة النيل للأوراق المالية"))
    page.form._save()

    assert pump(screen.root,
                lambda: page.form is not None
                and "مسجلة بالفعل" in page.form.message_label.cget("text")), \
        "الإضافة لكود موجود مرفضتش"
    assert "تعديل بيانات شركة أوراق مالية موجودة" in page.form.message_label.cget("text")
    assert read_rows(screen.engine, "tbl_Savedcompaniesbrokerage") == []


def test_the_code_check_brings_the_name_from_the_company_table(screen):
    page = screen.page
    page.add_button.invoke()
    screen.root.update()
    form = page.form
    form.entries["company_code"].insert(0, "1001")
    form._check_code()

    assert pump(screen.root, lambda: "مسجلة في جدول الشركات" in form.code_status_label.cget("text")), \
        form.code_status_label.cget("text")
    assert form.entries["company_name"].get() == "شركة النيل للأوراق المالية"


def test_an_unknown_code_is_reported_as_new(screen):
    page = screen.page
    page.add_button.invoke()
    screen.root.update()
    form = page.form
    form.entries["company_code"].insert(0, "777")
    form._check_code()

    assert pump(screen.root, lambda: "مش مسجلة" in form.code_status_label.cget("text")), \
        form.code_status_label.cget("text")


# =========================================================
# ✏️ التعديل: أحدث سجل، وحفظ سجل جديد
# =========================================================
def test_editing_loads_the_newest_record(screen):
    page = screen.page
    page.edit_button.invoke()
    screen.root.update()
    page.lookup.code_entry.insert(0, "1001")
    page.lookup.submit()

    assert pump(screen.root, lambda: page.form is not None), "فورم التعديل ماتفتحش"
    values = page.form.raw_values()
    assert values["market_usd"] == "13.75", values       # سجل 20261215 لا 20261101
    assert values["coupon_no"] == "3"
    assert values["company_code"] == "001001"
    assert "20261215" in page.form.note and "101500" in page.form.note, page.form.note


def test_editing_inserts_a_new_row_and_never_updates(screen):
    page = screen.page
    before = read_rows(screen.engine, "Tbl_companiesBrokerage")

    page.edit_button.invoke()
    screen.root.update()
    page.lookup.code_entry.insert(0, "1001")
    page.lookup.submit()
    assert pump(screen.root, lambda: page.form is not None)

    fill(page.form, {"market_usd": "14.5"})
    page.form._save()
    assert pump(screen.root, lambda: page.form is None), "الفورم ماتقفلش بعد الحفظ"

    after = read_rows(screen.engine, "Tbl_companiesBrokerage")
    assert len(after) == len(before) + 1, "التعديل ماضافش سجل جديد"
    newest = after[-1]
    assert float(newest["CAMT2D"]) == 14.5
    assert (newest["CDATE"], newest["CTIM"]) > (before[-1]["CDATE"], before[-1]["CTIM"])
    # السجلات القديمة زي ما هي — مفيش تعديل عليها
    assert [row["CAMT2D"] for row in after[:len(before)]] == [row["CAMT2D"] for row in before]


def test_the_screen_never_updates_or_deletes():
    """مفيش أي جملة تعديل أو حذف في الشاشة — الحفظ كله إضافة سجل جديد."""
    source = open(page_module.__file__, encoding="utf-8").read()
    assert "UPDATE {" not in source
    assert "UPDATE [" not in source
    assert "DELETE FROM" not in source


def test_an_unknown_code_opens_no_form(screen):
    page = screen.page
    page.edit_button.invoke()
    screen.root.update()
    page.lookup.code_entry.insert(0, "999999")
    page.lookup.submit()

    assert pump(screen.root, lambda: "مفيش" in page.lookup.status_label.cget("text"))
    assert page.form is None


# =========================================================
# 🧱 الأعمدة والتحقق
# =========================================================
def test_a_missing_column_is_reported_in_arabic_before_any_write(screen):
    """عمود ناقص في الجدول: رسالة واضحة بدل خطأ SQL، ومفيش صف بيتكتب."""
    page = screen.page
    broken_dir = screen.tmp_path / "broken"
    broken_dir.mkdir()
    broken = make_engine(broken_dir, saved_columns=COLUMNS.replace(", CMCOD TEXT", ""))
    page.app.engine = broken

    page.add_button.invoke()
    screen.root.update()
    fill(page.form, NEW_COMPANY)
    page.form._save()
    assert pump(screen.root,
                lambda: page.form is not None
                and "ناقص أعمدة" in page.form.message_label.cget("text")), \
        page.form.message_label.cget("text")
    assert "CMCOD" in page.form.message_label.cget("text")
    with broken.connect() as connection:
        written = connection.execute(
            text("SELECT COUNT(*) FROM [tbl_Savedcompaniesbrokerage]")).scalar()
    assert written == 0, "اتكتب صف رغم إن العمود ناقص"


def test_letters_in_an_amount_block_the_save(screen):
    page = screen.page
    page.add_button.invoke()
    screen.root.update()
    fill(page.form, dict(NEW_COMPANY, nominal_usd="abc"))
    page.form._save()
    screen.root.update()

    assert page.form is not None
    assert "لازم رقم" in page.form.error_labels["nominal_usd"].cget("text")
    assert read_rows(screen.engine, "tbl_Savedcompaniesbrokerage") == []


def test_more_than_four_decimals_block_the_save(screen):
    page = screen.page
    page.add_button.invoke()
    screen.root.update()
    fill(page.form, dict(NEW_COMPANY, market_egp="12.123456"))
    page.form._save()
    screen.root.update()

    assert page.form is not None
    assert "لازم رقم" in page.form.error_labels["market_egp"].cget("text")
    assert read_rows(screen.engine, "tbl_Savedcompaniesbrokerage") == []
