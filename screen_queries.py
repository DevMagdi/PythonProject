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
import datetime
import decimal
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


# =========================================================
# 🏢 شركات الأوراق المالية — جدولان: شركات البنك (قراءة) وسجلاتنا (كتابة)
# =========================================================
# الأسماء زي ما محمد كتبها بالحرف:
#   Tbl_companiesBrokerage      — جدول الشركات عند البنك. **قراءة بس**: بنسأله
#                                 إذا كان الكود مسجل، وبناخد منه الاسم. مفيش
#                                 كتابة فيه من الشاشة دي خالص.
#   tbl_Savedcompaniesbrokerage — سجلات الشاشة. كل حفظ **بيضيف صف جديد**،
#                                 ومفيش UPDATE ولا DELETE: التاريخ بيتحفظ.
COMPANIES_BROKERAGE_TABLE = "Tbl_companiesBrokerage"
SAVED_COMPANIES_TABLE = "tbl_Savedcompaniesbrokerage"

COMPANIES_BROKERAGE_COLUMNS = {"code": "CCOM", "name": "CNAME"}

# كل أعمدة جدول السجلات، بنفس ترتيب الكتابة
SAVED_COMPANY_COLUMNS = (
    "CCOM", "CDATE", "CNAME", "CAMT1D", "CAMT1P", "CAMT2D", "CAMT2P",
    "CDAT", "CNO", "CDATL", "CAMT", "CMCOD",
)

# الحقول اللي في الفورم بترتيب محمد، وكل واحد قدامه عموده في الجدول
BROKERAGE_FORM_FIELDS = (
    ("company_name", "CNAME"),
    ("company_code", "CCOM"),
    ("nominal_usd", "CAMT1D"),
    ("nominal_egp", "CAMT1P"),
    ("market_usd", "CAMT2D"),
    ("market_egp", "CAMT2P"),
    ("price_date", "CDAT"),
    ("coupon_no", "CNO"),
    ("last_coupon_date", "CDATL"),
    ("coupon_net", "CAMT"),
)

# المبالغ والتواريخ: كل نوع له تحقق واحد. الحقل الاختياري اللي فاضي بيتخزن
# NULL — الفورم مش بيفترض قيمة مكانش قالها.
BROKERAGE_AMOUNT_FIELDS = (
    "nominal_usd", "nominal_egp", "market_usd", "market_egp", "coupon_net",
)
BROKERAGE_DATE_FIELDS = ("price_date", "last_coupon_date")
BROKERAGE_REQUIRED_FIELDS = ("company_name", "company_code")

# أقصى عدد أرقام عشرية في المبلغ — دقة أعمدة المبالغ في الجدول.
BROKERAGE_MAX_DECIMALS = 4

_AMOUNT_PATTERN = re.compile(r"\d+(?:\.\d{1,%d})?" % BROKERAGE_MAX_DECIMALS)
_DATE_PATTERN = re.compile(r"(\d{4})[-/]?(\d{2})[-/]?(\d{2})")
# 31/12/2026 و31-12-2026: اليوم الأول (العرف المصري)، والسنة أربع أرقام في الآخر
_DAY_FIRST_PATTERN = re.compile(r"(\d{1,2})[-/](\d{1,2})[-/](\d{4})")


def _english_digits(value):
    """نص الأرقام بأرقام إنجليزية — الكيبورد العربي بيكتب ٠١٢ و١٢٣."""
    return "" if value is None else str(value).strip().translate(_ARABIC_DIGITS)


def brokerage_parse_amount(value):
    """
    مبلغ من نص المستخدم → ``Decimal``، أو None لو النص مش رقم.

    بيقبل الأرقام العربية الهندية وفاصلة الآلاف، ويرفض السالب والحروف
    وأكتر من ``BROKERAGE_MAX_DECIMALS`` رقم عشري.
    """
    text = _english_digits(value).replace(",", "").replace(" ", "")
    if not text or not _AMOUNT_PATTERN.fullmatch(text):
        return None
    return decimal.Decimal(text)


def brokerage_parse_date(value):
    """
    تاريخ من نص المستخدم → ``YYYYMMDD`` زي ما الجداول بتخزنه، أو None.

    بيقبل 20261231 و2026-12-31 و2026/12/31 و31/12/2026 و31-12-2026، ويرفض
    أي تاريخ مش موجود (20260231 مثلاً) قبل ما يوصل للسيرفر.
    """
    text = _english_digits(value).replace(" ", "")
    match = _DATE_PATTERN.fullmatch(text)
    if match:
        year, month, day = (int(part) for part in match.groups())
    else:
        day_first = _DAY_FIRST_PATTERN.fullmatch(text)
        if not day_first:
            return None
        day, month, year = (int(part) for part in day_first.groups())
    try:
        moment = datetime.date(year, month, day)
    except ValueError:
        return None
    return moment.strftime("%Y%m%d")


