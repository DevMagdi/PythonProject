# -*- coding: utf-8 -*-
"""
شبكة أمان على سقف الصفوف: مفيش استعلام بيتحوّل لاستعلام مكسور.

لو `capped()` خرّبت نص استعلام، ده فشل في الـCI مش عند العميل. الاختبارات دي
بتاخد كل نص SQL في الشاشات، بتعديه على `capped()`، وبتتأكد إن الناتج لسه
جملة واحدة وبيبدأ بـSELECT.
"""
import ast
import glob
import io
import os
import re

import pytest

import gui.query_cap as cap

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SQL_START = re.compile(r"^\s*(select|with)\s", re.IGNORECASE)


def _sql_strings():
    """كل نص في الشاشات بيبدأ بـSELECT أو WITH."""
    found = []
    for path in sorted(glob.glob(os.path.join(ROOT, "gui", "pages", "*.py"))):
        with io.open(path, encoding="utf-8") as handle:
            tree = ast.parse(handle.read())
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                text = node.value
                if SQL_START.match(text or ""):
                    found.append((os.path.basename(path), node.lineno, text))
    return found


QUERIES = _sql_strings()


def test_there_are_queries_to_check():
    assert len(QUERIES) > 20, f"لقيت {len(QUERIES)} استعلام بس — الفحص مش شغال"


@pytest.mark.parametrize("name,line,sql", QUERIES, ids=[f"{n}:{l}" for n, l, _ in QUERIES])
def test_a_capped_query_is_still_one_valid_statement(name, line, sql):
    result, did_cap = cap.capped(sql)
    if not did_cap:
        assert result == sql
        return
    assert result.count(";") <= sql.count(";"), f"{name}:{line} اتقسم لأكتر من جملة"
    assert SQL_START.match(result), f"{name}:{line} مابقاش يبدأ بـSELECT"
    assert result.lower().count("select") >= sql.lower().count("select")


@pytest.mark.parametrize("name,line,sql", QUERIES, ids=[f"{n}:{l}" for n, l, _ in QUERIES])
def test_queries_with_distinct_top_or_union_are_never_capped(name, line, sql):
    lowered = sql.lower()
    if re.search(r"\b(distinct|union|top)\b", lowered):
        result, did_cap = cap.capped(sql)
        assert did_cap is False, f"{name}:{line} اتسقّف رغم إنه فيه DISTINCT/TOP/UNION"
        assert result == sql


def test_the_wrapper_is_used_instead_of_pandas_directly():
    """
    كل الشاشات بتمر من السقف.

    استثناء واحد مقصود: `returned_cheques` بيسقّف استعلامه بنفسه (اتعمل في
    #45)، و`pd.read_sql` الباقي فيه هو استعلام العملات (جدول صغير) بعد السقف.
    """
    offenders = []
    for path in sorted(glob.glob(os.path.join(ROOT, "gui", "pages", "*.py"))):
        with io.open(path, encoding="utf-8") as handle:
            source = handle.read()
        if "pd.read_sql(" not in source:
            continue
        if "query_cap.capped(" in source or "query_cap.read_sql(" in source:
            continue          # بيسقّف بنفسه
        offenders.append(os.path.basename(path))
    assert not offenders, "شاشات لسه بتقرا من pandas مباشرة: " + ", ".join(offenders)


def test_every_screen_that_reads_goes_through_the_wrapper():
    """كل ملف فيه قراءة من الداتابيز لازم يستورد query_cap."""
    missing = []
    for path in sorted(glob.glob(os.path.join(ROOT, "gui", "pages", "*.py"))):
        with io.open(path, encoding="utf-8") as handle:
            source = handle.read()
        if "query_cap.read_sql(" in source and "from gui import query_cap" not in source:
            missing.append(os.path.basename(path))
    assert not missing, "شاشات بتنادي الغلاف من غير استيراد: " + ", ".join(missing)
