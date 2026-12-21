# -*- coding: utf-8 -*-
"""
اسم العميل وعنوانه فوق كشف الحساب: الشكل، المهلة، والكاش.

الباج الأول: عميل مالوش صفوف في BCLNT كان بيدخل على فرع احتياطي بيعمل
``df2.iloc[0]`` على نتيجة فاضية، فيطلع «single positional indexer is
out-of-bounds».
الباج التاني: استعلام البيانات الملغاة بـEBCLNT لوحده طلع
«[HY00] Query timeout expired» على العميل 19152.

الاختبارات دي بتقفل الاتنين: الشكل اللي بيتبعت للسيرفر (TOP 1، مفتاحين، من
غير DISTINCT ولا OR ولا دالة على العمود)، والمهلة بقت رسالة مش نافذة خطأ،
والكاش بيرجّع نفس البحث من غير قراءة تانية.
"""
import logging
import pathlib
import re

import pandas as pd
import pytest

import statement_balance

ROOT = pathlib.Path(__file__).resolve().parents[1]
TABLE = "[dbo].[Clients_Cairo]"

PRIMARY_COLS = ["Bname", "BADRS3", "BADRS4"]
CANCELLED_COLS = ["EBNAME", "EBADRS1", "EBADRS2", "EBADRS3", "EBADRS4"]
TIMEOUT_TEXT = ("('HY00', '[HY00][Microsoft][ODBC Driver 17 for SQL Server]"
                "Query timeout expired (0) (SQLExecDirectW)')")


@pytest.fixture(autouse=True)
def _clean_cache():
    statement_balance.clear_client_header_cache()
    yield
    statement_balance.clear_client_header_cache()


def _primary(*rows):
    return pd.DataFrame(list(rows), columns=PRIMARY_COLS)


def _cancelled(*rows):
    return pd.DataFrame(list(rows), columns=CANCELLED_COLS)


class FakeRead:
    """
    قارئ وهمي بيفرّق بين الاستعلامات من نص الـSQL، وبيسجّل كل نداء.

    ``lookup`` نتيجة جدول الأسماء الملغاة، و``lookup_ready`` هل الجدول فيه صفوف
    (الفحص اللي بيفرّق بين «لسه مااتحدثش» و«العميل مش ملغي»). الافتراضي: الجدول
    لسه مااتعملش، فالمسار القديم هو اللي بيشتغل — زي ما هو قبل الجدول.
    """

    def __init__(self, central=None, primary=None, cancelled=None,
                 lookup=None, lookup_ready=False):
        self.central = _primary() if central is None else central
        self.primary = _primary() if primary is None else primary
        self.cancelled = _cancelled() if cancelled is None else cancelled
        self.lookup = _cancelled() if lookup is None else lookup
        self.lookup_ready = lookup_ready
        self.calls = []

    def __call__(self, sql, params):
        self.calls.append((sql, dict(params)))
        if "TBL_CancelledClients" in sql:
            if "has_rows" in sql:
                if isinstance(self.lookup, str):
                    _value(self.lookup)
                return pd.DataFrame([[1]] if self.lookup_ready else [],
                                    columns=["has_rows"])
            return _value(self.lookup)
        if "TBL_client_name" in sql:
            return _value(self.central)
        if "WHERE BCLNT" in sql:
            return _value(self.primary)
        if "WHERE EBBR" in sql:
            return _value(self.cancelled)
        raise AssertionError(f"استعلام غير متوقع: {sql}")


