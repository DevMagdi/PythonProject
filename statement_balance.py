# -*- coding: utf-8 -*-
"""
statement_balance — كل حساب كشف الحساب في مكان واحد، بدون سقف صامت.

كان الحساب ده مكتوب جوه شاشة استعلام الحسابات، والاستعلام بياخد أول 5000 حركة
بس، فالرصيد الجاري والرصيد الختامي بيتحسبوا على حركات ناقصة لأي عميل عنده
أكتر من 5000 حركة، من غير أي تنبيه على الشاشة.

القواعد هنا هي قواعد الشاشة القديمة بالحرف:

1. الأكواد 1 و 2 إضافة (دائن)، والأكواد 3 و 4 خصم (مدين)، وأي كود تاني
   إشارة المبلغ هي اللي بتحدد.
2. أي رصيد ينزل تحت الصفر قبل أو في 2016-06-30 بيتصفّر.
3. عند عبور 2016-06-30 بيتحط سطر «رصيد منقول» بالـ PBAL، والرصيد الجاري
   يبدأ منه.

الفرق الوحيد إن الحساب بيتم على كل الحركات المطابقة للفلتر، مش على أول 5000.
والملفات دي بتستورد من غير tkinter عشان تتختبر على أي جهاز. أي اسم جدول
بيعدي على ``utils.safe_table`` زي باقي استعلامات الشاشات.
"""
import logging
import os
import time

import arabic_names
from utils import safe_table

logger = logging.getLogger(__name__)

# أكواد نوع الحركة زي ما هي في قاعدة البيانات
CREDIT_CODES = ("1", "2")   # إضافة
DEBIT_CODES = ("3", "4")    # خصم

# تاريخ نقل الرصيد: الرصيد السالب قبله بيتصفّر
CUTOFF = "20160630"

SETTLEMENT_DESC = "رصيد منقول (PBAL)"
SETTLEMENT_TRX = "تسوية"


def to_float(value, default=0.0):
    """تحويل آمن لرقم — نفس سلوك float(namt or 0.0) القديم."""
    if value is None:
        return default
    if isinstance(value, str) and not value.strip():
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def direction_of(code, amount):
    """
    قلب القاعدة: (دائن، مدين) من كود منزوع المسافات ومن مبلغ float.

    **القاعدة مكتوبة هنا مرة واحدة بس.** قبل كده كانت مكتوبة تاني جوه
    rows_from_records، والشاشة بتستخدم النسخة التانية، فأي تعديل هنا مكانش
    بيوصل للكشف. دلوقتي الاتنين بينادوا الدالة دي.

    الأكواد بتتقرا من CREDIT_CODES/DEBIT_CODES. قبل كده الثوابت كانت مكتوبة
    ومفيش حاجة بتقراها، والقيم كانت literals جوه الدالة — فتعديل الثوابت
    مكانش بيعمل أي فرق.
    """
    negative = amount < 0
    if negative:
        amount = -amount

    if code in DEBIT_CODES:
        return 0.0, amount
    if code in CREDIT_CODES:
        return amount, 0.0
    # كود مش معروف: إشارة المبلغ هي اللي بتحدد (سالب = مدين)
    return (0.0, amount) if negative else (amount, 0.0)


def credit_debit(ncod1, namt):
    """
    يرجع (دائن، مدين) للمبلغ حسب كود الحركة.

    الحالة الشائعة (كود نصي ومبلغ float) بتعدي من غير أي تحويل، عشان الشاشة
    بتنده الدالة دي لكل صف في الكشف.
    """
    amount = namt if namt.__class__ is float else to_float(namt)
    code = ncod1.strip() if ncod1.__class__ is str else str(ncod1 if ncod1 is not None else "").strip()
    return direction_of(code, amount)


def signed_delta(ncod1, namt):
    """أثر الحركة على الرصيد (موجب إضافة، سالب خصم)."""
    credit, debit = credit_debit(ncod1, namt)
    return credit - debit


def apply_floor(balance, ndatm_raw):
    """تصفير المكشوف: الرصيد السالب قبل أو في 2016-06-30 بيرجع صفر."""
    if balance < 0 and str(ndatm_raw if ndatm_raw is not None else "").strip() <= CUTOFF:
        return 0.0
    return balance


def _date_of(row):
    """تاريخ الصف سواء جا من dict الشاشة أو من صف قاعدة البيانات."""
    for key in ("ndatm_raw", "ndatm"):
        if key in row:
            value = row.get(key)
            return str(value if value is not None else "").strip()
    return ""


def opening_balance(history_rows, start=0.0):
    """
    الرصيد الافتتاحي = مجموع الحركات اللي قبل تاريخ البداية، مع تصفير المكشوف.

    ``history_rows`` لازم تكون مرتبة بالتاريخ. الحركات اللي بعد 2016-06-30
    مابتتصفّرش أبداً، فممكن تتجمع في قاعدة البيانات بدل ما تتقري صف صف
    (شوف ``opening_balance_from_totals``).
    """
    balance = float(start or 0.0)
    cutoff = CUTOFF
    for row in history_rows:
        credit, debit = credit_debit(row.get("ncod1"), row.get("namt"))
        balance += credit - debit
        if balance < 0 and _date_of(row) <= cutoff:
            balance = 0.0
    return balance


def opening_balance_records(records, start=0.0):
    """
    نفس ``opening_balance`` لكن على صفوف قاعدة البيانات (itertuples).

    من غير تحويل كل صف لقاموس: التحويل كان بيكلف أكتر من الحساب نفسه على
    الحركات القليلة.
    """
    balance = float(start or 0.0)
    cutoff = CUTOFF
    for record in records:
        credit, debit = credit_debit(record.ncod1, record.namt)
        balance += credit - debit
        if balance < 0 and str(record.ndatm).strip() <= cutoff:
            balance = 0.0
    return balance


def opening_balance_from_totals(historical_balance, post_cutoff_total):
    """
    الرصيد الافتتاحي لما الجزء اللي بعد 2016-06-30 بيتجمع في SQL.

    التصفير مش ممكن يشتغل على حركة بعد 2016-06-30، فالجزء ده جمع عادي
    وبيتضاف على رصيد الجزء التاريخي بدون أي فرق في النتيجة.
    """
    return float(historical_balance or 0.0) + float(post_cutoff_total or 0.0)


