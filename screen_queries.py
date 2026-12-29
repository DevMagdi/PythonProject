# -*- coding: utf-8 -*-
"""
screen_queries — جمل SQL الخاصة بالشاشات، مكتوبة مرة واحدة وقابلة للاختبار.

القاعدتان اللي كل استعلام هنا بيمشي عليها:

1. **أي قيمة يدخلها المستخدم تروح كـ parameter**، ومابتتحطش أبداً جوه نص الـ SQL.
   ده بيمنع حقن SQL حتى لو المستخدم كتب `' OR 1=1 --`.
2. **أي اسم جدول جاي من الداتابيز (metadata)** بيعدي على `utils.safe_table`
   اللي بيرفض الأقواس والفواصل وعلامات التنصيص ويحط الأقواس المربعة.

الملف ده منطق نقي (مفيش tkinter ولا pandas)، فالاختبارات بتشغّله مباشرة.
"""
import re

import statement_balance
from utils import quote_identifier, safe_table


def _text(value):
    """نص نظيف للقيمة اللي رايحة كـ parameter."""
    return "" if value is None else str(value).strip()


def branch_table(branch_code):
    """
    اسم جدول العملاء المرتبط بكود الفرع.

    بيرجع (sql, params).
    """
    sql = (
        "SELECT TableName FROM [dbo].[TBL_Branches] "
        "WHERE BranchCode = :branch"
    )
    return sql, {"branch": _text(branch_code)}


def client_name(table, cust_str, cust_int_str):
    """اسم العميل من جدول الفرع — بالشكلين النصي والرقمي لنفس الرقم."""
    sql = (
        f"SELECT TOP 1 BNAME FROM {safe_table(table)} "
        "WHERE BCLNT = :cust OR BCLNT = :cust_int"
    )
    return sql, {"cust": _text(cust_str), "cust_int": _text(cust_int_str)}


def guarantees_rows(branch_code, cust_str, cust_int_str, currency_code, year):
    """خطابات الضمان لعميل في فرع وعملة وسنة محددة."""
    sql = f"""
        SELECT LGNO, LGTYPE, LGVAL, LGCVRP, LGCVAL, LGCINV, LGIDAT, LGDUDT, LGBNAM
        FROM [dbo].[TBL_gurantees]
        WHERE LGBR = :branch
          AND (LGCNO = :cust OR LGCNO = :cust_int)
          AND LGCUR = :currency
          AND LGIDAT <= :year_end
    """
    return sql, {
        "branch": _text(branch_code),
        "cust": _text(cust_str),
        "cust_int": _text(cust_int_str),
        "currency": _text(currency_code),
        "year_end": f"{_text(year)}-12-31",
    }


def defaulted_clients_rows(branch_code, cust_str, cust_int_str):
    """العملاء المتعثرون لعميل في فرع."""
    sql = """
        SELECT Dcur, ddat, Dname, dcod, dtel1, dtel2, ddat1, ddat2,
               dno, damt1, damt2, damt3, damt4, damt5, damt6, damt7, damt8, damt9, damt10, dclntm
        FROM [dbo].[tbl_defaulted_customers]
        WHERE DBR = :branch
          AND (Dclnt = :cust OR Dclnt = :cust_int)
    """
    return sql, {
        "branch": _text(branch_code),
        "cust": _text(cust_str),
        "cust_int": _text(cust_int_str),
    }


def sponsors_rows(branch_code, currency_code, cust_str, cust_int_str):
    """الكفلاء لعميل في فرع وعملة."""
    sql = """
        SELECT fclntk, fclntm, fnam
        FROM [dbo].[tbl_sponsers]
        WHERE fbr = :branch
          AND fcur = :currency
          AND (fclnt = :cust OR fclnt = :cust_int)
    """
    return sql, {
        "branch": _text(branch_code),
        "currency": _text(currency_code),
        "cust": _text(cust_str),
        "cust_int": _text(cust_int_str),
    }


def returned_cheques_rows(branch_code, cust_str, cust_int_str):
    """الشيكات المرتدة لعميل في فرع."""
    sql = """
        SELECT ccur, camt1, camt9, camt7, camt8, cchno, cdat1, csub, cgl
        FROM [dbo].[tbl_refferedcheques]
        WHERE cbr = :branch
          AND (cclnt = :cust OR cclnt = :cust_int)
    """
    return sql, {
        "branch": _text(branch_code),
        "cust": _text(cust_str),
        "cust_int": _text(cust_int_str),
    }