def _value(value):
    if isinstance(value, str):
        if value == "timeout":
            raise RuntimeError(TIMEOUT_TEXT)
        if value == "boom":
            raise ValueError("اسم الجدول غلط")
        if value == "missing":
            # 208: الجدول لسه مااتعملش على سيرفر البنك
            raise RuntimeError("('42S02', \"[42S02] [Microsoft][ODBC Driver 17 for SQL Server]"
                               "[SQL Server]Invalid object name 'dbo.TBL_CancelledClients'.\")")
        if value == "denied":
            # 229: الجدول موجود وحساب التشغيل مالوش صلاحية عليه
            raise RuntimeError("('42000', \"[42000] [Microsoft][ODBC Driver 17 for SQL Server]"
                               "[SQL Server]The SELECT permission was denied on the object "
                               "'TBL_CancelledClients', database 'FIB', schema 'dbo'.\")")
    return value


# ---------------------------------------------------------------------------
# النص اللي بيتعرض
# ---------------------------------------------------------------------------
def test_zero_rows_in_both_queries_gives_the_no_data_message():
    assert statement_balance.client_header_text(_primary(), _cancelled()) == \
        statement_balance.NO_CLIENT_HEADER


def test_no_cancelled_frame_and_empty_primary_does_not_raise():
    assert statement_balance.client_header_text(_primary()) == statement_balance.NO_CLIENT_HEADER
    assert statement_balance.client_header_text(None, None) == statement_balance.NO_CLIENT_HEADER


def test_primary_row_shows_name_and_address():
    text = statement_balance.client_header_text(_primary(["أحمد", "شارع ١", "القاهرة"]))
    assert "أحمد" in text and "شارع ١" in text and "القاهرة" in text


def test_many_rows_use_the_first():
    frame = _primary(["أول", "ع١", "م١"], ["تاني", "ع٢", "م٢"], ["تالت", "ع٣", "م٣"])
    text = statement_balance.client_header_text(frame)
    assert "أول" in text and "تاني" not in text


def test_cancelled_row_shows_all_four_address_parts():
    frame = _cancelled(["سوميه عبد الستار السيد", "تحفظ المراسلات بالبنك", "", "شبرا", "القاهرة"])
    text = statement_balance.client_header_text(_primary(), frame)
    assert "سوميه" in text
    for part in ("تحفظ المراسلات بالبنك", "شبرا", "القاهرة"):
        assert part in text, part


def test_cancelled_address_is_not_filtered_or_validated():
    """عنوان جواه نص إداري بيتعرض زي ما هو، ومفيش تحقق على شكله."""
    frame = _cancelled(["اسم", "تحفظ المراسلات بالبنك", None, None, None])
    text = statement_balance.client_header_text(_primary(), frame)
    assert "تحفظ المراسلات بالبنك" in text


def test_the_name_is_cleaned_and_the_address_is_passed_through():
    """
    الاسم بيتعرض بقاعدة الأسماء المشتركة (arabic_names): المسافات الزيادة
    بتتشال، والرقم اللي في أول الاسم بيتشال، والاسم الملزوق بيتقسم صح.
    العنوان بيتعرض زي ما هو — مفيش فلتر ولا تحقق على محتواه.
    """
    frame = _cancelled(["   0سوميه عبد الستار   ", "  عنوان  ", None, None, None])
    text = statement_balance.client_header_text(_primary(), frame)
    assert "سوميه عبد الستار" in text
    assert "0سوميه" not in text
    assert "عنوان" in text


def test_a_glued_name_is_split_the_same_way_on_every_screen():
    """نفس الاسم الملزوق لازم يطلع صح في سطر الكشف زي الشاشات."""
    frame = _cancelled(["جلالسعد حسن شعبان", None, None, None, None])
    text = statement_balance.client_header_text(_primary(), frame)
    assert "جلال سعد حسن شعبان" in text
    assert "جل السعد" not in text


def test_null_values_render_as_empty_not_nan():
    for text in (
        statement_balance.client_header_text(_primary([None, None, None])),
        statement_balance.client_header_text(
            _primary(), _cancelled([None, float("nan"), None, None, None])),
    ):
        lowered = text.lower()
        assert "none" not in lowered, text
        assert "nan" not in lowered, text