def rows_from_records(records, trx_map=None, acc_map=None, add_map=None):
    """
    يبني صفوف الكشف من صفوف قاعدة البيانات (itertuples) مرة واحدة.

    القاعدة بتتكتب هنا مرة واحدة، والقيم بتتحول مرة واحدة لكل صف. الشاشة
    بتنده الدالة دي بدل ما تكرر الاشتقاق في حلقة عندها.

    الأسماء (اسم الحركة، الحساب الرئيسي، اسم المستند) جاية من قواميس محمّلة
    قبل كده؛ اللي مش موجود بيرجع بالكود زي القديم.
    """
    trx_map = trx_map or {}
    acc_map = acc_map or {}
    add_map = add_map or {}
    out = []
    append = out.append
    # ربط محلي للدالة: نفس التنفيذ الواحد، من غير بحث في الـ globals لكل صف
    direction = direction_of

    # المسار السريع: صفوف قاعدة البيانات دايمًا فيها الأعمدة دي.
    try:
        for record in records:
            ndatm = str(record.ndatm).strip()
            if len(ndatm) == 8 and ndatm.isdigit():
                ndatm_fmt = f"{ndatm[:4]}-{ndatm[4:6]}-{ndatm[6:]}"
            else:
                ndatm_fmt = ndatm

            trx_code = str(record.ncod1).strip()
            amount = record.namt
            if amount.__class__ is not float:
                amount = to_float(amount)
            # نفس دالة القاعدة اللي credit_debit بيناديها — تنفيذ واحد بس
            credit, debit = direction(trx_code, amount)

            ncod2_val = str(record.ncod2).strip()
            gl_code = str(record.ngl).strip()

            append({
                "ndatm_raw": ndatm,
                "ndatm_fmt": ndatm_fmt,
                "desc": record.nbian,
                "credit": credit,
                "debit": debit,
                "trx_name": str(trx_map.get(trx_code, trx_code) or "").strip(),
                "doc_code": ncod2_val,
                "gl_main_name": acc_map.get(gl_code, gl_code),
                "gl_sub": str(record.nsb).strip(),
                "nseq": str(record.nseq).strip(),
                "doc_name": str(add_map.get(ncod2_val, "")).strip(),
            })
    except AttributeError:
        return _rows_from_records_slow(records, trx_map, acc_map, add_map)

    return out


def _rows_from_records_slow(records, trx_map, acc_map, add_map):
    """نفس البناء لكن بأسماء أعمدة اختيارية — للحالات غير المتوقعة بس."""
    out = []
    for record in records:
        ndatm = str(getattr(record, "ndatm", "")).strip()
        if len(ndatm) == 8 and ndatm.isdigit():
            ndatm_fmt = f"{ndatm[:4]}-{ndatm[4:6]}-{ndatm[6:]}"
        else:
            ndatm_fmt = ndatm

        trx_code = str(getattr(record, "ncod1", "")).strip()
        credit, debit = credit_debit(trx_code, getattr(record, "namt", 0.0))
        ncod2_val = str(getattr(record, "ncod2", "")).strip()
        gl_code = str(getattr(record, "ngl", "")).strip()

        out.append({
            "ndatm_raw": ndatm,
            "ndatm_fmt": ndatm_fmt,
            "desc": getattr(record, "nbian", ""),
            "credit": credit,
            "debit": debit,
            "trx_name": str(trx_map.get(trx_code, trx_code) or "").strip(),
            "doc_code": ncod2_val,
            "gl_main_name": acc_map.get(gl_code, gl_code),
            "gl_sub": str(getattr(record, "nsb", "")).strip(),
            "nseq": str(getattr(record, "nseq", "")).strip(),
            "doc_name": str(add_map.get(ncod2_val, "")).strip(),
        })
    return out


def sort_rows(rows):
    """ترتيب العرض: التاريخ، وبعدين الإضافة قبل الخصم، وبعدين المبلغ."""
    rows.sort(key=lambda item: (
        item["ndatm_raw"],
        item["debit"] > 0,
        max(item["credit"], item["debit"]),
    ))
    return rows


def settlement_row(pbal_val):
    """سطر «رصيد منقول» اللي بيتحط عند عبور 2016-06-30."""
    return {
        "ndatm_raw": CUTOFF,
        "ndatm_fmt": "2016-06-30",
        "desc": SETTLEMENT_DESC,
        "credit": 0.0,
        "debit": 0.0,
        "trx_name": SETTLEMENT_TRX,
        "gl_main_name": "",
        "gl_sub": "",
        "nseq": "",
        "doc_code": "",
        "doc_name": "",
        "balance": float(pbal_val or 0.0),
        "is_settlement": True,
    }


def build_statement_rows(rows, opening, pbal_val, date_from):
    """
    يحسب الرصيد الجاري لكل حركة على كل الصفوف اللي جاتله.

    ``rows`` لازم تكون مرتبة بـ ``sort_rows``. بيرجع قائمة جديدة فيها سطر
    «رصيد منقول» لو الكشف بيبدأ قبل 2016-06-30.
    """
    running = float(opening or 0.0)
    pbal = float(pbal_val or 0.0)
    cutoff = CUTOFF
    passed_cutoff = bool(date_from) and str(date_from).strip() > cutoff
    result = []
    append = result.append

    # المسار السريع: صفوف الشاشة دايمًا فيها ndatm_raw نصي و credit/debit أرقام.
    # أي صف على غير المتوقع بيرجع للمسار البطيء اللي بيحوّل ويستحمل الغياب.
    try:
        for item in rows:
            date_raw = item["ndatm_raw"]

            if not passed_cutoff and date_raw > cutoff:
                append(settlement_row(pbal))
                running = pbal
                passed_cutoff = True

            running += item["credit"] - item["debit"]

            if running < 0 and date_raw <= cutoff:
                running = 0.0

            item["balance"] = running
            append(item)
    except (KeyError, TypeError):
        return _build_statement_rows_slow(rows, opening, pbal, date_from)

    return result


def _build_statement_rows_slow(rows, opening, pbal_val, date_from):
    """نفس الحساب لكن بتحويل قيم لكل صف — للحالات غير المتوقعة بس."""
    running = float(opening or 0.0)
    pbal = float(pbal_val or 0.0)
    cutoff = CUTOFF
    passed_cutoff = bool(date_from) and str(date_from).strip() > cutoff
    result = []
    append = result.append

    for item in rows:
        date_raw = str(item.get("ndatm_raw", "") or "").strip()

        if not passed_cutoff and date_raw > cutoff:
            append(settlement_row(pbal))
            running = pbal
            passed_cutoff = True

        running += to_float(item.get("credit")) - to_float(item.get("debit"))

        if running < 0 and date_raw <= cutoff:
            running = 0.0

        item["balance"] = running
        append(item)

    return result


