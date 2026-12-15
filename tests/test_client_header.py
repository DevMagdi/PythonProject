# -*- coding: utf-8 -*-
"""
استعلام حركات العملاء: بحث بنتيجة فاضية لازم يعدّي من غير استثناء.

الباج: عميل مالوش صفوف في BCLNT كان بيدخل على فرع احتياطي بيعمل
``df2.iloc[0]`` على نتيجة فاضية، فيطلع «single positional indexer is
out-of-bounds». النتيجة الفاضية حالة عادية ولازم تبان رسالة مش خطأ.
"""
import pathlib
import re

import pandas as pd

import statement_balance

ROOT = pathlib.Path(__file__).resolve().parents[1]

PRIMARY_COLS = ["Bname", "BADRS3", "BADRS4"]
FALLBACK_COLS = ["EBname", "EBADRS3", "EBADRS4"]


def test_zero_rows_in_both_queries_gives_the_no_data_message():
    text = statement_balance.client_header_text(
        pd.DataFrame(columns=PRIMARY_COLS), pd.DataFrame(columns=FALLBACK_COLS)
    )
    assert text == statement_balance.NO_CLIENT_HEADER


def test_no_fallback_frame_and_empty_primary_does_not_raise():
    assert statement_balance.client_header_text(pd.DataFrame(columns=PRIMARY_COLS)) == \
        statement_balance.NO_CLIENT_HEADER
    assert statement_balance.client_header_text(None, None) == statement_balance.NO_CLIENT_HEADER


def test_one_row():
    frame = pd.DataFrame([["أحمد", "شارع ١", "القاهرة"]], columns=PRIMARY_COLS)
    text = statement_balance.client_header_text(frame)
    assert "أحمد" in text and "شارع ١" in text and "القاهرة" in text


def test_many_rows_use_the_first():
    frame = pd.DataFrame(
        [["أول", "ع١", "م١"], ["تاني", "ع٢", "م٢"], ["تالت", "ع٣", "م٣"]], columns=PRIMARY_COLS
    )
    text = statement_balance.client_header_text(frame)
    assert "أول" in text and "تاني" not in text


def test_fallback_is_used_when_primary_is_empty():
    fallback = pd.DataFrame([["English Name", "St 1", "Cairo"]], columns=FALLBACK_COLS)
    text = statement_balance.client_header_text(pd.DataFrame(columns=PRIMARY_COLS), fallback)
    assert "English Name" in text and "Cairo" in text


def test_null_values_render_as_empty_not_nan():
    frame = pd.DataFrame([[None, None, None]], columns=PRIMARY_COLS)
    text = statement_balance.client_header_text(frame)
    assert "None" not in text and "nan" not in text.lower()


def test_the_screen_no_longer_indexes_the_header_frames_directly():
    """حارس: مفيش iloc[0] على نتائج الهيدر في الشاشة نفسها."""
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


# ---------------------------------------------------------------------------
# المصفوفة الكاملة على الاستعلامين الحقيقيين: read وهمية بتفرّق بين SQL الأساسي
# (BCLNT) والاحتياطي (EBCLNT) من نص الاستعلام نفسه.
# ---------------------------------------------------------------------------
TABLE = "[dbo].[Clients_Cairo]"


class FakeRead:
    def __init__(self, primary=None, fallback=None):
        self.primary, self.fallback, self.calls = primary, fallback, []

    def __call__(self, sql, params):
        self.calls.append((sql, dict(params)))
        if "WHERE BCLNT" in sql:
            return self.primary
        if "WHERE EBCLNT" in sql:
            return self.fallback
        raise AssertionError(f"استعلام غير متوقع: {sql}")


def _primary(*rows):
    return pd.DataFrame(list(rows), columns=PRIMARY_COLS)


def _fallback(*rows):
    return pd.DataFrame(list(rows), columns=FALLBACK_COLS)


def test_matrix_1_normal_account_shows_primary_and_skips_the_fallback():
    read = FakeRead(primary=_primary(["أحمد علي", "شارع النيل", "الجيزة"]),
                    fallback=_fallback(["SHOULD NOT SHOW", "x", "y"]))
    text = statement_balance.load_client_header(read, TABLE, 19152)

    assert "أحمد علي" in text and "شارع النيل" in text and "الجيزة" in text
    assert "SHOULD NOT SHOW" not in text
    assert len(read.calls) == 1, "الاحتياطي اتشغّل من غير لزوم"
    assert "BCLNT" in read.calls[0][0] and "EBCLNT" not in read.calls[0][0]


def test_matrix_2_empty_primary_uses_the_fallback_name_not_the_no_data_message():
    """الحالة الحقيقية: مفيش BCLNT، والاسم موجود بـ EBCLNT."""
    read = FakeRead(primary=_primary(), fallback=_fallback(["Mohamed Ali", "El Nil St", "Giza"]))
    text = statement_balance.load_client_header(read, TABLE, 19152)

    assert statement_balance.NO_CLIENT_HEADER not in text
    assert "Mohamed Ali" in text and "El Nil St" in text and "Giza" in text
    assert len(read.calls) == 2
    first_sql, second_sql = read.calls[0][0], read.calls[1][0]
    assert "WHERE BCLNT" in first_sql
    assert "WHERE EBCLNT" in second_sql and "EBname" in second_sql, \
        "الاستعلام التاني لازم يكون الاحتياطي، مش الأساسي تاني"
    assert read.calls[1][1] == {"client_no": 19152}