def test_column_case_from_the_driver_does_not_lose_the_name():
    """بعض إصدارات الدرايفر بترجع أسماء الأعمدة كبيرة: الاسم مايضيعش."""
    frame = pd.DataFrame([["اسم", "ع", "م"]], columns=["BNAME", "BADRS3", "BADRS4"])
    assert "اسم" in statement_balance.client_header_text(frame)


# ---------------------------------------------------------------------------
# شكل الاستعلامات: ده اللي بيحدد السرعة على السيرفر
# ---------------------------------------------------------------------------
def test_the_cancelled_query_is_one_keyed_read_that_cannot_scan():
    sql = statement_balance.client_header_cancelled_query(TABLE)
    upper = sql.upper()
    assert "TOP 1" in upper
    assert "DISTINCT" not in upper
    assert " OR " not in upper
    assert "EBBR = :branch_no" in sql
    assert "EBCLNT = :client_no" in sql
    assert sql.index("EBBR = :branch_no") < sql.index("EBCLNT = :client_no"), \
        "ترتيب المفاتيح لازم يطابق ترتيب الفهرس: EBBR الأول"
    for function in ("CONVERT(", "CAST(", "RTRIM(", "LTRIM(", "ISNULL("):
        assert function not in upper, function


def test_the_primary_query_is_also_top_1_without_distinct():
    sql = statement_balance.client_header_primary_query(TABLE)
    upper = sql.upper()
    assert "TOP 1" in upper and "DISTINCT" not in upper
    assert "WHERE BCLNT = :client_no" in sql
    assert "Bname IS NOT NULL" in sql and "Bname <> ''" in sql


def test_the_queries_use_the_table_and_bound_parameters_only():
    for sql in (statement_balance.client_header_primary_query(TABLE),
                statement_balance.client_header_cancelled_query(TABLE)):
        assert TABLE in sql
        assert "19152" not in sql
    assert ":client_no" in statement_balance.client_header_primary_query(TABLE)
    assert ":branch_no" in statement_balance.client_header_cancelled_query(TABLE)


# ---------------------------------------------------------------------------
# المصفوفة على الاستعلامين الحقيقيين
# ---------------------------------------------------------------------------
def test_matrix_1_normal_account_reads_once_and_skips_the_cancelled_query():
    read = FakeRead(primary=_primary(["أحمد علي", "شارع النيل", "الجيزة"]),
                    cancelled=_cancelled(["SHOULD NOT SHOW", "", "", "", ""]))
    text = statement_balance.load_client_header(read, TABLE, 19152, "1")

    assert "أحمد علي" in text and "SHOULD NOT SHOW" not in text
    assert len(read.calls) == 2, "الملغاة اتقرأت من غير لزوم"
    assert "TBL_client_name" in read.calls[0][0]
    assert "TBL_client_name" not in read.calls[1][0]


def test_matrix_2_empty_primary_reads_the_cancelled_row_with_both_keys():
    read = FakeRead(primary=_primary(),
                    cancelled=_cancelled(["سوميه عبد الستار", "تحفظ المراسلات بالبنك", "", "شبرا", "القاهرة"]))
    text = statement_balance.load_client_header(read, TABLE, 19152, "1")

    assert "سوميه عبد الستار" in text
    assert statement_balance.NO_CLIENT_HEADER not in text
    # المركزي، جدول الفرع، جدول الملغاة (لسه فاضي)، الفحص بتاعه، الملغاة القديمة
    assert len(read.calls) == 5, [call[0].splitlines()[0] for call in read.calls]
    central_sql, branch_sql = read.calls[0][0], read.calls[1][0]
    assert "TBL_client_name" in central_sql
    assert "TBL_client_name" not in branch_sql and "WHERE BCLNT" in branch_sql
    assert "TBL_CancelledClients" in read.calls[2][0]
    old_cancelled_sql = read.calls[4][0]
    assert "WHERE EBBR" in old_cancelled_sql and "EBCLNT" in old_cancelled_sql
    assert read.calls[4][1] == {"client_no": 19152, "branch_no": "1"}