# أسماء جداول شاشة الشيكات والكمبيالات — كل اسم في مكان واحد.
# الاسم المعتمد عند العميل بحروف صغيرة وtbl_ في الأول. الكود القديم (gui.py)
# بيكتب الجدول الأول TBL_Cheques_and_promissoryNotes؛ أي خلاف مع قاعدة البيانات
# بيتصلّح من السطر بتاعه لوحده.
CHEQUES_AND_PROMISSORY_TABLE = "tbl_cheques_and_promissory_notes"
CLIENT_NAMES_TABLE = "tbl_asher"
CURRENCY_TABLE = "tbl_currency"

# عدد احتمالات رقم العميل (زي ما اتكتب، من غير أصفار، 6 خانات، 7 خانات) وكود
# الفرع (زي ما اتكتب، من غير أصفار، 3 خانات) — ثابت، فنص الاستعلام ثابت
# والباراميترات بعددها.
CLIENT_NUMBER_SLOTS = 4
BRANCH_NUMBER_SLOTS = 3
# كود الشركة في شاشة شركات الأوراق المالية: نفس عدد احتمالات رقم العميل،
# لأن نفس الداتابيز بتخزن الأكواد بأطوال مختلفة.
COMPANY_CODE_SLOTS = 4


def currencies():
    """
    قائمة العملات (الكود والاسم) لشاشة الشيكات والكمبيالات.

    الصفوف اللي كودها أو اسمها فاضي بتتشال على السيرفر، والشاشة بتحوّل الاسم
    المختار لكوده من نفس القايمة — فمفيش استعلام تاني وقت البحث.
    """
    sql = f"""
        SELECT FCUR, CNM
        FROM {safe_table(CURRENCY_TABLE)}
        WHERE FCUR IS NOT NULL
          AND CNM IS NOT NULL
          AND LTRIM(RTRIM(CAST(CNM AS NVARCHAR(200)))) <> ''
        ORDER BY FCUR
    """
    return sql, {}


def _variant_params(prefix, values, slots):
    """
    باراميترات الاحتمالات بعدد ثابت.

    الأرقام في النظام القديم متخزنة بأطوال مختلفة (10 و000010 و0000010 نفس
    العميل)، ولو ربطنا الشكل اللي اتكتب بس، العميل اللي بيتكتب 10 بيرجع فاضي
    وصفوفه قاعدة تحت 000010. بنكرر آخر احتمال لو الاحتمالات أقل من عدد
    الخانات، فنص الاستعلام ثابت والباراميترات دايمًا موجودة.
    """
    clean = [str(value).strip() for value in (values or []) if str(value).strip()]
    if not clean:
        clean = [""]
    while len(clean) < slots:
        clean.append(clean[-1])
    return {f"{prefix}_{index}": value for index, value in enumerate(clean[:slots])}