def totals(rows):
    """
    إجماليات الكشف على كل الصفوف (بدون سطر «رصيد منقول»).

    بترجع عدد الحركات، مجموع الدائن، مجموع المدين، والرصيد الختامي.
    """
    count = 0
    credit_total = 0.0
    debit_total = 0.0
    closing = None

    for item in rows:
        closing = item.get("balance", closing)
        if item.get("is_settlement"):
            continue
        count += 1
        credit_total += to_float(item.get("credit"))
        debit_total += to_float(item.get("debit"))

    return {
        "count": count,
        "credit_total": credit_total,
        "debit_total": debit_total,
        "closing_balance": float(closing or 0.0),
    }


def summary_text(total_count, shown_count, money_fmt=None):
    """
    سطر الحقيقة تحت الجدول: كام حركة اتقريت وكام اللي معروض.

    مفيش سقف صامت: لو المعروض أقل من الإجمالي، السطر بيقولها بالأرقام.
    """
    fmt = money_fmt or (lambda value: f"{float(value or 0.0):,.2f}")
    if total_count and shown_count and shown_count < total_count:
        return f"معروض {shown_count:,} من {total_count:,} حركة مطابقة"
    return f"{int(total_count or 0):,} حركة مطابقة"


def movements_query(table, has_from, has_to):
    """
    استعلام حركات الكشف — كل الحركات المطابقة، بدون TOP.

    الشاشة القديمة كانت بتاخد أول 5000 حركة بالتاريخ، فالرصيد كان بيتحسب
    على جزء من الحركات. مفيش سقف هنا خالص.
    """
    sql = (
        "SELECT ngl, ncur, ndatm, nbian, namt, ncod1, nsb, nseq, ncod2 "
        f"FROM {safe_table(table)} "
        "WHERE NCLNT = :client_no AND ngl = :acc_code AND ncur = :curr_code"
    )
    if has_from:
        sql += " AND ndatm >= :date_from"
    if has_to:
        sql += " AND ndatm <= :date_to"
    return sql + " ORDER BY ndatm ASC"


def history_floor_query(table):
    """
    الحركات اللي قبل أو في 2016-06-30 (وقبل تاريخ البداية) — دي الوحيدة اللي
    محتاجة تتقري صف صف عشان تصفير المكشوف بيعتمد على الترتيب.
    """
    return (
        "SELECT ncod1, namt, ndatm "
        f"FROM {safe_table(table)} "
        "WHERE NCLNT = :client_no AND ngl = :acc_code AND ncur = :curr_code "
        f"AND ndatm <= '{CUTOFF}' AND ndatm < :date_from "
        "ORDER BY ndatm ASC"
    )


def history_totals_query(table):
    """
    مجموع الحركات بين 2016-06-30 وتاريخ البداية في صف واحد.

    الجزء ده مابيتصفّرش أبداً، فجمعه في SQL بيدي نفس النتيجة بالحرف وبيوفر
    قراءة كل تاريخ العميل في بايثون.
    """
    signed = (
        "CASE WHEN ncod1 IN ('1','2') THEN ABS(ISNULL(namt, 0)) "
        "WHEN ncod1 IN ('3','4') THEN -ABS(ISNULL(namt, 0)) "
        "ELSE ISNULL(namt, 0) END"
    )
    return (
        f"SELECT ISNULL(SUM({signed}), 0) AS signed_total, "
        "ISNULL(SUM(CASE WHEN "
        f"{signed} > 0 THEN {signed} ELSE 0 END), 0) AS credit_total, "
        "ISNULL(SUM(CASE WHEN "
        f"{signed} < 0 THEN -({signed}) ELSE 0 END), 0) AS debit_total, "
        "COUNT(*) AS row_count "
        f"FROM {safe_table(table)} "
        "WHERE NCLNT = :client_no AND ngl = :acc_code AND ncur = :curr_code "
        f"AND ndatm > '{CUTOFF}' AND ndatm < :date_from"
    )



NO_CLIENT_HEADER = "لا توجد بيانات فرع/عنوان لهذا العميل."

# مهلة الاستعلام (``QUERY_TIMEOUT_SECONDS`` في database.py، 8 ثواني افتراضياً)
# لما بتخلص، الشاشة كانت بتقع بنافذة pyodbc فيها نص الخطأ الإنجليزي. السطر ده
# بيقول للمستخدم الحقيقة: الاستعلام طلع بالمهلة، مش إن مفيش بيانات.
HEADER_TIMEOUT = (
    "تعذر جلب اسم العميل: استعلام البيانات الأساسية خد أكتر من الوقت المسموح.\n"
    "الجدول محتاج فهرس على (EBBR, EBCLNT) — كلّم مسؤول الداتابيز."
)

# خطأ غير المهلة (صلاحية، اتصال، اسم جدول غلط): اللابل بيقول إن الاسم ماتجابش،
# والتفاصيل بتتعرض في رسالة الخطأ زي الأول.
HEADER_ERROR = "تعذر جلب اسم العميل — التفاصيل في رسالة الخطأ أسفل الشاشة."

_TIMEOUT_MARKERS = (
    "query timeout expired",
    "timeout expired",
    "[hy00]",
    "hy00",
    "(1222)",                          # تجاوز مهلة القفل على SQL Server
    "lock request time out period exceeded",
)

# علامة بتتحط جنب الاسم لما يكون جاي من البيانات الملغاة، عشان الموظف يعرف
# إن ده حساب ملغي مش حساب شغال. النص بيتحط على اللابل نفسه، فبيتنقل تلقائياً
# لـmeta الكشف (client_info) وبيدخل الملف.
CANCELLED_MARKER = "(حساب ملغي)"

# أعمدة الاسم والعنوان: العادية (B*) والملغاة (EB*)
PRIMARY_HEADER_COLUMNS = ("Bname", "BADRS3", "BADRS4")
CANCELLED_HEADER_COLUMNS = ("EBNAME", "EBADRS1", "EBADRS2", "EBADRS3", "EBADRS4")

# كاش الاسم والعنوان: نفس الفرع ونفس رقم العميل بيتقرا من الداتابيز مرة واحدة
# في الجلسة، والبحث المتكرر بيرجع من الذاكرة.
# - المكان: قاموس في الموديول ده (``_HEADER_CACHE``)، مفتاحه (الجدول، الفرع، رقم العميل).
# - العمر: ``HEADER_CACHE_TTL_SECONDS`` (افتراضي 600 ثانية، ``FGB_HEADER_CACHE_TTL``).
#   صفر معناها الكاش مقفول.
# - الحجم: ``HEADER_CACHE_MAX`` مدخل، والأقدم بيتشال الأول.
# - البطلان: انتهاء العمر، أو ``clear_client_header_cache()``.
# - اللي بيتخزن: الاسم والعنوان اللي طلعوا فعلاً. «مفيش بيانات» والمهلة مابيتخزنوش،
#   عشان لو البيانات اتضافت أو الفهرس اتعمل، البحث الجاي يحاول تاني.
_HEADER_CACHE = {}
HEADER_CACHE_MAX = 256
HEADER_CACHE_TTL_SECONDS = max(0, int(os.getenv("FGB_HEADER_CACHE_TTL", "600")))