def test_matrix_3_both_empty_gives_the_message_and_no_exception():
    read = FakeRead()
    assert statement_balance.load_client_header(read, TABLE, 19152, "1") == \
        statement_balance.NO_CLIENT_HEADER
    assert len(read.calls) == 5


def test_matrix_4_without_a_branch_there_is_no_cancelled_query():
    """من غير رقم فرع: لا المركزي ولا الملغاة — قراءة واحدة على جدول الفرع."""
    read = FakeRead()
    assert statement_balance.load_client_header(read, TABLE, 19152) == \
        statement_balance.NO_CLIENT_HEADER
    assert len(read.calls) == 1, "من غير فرع: جدول الفرع بس"
    assert "TBL_client_name" not in read.calls[0][0], \
        "المركزي بيتقرأ بـBBR + BCLNT، فمن غير فرع مايتقراش"


def test_a_reader_returning_none_is_treated_as_empty():
    read = FakeRead(primary=None, cancelled=None)
    assert statement_balance.load_client_header(read, TABLE, 1, "1") == \
        statement_balance.NO_CLIENT_HEADER


# ---------------------------------------------------------------------------
# المهلة: رسالة، مش نافذة خطأ
# ---------------------------------------------------------------------------
def test_a_timeout_in_the_cancelled_query_shows_a_timeout_line_not_a_crash():
    read = FakeRead(primary=_primary(), cancelled="timeout")
    text = statement_balance.load_client_header(read, TABLE, 19152, "1")
    assert text == statement_balance.HEADER_TIMEOUT
    assert text != statement_balance.NO_CLIENT_HEADER, "المهلة مش «مفيش بيانات»"


def test_a_timeout_in_the_primary_still_tries_the_cancelled_query():
    read = FakeRead(primary="timeout",
                    cancelled=_cancelled(["اسم ملغى", "", "", "", ""]))
    text = statement_balance.load_client_header(read, TABLE, 19152, "1")
    assert "اسم ملغى" in text


def test_two_timeouts_give_the_timeout_line():
    read = FakeRead(primary="timeout", cancelled="timeout")
    assert statement_balance.load_client_header(read, TABLE, 19152, "1") == \
        statement_balance.HEADER_TIMEOUT


def test_an_error_that_is_not_a_timeout_is_still_raised():
    """الصلاحية والاتصال واسم الجدول الغلط مايتغطوش على إنهم مهلة."""
    with pytest.raises(ValueError):
        statement_balance.load_client_header(FakeRead(primary="boom"), TABLE, 19152, "1")


# ---------------------------------------------------------------------------
# الكاش
# ---------------------------------------------------------------------------
def test_a_repeated_search_does_not_read_the_database_again():
    read = FakeRead(primary=_primary(["أحمد علي", "شارع النيل", "الجيزة"]))
    first = statement_balance.load_client_header(read, TABLE, 19152, "1")
    calls_after_first = len(read.calls)
    second = statement_balance.load_client_header(read, TABLE, 19152, "1")

    assert first == second
    assert len(read.calls) == calls_after_first, "البحث التاني رجع للداتابيز"


def test_the_cache_is_per_branch_and_per_customer():
    read = FakeRead(primary=_primary(["أحمد علي", "شارع النيل", "الجيزة"]))
    statement_balance.load_client_header(read, TABLE, 19152, "1")
    after_first = len(read.calls)
    statement_balance.load_client_header(read, TABLE, 19152, "2")
    statement_balance.load_client_header(read, TABLE, 99999, "1")
    assert len(read.calls) == after_first * 3, "المفتاح لازم يشمل الفرع ورقم العميل"


