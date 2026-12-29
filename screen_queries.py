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
# ✍️ تسجيل/تعديل شركة أوراق مالية — نفس الجدول ونفس الأعمدة
# =========================================================
# الحقول اللي في الفورم بترتيب محمد، وكل واحد قدامه عموده في الجدول.
# مفيش عمود مخترع: كل عمود هنا هو اللي الشاشة بتقراه فعلاً في
# ``BROKERAGE_COMPANY_COLUMNS`` فوق، فالكتابة والقراءة على نفس الأعمدة.
BROKERAGE_FORM_FIELDS = (
    ("company_name", "cname"),
    ("company_code", "ccom"),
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
# NULL — الجدول أصلاً فيه صفوف ناقصة، والفورم مش بيفترض قيمة مكانش قالها.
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
    وأكتر من ``BROKERAGE_MAX_DECIMALS`` رقم عشري (السيرفر كان هيدوّرها بصمت).
    """
    text = _english_digits(value).replace(",", "").replace(" ", "")
    if not text or not _AMOUNT_PATTERN.fullmatch(text):
        return None
    return decimal.Decimal(text)


def brokerage_parse_date(value):
    """
    تاريخ من نص المستخدم → ``YYYYMMDD`` زي ما الجدول بيخزنه، أو None.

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

    اسم الشركة وكودها مطلوبين (بيهم بيتسجل السجل)، والباقي اختياري: الفاضي
    بيتخزن NULL، والمكتوب بيتحقق منه. رسائل الخطأ عربية ومكتوبة للحقل نفسه
    عشان الشاشة تحطها تحت الخانة اللي غلط.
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


# سجلات الشركة كاملة للتعديل: نفس أعمدة العرض + الكود (ccom)، لأن الفورم
# بيعرض الكود ويحفظه، والتعديل بيطابق السجل بكوده.
BROKERAGE_COMPANY_RECORD_COLUMNS = ("ccom",) + BROKERAGE_COMPANY_COLUMNS


def brokerage_company_records(company_code):
    """
    سجلات شركة أوراق مالية كاملة (بالكود) — لشاشة التعديل.

    نفس فلترة ``brokerage_company_rows`` بالظبط (الكود بكل أشكاله المتخزنة،
    وكل صفوف الشركة بترجع)، بس الكود نفسه مع الأعمدة عشان الفورم يفتح على
    السجل بكوده ويحفظه. الترتيب نفسه، والاختيار بين الصفوف بيحصل في
    ``brokerage_latest_row``.

    بيرجع (sql, params).
    """
    sql = f"""
        SELECT {", ".join(BROKERAGE_COMPANY_RECORD_COLUMNS)}
        FROM {safe_table(BROKERAGE_COMPANIES_TABLE)}
        WHERE ccom IN (:company_0, :company_1, :company_2, :company_3)
        ORDER BY cname, CNO, CDAT
    """
    params = _variant_params(
        "company", statement_balance.client_number_variants(company_code), COMPANY_CODE_SLOTS)
    return sql, params


# تعريف التكرار: نفس الشركة (الكود بأي شكل + الاسم) **ونفس رقم الكوبون**،
# ولو تاريخ السعر مكتوب لازم يتطابق كمان. الكوبون شرط: لو مفيش كوبون ولا
# تاريخ، السجلين مش ممكن يتفرّقوا، فمنع التاني كان هيمنع سجل مشروع.
BROKERAGE_DUPLICATE_PARTS = (
    "ccom IN (:code_0, :code_1, :code_2, :code_3)",
    "cname = :company_name",
    ":coupon_no IS NOT NULL",
    "CNO = :coupon_no",
    "(:price_date IS NULL OR CDAT = :price_date)",
)

# تعريف «نفس السجل» بعد الكتابة (كود + اسم + كوبون + تاريخ السعر، والـNULL
# بيتطابق مع NULL) — بيتقرا بيه السجل بعد الحفظ للتأكيد.
BROKERAGE_IDENTITY_PARTS = (
    "ccom IN (:code_0, :code_1, :code_2, :code_3)",
    "cname = :company_name",
    "(CNO = :coupon_no OR (CNO IS NULL AND :coupon_no IS NULL))",
    "(CDAT = :price_date OR (CDAT IS NULL AND :price_date IS NULL))",
)


def _brokerage_code_params(values):
    """باراميترات الكود بكل أشكاله المتخزنة (1001 و001001 و0001001)."""
    return _variant_params(
        "code", statement_balance.client_number_variants(values.get("company_code")),
        COMPANY_CODE_SLOTS)


# مطابقة السجل الأصلي بكل أعمده العشرة، والـNULL بيتطابق مع NULL.
# مكتوبة بالحرف (مش مولّدة) عشان حارس حقن SQL يشوف إنها ثوابت.
BROKERAGE_ROW_MATCH_PARTS = (
    "(cname = :orig_company_name OR (cname IS NULL AND :orig_company_name IS NULL))",
    "(ccom = :orig_company_code OR (ccom IS NULL AND :orig_company_code IS NULL))",
    "(CAMT1D = :orig_nominal_usd OR (CAMT1D IS NULL AND :orig_nominal_usd IS NULL))",
    "(CAMT1P = :orig_nominal_egp OR (CAMT1P IS NULL AND :orig_nominal_egp IS NULL))",
    "(CAMT2D = :orig_market_usd OR (CAMT2D IS NULL AND :orig_market_usd IS NULL))",
    "(CAMT2P = :orig_market_egp OR (CAMT2P IS NULL AND :orig_market_egp IS NULL))",
    "(CDAT = :orig_price_date OR (CDAT IS NULL AND :orig_price_date IS NULL))",
    "(CNO = :orig_coupon_no OR (CNO IS NULL AND :orig_coupon_no IS NULL))",
    "(CDATL = :orig_last_coupon_date OR (CDATL IS NULL AND :orig_last_coupon_date IS NULL))",
    "(CAMT = :orig_coupon_net OR (CAMT IS NULL AND :orig_coupon_net IS NULL))",
)


def _amount_key(value):
    """مفتاح مقارنة للمبلغ: Decimal مطبّع، أو None."""
    if value is None or value == "":
        return None
    try:
        return decimal.Decimal(str(value)).normalize()
    except (decimal.InvalidOperation, ValueError):
        return None


def brokerage_values_match(values, original):
    """
    القيم اللي هتتحفظ هي هي اللي اتقرت من الجدول؟

    بتتستخدم بعد الحفظ: لو الموظف ما غيّرش حاجة، السجل الأصلي لازم يفضل
    موجود زي ما هو (حفظ من غير تغيير مش فشل). ولو غيّر، لازم نسخته القديمة
    تختفي — ده التأكيد إن التعديل نزل فعلًا.
    """
    for field, column in BROKERAGE_FORM_FIELDS:
        left = values.get(field)
        right = brokerage_row_value(original, column)
        if field in BROKERAGE_AMOUNT_FIELDS:
            if _amount_key(left) != _amount_key(right):
                return False
        elif field in BROKERAGE_DATE_FIELDS:
            if securities_day_key(left) != securities_day_key(right):
                return False
        elif _text(left) != _text(right):
            return False
    return True


def brokerage_company_row_count(original):
    """
    عدد الصفوف المطابقة للسجل الأصلي بكل أعمدته العشرة (NULL = NULL).

    بيرجع (sql, params).
    """
    match = " AND ".join(BROKERAGE_ROW_MATCH_PARTS)
    sql = f"""
        SELECT COUNT(*) AS matches
        FROM {safe_table(BROKERAGE_COMPANIES_TABLE)}
        WHERE {match}
    """
    return sql, _brokerage_original_params(original)


def brokerage_company_insert(values):
    """
    إضافة شركة جديدة — إدخال واحد، والتكرار محسوم جوه نفس الجملة.

    ``WHERE NOT EXISTS`` جوه جملة الإدخال نفسها: الفحص والإدخال بيحصلوا في
    خطوة واحدة على السيرفر، فمستخدمين الاتنين بيضغطوا حفظ في نفس اللحظة
    مايقدروش يسجلوا نفس السجل مرتين. ``rowcount`` صفر = مكرر.

    بيرجع (sql, params).
    """
    columns = [column for _field, column in BROKERAGE_FORM_FIELDS]
    placeholders = [f":{field}" for field, _column in BROKERAGE_FORM_FIELDS]
    duplicate = " AND ".join(BROKERAGE_DUPLICATE_PARTS)
    sql = f"""
        INSERT INTO {safe_table(BROKERAGE_COMPANIES_TABLE)}
            ({", ".join(columns)})
        SELECT {", ".join(placeholders)}
        WHERE NOT EXISTS (
            SELECT 1
            FROM {safe_table(BROKERAGE_COMPANIES_TABLE)}
            WHERE {duplicate}
        )
    """
    params = dict(values)
    params.update(_brokerage_code_params(values))
    return sql, params


def brokerage_company_record_count(values):
    """
    عدد السجلات اللي بتطابق قيم الفورم بالظبط (كود + اسم + كوبون + تاريخ السعر).

    بعد الحفظ الشاشة بتقرا الرقم ده: أكبر من صفر معناها إن السجل اللي المفروض
    اتكتب موجود فعلًا في الجدول — تأكيد حقيقي مش مجرد ``rowcount``.

    بيرجع (sql, params).
    """
    identity = " AND ".join(BROKERAGE_IDENTITY_PARTS)
    sql = f"""
        SELECT COUNT(*) AS matches
        FROM {safe_table(BROKERAGE_COMPANIES_TABLE)}
        WHERE {identity}
    """
    params = dict(values)
    params.update(_brokerage_code_params(values))
    return sql, params


def brokerage_values_from_row(row):
    """قيم السجل زي ما هي في الجدول بمفاتيح الفورم — للعدّ والمطابقة."""
    return {field: brokerage_row_value(row, column)
            for field, column in BROKERAGE_FORM_FIELDS}


def _brokerage_original_params(original):
    """باراميترات السجل الأصلي زي ما اتقرا من الجدول، بأسماء ``orig_*``."""
    return {f"orig_{field}": brokerage_row_value(original, column)
            for field, column in BROKERAGE_FORM_FIELDS}


def brokerage_company_update(values, original):
    """
    تعديل سجل شركة موجود — بيوصل للسجل بالظبط اللي اتقرا، وبشرط واحد.

    الجدول مفيهوش مفتاح أساسي معروف، والكود مش فريد، فالتعديل بيطابق **كل**
    الأعمدة العشرة زي ما اتقرت (والـNULL بيتطابق مع الـNULL). كده مستحيل
    يتعدل سجل تاني بالغلط، ولو حد عدّل السجل في نفس اللحظة مفيش صف بيتطابق
    والشاشة بتقول للموظف يبحث تاني.

    التكرار محسوم جوه نفس الجملة (``NOT EXISTS``): التعديل ما بينجحش لو
    هيخلّي سجل تاني بنفس الكوبون وتاريخ السعر، فمفيش فجوة بين فحص وكتابة.

    بيرجع (sql, params).
    """
    assignments = ", ".join(
        f"{column} = :{field}" for field, column in BROKERAGE_FORM_FIELDS
    )
    match = " AND ".join(
        f"({column} = :orig_{field} OR ({column} IS NULL AND :orig_{field} IS NULL))"
        for field, column in BROKERAGE_FORM_FIELDS
    )
    duplicate = " AND ".join(BROKERAGE_DUPLICATE_PARTS)
    sql = f"""
        UPDATE {safe_table(BROKERAGE_COMPANIES_TABLE)}
        SET {assignments}
        WHERE {match}
          AND NOT EXISTS (
              SELECT 1
              FROM {safe_table(BROKERAGE_COMPANIES_TABLE)}
              WHERE {duplicate}
                AND NOT ({match})
          )
    """
    params = dict(values)
    params.update(_brokerage_original_params(original))
    params.update(_brokerage_code_params(values))
    return sql, params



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


def _coupon_sort_key(value):
    """ترتيب رقم الكوبون: الرقم الرقمي برقمه، وأي نص تاني بعده."""
    text = _plain_code(value)
    if text.isdigit():
        return (0, int(text), "")
    return (1, 0, text)


def brokerage_latest_row(rows):
    """
    آخر سجل للشركة من صفوفها.

    «آخر سجل» = الأحدث في تاريخ السعر (CDAT)، وبعده الأحدث في تاريخ صرف آخر
    كوبون (CDATL)، وبعده أعلى رقم كوبون. التاريخ الفاضي بيتحسب الأقدم، عشان
    سجل له تاريخ يغلب سجل من غير تاريخ. بيرجع dict أو None.
    """
    rows = list(rows or [])
    if not rows:
        return None

    def key(row):
        return (
            securities_day_key(brokerage_row_value(row, "CDAT")),
            securities_day_key(brokerage_row_value(row, "CDATL")),
            _coupon_sort_key(brokerage_row_value(row, "CNO")),
            _text(brokerage_row_value(row, "cname")),
        )

    return max(rows, key=key)


# =========================================================
# 🧾 شاشة «حركة أوراق مالية» — تسجيل الحركة المحاسبية لعملاء البنك (أوراق مالية)
# =========================================================
# أسماء الجداول والأعمدة كلها هنا، في مكان واحد، زي باقي الشاشات.
#
# قاعدة البنك فيها تلات جداول بس لهذه الشاشة، وأسماؤها زي ما محمد كتبها:
#   tbl_companiestransactionsHistory  — الحركة (القائمة اللي بتتعرض)
#   tbl_companiestransactionUpdate    — الرصيد (FSHR) لكل مفتاح
#   tbl_companiesBrokerage            — اسم الشركة (CCOM -> CNAME)
# مفيش جدول حركة مستورد ولا جدول ملفات، فالشاشة مش بتسأل عن أي جدول تاني.
# الأعمدة في الجدولين الأولين: NBR، NCLNT، NDOC (الملف)، NCOM (الشركة)، NCUR،
# وفي السجل كمان NDATE / NTIM / NSEQ / NCODD / NSHR / NCOD2 / NMCOD، وفي
# الرصيد FSHR / FDATE / FMCOD / FCOD2.
# شركة الأوراق المالية: اسم الجدول اللي محمد كتبه بنفسه، والأعمدة CCOM/CNAME.
SECURITIES_COMPANY_TABLE = "tbl_companiesBrokerage"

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
