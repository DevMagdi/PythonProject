# -*- coding: utf-8 -*-
"""
شاشة «تسجيل شركات الأوراق المالية»: زرارين، فورم إضافة، وفورم تعديل.

الشاشة الحقيقية على نافذة Tk حقيقية، وقاعدة البيانات **حقيقية** (SQLite) بنفس
أعمدة الجدول ونفس نص الاستعلامات — مفيش قارئ وهمي ولا صفوف مزيّفة. اللي بيتثبت:

- الشاشة بتفتح على زرارين بالنص اللي محمد قاله، ومفيش حقل بحث في وشها.
- الإضافة بتكتب سجل واحد في الجدول بالقيم اللي اتكتبت (بما فيها العشريات).
- نفس السجل (نفس الكود والاسم والكوبون وتاريخ السعر) بيترفض، والفورم بيفضل
  مفتوح والبيانات اللي فيه ما بتضيعش، ومفيش صف بيتكتب.
- نفس الكود باسم أو كوبون مختلف مسموح — الشركة الواحدة ليها أكتر من سجل.
- مبلغ فيه حروف أو أكتر من أربع أرقام عشرية بيوقف الحفظ قبل أي كتابة.
- التعديل بيحمّل **آخر سجل** للشركة (الأحدث في تاريخ السعر) ويعدّل هو بس.
- كود مش مسجل بيقول «مفيش شركة» ومابيفتحش فورم.
- سجل اتشال من الداتابيز بعد ما الشاشة قرأته بيترفض تعديله (مفيش صف بيتطابق).

اللي مش بيثبت: شكل الواجهة على ويندوز، وسلوك SQL Server نفسه (ده في
``tests/test_brokerage_companies_sqlserver.py``).
"""
import decimal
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

# SQLite مابيعرفش يربط Decimal زي pyodbc — بنحوّله لرقم في الاختبار بس.
sqlite3.register_adapter(decimal.Decimal, lambda value: float(value))

ADD_LABEL = "إضافة شركة جديدة"
EDIT_LABEL = "تعديل بيانات شركة أوراق مالية موجودة"

# نفس أعمدة الجدول الحقيقي بالترتيب اللي الشاشة بتقراه بيه
CREATE_TABLE = (
    "CREATE TABLE [tbl_brokerageCompanies] ("
    " ccom TEXT NULL, cname TEXT NULL,"
    " CAMT1D NUMERIC NULL, CAMT1P NUMERIC NULL, CAMT2D NUMERIC NULL, CAMT2P NUMERIC NULL,"
    " CDAT TEXT NULL, CNO TEXT NULL, CDATL TEXT NULL, CAMT NUMERIC NULL)"
)

SEED = [
    ("001001", "شركة النيل للأوراق المالية", 10, 480, 12.5, 600, "20261101", "1", "20261001", 7.25),
    ("001001", "شركة النيل للأوراق المالية", 10, 480, 13.75, 660, "20261215", "3", "20261201", 8.1),
    ("001001", "النيل للسمسرة", 5, 240, 6.25, 300, "20261202", "1", "20261102", 3.5),
    ("2002", "شركة تانية خالص", 1, 48, 1, 48, "20261204", "9", "20261104", 0.5),
]

INSERT_SEED = (
    "INSERT INTO [tbl_brokerageCompanies]"
    " (ccom, cname, CAMT1D, CAMT1P, CAMT2D, CAMT2P, CDAT, CNO, CDATL, CAMT)"
    " VALUES (:ccom, :cname, :c1d, :c1p, :c2d, :c2p, :cdat, :cno, :cdatl, :camt)"
)

SELECT_ALL = (
    "SELECT ccom, cname, CAMT1D, CAMT1P, CAMT2D, CAMT2P, CDAT, CNO, CDATL, CAMT"
    " FROM [tbl_brokerageCompanies] ORDER BY cname, CNO, CDAT"
)