def test_the_cache_expires():
    read = FakeRead(primary=_primary(["أحمد علي", "شارع النيل", "الجيزة"]))
    statement_balance.load_client_header(read, TABLE, 19152, "1", now=1000.0)
    after_first = len(read.calls)
    statement_balance.load_client_header(
        read, TABLE, 19152, "1", now=1000.0 + statement_balance.HEADER_CACHE_TTL_SECONDS + 1)
    assert len(read.calls) == after_first * 2, "المدخل القديم فضل في الكاش"


def test_the_cache_can_be_cleared():
    read = FakeRead(primary=_primary(["أحمد علي", "شارع النيل", "الجيزة"]))
    statement_balance.load_client_header(read, TABLE, 19152, "1")
    after_first = len(read.calls)
    statement_balance.clear_client_header_cache()
    statement_balance.load_client_header(read, TABLE, 19152, "1")
    assert len(read.calls) == after_first * 2


def test_empty_and_timeout_results_are_not_cached():
    """«مفيش بيانات» والمهلة بيتعاد السؤال فيهم، عشان البيانات ممكن تتضاف."""
    empty = FakeRead()
    statement_balance.load_client_header(empty, TABLE, 19152, "1")
    first = len(empty.calls)
    statement_balance.load_client_header(empty, TABLE, 19152, "1")
    assert len(empty.calls) == 2 * first, "«مفيش بيانات» اتحفظت في الكاش"

    timed_out = FakeRead(primary="timeout", cancelled="timeout")
    statement_balance.load_client_header(timed_out, TABLE, 19152, "1")
    first = len(timed_out.calls)
    statement_balance.load_client_header(timed_out, TABLE, 19152, "1")
    assert len(timed_out.calls) == 2 * first, "المهلة اتحفظت في الكاش"


# ---------------------------------------------------------------------------
# حراس على الشاشة
# ---------------------------------------------------------------------------
def test_the_screen_no_longer_indexes_the_header_frames_directly():
    source = (ROOT / "gui" / "pages" / "nuwairy.py").read_text(encoding="utf-8")
    assert not re.search(r"df[23]\.iloc\[", source)
    assert "load_client_header" in source


def test_every_first_row_pick_in_pages_is_guarded_by_an_emptiness_check():
    """
    أي ``X.iloc[0]`` في gui/pages لازم يكون قبله بـ 40 سطر على الأكتر
    فحص فاضي (empty أو not X)، أو يكون في نفس السطر.
    """
    offenders = []
    for path in sorted((ROOT / "gui" / "pages").glob("*.py")):
        lines = path.read_text(encoding="utf-8").splitlines()
        for number, line in enumerate(lines):
            match = re.search(r"(\w+)\.iloc\[0\]", line)
            if not match:
                continue
            frame = match.group(1)
            window = "\n".join(lines[max(0, number - 40):number + 1])
            if re.search(rf"{frame}\.empty|not {frame}\b|len\({frame}\)", window):
                continue
            offenders.append(f"{path.name}:{number + 1}: {line.strip()}")
    assert not offenders, "iloc[0] من غير فحص فاضي:\n" + "\n".join(offenders)


def test_the_screen_goes_through_load_client_header_with_its_own_table_and_branch():
    source = (ROOT / "gui" / "pages" / "nuwairy.py").read_text(encoding="utf-8")
    assert "statement_balance.load_client_header(" in source
    assert "BCLNT = :client_no" not in source, "الاستعلام رجع مكتوب جوه الشاشة"
    assert "branch_code," in source, "الشاشة مش بتبعت رقم الفرع"


def test_the_cancelled_row_is_marked_as_a_cancelled_account():
    """الاسم من البيانات الملغاة لازم يبان إنه حساب ملغي."""
    frame = _cancelled(["سوميه عبد الستار السيد", "تحفظ المراسلات بالبنك", "", "شبرا", "القاهرة"])
    text = statement_balance.client_header_text(_primary(), frame)
    assert "سوميه عبد الستار السيد (حساب ملغي)" in text
    assert text.count(statement_balance.CANCELLED_MARKER) == 1