def brokerage_company_clean(values):
    """
    تنضيف وتحقق قيم الفورم → ``(قيم جاهزة للحفظ، أخطاء لكل حقل)``.

    اسم الشركة وكودها مطلوبين، والباقي اختياري: الفاضي بيتخزن NULL،
    والمكتوب بيتحقق منه. رسائل الخطأ عربية وبتتحط تحت الخانة نفسها.
    """
    values = dict(values or {})
    clean = {}
    errors = {}

    name = _text(values.get("company_name"))
    if not name:
        errors["company_name"] = "اكتب اسم الشركة"
    clean["company_name"] = name

    code = _text(values.get("company_code"))
    if not code:
        errors["company_code"] = "اكتب كود الشركة"
    clean["company_code"] = code

    for field in BROKERAGE_AMOUNT_FIELDS:
        raw = _text(values.get(field))
        if not raw:
            clean[field] = None
            continue
        amount = brokerage_parse_amount(raw)
        if amount is None:
            errors[field] = (
                "لازم رقم موجب، وبأربع أرقام عشرية على الأكثر (مثال: 12.50)"
            )
        clean[field] = amount

    for field in BROKERAGE_DATE_FIELDS:
        raw = _text(values.get(field))
        if not raw:
            clean[field] = None
            continue
        day = brokerage_parse_date(raw)
        if day is None:
            errors[field] = "التاريخ لازم يكون 20261231 أو 2026-12-31"
        clean[field] = day

    coupon = _text(values.get("coupon_no"))
    clean["coupon_no"] = coupon or None

    return clean, errors


def saved_company_missing_columns(present_names):
    """
    الأعمدة المطلوبة اللي مش موجودة في الجدول، من أسماء الأعمدة الحقيقية.

    الشاشة بتقرا أسماء الأعمدة من metadata قاعدة البيانات (على SQL Server من
    ``sys.columns``) وبتنادي الدالة دي قبل أي كتابة، فلو عمود ناقص بيطلع
    رسالة عربية واضحة بدل خطأ SQL.
    """
    present = {str(name).strip().lower() for name in (present_names or ())}
    return [column for column in SAVED_COMPANY_COLUMNS if column.lower() not in present]


def _company_code_params(company_code):
    """باراميترات الكود بكل أشكاله المتخزنة (1001 و001001 و0001001)."""
    return _variant_params(
        "company", statement_balance.client_number_variants(company_code),
        COMPANY_CODE_SLOTS)


def company_code_exists(company_code):
    """
    الشركة مسجلة في جدول البنك ``Tbl_companiesBrokerage``؟

    قراءة بس. بيرجع (sql, params).
    """
    sql = f"""
        SELECT COUNT(*) AS matches
        FROM {safe_table(COMPANIES_BROKERAGE_TABLE)}
        WHERE CCOM IN (:company_0, :company_1, :company_2, :company_3)
    """
    return sql, _company_code_params(company_code)


def company_name_rows(company_code):
    """اسم الشركة من جدول البنك بكودها (قراءة بس). بيرجع (sql, params)."""
    sql = f"""
        SELECT CCOM, CNAME
        FROM {safe_table(COMPANIES_BROKERAGE_TABLE)}
        WHERE CCOM IN (:company_0, :company_1, :company_2, :company_3)
        ORDER BY CNAME
    """
    return sql, _company_code_params(company_code)


def _brokerage_table(table):
    """
    اسم الجدول لازم يكون واحد من الجدولين المعروفين.

    الكتابة والقراءة بياخدوا اسم الجدول من الشاشة (جدول السجلات للإضافة،
    وجدول الشركات للتعديل)، والتحقق هنا بيمنع أي اسم تاني من الوصول لـSQL.
    """
    if table not in (COMPANIES_BROKERAGE_TABLE, SAVED_COMPANIES_TABLE):
        raise ValueError(f"جدول غير معروف في شاشة الشركات: {table}")
    return table


def company_records(table, company_code):
    """
    سجلات الشركة من الجدول المطلوب، الأحدث الأول.

    الترتيب بتاريخ الحركة (CDATE) وبعده وقت الحركة (CTIM) — نفس ترتيب
    «الأحدث» اللي الشاشة بتختار بيه. بيرجع (sql, params).
    """
    columns = ", ".join(SAVED_COMPANY_COLUMNS)
    sql = f"""
        SELECT {columns}
        FROM {safe_table(_brokerage_table(table))}
        WHERE CCOM IN (:company_0, :company_1, :company_2, :company_3)
        ORDER BY CDATE DESC
    """
    return sql, _company_code_params(company_code)