def clear_client_header_cache():
    """يمسح كاش الاسم والعنوان (بعد تعديل بيانات عميل، أو في الاختبارات)."""
    _HEADER_CACHE.clear()


def client_header_cache_key(table_name, branch_no, client_no):
    """مفتاح الكاش: الفرع جزء منه، فكل فرع ليه مدخلاته لوحده."""
    return (
        str(table_name or "").strip().lower(),
        str(branch_no or "").strip(),
        str(client_no or "").strip(),
    )


def _cache_get(key, moment):
    entry = _HEADER_CACHE.get(key)
    if entry is None:
        return None
    text, stamp = entry
    if HEADER_CACHE_TTL_SECONDS and (moment - stamp) > HEADER_CACHE_TTL_SECONDS:
        _HEADER_CACHE.pop(key, None)
        return None
    return text


def _cache_put(key, text, moment):
    if HEADER_CACHE_TTL_SECONDS <= 0:
        return
    while len(_HEADER_CACHE) >= HEADER_CACHE_MAX:
        _HEADER_CACHE.pop(next(iter(_HEADER_CACHE)), None)
    _HEADER_CACHE[key] = (text, moment)


def _clean_cell(value):
    """NULL من SQL بييجي NaN أو None: بيبقى نص فاضي، مش «nan» ولا «None»."""
    try:
        if value is None or value != value:
            return ""
    except Exception:
        pass
    text = str(value).strip()
    return "" if text.lower() in ("nan", "none", "<na>", "nat") else text


def _first_row_text(frame, columns):
    """
    أول صف من frame كنصوص، أو None لو frame فاضي أو مش موجود.

    أسماء الأعمدة بتترجع من الدرايفر بحالة الأحرف اللي في SELECT، وبعض الإصدارات
    بترجعها كبيرة — فالبحث هنا بحالة موحّدة عشان الاسم مايضيعش من فرق حالة حرف.
    """
    if frame is None or len(frame) == 0:
        return None
    row = frame.iloc[0]
    by_name = {str(name).lower(): value for name, value in row.items()}
    return [_clean_cell(by_name.get(column.lower())) for column in columns]


def _join_address(*parts):
    """مقاطع العنوان اللي فيها نص بس، بينها مسافة."""
    return "   ".join(part for part in parts if part)


def client_identity_from_frames(central=None, primary=None, cancelled=None):
    """
    (الاسم، العنوان، هل جاء من البيانات الملغاة) من أول نتيجة فيها صف.

    الترتيب هو ترتيب البحث: جدول العملاء المركزي، بعدين جدول الفرع بـBCLNT،
    بعدين جدول الفرع بمفاتيح البيانات الملغاة.
    """
    for frame, columns in ((central, PRIMARY_HEADER_COLUMNS),
                           (primary, PRIMARY_HEADER_COLUMNS)):
        found = _first_row_text(frame, columns)
        if found is not None:
            return found[0], _join_address(found[1], found[2]), False

    found = _first_row_text(cancelled, CANCELLED_HEADER_COLUMNS)
    if found is not None:
        return found[0], _join_address(*found[1:]), True

    return None, None, False


def client_header_text(primary, cancelled=None, central=None):
    """
    سطر اسم العميل وعنوانه فوق كشف الحساب.

    ``central``: نتيجة جدول العملاء المركزي بـBCLNT (BNAME, BADRS3, BADRS4).
    ``primary``: نتيجة جدول الفرع بـBCLNT (Bname, BADRS3, BADRS4).
    ``cancelled``: نتيجة جدول الفرع بمفاتيح الملغاة (EBNAME, EBADRS1..4).

    أول نتيجة فيها صف هي اللي بتتعرض، ولو جت من الملغاة بيتحط جنب الاسم
    ``CANCELLED_MARKER``. أي نتيجة فاضية حالة عادية: ``NO_CLIENT_HEADER``.

    القيم بتتقصّر من المسافات وبس: عنوان زي «تحفظ المراسلات بالبنك» بيتعرض زي
    ما هو، ومفيش أي فلتر أو تحقق على محتواه.
    """
    name, address, is_cancelled = client_identity_from_frames(central, primary, cancelled)
    if name is None:
        return NO_CLIENT_HEADER
    name = arabic_names.fix_arabic_name(name)
    label = f"{name} {CANCELLED_MARKER}".strip() if is_cancelled else name
    return f"اسم العميل: {label}\nالعنوان: {address}"


def _key_values(value, variants=None):
    """
    قيم المفتاح اللي بتتسأل عليها في العمود.

    من غير ``variants`` القيمة بترجع زي ما هي (حتى لو ``None``) — قيمة واحدة،
    فالاستعلام بيفضل بنفس شكله القديم بالحرف: ``BCLNT = :client_no``. النص
    بيتقص من المسافات قبل ما يتبعت، عشان الطرفين يتفقوا: الجدول الصغير بيخزن
    المفتاح مقصوص، فبحث بـ' 01' لازم يلاقي '01' — وإلا الاسم يضيع في المسارين.

    لما يبقى فيه احتمالات (زي الأصفار البادئة اللي شاشة التعليمات بتبنيها)،
    التكرار والفاضي بيتشالوا. احتمالات أكتر من قيمة بتتحول لـ``IN``.
    """
    if not variants:
        return [value.strip() if isinstance(value, str) else value]
    if not variants:
        return [value]

    values = []
    for item in variants:
        if item is None:
            continue
        text = str(item).strip()
        if text and text not in values:
            values.append(text)
    return values


def client_number_variants(value):
    """
    احتمالات رقم العميل زي ما الداتا متخزنة: الرقم زي ما اتكتب، ومن غير أصفار
    البداية، وبأصفار 6 و7 خانات.

    أرقام العملاء في النظام القديم متخزنة بأطوال مختلفة (10 و000010 و0000010
    كلهم نفس العميل)، والشاشات كانت بتبني الاحتمالات دي بنفسها. الفرق إنها
    هنا بتتحوّل باراميترات مربوطة، مش نص في الاستعلام.
    """
    clean = "" if value is None else str(value).strip()
    if not clean:
        return None
    variants = []
    for item in (clean, clean.lstrip("0"), clean.zfill(6), clean.zfill(7)):
        if item and item not in variants:
            variants.append(item)
    return variants or None