def test_the_normal_row_carries_no_cancelled_marker():
    """الحساب العادي مايتحطش عليه العلامة."""
    text = statement_balance.client_header_text(_primary(["أحمد علي", "شارع النيل", "الجيزة"]))
    assert statement_balance.CANCELLED_MARKER not in text
    assert "حساب ملغي" not in text


def test_the_marker_survives_the_real_query_path():
    """نفس الحالة من غير ما ننادي الدالة مباشرة: قراءة عادية فاضية ثم ملغاة."""
    read = FakeRead(primary=_primary(),
                    cancelled=_cancelled(["سوميه عبد الستار", "", "", "شبرا", "القاهرة"]))
    text = statement_balance.load_client_header(read, TABLE, 19152, "1")
    assert text.count(statement_balance.CANCELLED_MARKER) == 1
    assert "سوميه عبد الستار" in text


# ---------------------------------------------------------------------------
# جدول العملاء المركزي: أسرع طريق لاسم برقم العميل
# ---------------------------------------------------------------------------
def test_the_central_table_answers_first_and_the_rest_is_skipped():
    read = FakeRead(central=_primary(["أحمد علي", "شارع النيل", "الجيزة"]),
                    primary=_primary(["SHOULD NOT SHOW", "", ""]),
                    cancelled=_cancelled(["SHOULD NOT SHOW", "", "", "", ""]))
    text = statement_balance.load_client_header(read, TABLE, 19152, "1")

    assert "أحمد علي" in text
    assert "SHOULD NOT SHOW" not in text
    assert len(read.calls) == 1
    assert "TBL_client_name" in read.calls[0][0]
    assert statement_balance.CANCELLED_MARKER not in text


def test_the_central_query_is_indexed_shape():
    sql = statement_balance.client_header_central_query()
    upper = sql.upper()
    assert "TBL_CLIENT_NAME" in upper
    assert "TOP 1" in upper and "DISTINCT" not in upper
    # الفرع جزء من المفتاح: BBR الأول وبعده BCLNT، زي ترتيب فهرس البحث
    assert "WHERE BBR = :branch_no AND BCLNT = :client_no" in sql
    assert "BNAME IS NOT NULL" in sql


def test_a_timeout_in_the_central_table_does_not_stop_the_next_step():
    read = FakeRead(central="timeout", primary=_primary(["أحمد علي", "شارع النيل", "الجيزة"]))
    text = statement_balance.load_client_header(read, TABLE, 19152, "1")
    assert "أحمد علي" in text
    assert len(read.calls) == 2


def test_a_timeout_in_the_branch_table_does_not_stop_the_cancelled_step():
    read = FakeRead(primary="timeout", cancelled=_cancelled(["سوميه", "", "", "", ""]))
    text = statement_balance.load_client_header(read, TABLE, 19152, "1")
    assert "سوميه" in text
    assert text.count(statement_balance.CANCELLED_MARKER) == 1
    assert len(read.calls) == 5


def test_three_timeouts_give_the_timeout_line():
    read = FakeRead(central="timeout", primary="timeout", cancelled="timeout")
    assert statement_balance.load_client_header(read, TABLE, 19152, "1") == \
        statement_balance.HEADER_TIMEOUT


def test_the_identity_is_shared_so_the_balance_screen_gets_the_same_answer():
    """نفس الدالة بترجّع الأجزاء، مش نص جاهز، عشان شاشة الرصيد تستخدمها."""
    read = FakeRead(cancelled=_cancelled(["سوميه", "شبرا", "", "", ""]))
    name, address, is_cancelled, timed_out = statement_balance.load_client_identity(
        read, TABLE, 19152, "1")
    assert name == "سوميه"
    assert is_cancelled is True and timed_out is False
    assert address