def test_matrix_3_both_empty_gives_the_message_and_no_exception():
    read = FakeRead(primary=_primary(), fallback=_fallback())
    text = statement_balance.load_client_header(read, TABLE, 19152)
    assert text == statement_balance.NO_CLIENT_HEADER
    assert len(read.calls) == 2


def test_matrix_4_null_values_never_reach_the_label():
    for frame, read in (
        ("primary", FakeRead(primary=_primary([None, None, None]))),
        ("primary-nan", FakeRead(primary=_primary([float("nan"), "عنوان", float("nan")]))),
        ("fallback", FakeRead(primary=_primary(), fallback=_fallback([None, float("nan"), None]))),
    ):
        text = statement_balance.load_client_header(read, TABLE, 1)
        lowered = text.lower()
        assert "none" not in lowered, (frame, text)
        assert "nan" not in lowered, (frame, text)


def test_matrix_5_many_rows_do_not_crash_and_use_the_first():
    read = FakeRead(primary=_primary(["أول", "ع١", "م١"], ["تاني", "ع٢", "م٢"]))
    text = statement_balance.load_client_header(read, TABLE, 1)
    assert "أول" in text and "تاني" not in text


def test_a_reader_returning_none_is_treated_as_empty():
    read = FakeRead(primary=None, fallback=None)
    assert statement_balance.load_client_header(read, TABLE, 1) == statement_balance.NO_CLIENT_HEADER


def test_the_queries_use_the_table_and_a_bound_parameter_only():
    """الرقم بيتبعت كـ bind مش بيتلزّق في النص."""
    for sql in (statement_balance.client_header_primary_query(TABLE),
                statement_balance.client_header_fallback_query(TABLE)):
        assert TABLE in sql
        assert ":client_no" in sql
        assert "19152" not in sql


def test_the_screen_goes_through_load_client_header_with_its_own_table():
    source = (ROOT / "gui" / "pages" / "nuwairy.py").read_text(encoding="utf-8")
    assert "statement_balance.load_client_header(" in source
    assert "BCLNT = :client_no" not in source, "الاستعلام رجع مكتوب جوه الشاشة"


# ---------------------------------------------------------------------------
# مهلة الاستعلام: العميل 19152 وقع بـ «[HY00] Query timeout expired» على
# استعلام EBCLNT. الشاشة مكانتش بتوصل لأي نتيجة، وكانت بتطلع نافذة خطأ.
# ---------------------------------------------------------------------------
TIMEOUT_TEXT = ("('HY00', '[HY00] [Microsoft][ODBC Driver 17 for SQL Server]"
                "Query timeout expired (0) (SQLExecDirectW)')")


def _raising_reader(*, primary=None, fallback=None):
    """قارئ بيرمي نفس خطأ pyodbc لما القيمة المطلوبة تكون "timeout"."""

    def read(sql, params):
        if "WHERE BCLNT" in sql:
            value = primary
        elif "WHERE EBCLNT" in sql:
            value = fallback
        else:
            raise AssertionError(f"استعلام غير متوقع: {sql}")
        if isinstance(value, str):
            if value == "timeout":
                raise RuntimeError(TIMEOUT_TEXT)
            if value == "boom":
                raise ValueError("اسم الجدول غلط")
        return value

    return read


def test_the_fallback_query_uses_top_1_and_not_distinct():
    """
    DISTINCT بيجبر SQL Server يقرا كل الصفوف المطابقة ويعمل لها تجميع قبل ما
    يرجّع أول صف. TOP 1 بيوقف عند أول صف مطابق.
    """
    sql = statement_balance.client_header_fallback_query(TABLE).upper()
    assert "TOP 1" in sql
    assert "DISTINCT" not in sql


def test_the_fallback_query_ignores_rows_with_an_empty_name():
    """نفس شرط الشاشات الشغالة: صف الحركة اللي اسمه فاضي مش اسم."""
    sql = statement_balance.client_header_fallback_query(TABLE)
    assert "EBname IS NOT NULL" in sql
    assert "EBname <> ''" in sql


def test_a_timeout_in_the_fallback_shows_a_timeout_line_not_a_crash():
    read = _raising_reader(primary=_primary(), fallback="timeout")
    text = statement_balance.load_client_header(read, TABLE, 19152)
    assert text == statement_balance.HEADER_TIMEOUT
    assert text != statement_balance.NO_CLIENT_HEADER, "المهلة مش «مفيش بيانات»"


def test_a_timeout_in_the_primary_still_tries_the_fallback():
    read = _raising_reader(primary="timeout", fallback=_fallback(["Mohamed Ali", "El Nil", "Giza"]))
    text = statement_balance.load_client_header(read, TABLE, 19152)
    assert "Mohamed Ali" in text and "Giza" in text


def test_two_timeouts_give_the_timeout_line():
    read = _raising_reader(primary="timeout", fallback="timeout")
    assert statement_balance.load_client_header(read, TABLE, 19152) == \
        statement_balance.HEADER_TIMEOUT


def test_an_error_that_is_not_a_timeout_is_still_raised():
    """الصلاحية والاتصال واسم الجدول الغلط مايتغطوش على إنهم مهلة."""
    read = _raising_reader(primary="boom")
    try:
        statement_balance.load_client_header(read, TABLE, 19152)
    except ValueError as exc:
        assert "اسم الجدول غلط" in str(exc)
    else:
        raise AssertionError("الاستثناء اتغطّى، المفروض يطلع للمستخدم")