def cheques_and_promissory_rows(branch_code, client_no, currency_code):
    """
    شيكات وكمبيالات عميل في فرع وعملة واحدة.

    التلات مفاتيح (الفرع CBR، العميل CCLNT، العملة CCUR) كلهم في WHERE، وكل
    احتمال لأرقام الفرع والعميل باراميتر مربوط — عشان الاستعلام يمشي على
    الفهرس بدل ما يقرا شيكات العميل في كل فروعه وعملاته. الأعمدة اللي بترجع
    هي اللي الشاشة بتعرضها بس (كود العملة واسمها مش محتاجين: الشاشة بتعرض اسم
    العملة اللي المستخدم اختارها).

    الاسم المعروض بيجي من المسار المشترك المقيّد بالفرع
    (``statement_balance.client_display_name``). ``tbl_asher`` (BNAME) هو نفس
    مصدر الكود القديم، وبيتستخدم احتياطي لما المسار المشترك مايلاقيش الاسم —
    وربطه بـOUTER APPLY مع MAX (صف واحد دايمًا) مش LEFT JOIN: رقم العميل المتكرر في
    ``tbl_asher`` كان هيضاعف الصفوف، والإجمالي اللي فوق بيجمع صفوف النتيجة،
    فكان هيطلع مضاعف. مفيش عمود فرع متأكد في الجدول ده، فمفيش شرط فرع هنا؛
    لو الـDBA أكد وجوده، يتضاف جوه الـAPPLY.
    """
    sql = f"""
        SELECT cp.CCHNO, cp.CCOD1, cp.CCLIENT, cp.CGl AS CGL, cp.CSUB,
               cp.CDAT1, cp.CDAT4, cp.CAMT1, cp.CCOD5, cp.CSEQ, cp.CYYY,
               a.BNAME
        FROM {safe_table(CHEQUES_AND_PROMISSORY_TABLE)} AS cp
        OUTER APPLY (
            SELECT MAX(n.BNAME) AS BNAME
            FROM {safe_table(CLIENT_NAMES_TABLE)} AS n
            WHERE n.BCLNT = cp.CCLNT
        ) AS a
        WHERE cp.CBR IN (:branch_0, :branch_1, :branch_2)
          AND cp.CCLNT IN (:client_0, :client_1, :client_2, :client_3)
          AND cp.CCUR = :currency
        ORDER BY cp.CDAT4, cp.CSEQ
    """
    params = {}
    params.update(_variant_params(
        "branch", statement_balance.branch_number_variants(branch_code), BRANCH_NUMBER_SLOTS))
    params.update(_variant_params(
        "client", statement_balance.client_number_variants(client_no), CLIENT_NUMBER_SLOTS))
    params["currency"] = _text(currency_code)
    return sql, params


def local_recruitment_rows(cust_str, cust_int_str):
    """بيانات التوظيف المحلي لعميل."""
    sql = """
        SELECT IGL, ISUB, ICUR, ICOD, IAMT17, IAMT19, IAMT20, IAMT21
        FROM [dbo].[tbl_localrecruitmentprocesses]
        WHERE iclnt = :cust OR iclnt = :cust_int
    """
    return sql, {"cust": _text(cust_str), "cust_int": _text(cust_int_str)}


def collaterals_client_name(table, account_no):
    """اسم العميل من جدول الفرع بالضمانات (قيمة مربوطة + اسم جدول متحقق منه)."""
    sql = f"SELECT Bname FROM {safe_table(table)} WHERE bclnt = :account"
    return sql, {"account": _text(account_no)}


def _cell_text(row, key):
    """قيمة نصية من صف نتيجة، أو None لو فاضية أو NaN."""
    getter = getattr(row, "get", None)
    if not callable(getter):
        return None
    value = getter(key)
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.lower() == "nan":
        return None
    return text


def load_returned_cheques(read_sql, branch_code, cust_no, clean_name=None):
    """
    كل خطوات شاشة الشيكات المرتدة في دالة واحدة — قابلة للاختبار من غير tkinter.

    ``read_sql(sql_text, params) -> DataFrame`` هي اللي بتنفّذ الاستعلام.

    القاعدة المهمة: **استعلام الشيكات بيتم دايمًا**، سواء عرفنا اسم العميل ولا لأ،
    وسواء استعلام اسم الجدول/العميل نجح أو وقع. (قبل كده كان متزحزح جوه بلوك
    الـ except، يعني ماكانش بيتنفذ غير لما البحث عن الاسم يفشل.)

    يرجّع (اسم العميل، DataFrame الشيكات).
    """
    cust_str = str(cust_no if cust_no is not None else "").strip()
    try:
        cust_int_str = str(int(cust_str))
    except (TypeError, ValueError):
        cust_int_str = cust_str

    # 1. اسم جدول العملاء للفرع — لو الاستعلام وقع، الشيكات بتتسحب برضه
    target_table = None
    try:
        branch_sql, branch_params = branch_table(branch_code)
        branch_rows = read_sql(branch_sql, branch_params)
        if branch_rows is not None and not branch_rows.empty:
            target_table = _cell_text(branch_rows.iloc[0], "TableName")
    except Exception:
        target_table = None

    # 2. اسم العميل من المسار المشترك اللي كل الشاشات بتستخدمه: البيانات
    # الأساسية المركزية بالفرع ورقم العميل، بعدين جدول الفرع، بعدين الملغاة
    # (والاسم الجاي من الملغاة بياخد «(حساب ملغي)»).
    # قبل كده كان استعلام على جدول الفرع لوحده بـBCLNT من غير الفرع، فاسم
    # موجود في البيانات الأساسية كان بيطلع «غير مسجل».
    # لو الاستعلام وقع، الاسم يفضل "غير مسجل" والشيكات بتتسحب زي الأول.
    fetched_name = statement_balance.CLIENT_UNKNOWN
    try:
        found = statement_balance.client_display_name(
            read_sql, target_table, cust_str, branch_code,
            client_variants=statement_balance.client_number_variants(cust_str),
            branch_variants=statement_balance.branch_number_variants(branch_code),
        )
        if found in (statement_balance.CLIENT_UNKNOWN, statement_balance.CLIENT_NAME_TIMEOUT):
            # «مفيش اسم» أو «مهلة» كلام الدالة المشتركة نفسه، مش اسم بيتنضف
            fetched_name = found
        elif found:
            fetched_name = clean_name(found) if clean_name else found
    except Exception:
        pass

    # 3. الشيكات المرتدة
    cheque_sql, cheque_params = returned_cheques_rows(branch_code, cust_str, cust_int_str)
    cheques = read_sql(cheque_sql, cheque_params)
    return fetched_name, cheques


