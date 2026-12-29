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
    for name in ("create_system_tables.sql", "least_privilege.sql",
                 "read_committed_snapshot.sql",
                 "diagnose_header_lookup.sql", "index_header_lookup.sql",
                 "create_cancelled_clients_lookup.sql",
                 "cancelled_clients_nightly_job.sql",
                 "index_cheques_and_promissory.sql",
                 "index_brokerage_companies.sql",
                 "index_securities_movement.sql"):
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


def test_the_header_index_script_covers_exactly_what_the_code_queries():
    """
    سكربت الفهرس وسكربت التشخيص لازم يفضلوا متطابقين مع استعلام الكود:
    نفس العمود اللي في WHERE (EBCLNT) ونفس الأعمدة اللي في SELECT.
    """
    import statement_balance

    index_script = _text("deploy/sql/index_header_lookup.sql")
    diagnose_script = _text("deploy/sql/diagnose_header_lookup.sql")
    query = statement_balance.client_header_cancelled_query("dbo.TBL_cairo")

    assert "EBCLNT = :client_no" in query
    for column in ("EBCLNT", "EBNAME", "EBADRS1", "EBADRS2", "EBADRS3", "EBADRS4"):
        assert column in query.upper(), column
        assert column in index_script.upper(), column
        assert column in diagnose_script.upper(), column

    # ترتيب المفاتيح في الفهرس = ترتيب الشرط في الكود: EBBR الأول وبعده EBCLNT.
    key = re.search(r"\(EBBR,\s*EBCLNT\)\s*INCLUDE", index_script)
    assert key, "مفتاح الفهرس لازم يكون (EBBR, EBCLNT)"
    assert query.index("EBBR = :branch_no") < query.index("EBCLNT = :client_no")


def test_the_index_script_is_dry_run_by_default():
    """سكربت DDL على جدول حركات مايتنفذش بالغلط."""
    script = _text("deploy/sql/index_header_lookup.sql")
    assert re.search(r"DECLARE\s+@dry_run\s+bit\s*=\s*1", script)
    assert "sp_executesql" in script


# ---------------------------------------------------------------------------
# جدول الأسماء الملغاة: السكربت لازم يطابق اللي الكود بيسأله بالحرف
# ---------------------------------------------------------------------------
def _lookup_script():
    return _text("deploy/sql/create_cancelled_clients_lookup.sql")


def test_the_lookup_script_creates_the_table_the_code_queries():
    """
    اسم الجدول في الكود هو نفسه اللي في السكربت — وإلا الشاشة تفضل على
    الاستعلام القديم (البطيء) ومحدش ياخد باله.
    """
    import statement_balance

    script = _lookup_script()
    table = statement_balance.CANCELLED_LOOKUP_TABLE.strip("[]").replace("].[", ".")
    assert f"CREATE TABLE {table}" in script, table
    assert statement_balance.CANCELLED_LOOKUP_TABLE in \
        statement_balance.client_cancelled_lookup_query()
    assert statement_balance.CANCELLED_LOOKUP_TABLE in \
        statement_balance.cancelled_lookup_probe_query()


def test_the_lookup_table_columns_cover_what_the_code_selects():
    import statement_balance

    script = _lookup_script().upper()
    query = statement_balance.client_cancelled_lookup_query().upper()
    for column in ("EBBR", "EBCLNT", "EBNAME", "EBADRS1", "EBADRS2", "EBADRS3", "EBADRS4"):
        assert column in query, column
        assert column in script, column


def test_the_lookup_table_key_is_branch_and_client():
    """المفتاح الأساسي (EBBR, EBCLNT) — نفس ترتيب شرط الكود."""
    import re

    script = _lookup_script()
    key = re.search(r"PRIMARY KEY CLUSTERED\s*\(EBBR,\s*EBCLNT\)", script)
    assert key, "المفتاح لازم يكون (EBBR, EBCLNT)"