def branch_number_variants(value):
    """احتمالات كود الفرع: زي ما اتكتب، ومن غير أصفار البداية، و3 خانات."""
    clean = "" if value is None else str(value).strip()
    if not clean:
        return None
    variants = []
    for item in (clean, clean.lstrip("0"), clean.zfill(3)):
        if item and item not in variants:
            variants.append(item)
    return variants or None


def _key_params(name, values):
    """
    باراميترات عمود المفتاح: اسم واحد لقيمة واحدة (``client_no``)، وأسماء
    مرقّمة للاحتمالات (``client_no_0`` … ``client_no_3``).

    الشكل ده لازم يطابق شكل الشرط اللي ``client_header_*_query`` بتبنيه بنفس
    ``_key_values`` — الاتنين بيقروا نفس القيم، فالاسم دايمًا موجود.
    """
    if len(values) <= 1:
        return {name: values[0] if values else None}
    return {f"{name}_{index}": value for index, value in enumerate(values)}


def client_header_params(client_no, branch_no=None, client_variants=None,
                         branch_variants=None):
    """
    باراميترات الاستعلامات التلاتة، بنفس القيم اللي الاستعلامات اتبنت بيها.

    المفاتيح الزيادة في استعلام مش بيستخدمها بتتجاهل، فمفيش داعي لنسخة لكل
    استعلام، ومستحيل يحصل إن الاستعلام مستني باراميتر مش موجود.
    """
    params = {}
    params.update(_key_params("branch_no", _key_values(branch_no, branch_variants)))
    params.update(_key_params("client_no", _key_values(client_no, client_variants)))
    return params


def client_header_central_query(client_variants=None, branch_variants=None):
    """
    الاسم والعنوان من جدول العملاء المركزي ``dbo.TBL_client_name`` بمفتاحين:
    BBR (الفرع) وBCLNT (رقم العميل).

    رقم العميل بيتكرر بين الفروع، فمفتاح BCLNT لوحده بيرجّع أول صف موجود بأي
    فرع — وده اللي طلّع بيانات شخص من فرع تاني على شاشة الاستعلام. الفرع جزء
    من المفتاح، مش شرط اختياري.

    ``client_variants`` / ``branch_variants`` اختيارية: احتمالات الأصفار
    البادئة اللي بعض الشاشات بتبنيها. من غيرها المفتاح قيمة واحدة زي الأول.

    اسم الجدول ثابت في الكود (مش جاي من الداتابيز) فمفيش داعي لـsafe_table.
    """
    # الاحتمالات بتتحول لـIN بأسماء باراميترات مرقّمة. الأسماء نفسها ثابتة
    # الشكل (اسم العمود + رقم)، والقيم كلها بتروح parameters مربوطة، فمفيش
    # قيمة مستخدم بتتحط في نص الـSQL.
    branch_keys = [f"branch_no_{index}"
                   for index in range(len(_key_values(None, branch_variants)))]
    client_keys = [f"client_no_{index}"
                   for index in range(len(_key_values(None, client_variants)))]
    branch_sql = "BBR = :branch_no"
    if len(branch_keys) > 1:
        branch_sql = f"BBR IN ({', '.join(':' + key for key in branch_keys)})"
    client_sql = "BCLNT = :client_no"
    if len(client_keys) > 1:
        client_sql = f"BCLNT IN ({', '.join(':' + key for key in client_keys)})"
    return (
        "SELECT TOP 1 BNAME, BADRS3, BADRS4\n"
        "FROM [dbo].[TBL_client_name]\n"
        f"WHERE {branch_sql} AND {client_sql}\n"
        "  AND BNAME IS NOT NULL AND BNAME <> ''"
    )


def client_header_primary_query(table_name, client_variants=None):
    """
    الاسم والعنوان من جدول الفرع بـBCLNT: مفتاح واحد، ``TOP 1``.

    نفس شكل الشاشات الشغالة (stopped_cheques.py وinstructions.py): ``TOP 1``
    بدل ``DISTINCT`` (الـDISTINCT بيجبر قراءة كل الصفوف المطابقة قبل ما يرجّع
    أول صف)، وشرط إن الاسم مش NULL ومش فاضي.
    """
    table = safe_table(table_name)
    client_keys = [f"client_no_{index}"
                   for index in range(len(_key_values(None, client_variants)))]
    client_sql = "BCLNT = :client_no"
    if len(client_keys) > 1:
        client_sql = f"BCLNT IN ({', '.join(':' + key for key in client_keys)})"
    return (
        "SELECT TOP 1 Bname, BADRS3, BADRS4\n"
        f"FROM {table}\n"
        f"WHERE {client_sql}\n"
        "  AND Bname IS NOT NULL AND Bname <> ''"
    )


def client_header_cancelled_query(table_name, client_variants=None, branch_variants=None):
    """
    الاسم والعنوان من البيانات الملغاة في جدول الفرع: EBBR + EBCLNT، ``TOP 1``.

    الشكل ده مقصود عشان يبقى seek على فهرس واحد ومستحيل يعمل scan:
    - مفيش ``DISTINCT``: بيجبر SQL Server يقرا كل الصفوف المطابقة ويعمل لها
      تجميع قبل ما يرجّع أول صف.
    - مفيش ``OR``: الـOR على عمودين بيمنع seek في حالات كتير.
    - مفيش أي دالة حوالين العمود (زي ``CONVERT`` أو ``RTRIM``): أي دالة على
      العمود نفسه بتلغي الفهرس.
    - الترتيب EBBR قبل EBCLNT هو ترتيب الفهرس في deploy/sql/index_header_lookup.sql.
    """
    table = safe_table(table_name)
    branch_keys = [f"branch_no_{index}"
                   for index in range(len(_key_values(None, branch_variants)))]
    client_keys = [f"client_no_{index}"
                   for index in range(len(_key_values(None, client_variants)))]
    branch_sql = "EBBR = :branch_no"
    if len(branch_keys) > 1:
        branch_sql = f"EBBR IN ({', '.join(':' + key for key in branch_keys)})"
    client_sql = "EBCLNT = :client_no"
    if len(client_keys) > 1:
        client_sql = f"EBCLNT IN ({', '.join(':' + key for key in client_keys)})"
    return (
        "SELECT TOP 1 EBNAME, EBADRS1, EBADRS2, EBADRS3, EBADRS4\n"
        f"FROM {table}\n"
        f"WHERE {branch_sql} AND {client_sql}\n"
        "  AND EBNAME IS NOT NULL AND EBNAME <> ''"
    )


def _is_query_timeout(exc):
    """هل الاستثناء ده مهلة استعلام؟ (مش خطأ اتصال ولا اسم جدول غلط)"""
    message = str(exc).lower()
    return any(marker in message for marker in _TIMEOUT_MARKERS)


