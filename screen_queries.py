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
# FSHR / FDATE / FCOD2، والموظف FMCOD (كان FMODE واتصلح بعد لوج التشغيل
# عند البنك). الحقول اللي هو ماسمّاهاش (مفاتيح الفرع والحساب
# والملف والشركة والعملة في جدول الحركة، وكود واسم الملف في FSPCOMPM) مكتوبة
# على نفس نمط الحقول اللي سمّاها، وكل واحدة سطر لوحده: لو اسم العمود عند البنك
# مختلف، بيتغيّر من السطر بتاعه هنا بس، والاستعلام والاختبارات بيمشوا عليه.
# أسماء الجداول التلاتة دي **زي ما هي في قاعدة البنك بالظبط**: FSPFTRPT /
# FSPFIWPM / FSPCOMPM، من غير أي بادئة. محمد أكدها من لوج تشغيل على السيرفر
# (٢٩ ديسمبر): البادئة TBL_ بتتضاف بس للجداول اللي بيستوردها الـETL من فولدر
# (etl.py سطر 307-308: `f"TBL_{folder_clean}"`)، والجداول دي مش مستوردة بالطريقة
# دي، فاسمها في SQL Server هو نفس اسم ملف AS/400 من غير بادئة.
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
    "employee": "FMCOD",
}

SECURITIES_FILE_COLUMNS = {
    "code": "PCODE",
    "name": "PNAME",
}

# شركة الأوراق المالية لهذه الشاشة: اسم الجدول اللي محمد كتبه بنفسه
# (``tbl_companiesBrokerage``)، مش جدول شاشة «تسجيل شركات الأوراق المالية»
# (``BROKERAGE_COMPANIES_TABLE`` = tbl_brokerageCompanies). الاتنين موجودين،
# وكل شاشة بتقرا من جدولها.
SECURITIES_COMPANY_TABLE = "tbl_companiesBrokerage"

# شركة الأوراق المالية: نفس جدول وأعمدة شاشة «تسجيل شركات الأوراق المالية»
# (``BROKERAGE_COMPANIES_TABLE`` و``brokerage_company_rows``) — الكود ccom والاسم
# cname. مش بنكتب اسم الجدول تاني: الثابت المشترك هو المصدر.
SECURITIES_COMPANY_COLUMNS = {
    "code": "ccom",
    "name": "cname",
}

# الأعمدة اللي الشاشة بتعرضها من جدول الحركة، بأسمائها في نتيجة الاستعلام
SECURITIES_MOVEMENT_DISPLAY = (
    "op_code", "serial", "move_date", "move_time", "op_code2",
    "update_serial", "update_date", "update_code2", "employee",
)

# كود العملية زي ما اتكتب في الورقة: (٢) إضافة، (٤) خصم
SECURITIES_OPERATION_ADD = "2"
SECURITIES_OPERATION_DEDUCT = "4"

