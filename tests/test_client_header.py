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
    assert "client_header_text" in source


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