# جدول الأسماء الملغاة الصغير اللي بيتعمل ويتحدث بسكربت
# deploy/sql/create_cancelled_clients_lookup.sql، والتحديث اليومي في
# deploy/sql/cancelled_clients_nightly_job.sql.
# ليه: أعمدة الملغاة في جدول الفرع (EBBR, EBCLNT, EBNAME) نوعها nvarchar(max)،
# وSQL Server مابيرفضش أي فهرس عليها، فكل بحث فيهم مسح على جدول الحركات كله
# (56 مليون صف في TBL_cairo) — مهما كانت المهلة. الجدول ده مفهرس على
# (EBBR, EBCLNT) وبيرد من غير ما يلمس جدول الحركات.
CANCELLED_LOOKUP_TABLE = "[dbo].[TBL_CancelledClients]"

# أخطاء معناها «الجدول لسه مااتعملش أو حساب التشغيل مالوش صلاحية عليه» — مش
# عيب في الاستعلام. في الحالة دي البرنامج بيرجع للطريقة القديمة بدل ما يوقع.
_LOOKUP_UNAVAILABLE_MARKERS = (
    "invalid object name",       # 208: الجدول مش موجود
    "permission was denied",     # 229: موجود ومفيش صلاحية
    "permission denied",
    "42s02",                     # SQLSTATE للكائن غير الموجود
)


def _is_lookup_unavailable(exc):
    """هل الخطأ معناه إن جدول الأسماء الملغاة مش جاهز (مش عيب في الاستعلام)؟"""
    message = str(exc).lower()
    return any(marker in message for marker in _LOOKUP_UNAVAILABLE_MARKERS)


def cancelled_lookup_probe_query():
    """
    هل جدول الأسماء الملغاة فيه صفوف؟

    استعلام واحد على أول صف من المفتاح الأساسي، وبيعرفنا الفرق بين «الجدول
    لسه مااتعملش/اتمسح» و«الجدول موجود ومفيش صف للعميل ده» — الأول معناه
    ارجع للطريقة القديمة، والتاني معناه العميل مش ملغي وخلاص.
    """
    return f"SELECT TOP 1 1 AS has_rows FROM {CANCELLED_LOOKUP_TABLE}"


def client_cancelled_lookup_query(client_variants=None, branch_variants=None):
    """
    الاسم والعنوان من جدول الأسماء الملغاة الصغير بمفتاحين: EBBR + EBCLNT.

    نفس شكل استعلام جدول الفرع بالحرف (TOP 1، مفتاحين، من غير DISTINCT ولا
    دالة على العمود)، بس على جدول مفهرس، فالرد seek على صف واحد.
    """
    branch_keys = [f"branch_no_{index}"
                   for index in range(len(_key_values(None, branch_variants)))]
    client_keys = [f"client_no_{index}"
                   for index in range(len(_key_values(None, client_variants)))]
    branch_sql = "EBBR = :branch_no"
    if len(branch_keys) > 1:
        branch_sql = f"EBBR IN ({', '.join(':' + key for key in branch_keys)})"
    client_sql = "EBCLNT = :client_no"
    if len(client_keys) > 1:
        client_sql = f"EBCLNT IN ({', '.join(':' + key for key in client_keys)})"
    return (
        "SELECT TOP 1 EBNAME, EBADRS1, EBADRS2, EBADRS3, EBADRS4\n"
        f"FROM {CANCELLED_LOOKUP_TABLE}\n"
        f"WHERE {branch_sql} AND {client_sql}"
    )


def _note_timeout(step, on_timeout=None):
    """
    مهلة في خطوة من خطوات قراءة الاسم: تتكتب في السجل، وتتبعت للشاشة لو عايزة.

    سجل بايثون العادي مش مربوط بملف في البرنامج، فالشاشة بتاخد الاسم وبتسجله
    في سجل الخطوات بتاعها (اللي بيتكتب في الداتابيز باسم مستخدم السيتركس).
    """
    logger.warning(
        "مهلة استعلام في قراءة اسم العميل — الخطوة: %s",
        HEADER_STEP_NAMES.get(step, step or "غير معروفة"),
    )
    if on_timeout is not None:
        try:
            on_timeout(step)
        except Exception:
            pass        # السجل مبيوقفش البحث


def _read_cancelled(read, table_name, params, client_variants=None, branch_variants=None,
                    on_timeout=None):
    """
    الاسم من البيانات الملغاة: جدول الأسماء الملغاة الصغير الأول، وبعدين — لو
    الجدول لسه مااتعملش أو فاضي — استعلام جدول الفرع القديم.

    بيرجّع ``(النتيجة، هل كانت مهلة)`` زي باقي خطوات الهيدر.

    الفرق المهم: لما الجدول موجود وفيه صفوف ومفيش صف للعميل ده، النتيجة نهائية
    — العميل مش ملغي — ومابنروحش لجدول الفرع، لأن ده مسح على 56 مليون صف.
    أسوأ حالة: عميل اتلغى النهاردة قبل التحديث الليلي بيبان بكرة الصبح.

    والفرق التاني: الجدول مش موجود أو الحساب مالوش صلاحية عليه → مابنفشلش
    الشاشة، بنرجع بالحرف للسلوك القديم (``client_header_cancelled_query``).
    """
    has_table = table_name is not None and str(table_name).strip() != ""

    def old_step():
        """السلوك القديم بالحرف: مسح على جدول الفرع بمفاتيح الملغاة."""
        if not has_table:
            return None, False
        return _read_header(
            read,
            client_header_cancelled_query(table_name, client_variants, branch_variants),
            params, step="cancelled", on_timeout=on_timeout,
        )

    def lookup_unavailable(exc):
        """الجدول مش موجود أو مفيش صلاحية: مش عيب في الاستعلام، ارجع للقديم."""
        if _is_query_timeout(exc):
            _note_timeout("cancelled_lookup", on_timeout)
            return None, True
        if not _is_lookup_unavailable(exc):
            raise
        logger.info("جدول الأسماء الملغاة مش جاهز — رجوع لجدول الفرع: %s", exc)
        return old_step()

    try:
        found = read(client_cancelled_lookup_query(client_variants, branch_variants), params)
    except Exception as exc:
        return lookup_unavailable(exc)

    if not _is_empty(found):
        return found, False

    # مفيش صف للعميل ده: هل الجدول فاضي (يعني لسه مااتحدثش)، ولا العميل مش
    # ملغي؟ الفرق مهم: الأول معناه ارجع للطريقة القديمة، والتاني رد نهائي.
    try:
        has_rows = read(cancelled_lookup_probe_query(), {})
    except Exception as exc:
        return lookup_unavailable(exc)

    if _is_empty(has_rows):
        return old_step()
    return found, False