# ---------------------------------------------------------------------------
# شاشة رصيد العميل: نفس الدالة، نفس الترتيب
# ---------------------------------------------------------------------------
def test_the_balance_screen_name_comes_from_its_own_rows_first():
    frame = pd.DataFrame({"BNAME": ["اسم من الرصيد"], "PGL": ["101"]})
    read = FakeRead(central=_primary(["اسم تاني", "", ""]))
    assert statement_balance.client_name(read, TABLE, 19152, "1", frame) == "اسم من الرصيد"
    assert read.calls == [], "قرأ الداتابيز والاسم موجود في الصفوف"


def test_the_balance_screen_falls_back_to_the_central_table():
    frame = pd.DataFrame({"BNAME": [None], "PGL": ["101"]})
    read = FakeRead(central=_primary(["اسم مركزي", "شبرا", "القاهرة"]))
    assert statement_balance.client_name(read, TABLE, 19152, "1", frame) == "اسم مركزي"


def test_the_balance_screen_marks_a_cancelled_name_once():
    frame = pd.DataFrame({"BNAME": ["   "], "PGL": ["101"]})
    read = FakeRead(cancelled=_cancelled(["سوميه", "شبرا", "", "", ""]))
    name = statement_balance.client_name(read, TABLE, 19152, "1", frame)
    assert name == f"سوميه {statement_balance.CANCELLED_MARKER}"
    assert name.count(statement_balance.CANCELLED_MARKER) == 1


def test_the_balance_screen_returns_empty_when_nothing_is_found():
    """الشاشة بتعرض «غير مدون» في الحالة دي."""
    assert statement_balance.client_name(FakeRead(), TABLE, 19152, "1", None) == ""


def test_the_balance_screen_uses_the_shared_function_not_a_copy():
    source = (ROOT / "gui" / "pages" / "customer_balance.py").read_text(encoding="utf-8")
    assert "statement_balance.client_name(" in source
    assert "EBNAME" not in source, "نسخة تانية من منطق الاسم في الشاشة"


# ---------------------------------------------------------------------------
# شاشة البحث عن عميل: نتيجة فيها صفوف من غير اسم
# ---------------------------------------------------------------------------
def test_missing_names_in_a_search_result_are_filled_from_the_same_resolution():
    frame = pd.DataFrame({"BCLNT": [1, 2], "BBR": [1, 1], "BNAME": ["", None],
                          "DISPLAY_NAME": ["", None]})
    def read(sql, params):
        if "TBL_client_name" in sql:
            return _primary(["اسم مركزي", "", ""]) if params.get("client_no") == 1 else _primary()
        if "WHERE BCLNT" in sql:
            return _primary()
        if "WHERE EBBR" in sql:
            return _cancelled(["سوميه", "", "", "", ""])
        raise AssertionError(sql)

    filled = statement_balance.fill_missing_names(frame, read, lambda code: TABLE)

    assert filled == 2
    assert frame.loc[0, "DISPLAY_NAME"] == "اسم مركزي"
    assert frame.loc[1, "DISPLAY_NAME"] == f"سوميه {statement_balance.CANCELLED_MARKER}"


def test_a_row_that_already_has_a_name_is_not_looked_up():
    frame = pd.DataFrame({"BCLNT": [1], "BBR": [1], "BNAME": ["أحمد"],
                          "DISPLAY_NAME": ["أحمد"]})
    read = FakeRead()
    assert statement_balance.fill_missing_names(frame, read, lambda code: TABLE) == 0
    assert read.calls == []


def test_name_filling_stops_at_the_limit():
    """نتيجة فيها صفوف كتير من غير اسم ماتبقاش استعلام لكل صف."""
    frame = pd.DataFrame({"BCLNT": list(range(1, 11)), "BBR": [1] * 10,
                          "BNAME": [""] * 10, "DISPLAY_NAME": [""] * 10})
    read = FakeRead(central=_primary(["اسم", "", ""]))
    filled = statement_balance.fill_missing_names(frame, read, lambda code: TABLE, limit=3)
    assert filled == 3
    assert frame.loc[3, "DISPLAY_NAME"] == ""


