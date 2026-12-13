# -*- coding: utf-8 -*-
"""
اختبارات ملفات النشر: سكربتات SQL والـ CI.

السكربتات دي بتتكتب بإيد ومحدش بيشغّلها في الاختبارات، فأقل حاجة نتأكد إنها
موجودة، وإن أسماء الجداول فيها مطابقة لللي الكود بيعمله فعلاً — عشان ما يحصلش
 drift بين السكربت والبرنامج.
"""
import os
import re
from pathlib import Path

import audit_log
import etl_db

ROOT = Path(__file__).parents[1]


def _text(relative_path):
    return (ROOT / relative_path).read_text(encoding="utf-8")


def test_the_system_table_script_matches_the_tables_the_code_creates():
    script = _text("deploy/sql/create_system_tables.sql")
    tables = [
        audit_log.DEFAULT_TABLE,
        etl_db.SqlTarget.INDEX_TABLE,
        etl_db.SqlTarget.FILES_LOG_TABLE,
        etl_db.SqlTarget.RUNS_TABLE,
    ]
    for table in tables:
        assert f"dbo.{table}" in script, f"{table} مش موجود في سكربت الإنشاء"


def test_the_privilege_script_covers_the_log_table_and_the_system_tables():
    script = _text("deploy/sql/least_privilege.sql")
    log_table = audit_log.DEFAULT_TABLE
    assert f"dbo.{log_table}" in script
    for table in (etl_db.SqlTarget.INDEX_TABLE, etl_db.SqlTarget.FILES_LOG_TABLE,
                  etl_db.SqlTarget.RUNS_TABLE):
        assert f"dbo.{table}" in script

    # السجل: البرنامج بيكتب وينضف بنفسه، فالصلاحيات دي موجودة افتراضياً
    grant = re.search(r"GRANT INSERT, SELECT, DELETE ON dbo\.(\w+) TO FGS_RUNTIME", script)
    assert grant and grant.group(1) == log_table
    # والبديل (job على السيرفر بدل DELETE) موثّق في نفس الملف
    assert "FGS_APP_LOG_retention" in script
    revoke = re.search(r"REVOKE DELETE ON dbo\.(\w+)", script)
    assert revoke and revoke.group(1) == log_table


def test_the_privilege_script_lists_what_it_does_not_grant():
    """السكربت لازم يقول بصراحة إيه اللي لسه محتاج صلاحية أعلى."""
    script = _text("deploy/sql/least_privilege.sql")
    for needed in ("SELECT على جداول البنك", "db_ddladmin", "sp_rename"):
        assert needed in script, needed


def test_the_sql_scripts_are_balanced():
    for name in ("create_system_tables.sql", "least_privilege.sql"):
        text = _text(f"deploy/sql/{name}")
        assert text.count("/*") == text.count("*/"), name
        assert text.lower().count("begin") >= text.lower().count("\nend"), name


def test_the_ci_workflow_exists_and_runs_the_suite_on_both_oses():
    workflow = _text(".github/workflows/tests.yml")
    assert "ubuntu-latest" in workflow
    assert "windows-latest" in workflow
    assert "pytest" in workflow
    assert "requirements.txt" in workflow


def test_the_paperwork_files_exist():
    for name in ("LICENSE", "CHANGELOG.md", "SECURITY.md"):
        assert (ROOT / name).exists(), name


def test_security_doc_states_the_retention_policy():
    text = _text("SECURITY.md")
    assert "retention_days" in text
    assert "30" in text