# اسم كل خطوة من خطوات قراءة الاسم، للنص اللي بيتكتب في السجل لما الخطوة
# تطلع بمهلة. من غيره كل مهلة بتوصل المستخدم بنفس النص، ومحدش يعرف أي استعلام
# محتاج فهرس: المركزي ولا جدول الفرع ولا الملغاة.
HEADER_STEP_NAMES = {
    "central": "البيانات الأساسية المركزية (TBL_client_name)",
    "primary": "البيانات الأساسية في جدول الفرع (BCLNT)",
    "cancelled_lookup": "جدول الأسماء الملغاة (TBL_CancelledClients)",
    "cancelled": "البيانات الملغاة في جدول الفرع (EBBR + EBCLNT)",
}


def _read_header(read, sql, params, step=None, on_timeout=None):
    """
    يقرا استعلام واحد من استعلامات الهيدر: ``(النتيجة، هل كانت مهلة)``.

    مهلة الاستعلام بترجع ``None`` مع علامة مهلة بدل ما ترمي استثناء، عشان باقي
    الخطوات تكمّل. أي استثناء تاني (اسم جدول غلط، اتصال مقفول، صلاحية) بيتعاد
    رميه زي الأول.

    ``step`` اسم الخطوة (``central`` / ``primary`` / ``cancelled``): بيتكتب في
    السجل مع المهلة، فاللي بيقرا السجل يعرف أي استعلام بالظبط عدّى الوقت المسموح
    بدل ما يفتح الشاشة ويجرّب. ``on_timeout`` اختياري: بيتنادى باسم الخطوة عشان
    الشاشة تسجله في سجل الخطوات بتاعها (اللي بيتكتب في الداتابيز باسم مستخدم
    السيتركس) — سجل بايثون لوحده مش مربوط بملف في البرنامج ده.
    """
    try:
        return read(sql, params), False
    except Exception as exc:
        if not _is_query_timeout(exc):
            raise
        _note_timeout(step, on_timeout)
        return None, True


def _is_empty(frame):
    return frame is None or len(frame) == 0


def load_client_identity(read, table_name, client_no, branch_no=None, now=None,
                         use_cache=True, client_variants=None, branch_variants=None,
                         on_timeout=None):
    """
    الاسم والعنوان بترتيب المحاولات، وأول نتيجة فيها صف بتوقف البحث.

    1. ``dbo.TBL_client_name`` بـBBR + BCLNT — الفرع جزء من المفتاح، ولو مفيش
       رقم فرع الخطوة دي بتتخطّى (مش بتتنفّذ بمفتاح ناقص).
    2. جدول الفرع بـBCLNT.
    3. البيانات الملغاة: جدول الأسماء الملغاة الصغير (``CANCELLED_LOOKUP_TABLE``)
       بـEBBR + EBCLNT، ولو الجدول ده لسه مااتعملش أو فاضي — جدول الفرع
       بمفاتيح الملغاة. التفاصيل في ``_read_cancelled``.

    مهلة في خطوة مابتوقفش اللي بعدها: الخطوة اللي طلعت بمهلة بتتعامل كأنها
    رجعت فاضي، والبحث بيكمل. لو كله فاضي وفيه مهلة، النتيجة بتقول كده
    (``timed_out``) عشان الشاشة تقول «مهلة» مش «مفيش بيانات».

    بيرجّع ``(name, address, is_cancelled, timed_out)``. الاسم ``None`` معناها
    مفيش نتيجة. النتيجة اللي فيها اسم بتتخزن في الكاش (الجدول، الفرع، رقم
    العميل) لحد ``HEADER_CACHE_TTL_SECONDS``.

    ``client_variants`` / ``branch_variants`` اختيارية: احتمالات الأصفار
    البادئة (زي ما شاشة التعليمات بتبنيها)، وبتتحوّل لـ``IN (...)`` في كل
    الخطوات. من غيرها كل مفتاح قيمة واحدة زي الأول.

    ``table_name`` ممكن يكون ``None`` (الفرع لسه مااتعرفش): ساعتها خطوة جدول
    الفرع بتتخطّى، لكن خطوة الملغاة بتشتغل على الجدول الصغير، لأنها مش محتاجة
    جدول الفرع أصلًا — مفتاحها الفرع ورقم العميل من الشاشة.
    """
    key = client_header_cache_key(table_name, branch_no, client_no)
    moment = time.monotonic() if now is None else now
    if use_cache:
        cached = _cache_get(key, moment)
        if cached is not None:
            return cached

    has_table = table_name is not None and str(table_name).strip() != ""
    params = client_header_params(client_no, branch_no, client_variants, branch_variants)
    central = None
    central_timeout = False
    if branch_no not in (None, ""):
        # من غير فرع مفيش مفتاح يميّز العميل عن نفسه في فرع تاني، فالمركزي
        # بيتخطّى خالص وبنروح على جدول الفرع (اللي هو فرع واحد بالتعريف).
        central, central_timeout = _read_header(
            read, client_header_central_query(client_variants, branch_variants), params,
            step="central", on_timeout=on_timeout,
        )

    primary = None
    primary_timeout = False
    if _is_empty(central) and has_table:
        primary, primary_timeout = _read_header(
            read, client_header_primary_query(table_name, client_variants), params,
            step="primary", on_timeout=on_timeout,
        )

    cancelled = None
    cancelled_timeout = False
    if _is_empty(central) and _is_empty(primary) and branch_no not in (None, ""):
        cancelled, cancelled_timeout = _read_cancelled(
            read, table_name, params, client_variants, branch_variants,
            on_timeout=on_timeout,
        )

    name, address, is_cancelled = client_identity_from_frames(central, primary, cancelled)
    timed_out = central_timeout or primary_timeout or cancelled_timeout
    identity = (name, address, is_cancelled, timed_out)

    if use_cache and name is not None:
        _cache_put(key, identity, moment)
    return identity


def client_name(read, table_name, client_no, branch_no=None, frame=None):
    """
    اسم العميل لوحده — لشاشة رصيد العميل ولأي شاشة عايزة الاسم مش السطر كامل.

    الأولوية: الاسم اللي جاي مع صفوف الشاشة نفسها (``frame``)، ولو مش مدون أو
    فاضي بيتجاب بنفس ترتيب ``load_client_identity``: جدول العملاء المركزي،
    بعدين جدول الفرع بـBCLNT، بعدين البيانات الملغاة. الاسم الجاي من الملغاة
    بياخد ``CANCELLED_MARKER``.

    بيرجّع نص فاضي لو مفيش اسم خالص، والشاشة بتعرض «غير مدون» في الحالة دي.
    """
    if frame is not None and not frame.empty and "BNAME" in frame.columns:
        known = frame[frame["BNAME"].notna()
                      & (frame["BNAME"].astype(str).str.strip() != "")]["BNAME"]
        if not known.empty:
            # نفس قاعدة الأسماء المشتركة: الاسم الملزوق بيتقسم صح
            return arabic_names.fix_arabic_name(str(known.iloc[0]).strip())

    name, _address, is_cancelled, _timed_out = load_client_identity(
        read, table_name, client_no, branch_no
    )
    if not name:
        return ""
    name = arabic_names.fix_arabic_name(name)
    return f"{name} {CANCELLED_MARKER}" if is_cancelled else name


