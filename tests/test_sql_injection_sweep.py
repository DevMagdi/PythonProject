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


def _target_names(target):
    return {node.id for node in ast.walk(target) if isinstance(node, ast.Name)}


def _comprehension_safe(node, safe_names):
    """
    قايمة متولدة: آمنة لو العنصر نفسه متحقق منه (quote_identifier(c))،
    أو لو المدخلات آمنة والعنصر آمن معاها (f":{c}" for c in self.COLUMNS).
    """
    if _is_safe_expression(node.elt, safe_names):
        return True
    inner = set(safe_names)
    for generator in node.generators:
        iterable = generator.iter
        safe_iterable = _is_safe_expression(iterable, safe_names) or _call_name(iterable) == "range"
        if not safe_iterable:
            return False
        inner |= _target_names(generator.target)
    return _is_safe_expression(node.elt, inner)


def _is_safe_expression(expr, safe_names):
    """التعبير ده مضمون إنه ميدخلش قيمة مستخدم في نص الاستعلام؟"""
    if isinstance(expr, ast.Constant):
        return True
    if isinstance(expr, ast.Call):
        name = _call_name(expr)
        if name in SAFE_CALLS:
            return True
        # join مسموح بس لو كل اللي بيتجمع متحقق منه (مش قيم خام)
        if name == "join":
            return all(_is_safe_expression(arg, safe_names) for arg in expr.args)
        return False
    if isinstance(expr, (ast.Name, ast.Attribute)):
        return ast.unparse(expr) in safe_names
    if isinstance(expr, ast.JoinedStr):
        return all(
            _is_safe_expression(part.value, safe_names)
            for part in expr.values if isinstance(part, ast.FormattedValue)
        )
    if isinstance(expr, ast.IfExp):
        return (_is_safe_expression(expr.body, safe_names)
                and _is_safe_expression(expr.orelse, safe_names))
    if isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.Add):
        return (_is_safe_expression(expr.left, safe_names)
                and _is_safe_expression(expr.right, safe_names))
    if isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.Mult):
        # ["?"] * len(values): العنصر ثابت والضرب عدد مرات
        return _is_safe_expression(expr.left, safe_names)
    if isinstance(expr, (ast.List, ast.Tuple, ast.Set)):
        return all(_is_safe_expression(item, safe_names) for item in expr.elts)
    if isinstance(expr, (ast.ListComp, ast.SetComp, ast.GeneratorExp)):
        return _comprehension_safe(expr, safe_names)
    return False


def _collect_assignments(nodes):
    """
    كل تعيينات نطاق واحد: (هدف، قيمة). قيمة None معناها تعيين غير موثوق
    (زي `x += ...`)، وأي اسم ليه تعيين واحد كده مبقاش آمن.

    مش بننزل جوه دوال/كلاسات متداخلة — كل نطاق ليه حساباته.
    """
    found = []

    def walk(node):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
                continue
            if isinstance(child, ast.Assign):
                found.extend((target, child.value) for target in child.targets)
            elif isinstance(child, ast.AnnAssign) and child.value is not None:
                found.append((child.target, child.value))
            elif isinstance(child, ast.AugAssign):
                found.append((child.target, None))
            walk(child)

    for node in nodes:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            continue
        if isinstance(node, ast.Assign):
            found.extend((target, node.value) for target in node.targets)
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            found.append((node.target, node.value))
        elif isinstance(node, ast.AugAssign):
            found.append((node.target, None))
        walk(node)
    return found


def _class_assignments(class_node):
    """
    تعيينات الكلاس: ثوابته + أي `self.X` بيتحط في أي دالة جواه.

    `self.X` بيتجمع من كل الدوال عشان التحليل يبقى مستقل عن ترتيب الدوال.
    """
    assignments = _collect_assignments(class_node.body)
    for node in class_node.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            assignments.extend(
                (target, value) for target, value in _collect_assignments(node.body)
                if isinstance(target, ast.Attribute)
            )
    return assignments


def _last_assignments(assignments):
    """لكل اسم: آخر تعيين له بترتيب الكود (المتغير المحلي بيحسب بآخر قيمة)."""
    ordered = sorted(
        ((target, value) for target, value in assignments),
        key=lambda item: getattr(item[0], "lineno", 0),
    )
    latest = {}
    for target, value in ordered:
        key = _scope_key(target)
        if key is not None:
            latest[key] = value
    return latest


