# -*- coding: utf-8 -*-
"""
اختبارات أمان استعلامات SQL.

الفكرة: أي استعلام مبني بـ f-string وفيه قيمة مستخدم بين علامتي تنصيص
(`WHERE X = '{value}'`) أو اسم جدول بين قوسين مربعة (`[dbo].[{table}]`)
بيتمسك أوتوماتيك، من غير ما نفتح الشاشات.

الملف ده كمان بيتأكد إن القيم بتوصل كـ parameters زي ما هي (يعني نص
الحقن ما بيتنفذش كـ SQL ولا بيتلغي).
"""
import ast
import os

import pytest

import screen_queries
from utils import safe_table

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP_DIRS = {".git", "__pycache__", "build", "dist", ".venv", "venv", "node_modules"}
SQL_HINTS = ("select", "insert into", "update ", "delete from", "merge into")


def _python_files():
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for name in sorted(filenames):
            if name.endswith(".py"):
                yield os.path.join(dirpath, name)


def _sql_f_strings(path):
    """كل الـ f-strings اللي شكلها استعلام SQL في الملف ده."""
    with open(path, encoding="utf-8") as fh:
        tree = ast.parse(fh.read(), filename=path)
    for node in ast.walk(tree):
        if not isinstance(node, ast.JoinedStr):
            continue
        literal = "".join(
            part.value for part in node.values
            if isinstance(part, ast.Constant) and isinstance(part.value, str)
        )
        low = literal.lower()
        if any(hint in low for hint in SQL_HINTS):
            yield node


def _interpolated_after(path):
    """(رقم السطر، الحرف اللي قبل القوس، التعبير) لكل قوس جاي بعد ' أو " أو [."""
    out = []
    for node in _sql_f_strings(path):
        values = node.values
        for i in range(len(values) - 1):
            current, following = values[i], values[i + 1]
            if not isinstance(following, ast.FormattedValue):
                continue
            if not isinstance(current, ast.Constant) or not isinstance(current.value, str):
                continue
            if not current.value:
                continue
            if current.value[-1] in ("'", '"', "["):
                out.append((following.lineno, current.value[-1], ast.unparse(following.value)))
    return out


def test_no_sql_value_is_pasted_into_the_statement_text():
    """مفيش قيمة مستخدم بتتحط بين علامتي تنصيص جوه نص الاستعلام."""
    problems = []
    for path in _python_files():
        for lineno, tail, expr in _interpolated_after(path):
            if tail == "[":
                continue  # بيتغطى في الاختبار اللي بعده
            problems.append(f"{os.path.relpath(path, ROOT)}:{lineno} -> {expr}")
    assert not problems, "قيم متلزقة جوه SQL بدل parameters:\n" + "\n".join(problems)


def test_no_table_name_is_pasted_inside_brackets():
    """أي اسم جدول جاي من الداتابيز بيعدي على safe_table مش بيتلزق جوه [dbo].[...]."""
    problems = []
    for path in _python_files():
        for lineno, tail, expr in _interpolated_after(path):
            if tail != "[":
                continue
            problems.append(f"{os.path.relpath(path, ROOT)}:{lineno} -> {expr}")
    assert not problems, "أسماء جداول متلزقة في SQL من غير تحقق:\n" + "\n".join(problems)


def test_no_sql_string_is_built_by_concatenation():
    """مفيش استعلام SQL متبني بـ + مع متغير."""
    problems = []
    for path in _python_files():
        with open(path, encoding="utf-8") as fh:
            tree = ast.parse(fh.read(), filename=path)
        for node in ast.walk(tree):
            if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
                left = node.left
                if isinstance(left, ast.Constant) and isinstance(left.value, str):
                    if any(hint in left.value.lower() for hint in SQL_HINTS):
                        problems.append(f"{os.path.relpath(path, ROOT)}:{node.lineno}")
    assert not problems, "استعلامات متجمعة بـ +:\n" + "\n".join(problems)


# --------------------------------------------------------------------------
# القيم بتوصل كـ parameters فعلًا، ونص الحقن ما بيتنفذش
# --------------------------------------------------------------------------
PAYLOAD = "' OR 1=1; DROP TABLE TBL_clients --"


@pytest.mark.parametrize("builder, args", [
    (screen_queries.client_name, ("tbl_clients", PAYLOAD, PAYLOAD)),
    (screen_queries.guarantees_rows, ("001", PAYLOAD, PAYLOAD, "USD", "2026")),
    (screen_queries.defaulted_clients_rows, ("001", PAYLOAD, PAYLOAD)),
    (screen_queries.sponsors_rows, ("001", "USD", PAYLOAD, PAYLOAD)),
    (screen_queries.returned_cheques_rows, ("001", PAYLOAD, PAYLOAD)),
    (screen_queries.local_recruitment_rows, (PAYLOAD, PAYLOAD)),
    (screen_queries.collaterals_client_name, ("tbl_clients", PAYLOAD)),
])
def test_injection_payload_never_lands_in_the_sql_text(builder, args):
    sql, params = builder(*args)
    assert PAYLOAD not in sql
    assert "OR 1=1" not in sql
    assert PAYLOAD in params.values()


def test_branch_table_binds_the_branch_code():
    sql, params = screen_queries.branch_table("001")
    assert "'001'" not in sql
    assert params == {"branch": "001"}
    assert ":branch" in sql


def test_guarantees_year_is_bound_not_pasted():
    sql, params = screen_queries.guarantees_rows("001", "1", "1", "USD", "2026")
    assert "2026-12-31" not in sql
    assert params["year_end"] == "2026-12-31"


# --------------------------------------------------------------------------
# safe_table
# --------------------------------------------------------------------------
def test_safe_table_normalizes_real_names():
    assert safe_table("tbl_clients") == "[dbo].[tbl_clients]"
    assert safe_table("[dbo].[tbl_clients]") == "[dbo].[tbl_clients]"
    assert safe_table(" dbo.tbl_clients ") == "[dbo].[tbl_clients]"


@pytest.mark.parametrize("bad", [
    "tbl]; DROP TABLE x --",
    "tbl'clients",
    "tbl;DELETE",
    "",
    None,
])
def test_safe_table_rejects_dangerous_names(bad):
    with pytest.raises(ValueError):
        safe_table(bad)


def test_safe_table_quotes_a_name_with_a_space_instead_of_refusing_it():
    # مسافة جوه اسم متقوس آمنة في SQL Server، فبنتعامل معاها كاسم عادي
    assert safe_table("tbl clients") == "[dbo].[tbl clients]"


def test_client_name_refuses_a_branch_table_that_is_not_a_plain_name():
    with pytest.raises(ValueError):
        screen_queries.client_name("tbl]; DROP TABLE x --", "1", "1")