def saved_company_newest(rows):
    """
    أحدث سجل من صفوف الشركة: الأكبر في (CDATE, CTIM).

    التاريخ والوقت متخزنين 8 و6 أرقام (زي شاشة الحركة)، فمقارنتهم كنص هي
    نفس مقارنة التاريخ والوقت. الصف اللي مالوش تاريخ بيتحسب الأقدم.
    بيرجع dict أو None.
    """
    rows = list(rows or [])
    if not rows:
        return None

    def key(row):
        return securities_day_key(brokerage_row_value(row, "CDATE"))

    return max(rows, key=key)


def saved_company_insert(values, moment, user_code=None, table=None):
    """
    حفظ سجل شركة: **إضافة صف جديد** في الجدول المطلوب.

    مفيش UPDATE ومفيش DELETE: كل حفظ بيسجل سجل جديد بتاريخ ووقت الحركة،
    والأحدث هو اللي بيظهر في التعديل. التاريخ والوقت بنفس صيغة شاشة الحركة
    (``%Y%m%d`` و``%H%M%S``)، وكود الموظف من هوية البرنامج أو NULL.

    بيرجع (sql, params).
    """
    columns = ", ".join(SAVED_COMPANY_COLUMNS)
    placeholders = ", ".join(f":{column}" for column in SAVED_COMPANY_COLUMNS)
    sql = f"""
        INSERT INTO {safe_table(_brokerage_table(table))}
            ({columns})
        VALUES ({placeholders})
    """
    params = {column: values.get(field) for field, column in BROKERAGE_FORM_FIELDS}
    params["CDATE"] = moment.strftime("%Y%m%d")
    params["CMCOD"] = user_code or None
    return sql, params


def inserted_row_count(result):
    """
    عدد الصفوف اللي جملة الكتابة نفسها كتبتها، من نتيجة تنفيذها.

    بناخد العدد من ``rowcount`` بتاع الـINSERT بدل ما نعيد القراءة من الجدول:
    القراءة القديمة كانت بتشترط صف واحد مطابق للكود **والتاريخ والوقت (CTIM)**،
    وحفظ نفس الشركة تاني في نفس اليوم (أو في نفس الثانية) بيخلي العدد مش ١،
    فالشاشة كانت بتعتبر الحفظ فاشل وهي كتبت. ``rowcount`` بيوصف الكتابة نفسها
    مش محتوى الجدول، فمفيش تكرار يقدر يلخبطه.

    بيرجع -1 لما السيرفر مابلغش بالعدد (زي ``SET NOCOUNT ON``)، وساعتها
    الشاشة بترجع لعدّ سجلات نفس اليوم (``saved_company_day_count``).
    """
    try:
        count = int(getattr(result, "rowcount", -1))
    except Exception:  # noqa: BLE001 - أي سيرفر مش بيقول العدد = احتياطي
        return -1
    return count if count >= 0 else -1


def saved_company_day_count(params, table=None):
    """
    عدد سجلات نفس الشركة في نفس اليوم (CCOM + CDATE) — **من غير CTIM**.

    دي احتياطية بس: بتتقرا لما ``inserted_row_count`` ماتعرفش العدد. الوقت
    مقصود إنه مش في الشرط: الشركة الواحدة ممكن تتسجل أكتر من مرة في نفس اليوم،
    وساعتها العدد بيطلع أكبر من ١ وكل الصفوف سليمة. يعني النجاح هنا معناه
    **صف واحد على الأقل**، مش صف واحد بالظبط.

    بيرجع (sql, params).
    """
    sql = f"""
        SELECT COUNT(*) AS matches
        FROM {safe_table(_brokerage_table(table))}
        WHERE CCOM IN (:company_0, :company_1, :company_2, :company_3)
          AND CDATE = :CDATE
    """
    values = dict(params)
    values.update(_company_code_params(params.get("CCOM")))
    return sql, values


def brokerage_row_value(row, column, default=None):
    """
    قيمة عمود من صف نتيجة، بحالة الأحرف اللي راجعة من السيرفر.

    SQL Server بيرجّع اسم العمود زي ما هو في الجدول (CAMT1D)، وقواعد تانية
    بترجّعه بحالة مختلفة — والقارن هنا مش بيفرق بين حالة الأحرف زي ما SQL Server
    نفسه ما بيفرقش في أسماء الأعمدة.
    """
    if row is None:
        return default
    try:
        if column in row:
            return row[column]
    except TypeError:
        return default
    wanted = str(column).lower()
    for key, value in row.items():
        if str(key).lower() == wanted:
            return value
    return default