def test_the_customer_search_screen_uses_the_shared_function():
    source = (ROOT / "gui" / "pages" / "customer.py").read_text(encoding="utf-8")
    assert "statement_balance.fill_missing_names(" in source
    assert "EBNAME" not in source


# ---------------------------------------------------------------------------
# المهلة في السجل: أي خطوة بالظبط؟
# ---------------------------------------------------------------------------
def test_a_timeout_names_the_step_it_happened_in(caplog):
    """
    المهلة بتتكتب في السجل باسم الخطوة اللي حصلت فيها.

    قبل كده كل مهلة كانت بتوصل المستخدم بنفس النص، ومحدش يعرف إذا كان
    الاستعلام اللي محتاج فهرس هو المركزي ولا جدول الفرع ولا الملغاة — والفرق
    بينهم هو الفرق بين «مفيش فهرس على (EBBR, EBCLNT)» و«الداتابيز بطيئة».
    """
    read = FakeRead(central="timeout", primary="timeout", cancelled="timeout")
    with caplog.at_level(logging.WARNING):
        assert statement_balance.load_client_header(read, TABLE, 19152, "1") == \
            statement_balance.HEADER_TIMEOUT

    messages = " ".join(record.getMessage() for record in caplog.records)
    for step in ("central", "primary", "cancelled"):
        assert statement_balance.HEADER_STEP_NAMES[step] in messages


def test_a_successful_read_logs_nothing(caplog):
    """القراءة اللي بتنجح مابتكتبش تحذير في السجل."""
    read = FakeRead(primary=_primary(["أحمد علي", "شارع النيل", "الجيزة"]))
    with caplog.at_level(logging.WARNING):
        statement_balance.load_client_header(read, TABLE, 19152, "1")
    assert [record for record in caplog.records
            if "مهلة" in record.getMessage()] == []


# ---------------------------------------------------------------------------
# ميزانية قراءة الاسم: واحدة للخطوات التلاتة
# ---------------------------------------------------------------------------
def test_the_name_budget_shrinks_and_never_goes_below_one_second():
    """
    الخطوة التانية بتاخد اللي فاضل من ميزانية الاسم، مش ميزانية جديدة.

    من غير الحساب ده، الشاشة كانت تقدر تستنى 3 × 20 ثانية على عميل واحد.
    """
    assert statement_balance.remaining_budget(100.0, 20, clock=lambda: 100.0) == 20
    assert statement_balance.remaining_budget(100.0, 20, clock=lambda: 112.0) == 8
    assert statement_balance.remaining_budget(100.0, 20, clock=lambda: 400.0) == 1


def test_the_timeout_hook_reports_the_step_to_the_screen():
    """
    الشاشة بتعرف أي خطوة طلعت بمهلة، عشان تسجلها في سجل الخطوات.

    سجل بايثون مش مربوط بملف في البرنامج، فالسطر اللي في السجل لوحده مش كفاية
    عشان حد يلاقي السبب بعد كده.
    """
    steps = []
    read = FakeRead(central="timeout", primary="timeout", cancelled="timeout")
    assert statement_balance.client_display_name(
        read, TABLE, 19152, "1", on_timeout=steps.append
    ) == statement_balance.CLIENT_NAME_TIMEOUT
    assert steps == ["central", "primary", "cancelled"]


def test_a_broken_timeout_hook_does_not_break_the_lookup():
    """لو سجل الخطوات وقع، البحث بيكمّل ويرجّع نفس النتيجة."""
    def boom(step):
        raise RuntimeError("سجل الخطوات واقع")

    read = FakeRead(central="timeout", primary="timeout", cancelled="timeout")
    assert statement_balance.client_display_name(read, TABLE, 19152, "1", on_timeout=boom) == \
        statement_balance.CLIENT_NAME_TIMEOUT
