# -*- coding: utf-8 -*-
"""
اختبارات أمان استعلامات SQL.

الفكرة: أي استعلام مبني بـ f-string ممنوع يدخله أي تعبير مش متحقق منه.
الفحص ده هو الحارس الوحيد في الريبو (مفيش CI)، فبيتشدد مش بيتوسّع:

- أي f-string شكله SQL (فيه كلمة SQL، أو `[dbo]`، أو قوس مربع جاي بعده تعبير)
  وكل تعبير جواه **لازم** يكون واحد من:
  * نداء `safe_table(...)` / `qualified_table(...)` / `quote_identifier(...)`
  * اسم متغير متأكد إنه اتعيّن من واحد من الثلاثة دول في نفس الملف
  * عدد placeholders (`...placeholders`, أو ناتج `",".join([...])`)
  * ثابت (رقم أو نص)

الاختبارات نفسها بتتحقق من الحارس: عينات فيها الثغرات الثلاثة لازم تتمسك،
وعينات سليمة لازم تعدي.
"""
import ast
import os
import re

import pytest

import screen_queries
from utils import safe_table

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP_DIRS = {".git", "__pycache__", "build", "dist", ".venv", "venv", "node_modules"}

SAFE_CALLS = {"safe_table", "qualified_table", "quote_identifier", "_safe_table_name"}
PLACEHOLDER_NAME = re.compile(r"placeholders?$", re.IGNORECASE)
# شكل جملة SQL: بداية بفعل SQL، أو فعل SQL جوه النص، أو [dbo] (يعني اسم جدول)
SQL_STATEMENT = re.compile(
    r"(?i)(^\s*(select|insert|update|delete|merge|with)\b)"
    r"|(\b(select|insert\s+into|delete\s+from|merge\s+into|update\s+\w+\s+set)\b)"
)
BRACKET_HINT = re.compile(r"(?i)\[dbo\]")
# استثناء صريح ومكتوب السبب: # noqa: sql-safe: <السبب>
NOQA = re.compile(r"#\s*noqa:\s*sql-safe(?::\s*(?P<reason>\S.*))?")


# --------------------------------------------------------------------------
# الحارس
# --------------------------------------------------------------------------
def _call_name(node):
    """اسم الدالة اللي بتتنادى (آخر جزء من الاسم)."""
    if not isinstance(node, ast.Call):
        return ""
    func = node.func
    if isinstance(func, ast.Attribute):
        return func.attr
    return getattr(func, "id", "")


def _is_safe_expression(expr, safe_names):
    """التعبير ده مضمون إنه ميدخلش قيمة مستخدم في نص الاستعلام؟"""
    if isinstance(expr, ast.Constant):
        return True
    if isinstance(expr, ast.Call):
        name = _call_name(expr)
        # join = قايمة أعمدة/placeholders متجمعة من حاجات متحقق منها في مكانها
        return name in SAFE_CALLS or name == "join"
    if isinstance(expr, ast.Name):
        return ast.unparse(expr) in safe_names or bool(PLACEHOLDER_NAME.search(expr.id))
    if isinstance(expr, ast.Attribute):
        if ast.unparse(expr) in safe_names:
            return True
        # self.X بيشاور على ثابت/اسم متحقق منه في نفس الكلاس
        return isinstance(expr.value, ast.Name) and expr.value.id == "self" and expr.attr in safe_names
    if isinstance(expr, ast.IfExp):
        return _is_safe_expression(expr.body, safe_names) and _is_safe_expression(expr.orelse, safe_names)
    if isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.Add):
        return _is_safe_expression(expr.left, safe_names) and _is_safe_expression(expr.right, safe_names)
    return False


def _is_placeholder_name(expr):
    return isinstance(expr, ast.Name) and bool(PLACEHOLDER_NAME.search(expr.id))


def _collect_safe_names(tree):
    """
    أسماء (ومتغيرات على self) متأكد إنها اسم جدول متحقق منه أو ثابت أو عدد placeholders.
    """
    safe_names = set()
    assignments = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            assignments.extend((target, node.value) for target in node.targets)
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            assignments.append((node.target, node.value))

    changed = True
    while changed:  # سلسلة تعيينات: a = safe_table(x); b = a
        changed = False
        for target, value in assignments:
            if not isinstance(target, (ast.Name, ast.Attribute)):
                continue
            key = ast.unparse(target)
            if key in safe_names:
                continue
            if _is_safe_expression(value, safe_names) or _call_name(value) == "join":
                safe_names.add(key)
                changed = True
    return safe_names


def _literal_of(node):
    return "".join(
        part.value for part in node.values
        if isinstance(part, ast.Constant) and isinstance(part.value, str)
    )


def _looks_like_sql(node):
    literal = _literal_of(node)
    return bool(SQL_STATEMENT.search(literal) or BRACKET_HINT.search(literal))