# اسم جدول شاشة «تسجيل شركات الأوراق المالية» — في مكان واحد، والاسم زي ما
# العميل كتبه بالظبط. أي خلاف في الاسم بيتصلّح من السطر ده لوحده.
BROKERAGE_COMPANIES_TABLE = "tbl_brokerageCompanies"

# الأعمدة اللي شاشة شركات الأوراق المالية بتعرضها، بترتيب عرضها. الاستعلام
# بيختار الأعمدة دي بس — مفيش SELECT *، والسكربت اللي في deploy/sql بيحطها
# INCLUDE في الفهرس، فالقراءة تبقى من الفهرس نفسه.
BROKERAGE_COMPANY_COLUMNS = (
    "cname", "CAMT1D", "CAMT1P", "CAMT2D", "CAMT2P", "CDAT", "CNO", "CDATL", "CAMT",
)


def brokerage_company_rows(company_code):
    """
    كل سجلات شركة أوراق مالية بكودها.

    الكود (ccom) مش فريد: الشركة الواحدة ليها أكتر من سجل بأسماء مختلفة، فالفلترة
    على الكود لوحده وكل الصفوف بترجع — مفيش TOP 1 ومفيش اختيار صف واحد.

    الكود بيتطابق بكل أشكاله المتخزنة زي أرقام العملاء والفروع في نفس الداتابيز
    (1001 و001001 و0001001 نفس الشركة)، والاحتمالات كلها باراميترات مربوطة مش
    محطوطة في نص الاستعلام. الترتيب بأعمدة معروضة عشان الصفوف تطلع بنفس الترتيب
    كل مرة.

    بيرجع (sql, params).
    """
    sql = f"""
        SELECT {", ".join(BROKERAGE_COMPANY_COLUMNS)}
        FROM {safe_table(BROKERAGE_COMPANIES_TABLE)}
        WHERE ccom IN (:company_0, :company_1, :company_2, :company_3)
        ORDER BY cname, CNO, CDAT
    """
    params = _variant_params(
        "company", statement_balance.client_number_variants(company_code), COMPANY_CODE_SLOTS)
    return sql, params


# =========================================================
# 🧾 شاشة «حركة أوراق مالية» — تسجيل الحركة المحاسبية لعملاء البنك (أوراق مالية)
# =========================================================
# أسماء الجداول والأعمدة كلها هنا، في مكان واحد، زي باقي الشاشات.
#
# مصدر الأسماء: ورقة محمد اليدوية عن جداول كود الملف (الحركة والتحديث). الأسماء
# اللي هو كتبها بالنص: الجداول FSPCOMPM / FXXBSCPM / FCSBSCPM / FSPFTRPT /
# FSPFIWPM، وحقول الحركة NCOD / NSHR / NDATE / NTIM / NCOD2، وحقول التحديث
# FSHR / FDATE / FCOD2 / FMODE. الحقول اللي هو ماسمّاهاش (مفاتيح الفرع والحساب
# والملف والشركة والعملة في جدول الحركة، وكود واسم الملف في FSPCOMPM) مكتوبة
# على نفس نمط الحقول اللي سمّاها، وكل واحدة سطر لوحده: لو اسم العمود عند البنك
# مختلف، بيتغيّر من السطر بتاعه هنا بس، والاستعلام والاختبارات بيمشوا عليه.
SECURITIES_MOVEMENT_TABLE = "FSPFTRPT"
SECURITIES_UPDATE_TABLE = "FSPFIWPM"
SECURITIES_FILE_TABLE = "FSPCOMPM"