def _scope_key(target):
    """مفتاح الاسم: اسم عادي، أو self.X لعنصر على الكائن."""
    if isinstance(target, ast.Name):
        return target.id
    if isinstance(target, ast.Attribute):
        return ast.unparse(target)
    return None


def _resolve(assignments, context, last_wins=False):
    """
    الأسماء الآمنة في نطاق.

    ``last_wins=True`` (المتغيرات المحلية): القيمة اللي بتوصل للاستعلام هي آخر
    تعيين. غير كده (ثوابت الكلاس وأسماء الموديول): **كل** تعيين لازم يكون آمن،
    لأن أي دالة تانية ممكن تعيد تعيينه بقيمة مستخدم.
    """
    if last_wins:
        latest = _last_assignments(assignments)
        return {
            key for key, value in latest.items()
            if value is not None and _is_safe_expression(value, context)
        }

    values = {}
    for target, value in assignments:
        key = _scope_key(target)
        if key is None:
            continue
        values.setdefault(key, []).append(value)

    return {
        key for key, items in values.items()
        if items and all(item is not None and _is_safe_expression(item, context) for item in items)
    }


def _analyze_scopes(tree):
    """
    تحليل بنطاقات: موديول / كلاس / دالة.

    الاسم آمن لو **كل** تعييناته في نطاقه آمنة (مش واحد منهم)، فإعادة تعيينه
    بقيمة مستخدم بترجّعه غير آمن.
    """
    module_assignments = _collect_assignments(tree.body)
    class_assignments = {}
    function_assignments = {}
    function_parent = {}  # id(function) -> id(function) اللي جواه
    enclosing = {}  # id(node) -> (class_id, function_id)

    def visit(node, class_id=None, function_id=None):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.ClassDef):
                class_assignments[id(child)] = _class_assignments(child)
                visit(child, id(child), None)
            elif isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                function_assignments[id(child)] = _collect_assignments(child.body)
                function_parent[id(child)] = function_id
                enclosing[id(child)] = (class_id, id(child))
                visit(child, class_id, id(child))
            else:
                enclosing[id(child)] = (class_id, function_id)
                visit(child, class_id, function_id)

    visit(tree)

    module_safe = set()
    class_safe = {class_id: set() for class_id in class_assignments}
    function_safe = {function_id: set() for function_id in function_assignments}

    for _ in range(4):  # نقاط تثبيت (سلاسل التعيينات)
        module_safe = _resolve(module_assignments, module_safe)
        for class_id, assignments in class_assignments.items():
            context = module_safe | class_safe[class_id]
            names = _resolve(assignments, context)
            # ثوابت الكلاس بتتقرأ من الدوال باسم self.X
            class_safe[class_id] = names | {f"self.{name}" for name in names if "." not in name}
        for function_id, assignments in function_assignments.items():
            class_id = enclosing.get(function_id, (None, None))[0]
            context = module_safe | (class_safe.get(class_id, set()) if class_id else set())
            # دالة جوه دالة: بتشوف متغيرات اللي جواها (closure) لو مش معرّفة عندها
            parent = function_parent.get(function_id)
            while parent is not None:
                context |= function_safe.get(parent, set())
                parent = function_parent.get(parent)
            context |= function_safe[function_id]
            function_safe[function_id] = _resolve(assignments, context, last_wins=True)

    # كل دالة بتورّث أسماء الدوال اللي جواها (closure) — بس أي اسم الابن بيعيّنه
    # بنفسه (حتى لو بقيمة مستخدم) بيتشال من الموروث: مش بنثق في نسخة الأب.
    effective = {}
    assigned = {}
    for function_id, assignments in function_assignments.items():
        own = {key for key in (_scope_key(target) for target, _ in assignments) if key}
        inherited = set()
        parent = function_parent.get(function_id)
        while parent is not None:
            inherited |= function_safe.get(parent, set())
            parent = function_parent.get(parent)
        effective[function_id] = set(function_safe[function_id]) | (inherited - own)
        assigned[function_id] = own

    return module_safe, class_safe, effective, enclosing, assigned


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
    module_safe, class_safe, function_safe, enclosing, assigned = _analyze_scopes(tree)
    problems = []

    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr) and _looks_like_sql(node):
            if _has_reasoned_escape(lines, node):
                continue
            class_id, function_id = enclosing.get(id(node), (None, None))
            own = assigned.get(function_id, set()) if function_id else set()
            context = set(module_safe) - own
            if class_id:
                context |= class_safe.get(class_id, set()) - own
            if function_id:
                context |= function_safe.get(function_id, set())
            for part in node.values:
                if not isinstance(part, ast.FormattedValue):
                    continue
                if _is_safe_expression(part.value, context):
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
    # S1: اسم متأكد في دالة، وبعدين اتعاد تعيينه بقيمة مستخدم في دالة تانية
    'def a():\n    t = safe_table(x)\ndef b():\n    t = user_input\n    return f"SELECT * FROM {t}"',
    # S2: join على قيم خام
    'sep = ","\nvalues = get_values()\nquery = f"SELECT * FROM T WHERE A IN ({sep.join(values)})"',
    # S3: جزء اتبني بـ += وبعدها دخل الاستعلام
    'frag = "SELECT"\nfrag += user_input\nquery = f"SELECT * FROM {frag}"',
    # S5: اسم شكله placeholders بس محتواه قيمة مستخدم
    'placeholders = user_input\nquery = f"SELECT * FROM T WHERE A IN ({placeholders})"',
    # S7: اسم آمن في الدالة الأم، والابن بيعيد تعيينه بقيمة مستخدم
    'def outer():\n    t = safe_table(x)\n    def inner():\n        t = user_input\n'
    '        return f"SELECT * FROM {t}"\n    return inner',
    # S6: self.X آمن في دالة واتعاد تعيينه في دالة تانية
    'class C:\n    def __init__(self):\n        self.t = safe_table(x)\n    def bad(self):\n'
    '        self.t = user_input\n    def q(self):\n        return f"SELECT * FROM {self.t}"',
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
    (screen_queries.cheques_and_promissory_rows, ("001", PAYLOAD, PAYLOAD)),
    (screen_queries.company_code_exists, (PAYLOAD,)),
    (screen_queries.company_name_rows, (PAYLOAD,)),
    (screen_queries.company_records,
     (screen_queries.SAVED_COMPANIES_TABLE, PAYLOAD)),
    (screen_queries.securities_movement_rows, (PAYLOAD, PAYLOAD, PAYLOAD, PAYLOAD, PAYLOAD)),
    (screen_queries.securities_duplicate_day_query, (PAYLOAD, PAYLOAD)),
    (screen_queries.securities_client_numbers_by_name, (PAYLOAD, PAYLOAD)),
    (screen_queries.securities_company_row, (PAYLOAD,)),
    (screen_queries.securities_balance_row, (PAYLOAD, PAYLOAD, PAYLOAD, PAYLOAD, PAYLOAD)),
    (screen_queries.securities_balance_delta_update,
     (1, "add", PAYLOAD, PAYLOAD, PAYLOAD, PAYLOAD, PAYLOAD, PAYLOAD, PAYLOAD)),
    (screen_queries.securities_history_insert,
     (PAYLOAD, PAYLOAD, PAYLOAD, PAYLOAD, PAYLOAD, 1, "2", PAYLOAD, PAYLOAD, PAYLOAD, PAYLOAD)),
    (screen_queries.securities_history_duplicate_count,
     (PAYLOAD, PAYLOAD, PAYLOAD, PAYLOAD, PAYLOAD, PAYLOAD, "2", 1)),
    (screen_queries.securities_next_serial_query,
     (PAYLOAD, PAYLOAD, PAYLOAD, PAYLOAD, PAYLOAD, PAYLOAD)),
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


def test_escape_markers_are_exactly_four_and_all_in_etl_db():
    """
    كل استثناء من الحارس محسوب: أربعة بس، كلهم في etl_db.

    الأربعة كلهم نفس الحالة: نص SQL ثابت، وأسماء الجداول بتعدي على
    ``quote_identifier``، والقيم كلها parameters مربوطة:
    1. عد الصفوف الجديدة (``_count_rows_sql``).
    2. INSERT في جدول الوجهة (``insert_rows``).
    3. INSERT في فهرس التكرار (``insert_index``).
    4. عد شكل الدفعة: offered/candidates (``_batch_shape_sql``) — اللي بيخلي
       عدد الصفوف اللي اتشالت معروف بدل ما يتشال بصمت.

    أي استثناء خامس لازم يتناقش مع المراجع، مش يتضاف بصمت.
    """
    markers = []
    for path in _python_files():
        if path.endswith("test_sql_injection_sweep.py"):
            continue
        with open(path, encoding="utf-8") as handle:
            for number, line in enumerate(handle.read().splitlines(), 1):
                if NOQA.search(line):
                    markers.append((os.path.relpath(path, ROOT), number))

    assert len(markers) == 4, markers
    assert {name for name, _ in markers} == {"etl_db.py"}, markers