def bracket_table(value):
    """اقتباس المعرّف في SQLite (بأقواس مربعة زي SQL Server، من غير dbo)."""
    return "[" + strip_qualified_name(value) + "]"


class FakeApp:
    """نفس العقد اللي الشاشة بتستخدمه: محرك قاعدة البيانات بس."""

    branch_mapping = {}

    def __init__(self, engine):
        self.engine = engine

    def _get_db_connection(self):
        return self.engine


class Dialogs:
    """بديل messagebox: بيسجّل الرسائل بدل ما يفتح نوافذ مودال في الاختبار."""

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
        except Exception:  # الفورم اتقفل في نص الانتظار
            done = False
        if done or time.time() > deadline:
            root.quit()
            return
        root.after(20, poll)

    root.after(20, poll)
    root.mainloop()
    return condition()


@pytest.fixture()
def screen(tmp_path, monkeypatch):
    """شاشة حقيقية + قاعدة SQLite حقيقية بنفس الجدول."""
    ui_display.require_display()
    monkeypatch.setattr(screen_queries, "safe_table", bracket_table)

    engine = sa.create_engine(f"sqlite:///{tmp_path / 'brokerage.db'}")
    with engine.begin() as connection:
        connection.execute(text(CREATE_TABLE))
        for row in SEED:
            connection.execute(text(INSERT_SEED), {
                "ccom": row[0], "cname": row[1], "c1d": row[2], "c1p": row[3],
                "c2d": row[4], "c2p": row[5], "cdat": row[6], "cno": row[7],
                "cdatl": row[8], "camt": row[9],
            })

    dialogs = Dialogs()
    monkeypatch.setattr(page_module, "messagebox", dialogs)

    root = None
    try:
        root = ctk.CTk()
        root.withdraw()
    except Exception as exc:  # noqa: BLE001 - بيئة من غير Tcl صالح
        if ui_display.is_display_error(exc):
            pytest.skip(f"مفيش Tcl/Tk صالح: {exc}")
        raise

    page = BrokerageCompaniesPage(root, app=FakeApp(engine))
    root.update()
    yield SimpleNamespace(page=page, root=root, engine=engine, dialogs=dialogs)
    try:
        root.destroy()
    except Exception:
        pass


def read_rows(engine):
    with engine.connect() as connection:
        return [dict(row) for row in connection.execute(text(SELECT_ALL)).mappings()]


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
# 🏠 الشاشة الأولى: زرارين
# =========================================================
def test_the_screen_opens_on_the_two_buttons_he_asked_for(screen):
    assert screen.page.add_button.cget("text") == ADD_LABEL
    assert screen.page.edit_button.cget("text") == EDIT_LABEL


def test_the_landing_screen_has_no_search_field(screen):
    """الشاشة بتبدأ بالزرارين، مش بحقل بحث زي شاشات الاستعلام."""
    assert not hasattr(screen.page, "search_entry")
    assert not hasattr(screen.page, "btn_search")


# =========================================================
# ➕ الإضافة
# =========================================================
def test_the_add_form_has_the_ten_fields_he_listed(screen):
    screen.page.add_button.invoke()
    screen.root.update()

    form = screen.page.form
    assert form is not None
    assert list(form.entries) == [
        "company_name", "company_code", "nominal_usd", "nominal_egp",
        "market_usd", "market_egp", "price_date", "coupon_no",
        "last_coupon_date", "coupon_net",
    ]


def test_saving_a_new_company_writes_exactly_one_row(screen):
    page = screen.page
    page.add_button.invoke()
    screen.root.update()
    form = page.form
    fill(form, NEW_COMPANY)
    form._save()

    assert pump(screen.root, lambda: page.form is None), "الفورم ماتقفلش بعد الحفظ"
    rows = [row for row in read_rows(screen.engine) if row["ccom"] == "3003"]
    assert len(rows) == 1
    saved = rows[0]
    assert saved["cname"] == "شركة الأمل للأوراق المالية"
    assert float(saved["CAMT1D"]) == 10.25
    assert float(saved["CAMT2P"]) == 552
    assert saved["CDAT"] == "20261228"
    assert saved["CNO"] == "4"
    assert saved["CDATL"] == "20261201"
    assert float(saved["CAMT"]) == 7.75
    assert screen.dialogs.messages[-1][0] == "info"