def _has_reasoned_escape(lines, node):
    """فيه `# noqa: sql-safe: <سبب>` على أي سطر من سطور الـ f-string؟"""
    first = node.lineno - 1
    last = getattr(node, "end_lineno", node.lineno)
    for line in lines[first:last]:
        match = NOQA.search(line)
        if match and (match.group("reason") or "").strip():
            return True
    return False


def find_problems(source, filename="<source>"):
    """كل تعبير مش متحقق منه جوه f-string شكله SQL + أي SQL متبني بـ +."""
    tree = ast.parse(source, filename=filename)
    lines = source.splitlines()
    safe_names = _collect_safe_names(tree)
    problems = []

    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr) and _looks_like_sql(node):
            if _has_reasoned_escape(lines, node):
                continue
            for part in node.values:
                if not isinstance(part, ast.FormattedValue):
                    continue
                if _is_safe_expression(part.value, safe_names) or _is_placeholder_name(part.value):
                    continue
                problems.append(
                    f"{filename}:{part.lineno}: تعبير مش متحقق منه في نص SQL -> {ast.unparse(part.value)}"
                )
        elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            left = node.left
            if isinstance(left, ast.Constant) and isinstance(left.value, str):
                if SQL_STATEMENT.search(left.value) or BRACKET_HINT.search(left.value):
                    problems.append(f"{filename}:{node.lineno}: نص SQL متبني بـ +")

    return problems


def _python_files():
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for name in sorted(filenames):
            if name.endswith(".py"):
                yield os.path.join(dirpath, name)


def test_no_unsafe_interpolation_inside_sql_f_strings():
    problems = []
    for path in _python_files():
        with open(path, encoding="utf-8") as handle:
            source = handle.read()
        problems.extend(find_problems(source, os.path.relpath(path, ROOT)))
    assert not problems, "قيم أو أسماء مش متحقق منها دخلت نص SQL:\n" + "\n".join(problems)


# --------------------------------------------------------------------------
# الحارس نفسه لازم يمسك الثغرات (mutation checks)
# --------------------------------------------------------------------------
@pytest.mark.parametrize("bad_source", [
    # ١) جزء فيه أقواس لوحده، من غير أي كلمة SQL
    'query = f"[dbo].[{table}]"',
    # ٢) اسم جدول بدون تحقق، والكلمة SQL موجودة
    'query = f"SELECT * FROM {table_name}"',
    # ٣) قيمة بدون علامات تنصيص جوه شرط
    'query = f"SELECT * FROM T WHERE LGBR = {branch_code}"',
    # ٤) قيمة بين علامتي تنصيص (الشكل القديم)
    'query = f"SELECT * FROM T WHERE NAME = \'{customer}\'"',
    # ٥) اسم "آمن" بس مش متأكد إنه اتعيّن من safe_table
    'clean_tbl = "[dbo].[" + name\nquery = f"SELECT * FROM {clean_tbl}"',
    # ٦) رقم مش متحقق منه (TOP) — لازم يبقى parameter زي أي قيمة
    'query = f"SELECT TOP {limit} * FROM T"',
])
def test_the_guard_catches_the_known_bad_shapes(bad_source):
    assert find_problems(bad_source), f"الحارس مامسكش الحالة: {bad_source}"


@pytest.mark.parametrize("good_source", [
    'query = f"SELECT * FROM {safe_table(name)}"',
    'table_sql = qualified_table(strip_qualified_name(name))\nquery = f"SELECT * FROM {table_sql}"',
    'placeholders = ",".join(["?"] * len(values))\nquery = f"SELECT * FROM T WHERE A IN ({placeholders})"',
    'message = f"لا يوجد جدول مربوط بالفرع ({branch_name})"',
])
def test_the_guard_lets_safe_shapes_through(good_source):
    assert not find_problems(good_source), f"الحارس رفض حالة سليمة: {good_source}"


def test_no_sql_string_is_built_by_concatenation():
    problems = []
    for path in _python_files():
        with open(path, encoding="utf-8") as handle:
            source = handle.read()
        problems.extend(p for p in find_problems(source, os.path.relpath(path, ROOT)) if "+" in p)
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


def test_every_sql_safe_escape_hatch_has_a_reason():
    """الاستثناء لازم يكون مكتوب السبب — علامة من غير سبب مش مقبولة."""
    problems = []
    for path in _python_files():
        if path.endswith("test_sql_injection_sweep.py"):
            continue  # الملف ده هو اللي بيعرّف العلامة نفسها
        with open(path, encoding="utf-8") as handle:
            for number, line in enumerate(handle.read().splitlines(), 1):
                if "# noqa: sql-safe" not in line:
                    continue
                match = NOQA.search(line)
                if not match or not (match.group("reason") or "").strip():
                    problems.append(f"{os.path.relpath(path, ROOT)}:{number}")
    assert not problems, "استثناءات من غير سبب:\n" + "\n".join(problems)