def brokerage_values_from_row(row):
    """قيم السجل زي ما هي في الجدول بمفاتيح الفورم."""
    return {field: brokerage_row_value(row, column)
            for field, column in BROKERAGE_FORM_FIELDS}


# =========================================================
# 🧾 شاشة «حركة أوراق مالية» — تسجيل الحركة المحاسبية لعملاء البنك (أوراق مالية)
# =========================================================
# أسماء الجداول والأعمدة كلها هنا، في مكان واحد، زي باقي الشاشات.
#
# قاعدة البنك فيها تلات جداول بس لهذه الشاشة، وأسماؤها زي ما محمد كتبها:
#   tbl_companiestransactionsHistory  — الحركة (القائمة اللي بتتعرض)
#   tbl_companiestransactionUpdate    — الرصيد (FSHR) لكل مفتاح
#   Tbl_companiesBrokerage            — اسم الشركة (CCOM -> CNAME)
# مفيش جدول حركة مستورد ولا جدول ملفات، فالشاشة مش بتسأل عن أي جدول تاني.
# الأعمدة في الجدولين الأولين: NBR، NCLNT، NDOC (الملف)، NCOM (الشركة)، NCUR،
# وفي السجل كمان NDATE / NTIM / NSEQ / NCODD / NSHR / NCOD2 / NMCOD، وفي
# الرصيد FSHR / FDATE / FMCOD / FCOD2.
# شركة الأوراق المالية: اسم الجدول اللي محمد كتبه بنفسه، والأعمدة CCOM/CNAME.
SECURITIES_COMPANY_TABLE = "Tbl_companiesBrokerage"

SECURITIES_COMPANY_COLUMNS = {
    "code": "ccom",
    "name": "cname",
}

# الأعمدة اللي الشاشة بتعرضها من جدول الحركة، بأسمائها في نتيجة الاستعلام
SECURITIES_MOVEMENT_DISPLAY = (
    "op_code", "serial", "move_date", "move_time", "op_code2", "shares", "employee",
)

# كود العملية زي ما اتكتب في الورقة: (٢) إضافة، (٤) خصم
SECURITIES_OPERATION_ADD = "2"
SECURITIES_OPERATION_DEDUCT = "4"

def securities_movement_rows(branch_code, account, file_no, company_code, currency_code):
    """
    حركة أوراق مالية لعميل على ملف وشركة وعملة، من سجل الحركات.

    الجدول الوحيد للحركة هو ``tbl_companiestransactionsHistory`` (قاعدة البنك
    فيها تلات جداول بس، ومفيش جدول حركة مستورد). الخمسة مفاتيح بأسمائهم في
    السجل: NBR، NCLNT، NDOC (الملف)، NCOM (الشركة)، NCUR، وكل احتمال لأرقامهم
    المتخزنة باراميتر مربوط عشان الاستعلام يمشي على الفهرس.

    اللي بيتعرض هو السجل نفسه: نوع العملية (NCODD: ٢ إضافة و٤ خصم)، رقم النمارة
    (NSEQ)، التاريخ (NDATE)، الوقت (NTIM)، كود الحركة (٢) (NCOD2)، عدد الأسهم
    (NSHR)، وكود الموظف (NMCOD). الأحدث الأول.
    """
    history = SECURITIES_HISTORY_COLUMNS
    sql = f"""
        SELECT {quote_identifier(history["operation"])} AS op_code,
               {quote_identifier(history["serial"])} AS serial,
               {quote_identifier(history["date"])} AS move_date,
               {quote_identifier(history["time"])} AS move_time,
               {quote_identifier(history["cancel_code"])} AS op_code2,
               {quote_identifier(history["shares"])} AS shares,
               {quote_identifier(history["employee"])} AS employee
        FROM {safe_table(SECURITIES_HISTORY_TABLE)}
        WHERE {quote_identifier(history["branch"])} IN (:branch_0, :branch_1, :branch_2)
          AND {quote_identifier(history["account"])} IN (:account_0, :account_1, :account_2, :account_3)
          AND {quote_identifier(history["file_no"])} IN (:file_0, :file_1, :file_2, :file_3)
          AND {quote_identifier(history["company"])} IN (:company_0, :company_1, :company_2, :company_3)
          AND {quote_identifier(history["currency"])} IN (:currency_0, :currency_1, :currency_2, :currency_3)
        ORDER BY {quote_identifier(history["date"])} DESC,
                 {quote_identifier(history["serial"])} DESC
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


def securities_company_row(company_code):
    """
    اسم شركة الأوراق المالية من كود الشركة، من جدول ``SECURITIES_COMPANY_TABLE``
    (``Tbl_companiesBrokerage``) اللي محمد سمّاه بنفسه.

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