def test_the_refresh_takes_the_newest_row_per_client():
    """الاسم الأحدث لكل عميل: ROW_NUMBER على (EBBR, EBCLNT) مرتّب بـSYS_ID."""
    import re

    script = _lookup_script()
    assert re.search(r"ROW_NUMBER\(\)\s*OVER\s*\(\s*PARTITION BY EBBR, EBCLNT\s+ORDER BY SYS_ID DESC\s*\)",
                     script), "الترتيب لازم يكون أكبر SYS_ID"
    assert "WHERE RN = 1" in script
    assert "EBCLNT IS NOT NULL" in script, "الصفوف اللي EBCLNT فيها فاضي مش ملغاة"


def test_the_refresh_swaps_inside_a_transaction_and_never_empties_the_table():
    """
    البناء في جدول مؤقت، والتبديل (مسح + إدخال) في ترانزاكشن واحد — عشان
    القارئ مايشوفش الجدول فاضي في نص التحديث.
    """
    script = _lookup_script()
    assert "TBL_CancelledClients_Stage" in script
    begin = script.index("BEGIN TRANSACTION")
    delete = script.index("DELETE FROM dbo.TBL_CancelledClients;")
    # الإدخال في الجدول نفسه، مش في جدول البناء (اسمه بيبدأ بنفس النص)
    insert = script.index("INSERT INTO dbo.TBL_CancelledClients\n")
    commit = script.index("COMMIT TRANSACTION")
    assert begin < delete < insert < commit


def test_the_refresh_refuses_to_write_an_empty_result():
    """مسح رجع صفر صف = حاجة غلط: الجدول القديم يفضل، والتحديث يفشل بصوت."""
    script = _lookup_script()
    assert "@rows = 0" in script
    assert "RAISERROR" in script
    guard = script.index("@rows = 0")
    swap = script.index("BEGIN TRANSACTION")
    assert guard < swap, "فحص الصفر لازم يكون قبل التبديل"


def test_the_lookup_scripts_never_touch_the_movement_table():
    """
    وعد للمستخدم: جدول الحركات مايتعدلش. السكربتات دي بتقرا منه بس.
    """
    import re

    for name in ("create_cancelled_clients_lookup.sql", "cancelled_clients_nightly_job.sql"):
        script = _text(f"deploy/sql/{name}")
        for statement in re.findall(r"\b(ALTER TABLE|UPDATE|DELETE FROM|TRUNCATE TABLE|DROP TABLE)\s+"
                                    r"(?:\[?dbo\]?\.)?\[?(\w+)", script, re.IGNORECASE):
            verb, table = statement
            assert table.lower() in ("tbl_cancelledclients", "tbl_cancelledclients_stage"), \
                f"{name}: {verb} على {table}"


def test_the_nightly_job_runs_the_refresh_on_a_schedule():
    script = _text("deploy/sql/cancelled_clients_nightly_job.sql")
    assert "usp_RefreshCancelledClients" in script
    assert "sp_add_job" in script and "sp_add_jobstep" in script
    assert "sp_add_schedule" in script and "sp_attach_schedule" in script
    assert "freq_type" in script
    assert "sp_delete_job" in script, "السكربت لازم يبقى آمن لو اتشغّل مرتين"


def test_the_lookup_script_grants_select_to_the_runtime_role():
    script = _lookup_script()
    assert "GRANT SELECT ON dbo.TBL_CancelledClients TO FGS_RUNTIME" in script


def test_the_refresh_reads_every_branch_table_not_one_hard_coded_table():
    """
    البنك عنده جدول حركة لكل فرع. لو السكربت قرا جدول واحد، كل عميل ملغي في
    فرع تاني بيطلع «مش ملغي» من غير أي خطأ — أسوأ نوع غلط.
    """
    script = _lookup_script()
    assert "JOIN dbo.TBL_Branches" in script, "القايمة لازم تيجي من TBL_Branches"
    assert "FROM dbo.TBL_cairo" not in script, "جدول واحد مكتوب بالنص"
    assert "UNION ALL" in script, "كل الجداول بتتقرا مع بعض"


def test_the_refresh_names_the_table_when_sys_id_is_missing():
    """SYS_ID مش مضمون: الفحص بيسمّي الجدول بدل ما الترتيب يفشل بخطأ غامض."""
    script = _lookup_script()
    assert "COL_LENGTH(" in script
    assert "SYS_ID" in script
    assert "@missing_sys_id" in script
    assert "RAISERROR(N'الجدول %s" in script, "الرسالة لازم تسمّي الجدول"


