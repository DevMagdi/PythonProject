# -*- coding: utf-8 -*-
"""
سقف لعدد الصفوف اللي بتترجع من السيرفر، مع إظهار الحقيقة للمستخدم.

قبل كده أغلب الشاشات كانت بتنادي `pd.read_sql` من غير TOP ولا صفحات، فعميل
عنده 200 ألف حركة بيسحبهم كلهم في الذاكرة ويرسمهم. السقف هنا بيحط `TOP` على
السيرفر، والشاشة بتقول «بتعرض أول N من M» بدل ما تسكت.

القواعد:
- الاستعلام اللي أصلاً فيه `TOP` أو `DISTINCT` أو `UNION` مابنلمسوش — بنقول
  إنه ماتسقّفش، والشاشة بتعرض إن دي كل الصفوف.
- السقف بيتحسب +1 صف عشان نعرف إن فيه أكتر من غير ما نعدّ على السيرفر.
"""
import os
import re

import pandas as pd

CAP_ROWS = max(1, int(os.getenv("FGB_MAX_ROWS", "5000")))

_UNSAFE = re.compile(r"\b(distinct|union|top)\b", re.IGNORECASE)


def can_cap(sql):
    """هل ينفع نحط TOP على الاستعلام ده؟"""
    if not sql or not sql.strip():
        return False
    if _UNSAFE.search(sql):
        return False
    return re.match(r"\s*select\s", sql, re.IGNORECASE) is not None


def capped(sql, cap=CAP_ROWS):
    """
    يرجّع (الاستعلام، هل اتسقّف فعلاً).

    بيحط `TOP (cap + 1)` بعد كلمة SELECT مباشرة. الصف الزيادة مش بيتعرض،
    وظيفته إنه يقول لنا إن فيه صفوف تانية على السيرفر.
    """
    if not can_cap(sql):
        return sql, False
    return re.sub(r"(\s*select\s)", r"\1TOP (%d) " % (int(cap) + 1), sql, count=1, flags=re.IGNORECASE), True


def shown_rows(df, cap=CAP_ROWS, was_capped=True):
    """
    يرجّع (الصفوف اللي هتتعرض، هل فيه أكتر على السيرفر).

    لو الاستعلام ماتسقّفش، الصفوف كلها بتتعرض ومفيش «أكتر».
    """
    if df is None:
        return df, False
    if not was_capped:
        return df, False
    try:
        count = len(df)
    except TypeError:
        return df, False
    if count > cap:
        return df.iloc[:cap], True
    return df, False


def read_page(sql, con, *args, total=None, **kwargs):
    """
    قراءة صفحة واحدة من السيرفر — من غير سقف ومن غير TOP.

    الشاشات اللي بتترقّم على السيرفر (OFFSET/FETCH) مينفعش يتحطلها ``TOP``:
    الجملة بتبقى غلط. الدالة دي بتقرا الاستعلام زي ما هو، وبتسجّل آخر نتيجة
    بنفس الشكل اللي باقي الشاشات بتقراه، عشان سطر العدد يقول الحقيقة بدل ما
    يسكت.
    """
    frame = pd.read_sql(sql, con, *args, **kwargs)
    shown = 0 if frame is None else len(frame)
    LAST_RESULT_MORE["more"] = bool(total is not None and total > shown)
    LAST_RESULT_MORE["did_cap"] = False
    return frame


def count_line(shown, total=None, more=False):
    """
    سطر العدد اللي بيتعرض فوق الجدول.

    `total` هو عدد الصفوف على السيرفر لو معروف، و`more` معناها إن فيه أكتر
    ومش عارفين كام بالظبط.
    """
    if total is not None and total > shown:
        return f"معروض أول {shown:,} من {total:,}"
    if more:
        return f"معروض أول {shown:,} — فيه صفوف أكتر على السيرفر"
    return f"{shown:,} صف"


# آخر نتيجة قرأها read_sql: هل اتقصت؟
LAST_RESULT_MORE = {"more": False, "did_cap": False}


def _keep_clause(original, sql_text):
    """
    نفس نوع الجملة اللي جاية، بعد ما السقف اتحط.

    لو اللي جاي `TextClause` (زي `text(query)` في كل الشاشات)، اللي رايح لـpandas
    لازم يفضل `TextClause` كمان. لو اتحول لنص عادي، pandas بتنفذه بـ
    `exec_driver_sql`، والأسماء اللي زي `:client_no` بتضيع: pyodbc مابيعرفش غير
    `?`، فبيشوف الـdict كأنه parameter واحد ويرفض:

        The SQL contains 0 parameter markers, but 1 parameters were supplied

    ودي كانت بتضرب كل استعلام بيتسقّف وفيه parameters — 58 مكان في الشاشات.
    على SQLite المشكلة دي مخفية، لأن sqlite3 بيقبل `:name` — وعشان كده
    الاختبارات لازم تحاكي pyodbc مش تكتفي بـSQLite.

    نص عادي بيتساب زي ما هو: بعض اللي بينادي بيدي نص، وساعتها مفيش `text()`
    يتعاد بناؤه (وده سلوكه من قبل التعديل).
    """
    if isinstance(original, str):
        return sql_text
    from sqlalchemy import text as _text

    return _text(sql_text)


def read_sql(sql, con, *args, notice=None, **kwargs):
    """
    بديل `pd.read_sql` بسقف على السيرفر، وبسطر يقول للمستخدم إن فيه أكتر.

    `notice` هي الويدجت اللي بيتحط فوقها سطر العدد (منطقة نتائج الشاشة). لو
    اتبعتت، الشاشة بتبلغ عن القص؛ ولو ماتبعتتش، السقف بيتطبق من غير إعلان —
    والاختبارات بتمنع الحالة دي.
    """
    capped_sql, did_cap = capped(str(sql))
    statement = _keep_clause(sql, capped_sql) if did_cap else sql
    frame = pd.read_sql(statement, con, *args, **kwargs)
    frame, more = shown_rows(frame, was_capped=did_cap)
    LAST_RESULT_MORE["more"] = more
    LAST_RESULT_MORE["did_cap"] = did_cap
    if notice is not None:
        from gui import count_notice
        count_notice.announce(notice, len(frame), more=more)
    return frame