SECURITIES_MOVEMENT_COLUMNS = {
    "branch": "NBR",
    "account": "NCLNT",
    "file_no": "NFILE",
    "company": "NCOMP",
    "currency": "NCUR",
    "op_code": "NCOD",
    "serial": "NSHR",
    "date": "NDATE",
    "time": "NTIM",
    "op_code2": "NCOD2",
}

SECURITIES_UPDATE_COLUMNS = {
    "serial": "FSHR",
    "date": "FDATE",
    "code2": "FCOD2",
    "employee": "FMODE",
}

SECURITIES_FILE_COLUMNS = {
    "code": "PCODE",
    "name": "PNAME",
}

# الأعمدة اللي الشاشة بتعرضها من جدول الحركة، بأسمائها في نتيجة الاستعلام
SECURITIES_MOVEMENT_DISPLAY = (
    "op_code", "serial", "move_date", "move_time", "op_code2",
    "update_serial", "update_date", "update_code2", "employee",
)

# كود العملية زي ما اتكتب في الورقة: (٢) إضافة، (٤) خصم
SECURITIES_OPERATION_ADD = "2"
SECURITIES_OPERATION_DEDUCT = "4"

def _column(mapping, key):
    """
    اسم عمود من الخريطة، بيتحقق ويتقفل بأقواس عبر ``quote_identifier``.

    نفس حارس أسماء الجداول: مينفعش اسم فيه ``;`` أو ``]`` أو أي حرف يسمح بحقن
    SQL يدخل نص الاستعلام، والخريطة نفسها ثوابت في الكود مش مدخل مستخدم.
    """
    try:
        name = mapping[key]
    except KeyError:  # خريطة ناقصة = عيب في الكود نفسه
        raise ValueError(f"عمود غير معروف: {key}")
    return quote_identifier(name)


def securities_movement_rows(branch_code, account, file_no, company_code, currency_code):
    """
    حركة أوراق مالية لعميل في فرع، على ملف وشركة وعملة واحدة.

    الخمسة مفاتيح كلهم في الـWHERE وبكل أشكالهم المتخزنة (زي أرقام العملاء
    والفروع في نفس الداتابيز: 55 و000055 نفس الملف)، وكل احتمال باراميتر مربوط
    عشان الاستعلام يمشي على الفهرس بدل ما يمسح الجدول.

    التحديث بيتوصل بالحركة عن طريق رقم الحركة (NSHR = FSHR) بـLEFT JOIN: الحركة
    اللي ملهاش تحديث هي نفسها الحالة اللي الورقة بتقول عليها «خطأ» (مفيش FSHR)،
    فلازم تظهر في النتيجة عشان الموظف يشوفها — INNER JOIN كان هيخبّيها.
    """
    movement = SECURITIES_MOVEMENT_COLUMNS
    update = SECURITIES_UPDATE_COLUMNS

    sql = f"""
        SELECT
            m.{quote_identifier(movement["op_code"])} AS op_code,
            m.{quote_identifier(movement["serial"])} AS serial,
            m.{quote_identifier(movement["date"])} AS move_date,
            m.{quote_identifier(movement["time"])} AS move_time,
            m.{quote_identifier(movement["op_code2"])} AS op_code2,
            u.{quote_identifier(update["serial"])} AS update_serial,
            u.{quote_identifier(update["date"])} AS update_date,
            u.{quote_identifier(update["code2"])} AS update_code2,
            u.{quote_identifier(update["employee"])} AS employee
        FROM {safe_table(SECURITIES_MOVEMENT_TABLE)} AS m
        LEFT JOIN {safe_table(SECURITIES_UPDATE_TABLE)} AS u
               ON u.{quote_identifier(update["serial"])} = m.{quote_identifier(movement["serial"])}
        WHERE m.{quote_identifier(movement["branch"])} IN (:branch_0, :branch_1, :branch_2)
          AND m.{quote_identifier(movement["account"])} IN (:account_0, :account_1, :account_2, :account_3)
          AND m.{quote_identifier(movement["file_no"])} IN (:file_0, :file_1, :file_2, :file_3)
          AND m.{quote_identifier(movement["company"])} IN (:company_0, :company_1, :company_2, :company_3)
          AND m.{quote_identifier(movement["currency"])} IN (:currency_0, :currency_1, :currency_2, :currency_3)
        ORDER BY m.{quote_identifier(movement["date"])}, m.{quote_identifier(movement["time"])}, m.{quote_identifier(movement["serial"])}
    """

    params = {}
    params.update(_variant_params(
        "branch", statement_balance.branch_number_variants(branch_code), BRANCH_NUMBER_SLOTS))
    params.update(_variant_params(
        "account", statement_balance.client_number_variants(account), CLIENT_NUMBER_SLOTS))
    params.update(_variant_params(
        "file", statement_balance.client_number_variants(file_no), CLIENT_NUMBER_SLOTS))
    params.update(_variant_params(
        "company", statement_balance.client_number_variants(company_code), COMPANY_CODE_SLOTS))
    params.update(_variant_params(
        "currency", statement_balance.client_number_variants(currency_code), CLIENT_NUMBER_SLOTS))
    return sql, params