def test_the_refresh_does_not_assume_the_address_columns_exist():
    """أعمدة العنوان بتتحط لو موجودة، وإلا NULL — مش شرط في كل جدول فرع."""
    script = _lookup_script()
    for column in ("EBADRS1", "EBADRS2", "EBADRS3", "EBADRS4"):
        assert f"COL_LENGTH(@full, N'{column}')" in script, column
        assert f"CAST(NULL AS NVARCHAR(200)) AS {column}" in script, column


def test_the_empty_stub_procedure_shouts_instead_of_doing_nothing():
    """
    الهيكل اللي بيتعمل أول مرة (قبل الـALTER) بيرمي خطأ. لو حد شغّل نص الملف
    بس، أول تنفيذ بيقول السبب بدل ما يعدي كأنه نجح.
    """
    script = _lookup_script()
    stub = script[script.index("IF OBJECT_ID('dbo.usp_RefreshCancelledClients', 'P') IS NULL"):]
    stub = stub[:stub.index("GO")]
    assert "RAISERROR(" in stub, "الهيكل بيسكت من غير ما يقول حاجة"


# ---------------------------------------------------------------------------
# فهرس شاشة «الشيكات والكمبيالات»
# ---------------------------------------------------------------------------
def test_the_cheques_index_script_covers_exactly_what_the_code_queries():
    """
    مفاتيح الفهرس = مفاتيح شرط الكود وبنفس الترتيب، والأعمدة المعروضة بتروح
    INCLUDE، وفهرس الأسماء بيغطي الـOUTER APPLY — وإلا البحث هيدفع مسح.
    """
    import screen_queries

    script = _text("deploy/sql/index_cheques_and_promissory.sql").upper()
    query, _params = screen_queries.cheques_and_promissory_rows("001", "1", "0")
    upper_query = query.upper()

    assert "CP.CBR IN (:BRANCH_0, :BRANCH_1, :BRANCH_2)" in upper_query
    assert "CP.CCLNT IN (:CLIENT_0, :CLIENT_1, :CLIENT_2, :CLIENT_3)" in upper_query
    assert "CP.CCUR = :CURRENCY" in upper_query
    where = upper_query[upper_query.index("WHERE CP.CBR"):]
    assert where.index("CP.CBR") < where.index("CP.CCLNT") < where.index("CP.CCUR")

    # مفاتيح جدول الشيكات بالترتيب، وأعمدة العرض في INCLUDE
    assert "N'CBR, CCLNT, CCUR'" in script
    for column in ("CCHNO", "CCOD1", "CCLIENT", "CGL", "CSUB", "CDAT1", "CDAT4",
                   "CAMT1", "CCOD5", "CSEQ", "CYYY"):
        assert column in script, column

    # فهرس جدول الأسماء اللي الـOUTER APPLY بيدور بيه
    assert "OUTER APPLY" in upper_query
    assert "N'BCLNT'" in script
    assert "N'BNAME'" in script

    # نفس أسماء الجداول اللي في ثوابت البايثون — مش نسخة تانية من الاسم
    assert screen_queries.CHEQUES_AND_PROMISSORY_TABLE.upper() in script
    assert screen_queries.CLIENT_NAMES_TABLE.upper() in script


def test_the_cheques_index_script_is_dry_run_by_default():
    """سكربت DDL على جدول حركات مايتنفذش بالغلط."""
    script = _text("deploy/sql/index_cheques_and_promissory.sql")
    assert re.search(r"DECLARE\s+@dry_run\s+bit\s*=\s*1", script)
    assert "sp_executesql" in script


def test_the_cheques_index_script_says_what_to_do_when_the_key_does_not_fit():
    """
    لو أي عمود مفتاحي nvarchar(max)، أو مجموع المفاتيح عدّى 900 بايت، الفهرس
    مستحيل — والسكربت لازم يقولها ويوجّه لجدول البحث زي الأسماء الملغاة.
    """
    script = _text("deploy/sql/index_cheques_and_promissory.sql")
    assert "nvarchar(max)" in script
    assert "max_length = -1" in script
    assert "900" in script
    assert "create_cancelled_clients_lookup.sql" in script


