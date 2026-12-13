# -*- coding: utf-8 -*-
"""
التشغيلات المعلّقة: جلسة سيتركس اتقطعت → السطر فضل RUNNING للأبد.

الحل: جملة تنضيف واحدة بتقفل التشغيل اللي مافيهوش أي نشاط لمدة محددة،
من غير أي عمود جديد ومن غير DDL.
"""
import ast
import io
import os

import etl_db


def test_the_sweep_only_touches_running_rows():
    sql = etl_db.stale_run_sweep_sql()
    assert "WHERE STATUS = 'RUNNING'" in sql
    assert "SET STATUS = 'ABANDONED'" in sql


def test_the_sweep_needs_a_long_idle_window():
    sql = etl_db.stale_run_sweep_sql()
    assert "DATEADD(minute, -:idle_minutes, GETDATE())" in sql
    assert etl_db.STALE_RUN_IDLE_MINUTES >= 5


def test_recent_activity_keeps_a_run_alive():
    """لو فيه ملف اتسجل قريب، التشغيل مش معلّق."""
    sql = etl_db.stale_run_sweep_sql()
    assert "NOT EXISTS" in sql
    assert "f.PROCESSED_AT > DATEADD(minute, -:idle_minutes, GETDATE())" in sql


def test_the_sweep_is_one_statement_and_has_no_ddl():
    sql = etl_db.stale_run_sweep_sql()
    assert sql.count(";") <= 1
    for forbidden in ("ALTER TABLE", "CREATE TABLE", "DROP ", "ADD "):
        assert forbidden not in sql


def test_a_new_run_sweeps_first():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with io.open(os.path.join(root, "etl_db.py"), encoding="utf-8") as handle:
        tree = ast.parse(handle.read())
    start_run = next(n for n in ast.walk(tree)
                     if isinstance(n, ast.FunctionDef) and n.name == "start_run")
    calls = {n.func.attr for n in ast.walk(start_run)
             if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)}
    assert "sweep_stale_runs" in calls


def test_the_sweep_failure_does_not_stop_a_run():
    """التنضيف لو فشل، التشغيل يكمل."""
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with io.open(os.path.join(root, "etl_db.py"), encoding="utf-8") as handle:
        tree = ast.parse(handle.read())
    start_run = next(n for n in ast.walk(tree)
                     if isinstance(n, ast.FunctionDef) and n.name == "start_run")
    handlers = [n for n in ast.walk(start_run) if isinstance(n, ast.ExceptHandler)]
    assert handlers, "نداء التنضيف مش محمي بـtry"