def test_the_same_record_twice_is_refused_and_nothing_is_written(screen):
    page = screen.page
    page.add_button.invoke()
    screen.root.update()
    fill(page.form, NEW_COMPANY)
    page.form._save()
    assert pump(screen.root, lambda: page.form is None)

    page.add_button.invoke()
    screen.root.update()
    fill(page.form, dict(NEW_COMPANY, company_code="003003"))
    page.form._save()
    assert pump(screen.root,
                lambda: page.form is not None
                and "مسجل بالفعل" in page.form.message_label.cget("text")), \
        "الفورم ماقالش إن السجل مكرر"

    assert len([row for row in read_rows(screen.engine) if row["ccom"].lstrip("0") == "3003"]) == 1
    assert "مسجل بالفعل" in page.form.message_label.cget("text")


def test_the_same_code_with_another_coupon_is_allowed(screen):
    """
    الكود لوحده مش مفتاح: الشركة ليها أكتر من سجل بكوابين وتواريخ مختلفة.
    """
    page = screen.page
    page.add_button.invoke()
    screen.root.update()
    fill(page.form, NEW_COMPANY)
    page.form._save()
    assert pump(screen.root, lambda: page.form is None)

    page.add_button.invoke()
    screen.root.update()
    fill(page.form, dict(NEW_COMPANY, coupon_no="5", price_date="20270110"))
    page.form._save()
    assert pump(screen.root, lambda: page.form is None)

    assert len([row for row in read_rows(screen.engine) if row["ccom"] == "3003"]) == 2


# =========================================================
# 🔢 التحقق من العشريات
# =========================================================
def test_letters_in_an_amount_block_the_save(screen):
    page = screen.page
    page.add_button.invoke()
    screen.root.update()
    fill(page.form, dict(NEW_COMPANY, nominal_usd="abc"))
    page.form._save()
    screen.root.update()

    assert page.form is not None
    assert "لازم رقم" in page.form.error_labels["nominal_usd"].cget("text")
    assert not [row for row in read_rows(screen.engine) if row["ccom"] == "3003"]


def test_more_than_four_decimals_block_the_save(screen):
    page = screen.page
    page.add_button.invoke()
    screen.root.update()
    fill(page.form, dict(NEW_COMPANY, market_egp="12.123456"))
    page.form._save()
    screen.root.update()

    assert page.form is not None
    assert "لازم رقم" in page.form.error_labels["market_egp"].cget("text")
    assert not [row for row in read_rows(screen.engine) if row["ccom"] == "3003"]


def test_the_name_and_the_code_are_required(screen):
    page = screen.page
    page.add_button.invoke()
    screen.root.update()
    fill(page.form, {"company_name": "", "company_code": ""})
    page.form._save()
    screen.root.update()

    assert "اكتب اسم الشركة" in page.form.error_labels["company_name"].cget("text")
    assert "اكتب كود الشركة" in page.form.error_labels["company_code"].cget("text")


# =========================================================
# ✏️ التعديل
# =========================================================
def test_editing_loads_the_latest_record_of_the_company(screen):
    page = screen.page
    page.edit_button.invoke()
    screen.root.update()
    page.lookup.code_entry.insert(0, "1001")
    page.lookup.submit()

    assert pump(screen.root, lambda: page.form is not None), "فورم التعديل ماتفتحش"
    values = page.form.raw_values()
    # آخر سجل لـ1001 هو 20261215 (كوبون 3)، مش 20261101 ولا 20261202
    assert values["price_date"] == "20261215"
    assert values["coupon_no"] == "3"
    assert values["market_usd"] == "13.75"
    assert values["company_name"] == "شركة النيل للأوراق المالية"
    assert values["company_code"] == "001001"