# ---------------------------------------------------------------------------
# فهرس شاشة «تسجيل شركات الأوراق المالية»
# ---------------------------------------------------------------------------
def test_the_brokerage_index_script_covers_exactly_what_the_code_queries():
    """
    مفتاح الفهرس = شرط الكود (ccom)، والأعمدة التسعة اللي الشاشة بتعرضها INCLUDE،
    واسم الجدول من ثابت البايثون نفسه — مش نسخة تانية من الاسم.
    """
    import screen_queries

    script = _text("deploy/sql/index_brokerage_companies.sql")
    query, _params = screen_queries.brokerage_company_rows("1001")

    assert "WHERE ccom IN (:company_0, :company_1, :company_2, :company_3)" in query
    assert screen_queries.BROKERAGE_COMPANIES_TABLE in script
    assert "N'ccom'" in script

    for column in screen_queries.BROKERAGE_COMPANY_COLUMNS:
        assert column in query, column
        assert column in script, column


def test_the_brokerage_index_script_is_dry_run_by_default():
    """سكربت DDL مايتنفذش بالغلط."""
    script = _text("deploy/sql/index_brokerage_companies.sql")
    assert re.search(r"DECLARE\s+@dry_run\s+bit\s*=\s*1", script)
    assert "sp_executesql" in script


def test_the_brokerage_index_script_says_what_to_do_when_the_key_does_not_fit():
    """
    لو ccom نوعه nvarchar(max)، أو طوله عدّى 900 بايت، الفهرس مستحيل — والسكربت
    لازم يقولها ويوجّه لجدول البحث زي الأسماء الملغاة.
    """
    script = _text("deploy/sql/index_brokerage_companies.sql")
    assert "nvarchar(max)" in script
    assert "max_length = -1" in script
    assert "900" in script
    assert "create_cancelled_clients_lookup.sql" in script


# ---------------------------------------------------------------------------
# فهارس شاشة «حركة أوراق مالية»
# ---------------------------------------------------------------------------
def test_the_securities_index_script_covers_exactly_what_the_code_queries():
    """
    مفاتيح الفهارس = شروط الاستعلام بالظبط، وأسماء الجداول والأعمدة من ثوابت
    البايثون نفسها: سجل الحركات والرصيد وجدول الشركات.
    """
    import screen_queries

    script = _text("deploy/sql/index_securities_movement.sql")
    query, _params = screen_queries.securities_movement_rows("001", "1001", "55", "10", "1")

    for table in (screen_queries.SECURITIES_HISTORY_TABLE,
                  screen_queries.SECURITIES_BALANCE_TABLE,
                  screen_queries.SECURITIES_COMPANY_TABLE):
        assert table in script, table

    for key in ("branch", "account", "file_no", "company", "currency"):
        column = screen_queries.SECURITIES_HISTORY_COLUMNS[key]
        assert column in query, column
        assert f"N'{column}'" in script, column

    # أعمدة العرض اللي الشاشة بتقراها من السجل
    for key in ("operation", "serial", "date", "time", "cancel_code"):
        assert f"N'{screen_queries.SECURITIES_HISTORY_COLUMNS[key]}'" in script, key

    for gone in ("FSPFTRPT", "FSPFIWPM", "FSPCOMPM"):
        assert gone not in script.upper()


def test_the_securities_index_script_is_dry_run_by_default():
    script = _text("deploy/sql/index_securities_movement.sql")
    assert re.search(r"DECLARE\s+@dry_run\s+bit\s*=\s*1", script)
    assert "sp_executesql" in script


def test_the_history_index_leads_with_the_branch_then_the_file():
    """
    ترتيب المفاتيح مقصود: NBR بعدين NCLNT بعدين NDOC، لأن عدّ تكرار الملف
    بيفلتر على الفرع والملف بس. الاستعلام الخمسة كلهم IN فالسيك بتاعه شغّال،
    والعدّ بيلاقي الفرع والملف في أول الفهرس.
    """
    script = _text("deploy/sql/index_securities_movement.sql")

    assert "(N'tbl_companiestransactionsHistory', 1, N'NBR')" in script
    assert "(N'tbl_companiestransactionsHistory', 2, N'NCLNT')" in script
    assert "(N'tbl_companiestransactionsHistory', 3, N'NDOC')" in script
    assert "N'NBR, NCLNT, NDOC, NCOM, NCUR'" in script


