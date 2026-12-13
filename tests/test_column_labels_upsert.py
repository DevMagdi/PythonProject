# -*- coding: utf-8 -*-
"""
تسميات الأعمدة في SYS_COLUMN_LABELS بتتكتب بجملة upsert واحدة.

قبل كده: UPDATE، ولو مافيش صف INSERT منفصل. مستخدمين اتنين بيستوردوا نفس
الوجهة في نفس اللحظة كانوا ممكن يتصادموا على المفتاح الأساسي، فالتشغيل التاني
يفشل بدل ما يحدّث التسمية.
"""
import ast
import io
import os

import etl_db


def test_the_statement_is_a_single_guarded_upsert():
    sql = etl_db.column_label_upsert_sql("SYS_COLUMN_LABELS")
    assert "WITH (UPDLOCK, HOLDLOCK)" in sql
    assert "IF @@ROWCOUNT = 0" in sql
    assert "INSERT INTO" in sql
    assert "SYS_COLUMN_LABELS" in sql
    assert "NOLOCK" not in sql


def test_the_write_is_one_execute_per_label():
    """مفيش UPDATE وبعده INSERT منفصلين — جملة واحدة بس."""
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with io.open(os.path.join(root, "etl_db.py"), encoding="utf-8") as handle:
        tree = ast.parse(handle.read())

    method = next(n for n in ast.walk(tree)
                  if isinstance(n, ast.FunctionDef) and n.name == "record_column_labels")
    executes = [n for n in ast.walk(method)
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                and n.func.attr == "execute"]
    assert len(executes) == 1, f"المفروض جملة واحدة لكل تسمية، لقيت {len(executes)}"


def test_no_ddl_is_added_by_the_upsert():
    sql = etl_db.column_label_upsert_sql("SYS_COLUMN_LABELS")
    for forbidden in ("ALTER TABLE", "CREATE TABLE", "DROP", "NVARCHAR(MAX)"):
        assert forbidden not in sql