def test_editing_saves_only_the_loaded_record(screen):
    page = screen.page
    page.edit_button.invoke()
    screen.root.update()
    page.lookup.code_entry.insert(0, "1001")
    page.lookup.submit()
    assert pump(screen.root, lambda: page.form is not None)

    fill(page.form, {"market_usd": "14.5", "coupon_net": "8.75"})
    page.form._save()
    assert pump(screen.root, lambda: page.form is None), "الفورم ماتقفلش بعد الحفظ"

    rows = read_rows(screen.engine)
    company = [row for row in rows if row["ccom"] == "001001"]
    assert len(company) == 3, "التعديل زوّد أو قلّل صفوف الشركة"
    edited = [row for row in company if row["CNO"] == "3"][0]
    assert float(edited["CAMT2D"]) == 14.5
    assert float(edited["CAMT"]) == 8.75
    other = [row for row in company if row["CNO"] == "1" and row["CDAT"] == "20261101"][0]
    assert float(other["CAMT2D"]) == 12.5


def test_an_unknown_code_says_so_and_opens_no_form(screen):
    page = screen.page
    page.edit_button.invoke()
    screen.root.update()
    page.lookup.code_entry.insert(0, "999999")
    page.lookup.submit()

    assert pump(screen.root, lambda: "مفيش" in page.lookup.status_label.cget("text"))
    assert "مفيش شركة مسجلة" in page.lookup.status_label.cget("text")
    assert page.form is None


def test_an_empty_code_is_refused_before_any_query(screen):
    page = screen.page
    page.edit_button.invoke()
    screen.root.update()
    page.lookup.submit()
    screen.root.update()

    assert "اكتب كود الشركة" in page.lookup.status_label.cget("text")


def test_a_record_deleted_after_the_lookup_is_not_updated(screen):
    """حد مسح السجل بعد ما الشاشة قرأته: مفيش صف بيتطابق، فمفيش تعديل."""
    page = screen.page
    page.edit_button.invoke()
    screen.root.update()
    page.lookup.code_entry.insert(0, "2002")
    page.lookup.submit()
    assert pump(screen.root, lambda: page.form is not None)

    with screen.engine.begin() as connection:
        connection.execute(text("DELETE FROM [tbl_brokerageCompanies] WHERE ccom = '2002'"))

    page.form._save()
    assert pump(screen.root,
                lambda: page.form is not None
                and "مفيش سجل مطابق" in page.form.message_label.cget("text")), \
        "التعديل على سجل مش موجود مرفضش"
    assert not [row for row in read_rows(screen.engine) if row["ccom"] == "2002"]


def test_two_identical_rows_are_never_both_updated(screen):
    """
    صفين متطابقين تمامًا: التعديل بيلاقي اتنين، فلازم يترجع كله ومايتعدلش
    ولا واحد — مش يتكتبوا الاتنين وبعدين يقول «مفيش حاجة اتعدلت».
    """
    page = screen.page
    duplicated = {
        "ccom": "5005", "cname": "شركة مكررة", "c1d": 3, "c1p": 144,
        "c2d": 3.5, "c2p": 168, "cdat": "20261201", "cno": "7",
        "cdatl": "20261101", "camt": 2.5,
    }
    with screen.engine.begin() as connection:
        connection.execute(text(INSERT_SEED), duplicated)
        connection.execute(text(INSERT_SEED), duplicated)

    page.edit_button.invoke()
    screen.root.update()
    page.lookup.code_entry.insert(0, "5005")
    page.lookup.submit()
    assert pump(screen.root, lambda: page.form is not None)

    fill(page.form, {"market_usd": "99"})
    page.form._save()
    assert pump(screen.root,
                lambda: page.form is not None
                and "2 سجل" in page.form.message_label.cget("text")), \
        "التعديل على صفين متطابقين مرفضش"

    rows = [row for row in read_rows(screen.engine) if row["ccom"] == "5005"]
    assert len(rows) == 2
    assert all(float(row["CAMT2D"]) == 3.5 for row in rows), "الصفين اتعدلوا!"