def securities_row_note(duplicated):
    """
    ملاحظات الصف: الملف اتسجل أكتر من مرة في نفس اليوم. الصف السليم «—».

    «بدون تحديث» اتشالت مع الجدول المستورد: القائمة بقت من سجل الحركات نفسه،
    وكل سطر فيه حركة مسجلة، فمفيش سطر «من غير تحديث» تاني.
    """
    return "تكرر في نفس اليوم" if duplicated else "—"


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
    - ``IX_SecuritiesHistory_Key`` بيبدأ بـNBR، فشرط على الملف لوحده مش seek: بيبقى
      مسح لجدول الحركة كل مرة. مع NBR الأول بيبقى seek صغير.

    الشركة والعملة والحساب مش في الشرط عن قصد: التكرار بتاع الملف مش بتاع حد
    فيهم. و``TRY_CAST`` بدل ``CAST`` عشان لو NDATE مش قابل للتحويل في لغة
    الجلسة، الاستعلام يرجع فاضي بدل ما يوقّع البحث كله.
    """
    history = SECURITIES_HISTORY_COLUMNS
    day_expression = (
        f"CONVERT(char(8), TRY_CAST({quote_identifier(history['date'])} AS date), 112)"
    )
    sql = f"""
        SELECT {day_expression} AS day_key, COUNT(*) AS movements
        FROM {safe_table(SECURITIES_HISTORY_TABLE)}
        WHERE {quote_identifier(history["branch"])} IN (:branch_0, :branch_1, :branch_2)
          AND {quote_identifier(history["file_no"])} IN (:file_0, :file_1, :file_2, :file_3)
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