def test_the_securities_grants_cover_the_company_and_currency_tables():
    """
    الصلاحيات اللي الشاشة محتاجاها فعلًا: قراءة جدول الشركات وقائمة العملات،
    والكتابة على جدولَي الرصيد والسجل. كل منحة جوه OBJECT_ID guard برسالة
    تحذير لو الجدول مش موجود.
    """
    script = _text("deploy/sql/least_privilege.sql")

    assert "GRANT SELECT ON dbo.tbl_companiesBrokerage TO FGS_RUNTIME" in script
    assert "GRANT SELECT ON dbo.TBL_Currency TO FGS_RUNTIME" in script
    assert "GRANT SELECT, UPDATE ON dbo.tbl_companiestransactionUpdate TO FGS_RUNTIME" in script
    assert "GRANT SELECT, INSERT ON dbo.tbl_companiestransactionsHistory TO FGS_RUNTIME" in script

    for table in ("tbl_companiesBrokerage", "TBL_Currency",
                  "tbl_companiestransactionUpdate", "tbl_companiestransactionsHistory"):
        guard = "IF OBJECT_ID(N'dbo.%s') IS NOT NULL" % table
        assert guard in script, table
        assert "تحذير: جدول %s مش موجود" % table in script, table


def test_the_history_index_keeps_the_max_plus_one_lock_narrow():
    """
    فهرس جدول السجل: الخمسة مفاتيح + NDATE + NSEQ، بنفس ترتيب شرط الحفظ، عشان
    قفل MAX+1 يبقى على مدى صغير. الفهرس عادي مش UNIQUE، والـUNIQUE مكتوب
    كملاحظة وقرار البنك.
    """
    import screen_queries

    script = _text("deploy/sql/index_securities_movement.sql")

    assert screen_queries.SECURITIES_HISTORY_TABLE in script
    columns = screen_queries.SECURITIES_HISTORY_COLUMNS
    keys = ", ".join(columns[key] for key in
                     ("branch", "account", "file_no", "company", "currency",
                      "date", "serial"))
    assert f"N'{keys}'" in script, keys
    for key in ("branch", "account", "file_no", "company", "currency", "date", "serial"):
        assert f"N'{columns[key]}'" in script, columns[key]

    # الفهرس عادي افتراضيًا، وUNIQUE متساب قراره للبنك
    assert "N'UNIQUE ' + */" in script
    assert "UNIQUE" in script
    assert "max_length = -1" in script
    assert "900" in script


def test_the_securities_index_script_says_what_to_do_when_the_key_does_not_fit():
    script = _text("deploy/sql/index_securities_movement.sql")
    assert "max_length = -1" in script
    assert "900" in script
    assert "create_cancelled_clients_lookup.sql" in script
    # قاعدة قديمة: مفيش STRING_SPLIT في الكود (بيتشرح في تعليق بس)
    assert "FROM STRING_SPLIT" not in script


def test_the_privilege_script_grants_the_write_screen_its_two_tables():
    """
    أول شاشة بتكتب على بيانات البنك: UPDATE على الرصيد وINSERT في السجل،
    والأسماء من ثوابت البايثون نفسها.
    """
    import screen_queries

    script = _text("deploy/sql/least_privilege.sql")

    # الأسماء دي هي نفسها ثوابت البايثون (الاختبار اللي تحت بيثبت ده)
    assert screen_queries.SECURITIES_BALANCE_TABLE == "tbl_companiestransactionUpdate"
    assert screen_queries.SECURITIES_HISTORY_TABLE == "tbl_companiestransactionsHistory"
    assert "GRANT SELECT, UPDATE ON dbo.tbl_companiestransactionUpdate" in script
    assert "GRANT SELECT, INSERT ON dbo.tbl_companiestransactionsHistory" in script
    # مفيش DELETE على بيانات البنك
    assert "DELETE ON dbo.tbl_companiestransactionsHistory" not in script
    assert "DELETE ON dbo.tbl_companiestransactionUpdate" not in script