# =========================================================
# 🔢 rowcount كاذب (ODBC مع trigger أو NOCOUNT بيرجّع -1)
# =========================================================
class _LyingResult:
    """نتيجة بتقول rowcount = -1 دايمًا، والباقي شغال زي الحقيقي."""

    rowcount = -1

    def __init__(self, inner):
        self._inner = inner

    def scalar(self):
        return self._inner.scalar()

    def mappings(self):
        return self._inner.mappings()


class _LyingConnection:
    def __init__(self, inner):
        self._inner = inner

    def __enter__(self):
        self._inner.__enter__()
        return self

    def __exit__(self, *args):
        return self._inner.__exit__(*args)

    def begin(self):
        return self._inner.begin()

    def close(self):
        return self._inner.close()

    def exec_driver_sql(self, statement, *args, **kwargs):
        return self._inner.exec_driver_sql(statement, *args, **kwargs)

    def execute(self, statement, params=None):
        return _LyingResult(self._inner.execute(statement, params))


class _LyingEngine:
    """محرك بيلف محرك حقيقي وبيرجّع -1 في كل rowcount."""

    def __init__(self, engine):
        self._engine = engine
        self.dialect = engine.dialect

    def connect(self):
        return _LyingConnection(self._engine.connect())


def test_a_lying_rowcount_cannot_fake_a_successful_insert(screen):
    """الحفظ مايعتمدش على rowcount خالص: الإضافة بتتأكد من عدد السجلات قبل وبعد."""
    page = screen.page
    page.app.engine = _LyingEngine(screen.engine)

    page.add_button.invoke()
    screen.root.update()
    fill(page.form, NEW_COMPANY)
    page.form._save()
    assert pump(screen.root, lambda: page.form is None), "الإضافة ماحصلتش مع rowcount -1"
    assert len([row for row in read_rows(screen.engine) if row["ccom"] == "3003"]) == 1

    page.add_button.invoke()
    screen.root.update()
    fill(page.form, NEW_COMPANY)
    page.form._save()
    assert pump(screen.root,
                lambda: page.form is not None
                and "مسجل بالفعل" in page.form.message_label.cget("text")), \
        "التكرار مرفضش مع rowcount -1"
    assert len([row for row in read_rows(screen.engine) if row["ccom"] == "3003"]) == 1


def test_a_lying_rowcount_cannot_fake_a_two_row_update(screen):
    page = screen.page
    page.app.engine = _LyingEngine(screen.engine)

    duplicated = {
        "ccom": "5005", "cname": "شركة مكررة", "c1d": 3, "c1p": 144,
        "c2d": 3.5, "c2p": 168, "cdat": "20261201", "cno": "7",
        "cdatl": "20261101", "camt": 2.5,
    }
    with screen.engine.begin() as connection:
        connection.execute(text(INSERT_SEED), duplicated)
        connection.execute(text(INSERT_SEED), duplicated)

    page.edit_button.invoke()
    screen.root.update()
    page.lookup.code_entry.insert(0, "5005")
    page.lookup.submit()
    assert pump(screen.root, lambda: page.form is not None)

    fill(page.form, {"market_usd": "99"})
    page.form._save()
    assert pump(screen.root,
                lambda: page.form is not None
                and "2 سجل" in page.form.message_label.cget("text")), \
        "الصفين المتطابقين اتعدلوا مع rowcount -1"

    rows = [row for row in read_rows(screen.engine) if row["ccom"] == "5005"]
    assert all(float(row["CAMT2D"]) == 3.5 for row in rows), "الصفين اتعدلوا!"