def securities_file_row(file_no):
    """
    كود الملف واسمه من FSPCOMPM — التحقق من كود الملف زي ما الورقة بتقول.

    الاستعلام بيرجع كود واسم بس (مفيش SELECT *)، والكود باراميتر مربوط بكل
    أشكاله المتخزنة. لو الكود مش مسجل، بيرجع صفر صفوف والشاشة بتقول «غير مسجل»
    وتكمل تعرض الحركة زي ما هي.
    """
    file_columns = SECURITIES_FILE_COLUMNS
    sql = f"""
        SELECT {quote_identifier(file_columns["code"])} AS file_code,
               {quote_identifier(file_columns["name"])} AS file_name
        FROM {safe_table(SECURITIES_FILE_TABLE)}
        WHERE {quote_identifier(file_columns["code"])} IN (:file_0, :file_1, :file_2, :file_3)
    """
    params = _variant_params(
        "file", statement_balance.client_number_variants(file_no), CLIENT_NUMBER_SLOTS)
    return sql, params


def _plain_code(value):
    """الكود كنص من غير أصفار عشرية زايدة — والقيمة الفاضية بترجع ""."""
    if value is None:
        return ""
    text = str(value).strip()
    if text.lower() == "nan":
        return ""
    if text.endswith(".0"):
        text = text[:-2]
    return text


def securities_operation_label(code):
    """نوع العملية زي ما المستخدم بيتوقعها: (٢) إضافة، (٤) خصم، وأي كود تاني زي ما هو."""
    text = _plain_code(code)
    if text == SECURITIES_OPERATION_ADD:
        return "إضافة"
    if text == SECURITIES_OPERATION_DEDUCT:
        return "خصم"
    return text or "—"


def securities_day_key(value):
    """
    مفتاح اليوم لخانة التاريخ: 20261201، و20261201 13:20، و2026-12-01 كلهم
    نفس اليوم — عشان تكرار الملف بيتحسب على اليوم مش على القيمة كاملة.
    """
    text = _plain_code(value)
    if not text:
        return ""
    digits = "".join(character for character in text[:8] if character.isdigit())
    if len(digits) == 8:
        return digits
    return text.split(" ")[0].split("T")[0]


def securities_duplicate_days(dates):
    """
    الأيام اللي الملف اتسجل فيها أكتر من مرة.

    ده اللي الورقة بتقول عليه «بيرجع تكرر الملف لو نفس اليوم»: الحركة بتتسجل
    في FSPFTRPT، ولو الملف اتسجل مرتين في نفس اليوم يبان على طول في الشاشة.
    """
    counts = {}
    for value in dates or ():
        key = securities_day_key(value)
        if not key:
            continue
        counts[key] = counts.get(key, 0) + 1
    return {key for key, count in counts.items() if count > 1}


def securities_row_note(has_update, duplicated):
    """
    ملاحظات الصف: مفيش تحديث (مفيش FSHR — الحالة اللي الورقة بتسميها خطأ)،
    والملف اتكرر في نفس اليوم. الصف السليم ملاحظته «—».
    """
    notes = []
    if not has_update:
        notes.append("بدون FSHR (خصم ملغي)")
    if duplicated:
        notes.append("تكرر في نفس اليوم")
    return " · ".join(notes) or "—"