# أعمدة جدول الرصيد بأسمائها عنده: FBR، FCLNT، FDOC، FCOM، FCUR، وFSHR
# (رصيد الأسهم — مش FSHR)، وFDATE / FMCOD / FCOD2. مفاتيح الفلترة
# اللي قال عليها (الفرع والحساب والملف والشركة والعملة) بنفس أسماء جدول الحركة،
# والعمودين اللي كان فيهم خلاف اتحددوا بأجوبة محمد (٢٩ ديسمبر):
# - ``date``: FDATE — مش FCOD2 (FCOD2 فضل «بيحوزه (٢)» زي الورقة).
# - ``employee``: FMCOD — مش Fmode ولا FMCODE.
SECURITIES_BALANCE_COLUMNS = {
    "branch": "FBR",
    "account": "FCLNT",
    "file_no": "FDOC",
    "company": "FCOM",
    "currency": "FCUR",
    "shares": "FSHR",
    "date": "FDATE",
    "employee": "FMCOD",
    "cancel_code": "FCOD2",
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


def _securities_balance_sql(with_lock):
    """
    نص قراءة الرصيد (FSHR) للمفتاح الخمسة، بالقفل أو من غيره.

    القفل بيتحط في الحفظ بس (``securities_balance_row``)؛ العرض العادي بيقرا
    من غير ``UPDLOCK``/``HOLDLOCK`` — تلميحات القفل للكتابة، والقراءة اللي
    مابتعقدهاش كتابة مش محتاجة تقفل الصفوف في وش الموظفين التانيين.
    """
    balance = SECURITIES_BALANCE_COLUMNS
    lock = " WITH (UPDLOCK, HOLDLOCK)" if with_lock else ""
    return f"""
        SELECT {quote_identifier(balance["branch"])} AS branch,
               {quote_identifier(balance["account"])} AS account,
               {quote_identifier(balance["file_no"])} AS file_no,
               {quote_identifier(balance["company"])} AS company,
               {quote_identifier(balance["currency"])} AS currency,
               {quote_identifier(balance["shares"])} AS shares
        FROM {safe_table(SECURITIES_BALANCE_TABLE)}{lock}
        WHERE {quote_identifier(balance["branch"])} IN (:branch_0, :branch_1, :branch_2)
          AND {quote_identifier(balance["account"])} IN (:account_0, :account_1, :account_2, :account_3)
          AND {quote_identifier(balance["file_no"])} IN (:file_0, :file_1, :file_2, :file_3)
          AND {quote_identifier(balance["company"])} IN (:company_0, :company_1, :company_2, :company_3)
          AND {quote_identifier(balance["currency"])} IN (:currency_0, :currency_1, :currency_2, :currency_3)
    """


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
    return (_securities_balance_sql(with_lock=True),
            _securities_key_params(branch_code, account, file_no, company_code, currency_code))


def securities_balance_read(branch_code, account, file_no, company_code, currency_code):
    """
    نفس قراءة الرصيد، **من غير قفل** — للعرض على الشاشة.

    الرصيد رقم واحد لكل مفتاح خمسة، والشاشة بتقراه مرة واحدة لكل بحث (مش لكل
    صف حركة) وبتعرضه في عمود «رصيد الأسهم» جنب «عدد الأسهم» بتاع الحركة.
    نفس المفاتيح الخمسة ونفس الشكل المخزّن اللي الحفظ بيستخدمهم، فاللي بيتعرض
    هو الصف اللي الحركة الجديدة هتتكتب عليه بالظبط.

    بيرجع (sql, params).
    """
    return (_securities_balance_sql(with_lock=False),
            _securities_key_params(branch_code, account, file_no, company_code, currency_code))


def securities_balance_text(frame, default="—"):
    """
    رصيد الأسهم كنص للعرض من نتيجة ``securities_balance_read``.

    - مفيش صف رصيد للمفتاح: ``default`` («—») — مش صفر، لأن الصفر معناه رصيد
      مسجل وصل لنقطة الصفر، والموظف محتاج يفرّق بين الحالتين.
    - صف موجود وFSHR فاضي (NULL): «0» — الرصيد متسجل، والقيمة صفر.
    - غير كده: الرقم زي ما هو، من غير كسور عشرية زايدة (1250.0 ← 1250).
    """
    if frame is None or getattr(frame, "empty", True):
        return default
    if "shares" not in getattr(frame, "columns", ()):
        return default
    return _whole_number_text(frame["shares"].iloc[0]) or "0"


def _whole_number_text(value):
    """رقم صحيح كنص: 1250.0 و«1250.00» و« 1250 » كلهم «1250»، والقيمة الفاضية نص فاضي."""
    text = _plain_code(value)
    if not text or text.lower() == "nan":
        return ""
    if re.fullmatch(r"-?\d+", text):
        return text
    try:
        number = decimal.Decimal(text)
    except decimal.InvalidOperation:
        return text
    if number == number.to_integral_value():
        return str(number.to_integral_value())
    return format(number.normalize(), "f")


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


# =========================================================
# 🧾 صكوك المضاربة الشرعية
# =========================================================
# الجدول والأعمدة زي ما محمد كتبهم بالحرف (29 ديسمبر): الشاشة تحت قائمة
# «المضاربات»، والقراءة من ``tbl_mudarabasukuk`` بمفتاحين — الفرع ``SBR``
# والعميل ``SCLNT``. الأسماء كلها هنا في مكان واحد، والشاشة والاختبارات
# بتقرا منها بدل ما تكرر النصوص.
MUDARABASUKUK_TABLE = "tbl_mudarabasukuk"

MUDARABASUKUK_COLUMNS = {
    "branch": "SBR",
    "client": "SCLNT",
    "name": "SNAME",
    "account": "SCLNT",
    "address1": "SADRS1",
    "address2": "SADRS2",
    "address3": "SADRS3",
    "address4": "SADRS4",
    "date": "SDATE",
    "count_5k": "SNO1",
    "count_10k": "SNO2",
    "count_100k": "SNO3",
    "amount": "SAMT",
}

# الأعمدة اللي بترجع من السيرفر، بنفس ترتيب اللي محمد سمّاهم.
MUDARABASUKUK_SELECT = (
    "name", "account", "address1", "address2", "address3", "address4",
    "date", "count_5k", "count_10k", "count_100k", "amount",
)

# صفحة واحدة = ١٠٠ سجل. الفرع ممكن يكون فيه ١٠٠ ألف صك، فالشاشة بتجيب صفحة
# واحدة بس من السيرفر والتنقل بين الصفحات بيقرا صفحة تانية — مفيش أي قراءة
# للفرع كله في الذاكرة.
MUDARABASUKUK_PAGE_SIZE = 100
# عميل واحد: صكوكه قليلة، والسقف ده حماية من بيانات شاذة مش ترقيم صفحات.
MUDARABASUKUK_CLIENT_LIMIT = 500

# أقصى عدد صفحات معروض في السطر: «صفحة ٣ من ١٠٠٠» — الرقم بيتحسب من COUNT(*)
# اللي جاي مع الإجماليات، مش من عدّ في بايثون.
MUDARABASUKUK_ADDRESS_SEPARATOR = " · "


def _mudarabasukuk_params(branch_code, client_no=None):
    """
    باراميترات الشرط: احتمالات الفرع، واحتمالات العميل لو اتبعت.

    رقم الفرع ورقم العميل متخزنين في النظام القديم بأطوال مختلفة (10 و000010
    و0000010 نفس العميل)، فبنفلتر بكل الاحتمالات زي شاشة الشيكات والكمبيالات،
    وعدد الخانات ثابت فـنص الاستعلام ثابت.
    """
    params = _variant_params(
        "branch", statement_balance.branch_number_variants(branch_code),
        BRANCH_NUMBER_SLOTS,
    )
    if _text(client_no):
        params.update(_variant_params(
            "client", statement_balance.client_number_variants(client_no),
            CLIENT_NUMBER_SLOTS,
        ))
    return params


def mudarabasukuk_rows(branch_code, client_no=None, offset=0, limit=None,
                       dialect="mssql"):
    """
    صفحة واحدة من صكوك الفرع، أو كل صكوك عميل واحد في الفرع.

    الترقيم على السيرفر (``OFFSET … FETCH NEXT``) مش في بايثون: الفرع ممكن
    يكون فيه ١٠٠ ألف صك، وسحبهم كلهم عشان نعرض ١٠٠ صف هو اللي كان بيبطّأ
    الشاشة. الترتيب ثابت عشان الصفحات ما تتكررش: العميل الأول (فصكوك العميل
    تبقى جنب بعضها في قايمة الفرع)، وبعده التاريخ الأحدث.

    ``dialect`` = ``"mssql"`` على SQL Server، وأي حاجة تانية (SQLite في
    الاختبارات) بتاخد ``LIMIT/OFFSET`` — نفس المعنى بصيغة تانية.
    """
    page_size = MUDARABASUKUK_PAGE_SIZE if limit is None else int(limit)
    page_size = max(1, min(page_size, MUDARABASUKUK_CLIENT_LIMIT))
    offset = max(0, int(offset or 0))

    select_sql = ", ".join(
        quote_identifier(MUDARABASUKUK_COLUMNS[key]) for key in MUDARABASUKUK_SELECT
    )
    branch_clause = (f"{quote_identifier(MUDARABASUKUK_COLUMNS['branch'])}"
                     " IN (:branch_0, :branch_1, :branch_2)")
    client_clause = ""
    if _text(client_no):
        client_clause = (
            f" AND {quote_identifier(MUDARABASUKUK_COLUMNS['client'])}"
            " IN (:client_0, :client_1, :client_2, :client_3)"
        )
    where = branch_clause + client_clause
    if _text(client_no):
        order = f"{quote_identifier(MUDARABASUKUK_COLUMNS['date'])} DESC"
    else:
        order = (f"{quote_identifier(MUDARABASUKUK_COLUMNS['client'])}, "
                 f"{quote_identifier(MUDARABASUKUK_COLUMNS['date'])} DESC")

    paging = ("OFFSET :offset ROWS FETCH NEXT :limit ROWS ONLY"
              if str(dialect).lower() == "mssql"
              else "LIMIT :limit OFFSET :offset")

    params = _mudarabasukuk_params(branch_code, client_no)
    params["offset"] = offset
    params["limit"] = page_size
    sql = f"""
        SELECT {select_sql}
        FROM {safe_table(MUDARABASUKUK_TABLE)}
        WHERE {where}
        ORDER BY {order}
        {paging}
    """
    return sql, params


def mudarabasukuk_totals(branch_code, client_no=None):
    """
    إجماليات المجموعة كلها — مش الصفحة المعروضة.

    صف واحد بيرجع عدد السجلات، عدد العملاء، مجموع كل فئة، وإجمالي المبلغ.
    المجاميع بتتحسب على السيرفر (زي ``statement_balance.history_totals_query``)
    عشان الشاشة تعرض «إجمالي الفرع» من غير ما تقرا صفوفه.

    ``CAST(… AS FLOAT)`` قبل الجمع: أعمدة المبالغ في النظام القديم ممكن تكون
    متخزنة نص، والجمع على نص بيرمي على SQL Server.
    """
    branch_clause = (f"{quote_identifier(MUDARABASUKUK_COLUMNS['branch'])}"
                     " IN (:branch_0, :branch_1, :branch_2)")
    client_clause = ""
    if _text(client_no):
        client_clause = (
            f" AND {quote_identifier(MUDARABASUKUK_COLUMNS['client'])}"
            " IN (:client_0, :client_1, :client_2, :client_3)"
        )
    where = branch_clause + client_clause
    counts = ",\n               ".join(
        f"SUM(CAST({quote_identifier(MUDARABASUKUK_COLUMNS[key])} AS FLOAT)) AS {key}"
        for key in ("count_5k", "count_10k", "count_100k")
    )
    amount = (f"SUM(CAST({quote_identifier(MUDARABASUKUK_COLUMNS['amount'])} AS FLOAT))")
    sql = f"""
        SELECT COUNT(*) AS row_count,
               COUNT(DISTINCT {quote_identifier(MUDARABASUKUK_COLUMNS['client'])}) AS client_count,
               {counts},
               {amount} AS amount_total
        FROM {safe_table(MUDARABASUKUK_TABLE)}
        WHERE {where}
    """
    return sql, _mudarabasukuk_params(branch_code, client_no)


def mudarabasukuk_page_count(row_count, page_size=MUDARABASUKUK_PAGE_SIZE):
    """عدد صفحات قايمة فيها ``row_count`` سجل (صفحة واحدة على الأقل)."""
    try:
        rows = int(row_count or 0)
    except (TypeError, ValueError):
        rows = 0
    size = max(1, int(page_size or MUDARABASUKUK_PAGE_SIZE))
    return max(1, (rows + size - 1) // size)


def mudarabasukuk_page_offset(page, page_size=MUDARABASUKUK_PAGE_SIZE):
    """أول صف في الصفحة ``page`` (من 0)."""
    try:
        index = int(page or 0)
    except (TypeError, ValueError):
        index = 0
    return max(0, index) * max(1, int(page_size or MUDARABASUKUK_PAGE_SIZE))


def mudarabasukuk_number(value, default=None):
    """
    رقم من عمود ممكن يكون نص أو رقم: بلا أصفار عشرية زايدة، والفاضي ``default``.

    الأعمدة دي (SNO1/SNO2/SNO3/SAMT) بتيجي من النظام القديم وممكن تكون
    ``nvarchar``، فالتحويل هنا مش افتراض — هو اللي بيمنع الشاشة تعرض «12.0».
    """
    if value is None:
        return default
    try:
        number = float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return default
    if number != number:  # NaN
        return default
    return int(number) if number == int(number) else number


def mudarabasukuk_address(row, separator=MUDARABASUKUK_ADDRESS_SEPARATOR):
    """العنوان كامل من المقاطع الأربعة، والمقاطع الفاضية بتتشال."""
    columns = MUDARABASUKUK_COLUMNS
    parts = []
    for key in ("address1", "address2", "address3", "address4"):
        raw = (row or {}).get(columns[key])
        if raw is None:
            continue
        text_value = str(raw).strip()
        if text_value:
            parts.append(text_value)
    return separator.join(parts)


def mudarabasukuk_client_name(row):
    """اسم العميل جاهز للعرض من ``SNAME``."""
    raw = (row or {}).get(MUDARABASUKUK_COLUMNS["name"])
    return "" if raw is None else str(raw).strip()


# =========================================================
# 💰 شاشة «أرباح كوبونات الأسهم» (31 ديسمبر)
# =========================================================
# اسم الجدول زي ما محمد كتبه بالحرف — مفيش جدول تاني في الشاشة دي.
COUPONS_PROFIT_TABLE = "tbl_coponesprofitBrokerage"

# الأعمدة العشرة اللي الشاشة بتعرضهم، بنفس ترتيب محمد: الاسم، العنوان، الجنسية،
# الأسهم (جنيه/دولار)، الأرباح (جنيه/دولار)، تاريخ الصرف، والرصيد المتراكم
# (دولار/جنيه). المفتاح اللي بنفلتر بيه هو ``HCODL`` (الرقم الكودي للعميل).
COUPONS_PROFIT_COLUMNS = {
    "client_code": "HCODL",
    "name": "HNAME",
    "address": "HADRS",
    "nationality": "HNAT",
    "shares_egp": "HSHRP",
    "shares_usd": "HSHRD",
    "profit_egp": "HAMTPR",
    "profit_usd": "HAMTDR",
    "payout_date": "HDATD",
    "balance_usd": "HAMTD",
    "balance_egp": "HAMTP",
}


def coupons_profit_rows(client_code):
    """
    أرباح كوبونات الأسهم لعميل واحد — فلتر على ``HCODL`` بس.

    الجدول مافيهوش عمود فرع، فمفيش فلتر فرع في الشاشة دي. الرقم بيتبعت
    باراميترات (احتمالات الرقم زي باقي الشاشات: 10 و000010 و0000010 نفس
    العميل)، فمفيش نص من إدخال المستخدم جوه الاستعلام.

    بيرجع (sql, params).
    """
    columns = COUPONS_PROFIT_COLUMNS
    selected = ", ".join(quote_identifier(columns[key]) for key in (
        "name", "address", "nationality", "shares_egp", "shares_usd",
        "profit_egp", "profit_usd", "payout_date", "balance_usd", "balance_egp",
    ))
    sql = f"""
        SELECT {selected}
        FROM {safe_table(COUPONS_PROFIT_TABLE)}
        WHERE {quote_identifier(columns["client_code"])} IN (:client_0, :client_1, :client_2, :client_3)
    """
    params = _variant_params(
        "client", statement_balance.client_number_variants(client_code), CLIENT_NUMBER_SLOTS)
    return sql, params