def fill_missing_names(frame, read, branch_table_for=None, source="BNAME",
                       target="DISPLAY_NAME", limit=20):
    """
    يكمّل الأسماء الناقصة في نتيجة بحث (شاشة البحث عن عميل بالاسم أو الرقم).

    أي صف اسمه فاضي أو NULL بيتجاب له اسم بنفس ``client_name``: جدول العملاء
    المركزي، بعدين جدول الفرع بتاع الصف (``BBR``)، بعدين البيانات الملغاة بعلامة
    ``CANCELLED_MARKER``. ``branch_table_for(branch_no)`` بترجّع اسم جدول الفرع
    (أو None)، واللي مابيرجّعش جدول بيتخطى لخطوة الملغاة مباشرة.

    ``limit`` سقف عدد الصفوف اللي بيتحل لها اسم في البحث الواحد، عشان نتيجة
    فيها 50 صف من غير اسم ماتبقاش 50 استعلام ورا بعض.

    بيرجّع عدد الصفوف اللي اتكمّلت.
    """
    if frame is None or len(frame) == 0 or source not in getattr(frame, "columns", []):
        return 0
    if target not in frame.columns:
        frame[target] = frame[source]

    filled = 0
    for index, row in frame.iterrows():
        if filled >= limit:
            break
        current = row.get(target)
        if current is not None and str(current).strip():
            continue
        client_no = row.get("BCLNT")
        branch_no = row.get("BBR")
        table = None
        if branch_table_for is not None:
            try:
                table = branch_table_for(branch_no)
            except Exception:
                table = None
        name = client_name(read, table, client_no, branch_no)
        if name:
            frame.at[index, target] = name
            filled += 1
    return filled


# اسم العميل اللي بيتعرض جنب نتائج الشاشة. كلمتين مختلفتين عن بعض عن قصد:
# - مفيش اسم خالص في البيانات الأساسية ولا الملغاة.
# - الاستعلام طلع بمهلة، فالاسم ماتجابش — مانقولش «غير مسجل» على حاجة مش متأكدين منها.
CLIENT_UNKNOWN = "غير مسجل"
CLIENT_NAME_TIMEOUT = "تعذر جلب اسم العميل (مهلة الاستعلام)"
# النص اللي بيقعد على اللابل من أول البحث لحد ما الاسم يوصل. القراءة بقت في
# الخلفية، فالشاشة بتترسم بالتعليمات على طول والاسم بيملا مكانه لما يرجع.
CLIENT_FETCHING = "جاري جلب اسم العميل..."


def remaining_budget(started, total, clock=time.monotonic):
    """
    الثواني الفاضلة من ميزانية واحدة لقراءة الاسم (ثانية واحدة على الأقل).

    ميزانية قراءة الاسم بتتقسم على الخطوات التلاتة (المركزي، جدول الفرع،
    الملغاة)، وكل خطوة بتاخد اللي فاضل منها بس. من غير الحساب ده، الشاشة كانت
    ممكن تستنى 3 × مهلة الاسم قبل ما تقول كلمة.
    """
    left = total - (clock() - started)
    return max(1, int(left))


def client_display_name(read, table_name, client_no, branch_no=None, fix=None,
                        client_variants=None, branch_variants=None, on_timeout=None):
    """
    اسم العميل اللي بيتعرض جنب نتائج أي شاشة استعلام.

    الترتيب هو ترتيب ``load_client_identity``، وكل خطوة بأعمدتها هي:
    1. البيانات الأساسية المركزية ``dbo.TBL_client_name``: BBR + BCLNT ← BNAME.
    2. البيانات الأساسية في جدول الفرع: BCLNT ← BNAME.
    3. البيانات الملغاة في جدول الفرع: EBBR + EBCLNT ← EBNAME.

    يعني البحث في الأساسية بـBCLNT وBNAME، والملغاة بـEBCLNT وEBNAME — مفيش خلط
    بين المجموعتين. الاسم اللي جاي من الملغاة بس هو اللي بياخد ``CANCELLED_MARKER``.

    ``fix`` اختياري: دالة تصلّح الاسم (زي ``fix_arabic_name`` في الشاشات) وبتتنفّذ
    على الاسم لوحده قبل ما العلامة تتضاف، فالعلامة ماتتعدلش.

    ``client_variants`` / ``branch_variants`` اختيارية: احتمالات الأصفار البادئة
    اللي الشاشة بتبنيها. بتمشي على الخطوات التلاتة كلها، فالاسم اللي في
    البيانات الأساسية بيتلاقى حتى لو الرقم متخزن بأصفار.

    بيرجّع ``CLIENT_UNKNOWN`` لو مفيش اسم، و``CLIENT_NAME_TIMEOUT`` لو الاستعلام
    طلع بمهلة من غير اسم.
    """
    name, _address, is_cancelled, timed_out = load_client_identity(
        read, table_name, client_no, branch_no,
        client_variants=client_variants, branch_variants=branch_variants,
        on_timeout=on_timeout,
    )
    if name:
        label = (fix(name) or name) if fix is not None else arabic_names.fix_arabic_name(name)
        return f"{label} {CANCELLED_MARKER}" if is_cancelled else label
    if timed_out:
        return CLIENT_NAME_TIMEOUT
    return CLIENT_UNKNOWN


def load_client_header(read, table_name, client_no, branch_no=None, now=None,
                       use_cache=True):
    """
    نص سطر اسم العميل وعنوانه، من نفس ترتيب ``load_client_identity``.

    الصفوف الفاضية بترجع ``NO_CLIENT_HEADER``، ومهلة في كل الخطوات بترجع
    ``HEADER_TIMEOUT``. باقي الاستثناءات بتترمي زي ما هي.
    """
    name, address, is_cancelled, timed_out = load_client_identity(
        read, table_name, client_no, branch_no, now=now, use_cache=use_cache
    )
    if name is None:
        return HEADER_TIMEOUT if timed_out else NO_CLIENT_HEADER
    label = f"{name} {CANCELLED_MARKER}".strip() if is_cancelled else name
    return f"اسم العميل: {label}\nالعنوان: {address}"