def securities_movement_rows(branch_code, account, file_no, company_code, currency_code):
    """
    حركة أوراق مالية لعميل في فرع، على ملف وشركة وعملة واحدة.

    الخمسة مفاتيح كلهم في الـWHERE وبكل أشكالهم المتخزنة (زي أرقام العملاء
    والفروع في نفس الداتابيز: 55 و000055 نفس الملف)، وكل احتمال باراميتر مربوط
    عشان الاستعلام يمشي على الفهرس بدل ما يمسح الجدول.

    التحديث بيتوصل بالحركة عن طريق رقم الحركة (NSHR = FSHR) بـOUTER APPLY مع
    ``ROW_NUMBER`` — نفس نمط شاشة الشيكات والكمبيالات:

    - الحركة اللي ملهاش تحديث (مفيش FSHR) هي الحالة اللي الورقة بتقول عليها
      «خطأ»، ولازم تظهر في النتيجة — JOIN عادي كان هيخبّيها.
    - ``ROW_NUMBER() ... WHERE row_no = 1`` بيمنع تكرار صف الحركة لو رقم التحديث
      متسجل أكتر من مرة: JOIN عادي كان بيطلّع الحركة الواحدة كذا مرة.    - الترتيب ``FDATE DESC`` بيختار آخر تحديث للحركة.

    ملاحظة عن الفرع: الورقة ماسمّتش أي عمود فرع في جدول التحديث، فمفيش شرط فرع
    جوه الـAPPLY (زي ``tbl_asher`` في شاشة الشيكات بالظبط). لو الـDBA أكد اسم
    عمود الفرع في FSPFIWPM، بيتضاف هنا وفي ``SECURITIES_UPDATE_COLUMNS`` بس.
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
            u.update_serial AS update_serial,
            u.update_date AS update_date,
            u.update_code2 AS update_code2,
            u.employee AS employee
        FROM {safe_table(SECURITIES_MOVEMENT_TABLE)} AS m
        OUTER APPLY (
            SELECT numbered.update_serial AS update_serial,
                   numbered.update_date AS update_date,
                   numbered.update_code2 AS update_code2,
                   numbered.employee AS employee
            FROM (
                SELECT u.{quote_identifier(update["serial"])} AS update_serial,
                       u.{quote_identifier(update["date"])} AS update_date,
                       u.{quote_identifier(update["code2"])} AS update_code2,
                       u.{quote_identifier(update["employee"])} AS employee,
                       ROW_NUMBER() OVER (
                           ORDER BY u.{quote_identifier(update["date"])} DESC,
                                    u.{quote_identifier(update["serial"])}
                       ) AS row_no
                FROM {safe_table(SECURITIES_UPDATE_TABLE)} AS u
                WHERE u.{quote_identifier(update["serial"])} = m.{quote_identifier(movement["serial"])}
            ) AS numbered
            WHERE numbered.row_no = 1
        ) AS u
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


def securities_company_row(company_code):
    """
    اسم شركة الأوراق المالية من كود الشركة، من جدول ``SECURITIES_COMPANY_TABLE``
    (``tbl_companiesBrokerage``) اللي محمد سمّاه بنفسه.

    الكود مش فريد في الجدول ده (الشركة الواحدة ليها أكتر من سجل بأسماء مختلفة)،
    والورقة بتقول إن ده طبيعي: بناخد صف واحد بس — الأول بالاسم عشان الاختيار
    يبقى ثابت مش عشوائي — والشاشة بتعرض الاسم ده.

    بيرجع (sql, params)؛ مفيش صف = الكود مش مسجل، والشاشة بتقولها صريح.
    """
    company = SECURITIES_COMPANY_COLUMNS
    sql = f"""
        SELECT {quote_identifier(company["code"])} AS company_code,
               {quote_identifier(company["name"])} AS company_name
        FROM {safe_table(SECURITIES_COMPANY_TABLE)}
        WHERE {quote_identifier(company["code"])} IN (:company_0, :company_1, :company_2, :company_3)
        ORDER BY {quote_identifier(company["name"])}
    """
    params = _variant_params(
        "company", statement_balance.client_number_variants(company_code), COMPANY_CODE_SLOTS)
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


_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


def normalize_number_text(value):
    """
    نص الأرقام بأرقام إنجليزية — أو نص فاضي لو فيه أي حرف تاني.

    المستخدم ممكن يكتب الرقم بأرقام عربية هندية (٠١٢) والكيبورد العربي شغال،
    والداتابيز مخزّنة أرقام إنجليزية. القيمة اللي فيها حروف بترجع "" عشان
    الشاشة تعرف إنها اسم مش رقم.
    """
    text = "" if value is None else str(value).strip().translate(_ARABIC_DIGITS)
    if text.endswith(".0"):
        text = text[:-2]
    return text if text.isdigit() else ""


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
    digits = "".join(character for character in text if character.isdigit())
    if len(digits) >= 8:
        return digits[:8]
    return text.split(" ")[0].split("T")[0]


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


def securities_duplicate_day_query(file_no, branch_code):
    """
    أيام الملف اللي اتسجلت فيها حركة أكتر من مرة — للملف في الفرع اللي اتختار.

    الاستعلام ده مستقل عن استعلام الحركة: الحركة نفسها مسقّفة (أول 5000 صف)
    وفيها فلتر على الشركة والعملة والحساب، فالتكرار اللي بره الفلتر أو بعد
    السقف كان هيضيع. هنا التجميع على يوم الحركة للملف لوحده، والنتيجة صفوف
    قليلة (يوم لكل تكرار) مش محتاجة سقف.

    الفرع شرط أساسي:
    - رقم الملف في البرنامج مربوط بالفرع (زي رقم العميل)، ومفيش داعي نعدّ تكرار
      ملف فرع تاني — نفس عيب ١٦ ديسمبر اللي طلع عميل فرع تاني في الكشف.
    - ``IX_SecuritiesMovement`` بيبدأ بـNBR، فشرط على الملف لوحده مش seek: بيبقى
      مسح لجدول الحركة كل مرة. مع NBR الأول بيبقى seek صغير.

    الشركة والعملة والحساب مش في الشرط عن قصد: التكرار بتاع الملف مش بتاع حد
    فيهم. و``TRY_CAST`` بدل ``CAST`` عشان لو NDATE مش قابل للتحويل في لغة
    الجلسة، الاستعلام يرجع فاضي بدل ما يوقّع البحث كله.
    """
    movement = SECURITIES_MOVEMENT_COLUMNS
    day_expression = (
        f"CONVERT(char(8), TRY_CAST({quote_identifier(movement['date'])} AS date), 112)"
    )
    sql = f"""
        SELECT {day_expression} AS day_key, COUNT(*) AS movements
        FROM {safe_table(SECURITIES_MOVEMENT_TABLE)}
        WHERE {quote_identifier(movement["branch"])} IN (:branch_0, :branch_1, :branch_2)
          AND {quote_identifier(movement["file_no"])} IN (:file_0, :file_1, :file_2, :file_3)
        GROUP BY {day_expression}
        HAVING COUNT(*) > 1
    """
    params = {}
    params.update(_variant_params(
        "branch", statement_balance.branch_number_variants(branch_code), BRANCH_NUMBER_SLOTS))
    params.update(_variant_params(
        "file", statement_balance.client_number_variants(file_no), CLIENT_NUMBER_SLOTS))
    return sql, params


def _escape_like(text):
    r"""
    تحويل محارف LIKE الخاصة لمعنى حرفي.

    اللي بيكتب اسم فيه % أو _ كان بيغيّر شكل البحث (% = أي حاجة)، فبيتكتب
    قبلها \ والاستعلام بيقول ESCAPE '\'.
    """
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def name_search_patterns(name):
    """
    صيغتا البحث بالاسم — نفس صيغ شاشة «بحث عن عميل» بالظبط.

    المستخدم بيكتب الاسم بمسافات أو ملزوق، والهمزات والياء والتاء المربوطة
    بتتكتب بأشكال مختلفة في الداتابيز، فبندوّر بصيغة ملزوقة (BNAME_SHRINK) وصيغة
    بالكلمات المتباعدة، وكل حرف بيتكتب بـ[] على أشكاله. محارف LIKE الخاصة
    (% و_) بتتهرّب الأول عشان تتعامل كحروف مش كأوامر بحث.
    """
    clean = " ".join(str(name or "").split())
    if not clean:
        return None, None
    spaced = "%".join(_escape_like(word) for word in clean.split(" "))
    shrunk = _escape_like(clean.replace(" ", ""))

    def normalize(text):
        for pattern, replacement in (
            (r"[يى]", "[يى]"),
            (r"[اأإآ]", "[اأإآ]"),
            (r"[هة]", "[هة]"),
            (r"[وؤ]", "[وؤ]"),
            (r"[ئ]", "[ئي]"),
        ):
            text = re.sub(pattern, replacement, text)
        return text

    return normalize(shrunk), normalize(spaced)


def securities_client_numbers_by_name(name, branch_code):
    """
    أرقام العملاء المطابقة للاسم — نفس مسار شاشة «بحث عن عميل».

    المدخل في خانة «اسم الحساب» ممكن يكون رقم (بيتبعت زي ما هو) أو اسم. الاسم
    بيتحوّل لأرقام من ``TBL_Search_Names`` (العمود الملزوق اللي الشاشة بتدور
    فيه) مربوط بـ``TBL_client_name``، ومقيّد بالفرع اللي المستخدم اختاره — عشان
    اسم متكرر في فرعين مايجيبش عميل فرع تاني.

    بيرجّع كل الأرقام المطابقة مش أول واحد بس: الشاشة لو لقيت أكتر من عميل
    بتوقف وتقول الأرقام بدل ما تختار واحد من دماغها. ``DISTINCT`` عشان العميل
    الواحد ممكن يكون له أكتر من صف في جدول البحث.
    """
    shrunk, spaced = name_search_patterns(name)
    sql = f"""
        SELECT DISTINCT TOP 20 orig.BCLNT AS client_no
        FROM [dbo].[TBL_Search_Names] AS search
        INNER JOIN [dbo].[TBL_client_name] AS orig
            ON search.BCLNT = orig.BCLNT
        WHERE (search.BNAME_SHRINK LIKE :name_shrunk ESCAPE '\\'
               OR search.BNAME_SHRINK LIKE :name_spaced ESCAPE '\\')
          AND orig.BBR IN (:branch_0, :branch_1, :branch_2)
        ORDER BY orig.BCLNT
    """
    params = {}
    params.update(_variant_params(
        "branch", statement_balance.branch_number_variants(branch_code), BRANCH_NUMBER_SLOTS))
    params["name_shrunk"] = f"{shrunk}%" if shrunk else ""
    params["name_spaced"] = f"%{spaced}%" if spaced else ""
    return sql, params


# =========================================================
# ✍️ تسجيل حركة (إضافة / خصم) — رصيد الأسهم وسجل الحركات
# =========================================================
# أسماء الجدولين زي ما محمد كتبهم بالحرف في آخر تصحيح (٢٩ ديسمبر)، بما فيها
# حرف الـt الصغير في «transaction» و«transactions»: tbl_companiestransactionUpdate
# وtbl_companiestransactionsHistory. الجدولين دول بتاعين البرنامج مش مستوردين،
# فمفيش بادئة TBL_.
SECURITIES_BALANCE_TABLE = "tbl_companiestransactionUpdate"
SECURITIES_HISTORY_TABLE = "tbl_companiestransactionsHistory"

# أعمدة جدول الرصيد. اللي محمد سمّاه بالنص: FSHR (رصيد الأسهم). مفاتيح الفلترة
# اللي قال عليها (الفرع والحساب والملف والشركة والعملة) بنفس أسماء جدول الحركة،
# والعمودين اللي كان فيهم خلاف اتحددوا بأجوبة محمد (٢٩ ديسمبر):
# - ``date``: FDATE — مش FCOD2 (FCOD2 فضل «بيحوزه (٢)» زي الورقة).
# - ``employee``: FMCOD — مش Fmode ولا FMCODE.
SECURITIES_BALANCE_COLUMNS = {
    "branch": "NBR",
    "account": "NCLNT",
    "file_no": "NFILE",
    "company": "NCOMP",
    "currency": "NCUR",
    "shares": "FSHR",
    "date": "FDATE",
    "employee": "FMCOD",
}

# أعمدة سجل الحركات — كلها بأسماء محمد حرفيًا.
SECURITIES_HISTORY_COLUMNS = {
    "file_no": "NDOC",
    "company": "NCOM",
    "currency": "NCUR",
    "date": "NDATE",
    "time": "NTIM",
    "serial": "NSEQ",
    "branch": "NBR",
    "account": "NCLNT",
    "operation": "NCODD",
    "shares": "NSHR",
    "cancel_code": "NCOD2",
    "employee": "NMCOD",
}

# كود العملية في سجل الحركات: (٢) إضافة و(٤) خصم — زي الورقة.
SECURITIES_HISTORY_ADD = "2"
SECURITIES_HISTORY_DEDUCT = "4"
# كود الإلغاء اللي بيتحط مع كل حركة جديدة
SECURITIES_HISTORY_CANCEL_CODE = "0"

SECURITIES_WRITE_SLOTS = CLIENT_NUMBER_SLOTS


def securities_balance_row(branch_code, account, file_no, company_code, currency_code):
    """
    رصيد الأسهم (FSHR) للمفتاح الخمسة — **مقفول** جوه ترانزاكشن الحفظ.

    ``WITH (UPDLOCK, HOLDLOCK)`` مقصودة: القفل ده هو اللي بيمنع ضياع التحديث.
    التحديث بقى نسبي (``FSHR = FSHR + :delta``) مش قيمة مطلقة، فلو موظفين
    اتنين حفظوا في نفس اللحظة، التاني بيستنى الأول (UPDLOCK على الصف) ويقرا
    الرصيد بعد تعديله. من غير القفل: الاتنين يقراوا 100 والاتنين يكتبوا 150.

    العزل: SQL Server في الوضع الافتراضي READ COMMITTED، و``UPDLOCK`` بيحوّل
    القراءة لقفل تحديث على الصف، و``HOLDLOCK`` بيمسكه لآخر الترانزاكشن (سلوك
    SERIALIZABLE على الصف/المدى) — فالقراءة والكتابة اللي بعدها بيشوفوا نفس
    الحالة. القفل بيتفك بالكوميت أو الرول باك.

    الاستعلام بيرجّع المفاتيح الخمسة المخزّنة زي ما هي + الرصيد: الشاشة بتستخدم
    نفس الشكل المخزّن في سطر الهيستوري عشان التسويات مايبقاش فيها شكلين لنفس
    المفتاح.

    بيرجع (sql, params). مفيش صف = مفيش رصيد مسجل للمفتاح.
    """
    balance = SECURITIES_BALANCE_COLUMNS
    sql = f"""
        SELECT {quote_identifier(balance["branch"])} AS branch,
               {quote_identifier(balance["account"])} AS account,
               {quote_identifier(balance["file_no"])} AS file_no,
               {quote_identifier(balance["company"])} AS company,
               {quote_identifier(balance["currency"])} AS currency,
               {quote_identifier(balance["shares"])} AS shares
        FROM {safe_table(SECURITIES_BALANCE_TABLE)} WITH (UPDLOCK, HOLDLOCK)
        WHERE {quote_identifier(balance["branch"])} IN (:branch_0, :branch_1, :branch_2)
          AND {quote_identifier(balance["account"])} IN (:account_0, :account_1, :account_2, :account_3)
          AND {quote_identifier(balance["file_no"])} IN (:file_0, :file_1, :file_2, :file_3)
          AND {quote_identifier(balance["company"])} IN (:company_0, :company_1, :company_2, :company_3)
          AND {quote_identifier(balance["currency"])} IN (:currency_0, :currency_1, :currency_2, :currency_3)
    """
    return sql, _securities_key_params(branch_code, account, file_no, company_code, currency_code)


def _securities_key_params(branch_code, account, file_no, company_code, currency_code):
    """الخمسة مفاتيح كباراميترات مربوطة بكل أشكالها المتخزنة."""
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
    return params


def securities_balance_delta_update(delta, kind, branch_code, account, file_no,
                                   company_code, currency_code, employee_code, move_date):
    """
    تعديل الرصيد **نسبيًا** وبشرط: إضافة بتجمع، وخصم بيطرح بشرط إن الرصيد يكفي.

    - إضافة: ``SET FSHR = FSHR + :delta``
    - خصم:  ``SET FSHR = FSHR - :delta ... AND FSHR >= :delta`` — لو الرصيد
      اتغير بين القراءة والكتابة (حالة نادرة تحت القفل)، التحديث مالوش صف
      والشاشة بترمي والترانزاكشن بترجع.

    مفيش قيمة مطلقة هنا: القيمة المطلقة هي اللي كانت بتضيّع تحديث موظف تاني.
    الشرط هو نفس مفاتيح الفلترة المخزّنة اللي اتقرت في ``securities_balance_row``،
    فالتعديل مايمسّش صف تاني. الشاشة لازم تتأكد إن ``rowcount == 1``.

    بيرجع (sql, params).
    """
    balance = SECURITIES_BALANCE_COLUMNS
    deduct = kind == SECURITIES_DEDUCT
    operator = "-" if deduct else "+"
    guard = f"\n          AND {quote_identifier(balance['shares'])} >= :delta" if deduct else ""
    sql = f"""
        UPDATE {safe_table(SECURITIES_BALANCE_TABLE)}
        SET {quote_identifier(balance["shares"])} =
                {quote_identifier(balance["shares"])} {operator} :delta,
            {quote_identifier(balance["date"])} = :move_date,
            {quote_identifier(balance["employee"])} = :employee
        WHERE {quote_identifier(balance["branch"])} = :branch
          AND {quote_identifier(balance["account"])} = :account
          AND {quote_identifier(balance["file_no"])} = :file_no
          AND {quote_identifier(balance["company"])} = :company
          AND {quote_identifier(balance["currency"])} = :currency{guard}
    """
    params = {
        "delta": int(delta),
        "branch": _text(branch_code),
        "account": _text(account),
        "file_no": _text(file_no),
        "company": _text(company_code),
        "currency": _text(currency_code),
        "employee": _text(employee_code),
        "move_date": move_date,
    }
    return sql, params


def securities_history_insert(branch_code, account, file_no, company_code, currency_code,
                              shares, operation, move_date, move_time, serial, employee_code):
    """
    سجل حركة جديد في جدول الهيستوري بالأعمدة اللي محمد كتبها.

    ``operation`` هو 2 إضافة و4 خصم، و``serial`` (رقم النمارة) بييجي من الشاشة:
    MAX + ١ لنفس المفتاح ونفس اليوم (تأكيد محمد)، ومحسوب جوه نفس الترانزاكشن
    المقفولة — شوف ``securities_next_serial_query``.

    الترتيب: الهيستوري بيتكتب قبل الرصيد، والشاشة بتتأكد إن صف واحد اتكتب.
    """
    history = SECURITIES_HISTORY_COLUMNS
    sql = f"""
        INSERT INTO {safe_table(SECURITIES_HISTORY_TABLE)} (
            {quote_identifier(history["file_no"])},
            {quote_identifier(history["company"])},
            {quote_identifier(history["currency"])},
            {quote_identifier(history["date"])},
            {quote_identifier(history["time"])},
            {quote_identifier(history["serial"])},
            {quote_identifier(history["branch"])},
            {quote_identifier(history["account"])},
            {quote_identifier(history["operation"])},
            {quote_identifier(history["shares"])},
            {quote_identifier(history["cancel_code"])},
            {quote_identifier(history["employee"])}
        ) VALUES (
            :file_no, :company, :currency, :move_date, :move_time, :serial,
            :branch, :account, :operation, :shares, :cancel_code, :employee
        )
    """
    params = {
        "file_no": _text(file_no),
        "company": _text(company_code),
        "currency": _text(currency_code),
        "move_date": _text(move_date),
        "move_time": _text(move_time),
        "serial": _text(serial),
        "branch": _text(branch_code),
        "account": _text(account),
        "operation": _text(operation),
        "shares": int(shares),
        "cancel_code": SECURITIES_HISTORY_CANCEL_CODE,
        "employee": _text(employee_code),
    }
    return sql, params


def securities_history_duplicate_count(branch_code, account, file_no, company_code,
                                       currency_code, move_date, operation, shares):
    """
    كام حركة في الهيستوري بنفس المفتاح ونفس اليوم ونفس نوع العملية ونفس عدد
    الأسهم؟ رقم أكبر من صفر = نفس الحركة اتسجلت قبل كده، والشاشة بتحذّر وتمنع.

    التاريخ بيتقارن على اليوم (``TRY_CAST`` لـdate) عشان الوقت مايفرقش.
    """
    history = SECURITIES_HISTORY_COLUMNS
    day_expression = f"TRY_CAST({quote_identifier(history['date'])} AS date)"
    sql = f"""
        SELECT COUNT(*) AS matches
        FROM {safe_table(SECURITIES_HISTORY_TABLE)}
        WHERE {quote_identifier(history["branch"])} IN (:branch_0, :branch_1, :branch_2)
          AND {quote_identifier(history["account"])} IN (:account_0, :account_1, :account_2, :account_3)
          AND {quote_identifier(history["file_no"])} IN (:file_0, :file_1, :file_2, :file_3)
          AND {quote_identifier(history["company"])} IN (:company_0, :company_1, :company_2, :company_3)
          AND {quote_identifier(history["currency"])} IN (:currency_0, :currency_1, :currency_2, :currency_3)
          AND {day_expression} = TRY_CAST(:move_date AS date)
          AND {quote_identifier(history["operation"])} = :operation
          AND {quote_identifier(history["shares"])} = :shares
    """
    params = _securities_key_params(branch_code, account, file_no, company_code, currency_code)
    params["move_date"] = _text(move_date)
    params["operation"] = _text(operation)
    params["shares"] = int(shares)
    return sql, params


# ---- منطق الحركة (نقي، بيتختبر من غير شاشة ولا قاعدة بيانات) --------------
SECURITIES_ADD = "add"
SECURITIES_DEDUCT = "deduct"


def securities_parse_shares(value):
    """
    عدد الأسهم من الفورم: عدد صحيح أكبر من صفر، وإلا ``None``.

    الأرقام العربية الهندية بتتحوّل الأول، والفاصلات (1,000) بتتشال.
    """
    text = "" if value is None else str(value).strip().translate(_ARABIC_DIGITS)
    text = text.replace(",", "").replace("٬", "").strip()
    if not text or not text.isdigit():
        return None
    number = int(text)
    return number if number > 0 else None


def securities_operation_code(kind):
    """كود العملية في الهيستوري: إضافة 2، خصم 4."""
    return SECURITIES_HISTORY_DEDUCT if kind == SECURITIES_DEDUCT else SECURITIES_HISTORY_ADD


def securities_deduction_check(balance, shares):
    """
    هل الخصم مسموح؟ بيرجع (مسموح، رسالة).

    - الرصيد صفر (أو مفيش رصيد مسجل) → «ما يقدر يخصم».
    - الخصم أكبر من الرصيد → «رصيدك كذا ومينفعش تخصم».
    - غير كده مسموح.
    """
    if balance is None:
        return False, "مفيش رصيد مسجل للمفتاح ده — مش ممكن الخصم."
    if balance <= 0:
        return False, "رصيد الأسهم صفر — مش ممكن الخصم."
    if shares > balance:
        return False, f"رصيدك {balance:,} سهم، ومينفعش تخصم {shares:,}."
    return True, ""


def securities_new_balance(balance, shares, kind):
    """الرصيد بعد الحركة: إضافة بتجمع، وخصم بيطرح."""
    current = int(balance or 0)
    if kind == SECURITIES_DEDUCT:
        return current - int(shares)
    return current + int(shares)


def securities_next_serial_query(branch_code, account, file_no, company_code,
                                 currency_code, move_date):
    """
    رقم النمارة (nseq) التالي لنفس المفتاح ونفس اليوم: MAX(nseq) + 1.

    محمد أكد إنه «آخر رقم + ١» لنفس المفتاح ونفس اليوم. الحساب لازم يتنفّذ جوه
    ترانزاكشن الحفظ وبنفس القفل (``UPDLOCK, HOLDLOCK`` على المفتاح واليوم): لو
    اتحسب بره، موظفين اتنين على نفس المفتاح في نفس اليوم ممكن ياخدوا نفس الرقم.

    سؤال للبنك: لو NSEQ لازم يكون فريد لكل (مفتاح + يوم)، الأفضل فهرس UNIQUE
    على (NBR, NCLNT, NFILE, NCOMP, NCUR, NDATE, NSEQ) — القفل بيمنع التكرار
    عمليًا، والفهرس بيبقى الضمانة الأخيرة على مستوى الداتابيز.
    """
    history = SECURITIES_HISTORY_COLUMNS
    sql = f"""
        SELECT ISNULL(MAX({quote_identifier(history["serial"])}), 0) + 1 AS next_serial
        FROM {safe_table(SECURITIES_HISTORY_TABLE)} WITH (UPDLOCK, HOLDLOCK)
        WHERE {quote_identifier(history["branch"])} IN (:branch_0, :branch_1, :branch_2)
          AND {quote_identifier(history["account"])} IN (:account_0, :account_1, :account_2, :account_3)
          AND {quote_identifier(history["file_no"])} IN (:file_0, :file_1, :file_2, :file_3)
          AND {quote_identifier(history["company"])} IN (:company_0, :company_1, :company_2, :company_3)
          AND {quote_identifier(history["currency"])} IN (:currency_0, :currency_1, :currency_2, :currency_3)
          AND TRY_CAST({quote_identifier(history["date"])} AS date) = TRY_CAST(:move_date AS date)
    """
    params = _securities_key_params(branch_code, account, file_no, company_code, currency_code)
    params["move_date"] = _text(move_date)
    return sql, params
