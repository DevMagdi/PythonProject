# -*- coding: utf-8 -*-
"""
etl_logic — منطق الـ ETL النقي (بدون قاعدة بيانات وبدون واجهة).

كل الدوال هنا بتشتغل على pandas فقط، وده اللي بيخليها قابلة للاختبار
مباشرة من غير SQL Server ولا Windows:

- قراءة الهيدر وتحديد الأعمدة
- تطبيع الشيت (بدون تخمين أرقام وبدون ضياع الأصفار البادئة)
- حساب هاش الصفوف بشكل مؤكد (framed) ومرتبط بجدول الوجهة
- عدّاد الصفوف المرفوضة وأسبابها
- تقرير تشغيل صادق (RunReport) بدل رسالة JOB DONE اللي مش بتعكس الحقيقة
"""
import datetime
import hashlib
import math
import re

import pandas as pd

# ========================================================
# 📋 القائمة القياسية لأعمدة ملفات الحركة
# ========================================================
STANDARD_ORDERED_COLS = [
    "CBR", "CNO", "CCER", "CGL", "CSB", "CDATT", "CCLNT", "CTYP", "CNAME", "CAMT",
    "CDAT1", "CSEQ", "CCOD2", "CSNO1", "CDAT2", "CCOD3", "CCOD4", "CCOD5", "CDAT3",
    "CCOD6", "CCOD7", "CDAT4", "CDAT7", "CDAT8", "CCOD8", "CDAT5", "CDAT9", "CBRT",
    "CCLNTT", "CAMT1", "CAMT2", "CAMT3", "CDAT12", "CCOD10", "CDAT6", "CAMT4",
    "CAMT5", "CMCOD", "CCOD9", "CEE", "CDAT10", "CDAT11", "CFLR",
]

# صفوف مش بيانات: سطور إعدادات Excel أو ترويسة فارغة.
#
# كل النماذج مثبّتة على القيمة الكاملة (^...$). قبل كده "Code" و "0" و "0.0"
# كانت بتتقري كجزء من النص، فأي صف أول عمود فيه "CustomerCode" أو "CODE123"
# كان بيتشال كأنه سطر إعدادات — بيانات حقيقية بتضيع من غير ما حد يعرف.
# واختبار الصفر مابقاش على العمود الأول خالص: صف فيه كود عميل "0" بيانات،
# والصفوف الفاضية بتتشال بـ blank_row_mask اللي بتشوف الصف كله.
GARBAGE_PATTERN = r'^(?:d,f(?:,|$)|fdw$|\?+|code$)'

# خلية فاضية وخلية مش موجودة = نفس القيمة بالنسبة للهاش (الاتنين "مفيش قيمة").
# من غير التوحيد ده، نفس الصف اللي جاي من ملف فيه عمود فاضي وملف تاني العمود
# نفسه مش موجود بياخد هاشين مختلفين، فالفهرس بيعدّه صف جديد ويتكتب مرتين.
NULL_SENTINEL = "\x00NULL"


def clean_header(val):
    """تنظيف اسم عمود جاي من الملف: مسافات ورموز تتحول _."""
    if val is None or (isinstance(val, float) and math.isnan(val)):
        return "UNK"
    if str(val).strip() == "":
        return "UNK"
    clean = re.sub(r'[^\w]+', '_', str(val).strip())
    return clean.strip('_') or "UNK"


def is_date_column(name):
    lowered = str(name).lower()
    return 'date' in lowered or 'time' in lowered


def detect_header_row(df, known_columns, max_scan=20):
    """
    بيدور على أول صف فيه أسماء أعمدة معروفة.

    يرجّع (رقم الصف أو None، قائمة الأعمدة النظيفة للصف ده).
    """
    known = set(known_columns or ())
    if df is None or df.empty:
        return None, []
    limit = min(max_scan, len(df))
    for row_index in range(limit):
        row_vals = [clean_header(x) for x in df.iloc[row_index].tolist()]
        if known.intersection(row_vals):
            return row_index, row_vals
    return None, []


def align_columns(df, expected_columns):
    """
    بيطابق عدد أعمدة الشيت مع الأعمدة المتوقعة.

    يرجّع (df جاهز، سبب الرفض أو None). لو الأعمدة مش مطابقة بنرفض
    الصفوف بعددها وسبب واضح بدل ما نتخطاها بصمت.
    """
    actual = len(df.columns)
    expected = len(expected_columns)
    if actual == expected:
        out = df.copy()
        out.columns = list(expected_columns)
        return out, None
    reason = f"عدد الأعمدة مختلف: الملف فيه {actual} والمتوقع {expected}"
    return None, reason


def garbage_mask(first_column):
    """
    ماسك لسطور إعدادات Excel اللي بتطلع في أول عمود.

    المطابقة على القيمة الكاملة بس. أي نص تاني — كود عميل، رقم مستند، "0" —
    مش سطر إعدادات، ومش من حق الدالة دي تشيله.
    """
    return first_column.astype(str).str.contains(GARBAGE_PATTERN, case=False, na=False)


def blank_row_mask(frame):
    """
    ماسك للصفوف اللي كل خلاياها فاضية أو أصفار — دي صفوف فاضية في الشيت.

    بديل اختبار الصفر القديم اللي كان على العمود الأول لوحده: الصف اللي فيه
    كود عميل "0" وفي باقي الأعمدة بيانات مش صف فاضي، والصف اللي كله فاضي
    بيتشال. الاتنين بيتعدّوا في filtered_rows، فالشيل بيبان في التقرير.
    """
    if frame is None or len(frame) == 0:
        return pd.Series(dtype=bool)
    text = frame.astype("string").apply(lambda column: column.str.strip())
    nothing = text.isna() | text.eq("")
    zero = text.apply(lambda column: column.str.fullmatch(r"0+(?:\.0+)?", na=False))
    return (nothing | zero).all(axis=1)


def _text_value(value):
    """
    تحويل قيمة لتمثيل نصي ثابت للهاش.

    الخلية الفاضية ("" أو مسافات) بترجع نفس رمز الخلية الغايبة، عشان الهاش
    يفضل واحد لنفس الصف مهما كان العمود موجود في الملف ولا لأ.
    """
    if value is None:
        return NULL_SENTINEL
    if isinstance(value, float) and math.isnan(value):
        return NULL_SENTINEL
    if value is pd.NaT:
        return NULL_SENTINEL
    text = str(value)
    if not text.strip():
        return NULL_SENTINEL
    return text


# ========================================================
# 🗓️ تواريخ: الترتيب بيتحدد من الملف نفسه
# ========================================================
# المشكلة اللي الدالة دي بتعالجها: pd.to_datetime من غير format بتقرا أي تاريخ
# فيه شرطة مائلة على إنه شهر/يوم (أمريكي). فملف مصري فيه "05/03/2026" (5 مارس)
# كان بيتحول لـ 2026-05-03، و"13/03/2026" كان بيفضل نص لأنه مستحيل يكون شهر 13،
# فالعمود يطلع فيه نوعين تاريخ مع بعض. مفيش حد كان بياخد باله.
#
# الحل: قبل أي تحويل، بنقرا قيم العمود ونستنتج الترتيب منها:
#   - أول مكوّن 4 خانات        → سنة أولاً (ISO)، مفيش لبس.
#   - أي مكوّن تاني > 12       → يوم أولاً (13/03 مستحيل يكون شهر 13).
#   - أي مكوّن أول > 12        → شهر أولاً (03/13).
#   - غير كده ملتبس            → يوم أولاً، وده الافتراضي المقصود لملفات البنوك.
# والقرار بيتثبّت للعمود كله، وكمان بين دفعات نفس الملف (resolved)، فمستحيل
# عمود واحد يتقري بترتيبين.
DATE_ORDER_DAY_FIRST = "day-first"
DATE_ORDER_MONTH_FIRST = "month-first"
DATE_ORDER_ISO = "iso"

# الحد الأقصى لقيم الملف اللي بتتطبع في رسالة الخطأ — القايمة كلها مش مفيدة
OFFENDING_VALUES_LIMIT = 5

_DATE_PARTS = r"^\s*(\d{1,4})\s*[/\-.]\s*(\d{1,2})\s*[/\-.]\s*(\d{1,4})"

# الصيغ المطلقة (سنة أولاً) مسموحة مع أي ترتيب: ملف فيه "2024-01-31" و
# "05/03/2026" مع بعض مقبول، والمهم إن "05/03" تتقري بنفس الترتيب في كل صف.
_COMMON_DATE_FORMATS = (
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%Y%m%d",
)
_DAY_FIRST_FORMATS = (
    "%d/%m/%Y %H:%M:%S",
    "%d/%m/%Y %H:%M",
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%d.%m.%Y",
)
_MONTH_FIRST_FORMATS = (
    "%m/%d/%Y %H:%M:%S",
    "%m/%d/%Y %H:%M",
    "%m/%d/%Y",
    "%m-%d-%Y",
    "%m.%d.%Y",
)


class DateFormatError(ValueError):
    """
    قيمة في عمود تاريخ ماقرأتش بأي صيغة.

    بنوقف الملف بدل ما نسيب القيمة زي ما هي: عمود فيه تواريخ بنوعين مختلفين
    أخطر من ملف فشل، لأن حد بيبني عليه قرار وهو مش شايف المشكلة.
    """


def _date_formats_for(order):
    """ترتيب الصيغ اللي بنجربها للترتيب المتفق عليه."""
    if order == DATE_ORDER_MONTH_FIRST:
        return _MONTH_FIRST_FORMATS + _COMMON_DATE_FORMATS
    return _DAY_FIRST_FORMATS + _COMMON_DATE_FORMATS


def detect_date_order(series):
    """
    ترتيب تاريخ العمود من قيمه هو، مش من إعداد ثابت في الكود.

    بيرجع واحد من DATE_ORDER_*.
    """
    if series is None or len(series) == 0:
        return DATE_ORDER_ISO

    text = series.astype("string").str.strip()
    text = text[text.notna() & text.ne("")]
    if len(text) == 0:
        return DATE_ORDER_ISO

    parts = text.str.extract(_DATE_PARTS)
    if parts.empty or parts[0].isna().all():
        return DATE_ORDER_ISO

    first = pd.to_numeric(parts[0], errors="coerce")
    second = pd.to_numeric(parts[1], errors="coerce")

    # الصفوف اللي مبداها 4 خانات سنة، مش يوم ولا شهر — ماليهاش لبس
    ambiguous = first < 1000
    if not bool(ambiguous.any()):
        return DATE_ORDER_ISO

    # مكوّن أول أكبر من 12 مستحيل يكون شهر، فهو اليوم → يوم أولاً (13/03)
    if bool((first[ambiguous] > 12).any()):
        return DATE_ORDER_DAY_FIRST
    # مكوّن تاني أكبر من 12 مستحيل يكون شهر، فهو اليوم → شهر أولاً (03/13)
    if bool((second[ambiguous] > 12).any()):
        return DATE_ORDER_MONTH_FIRST
    # كله تحت 13: ملتبس، والافتراضي يوم أولاً
    return DATE_ORDER_DAY_FIRST


def _parse_date_column(series, order, column):
    """
    يحوّل عمود تاريخ لتواريخ حقيقية بالترتيب المتفق عليه.

    بيرمي DateFormatError بأول OFFENDING_VALUES_LIMIT قيمة مش مفهومة بدل ما
    يسيبها نص في عمود تاريخ. الخلية الفاضية مش خطأ — دي "مفيش تاريخ".
    """
    text = series.astype("string")
    parsed = pd.Series(pd.NaT, index=series.index, dtype="datetime64[ns]")

    for date_format in _date_formats_for(order):
        pending = parsed.isna()
        if not bool(pending.any()):
            break
        try:
            attempt = pd.to_datetime(text[pending], format=date_format, errors="coerce")
        except (ValueError, TypeError):
            continue
        parsed.loc[pending] = attempt

    filled = text.str.strip().fillna("").ne("")
    failed = parsed.isna() & filled
    if bool(failed.any()):
        offenders = [str(value) for value in series[failed].head(OFFENDING_VALUES_LIMIT).tolist()]
        raise DateFormatError(
            f"عمود [{column}]: {int(failed.sum())} قيمة مش تاريخ بأي صيغة معروفة "
            f"(الترتيب المستنتج: {order}). أمثلة: {offenders}. "
            "الملف اتوقف بدل ما العمود يطلع فيه أكتر من نوع تاريخ."
        )
    return parsed


def prepare_chunk(df, columns, resolved=None):
    """
    تطبيع الشيت مع الاحتفاظ بالقيم كما هي.

    - كل الأعمدة بتفضل نص زي ما هي: مفيش تخمين أرقام ولا round،
      فأرقام المستندات وأكواد العملاء بتحتفظ بالأصفار البادئة (000123).
    - أعمدة التاريخ بس بتتوحد على YYYY-MM-DD، بترتيب مستنتج من قيم العمود
      نفسها (شوف detect_date_order)، وبتثبيت الترتيب للعمود كله.
    - قيمة في عمود تاريخ ماقرأتش: DateFormatError بالقيَم نفسها. مفيش صف
      بيفضل نص في عمود تاريخ.

    ``resolved``: قاموس اختياري بيتنقل بين دفعات نفس الملف، عشان العمود يتقري
    بترتيب واحد من أول دفعة لآخرها. الملف اللي مش بيبعته بياخد ترتيب كل دفعة
    لوحدها — الاختبارات بتستخدم ده.
    """
    if df is None or df.empty:
        return df

    out = df.copy()
    for col in list(out.columns):
        if not is_date_column(col):
            continue
        order = None
        if resolved is not None:
            order = resolved.get(str(col))
        if order is None:
            order = detect_date_order(out[col])
            if resolved is not None:
                resolved[str(col)] = order
        parsed = _parse_date_column(out[col], order, col)
        formatted = parsed.dt.strftime('%Y-%m-%d')
        # الخلية الفاضية تفضل زي ما هي ("" مش تاريخ ومش خطأ)
        out[col] = formatted.where(parsed.notna(), out[col])
    return out


def frame_field(value):
    """تغليف قيمة بطولها عشان مايحصلش تداخل بين القيم (framing)."""
    text = _text_value(value)
    return f"{len(text)}:{text}"


def compute_row_hashes(df, destination, columns, schema=None):
    """
    هاش SHA-256 لكل صف، مبني على:

    - اسم جدول الوجهة (عشان نفس الصف في جدولين مختلفين مالوش نفس الهاش)
    - أسماء الأعمدة وقيمها، كل واحدة ملفوفة بطولها

    التغليف بالطول بيمنع إن قيمتين مختلفتين يطلعوا نفس النص المدموج
    (مثال: ['AB','C'] و ['A','BC'] زمان كانوا بيطلعوا نفس الهاش).

    ``schema``: أعمدة الوجهة الكاملة (مفاتيح الخريطة العامة). لما تتبعت، الهاش
    بيتحسب على الأعمدة دي كلها، والعمود اللي مش موجود في الملف بيتحسب "مفيش
    قيمة". ده اللي بيخلي نفس الصف ياخد نفس الهاش مهما كانت مجموعة الأعمدة
    اللي الملف جابها معاه — قبل كده كان الهاش بيتحسب على أعمدة الملف بس، فنفس
    الصف من ملفين مختلفين في الهيدر كان بيتكتب مرتين.

    تنبيه تشغيلي: تغيير حساب الهاش معناه إن الهاشات القديمة في SYS_ROW_INDEX
    مش هتطابق الجديدة. أول استيراد لملف متسجل قبل كده بعد الترقية لازم يكون
    بعد إعادة بناء الفهرس للوجهة دي (شوف INSTALL.md).
    """
    if df is None or df.empty:
        return []

    if schema is not None:
        cols = sorted({str(c) for c in schema})
        missing = [c for c in cols if c not in df.columns]
        frame = df.reindex(columns=cols) if missing else df[cols]
    else:
        cols = [c for c in columns if c in df.columns]
        frame = df[cols]

    dest_part = f"dest={frame_field(destination)}"
    name_parts = "|".join(f"{len(str(c))}:{c}" for c in cols)

    hashes = []
    for row in frame.itertuples(index=False, name=None):
        fields = "|".join(frame_field(v) for v in row)
        payload = f"{dest_part}|cols={name_parts}|{fields}"
        hashes.append(hashlib.sha256(payload.encode('utf-8')).hexdigest())
    return hashes


STAGING_MAX_LEN = 120


def staging_table_name(destination, run_id):
    """
    اسم جدول staging خاص بكل تشغيل (مش جدول واحد مشترك للكل).

    القص بيحصل على اسم الوجهة بس، ورقم التشغيل بيفضل في الآخر كامل (أو ببصمة
    منه لو رقم التشغيل نفسه طويل): قبل كده القص على الطول الكلي كان بياكل رقم
    التشغيل مع الأسماء الطويلة، فيبقى تشغيلين على نفس جدول staging.
    """
    dest = re.sub(r'[^\w]+', '_', str(destination or "TBL")).strip('_') or "TBL"
    run = re.sub(r'[^\w]+', '_', str(run_id or "RUN")).strip('_') or "RUN"

    # رقم التشغيل: بنسيب منه اللي يجي في حدود ثلث الاسم، والباقي بصمة قصيرة منه
    run_budget = max(8, STAGING_MAX_LEN // 3)
    if len(run) > run_budget:
        digest = hashlib.sha256(run.encode("utf-8")).hexdigest()[:8]
        run = f"{run[:run_budget - 9]}_{digest}"

    dest_budget = STAGING_MAX_LEN - len("STG_") - len(run) - 1
    if len(dest) > dest_budget:
        dest = dest[:dest_budget]

    return f"STG_{dest}_{run}"


class RejectLog:
    """
    عدّاد الصفوف المرفوضة وأسبابها — بديل التخطي الصامت.

    العدّاد لوحده بيقول "٣٤ صف اترفضوا" ومش بيقول أنهي صفوف. عشان كده بنحتفظ
    كمان بأول ``SAMPLE_LIMIT`` صف مرفوض كنص (الصف نفسه + السبب)، واللي بيتكتب في
    جدول ``SYS_REJECTED_ROWS``. العدد الكامل بيفضل في العدّاد زي ما هو.
    """

    SAMPLE_LIMIT = 50

    def __init__(self):
        self.count = 0
        self.reasons = {}
        self.samples = []

    def add(self, count, reason, sample=None):
        count = int(count or 0)
        if count <= 0:
            return
        self.count += count
        self.reasons[reason] = self.reasons.get(reason, 0) + count
        if sample is not None and len(self.samples) < self.SAMPLE_LIMIT:
            self.samples.append({"reason": str(reason), "row": str(sample)[:2000]})

    def merge(self, other):
        if other is None:
            return
        self.count += other.count
        for reason, value in other.reasons.items():
            self.reasons[reason] = self.reasons.get(reason, 0) + value
        for sample in getattr(other, "samples", []):
            if len(self.samples) >= self.SAMPLE_LIMIT:
                break
            self.samples.append(dict(sample))

    def describe(self):
        if not self.reasons:
            return ""
        parts = [f"{reason} ({value})" for reason, value in sorted(self.reasons.items())]
        return "؛ ".join(parts)


class FileOutcome:
    """نتيجة ملف واحد — الحالة اللي بتتكتب في السجل وبتظهر للمستخدم."""

    COMPLETED = "COMPLETED"
    COMPLETED_WITH_REJECTS = "COMPLETED_WITH_REJECTS"
    FAILED = "FAILED"
    EMPTY = "EMPTY"
    STOPPED = "STOPPED"

    def __init__(self, name, path=""):
        self.name = name
        self.path = path
        self.status = self.EMPTY
        self.new_rows = 0
        # صفوف متطابقة اتشالت من نفس الدفعة (نسخة مطابقة ليها في نفس الدفعة)
        self.duplicate_rows = 0
        # صفوف ليها نسخة مطابقة في الجدول بالفعل (إعادة استيراد آمنة)
        self.already_stored = 0
        self.filtered_rows = 0
        self.chunks = 0
        self.error = ""
        self.rejects = RejectLog()

    @property
    def ok(self):
        return self.status in (self.COMPLETED, self.EMPTY, self.COMPLETED_WITH_REJECTS)

    @property
    def is_failure(self):
        return self.status == self.FAILED

    def summary(self):
        text = f"{self.name}: {self.new_rows} صف جديد"
        if self.duplicate_rows:
            text += f"، {self.duplicate_rows} مكرر"
        if self.already_stored:
            text += f"، {self.already_stored} موجود بالفعل"
        if self.filtered_rows:
            text += f"، {self.filtered_rows} سطر مش بيانات"
        if self.rejects.count:
            text += f"، {self.rejects.count} مرفوض ({self.rejects.describe()})"
        if self.error:
            text += f"، خطأ: {self.error}"
        return text


class RunReport:
    """تقرير التشغيل الكامل — هو المصدر الوحيد لحالة العملية."""

    def __init__(self, run_id):
        self.run_id = run_id
        self.started_at = datetime.datetime.now()
        self.finished_at = None
        self.files = []
        self.stopped = False
        self.fatal_error = ""
        self.destination = ""

    def add(self, outcome):
        self.files.append(outcome)

    def close(self):
        self.finished_at = datetime.datetime.now()

    @property
    def total_new(self):
        return sum(f.new_rows for f in self.files)

    @property
    def total_duplicates(self):
        return sum(f.duplicate_rows for f in self.files)

    @property
    def total_already_stored(self):
        return sum(f.already_stored for f in self.files)

    @property
    def total_rejects(self):
        return sum(f.rejects.count for f in self.files)

    @property
    def total_filtered(self):
        """صفوف اتشالت كأسطر مش بيانات — لازم تتعدّ عشان الشيل مايبقاش صامت."""
        return sum(f.filtered_rows for f in self.files)

    @property
    def failed_files(self):
        return [f for f in self.files if f.is_failure]

    @property
    def files_with_rejects(self):
        return [f for f in self.files if f.rejects.count]

    @property
    def files_with_filtered(self):
        return [f for f in self.files if f.filtered_rows]

    @property
    def ok(self):
        """
        العملية ناجحة بس لو مفيش ملف فشل، ومفيش صفوف مرفوضة، **ومفيش صفوف
        اتشالت كأسطر مش بيانات**.

        قبل كده filtered_rows مكانش بيتحسب هنا، فتقرير ممكن يقول JOB DONE
        وصفوف حقيقية اتشالت في نفس التشغيل.
        """
        return (not self.fatal_error
                and not self.stopped
                and not self.failed_files
                and not self.files_with_rejects
                and not self.files_with_filtered)

    def summary_lines(self):
        lines = [
            f"ملفات: {len(self.files)} | صفوف جديدة: {self.total_new} | "
            f"مكرر: {self.total_duplicates} | موجود بالفعل: {self.total_already_stored} | "
            f"مرفوض: {self.total_rejects} | أسطر مش بيانات: {self.total_filtered}"
        ]
        if self.total_filtered:
            lines.append(
                f"⚠️ {self.total_filtered} سطر اتشال كأنه سطر إعدادات Excel — "
                "راجع السجل، لو دي بيانات حقيقية لازم تتحول لملف مفهوم."
            )
        if self.total_duplicates:
            # الصفوف اللي بتضيع: متطابقة بالحرف مع صف تاني في نفس الدفعة
            lines.append(
                f"⚠️ {self.total_duplicates} صف مطابق اتشال ومش هيتسجل في الجدول "
                f"(الملف فيه حركتين متطابقتين بالحرف)"
            )
        if self.total_already_stored:
            lines.append(
                f"ℹ️ {self.total_already_stored} صف موجود بالفعل في الجدول (من تشغيل سابق "
                f"أو ملف تاني) — اتخطى (إعادة استيراد آمنة، مفيش داتا ضاعت)"
            )
        for outcome in self.files:
            lines.append(f"  - [{outcome.status}] {outcome.summary()}")
        if self.fatal_error:
            lines.append(f"  خطأ عام: {self.fatal_error}")
        return lines


# ========================================================
# 🧾 نص سجل الملفات (SYS_FILES_LOG.MESSAGE)
# ========================================================
# العدّادات بتتكتب في أول النص بعلامة ثابتة، عشان تفضل مقروءة حتى لو
# العمود قص النص عند حده (1000 حرف في etl_db.record_file).
DUPLICATE_MARKER = "مكرر:"
ALREADY_STORED_MARKER = "موجود بالفعل:"


def file_log_message(outcome):
    """
    نص سطر السجل لملف واحد: عدد الصفوف المتطابقة اللي اتشالت، وبعدها السبب.

    الرقمين بيتكتبوا قبل سبب الرفض مش بعده، عشان لو النص اتقص يفضلوا موجودين.
    """
    parts = []
    if outcome.duplicate_rows or outcome.already_stored:
        parts.append(f"{DUPLICATE_MARKER} {int(outcome.duplicate_rows)}")
        parts.append(f"{ALREADY_STORED_MARKER} {int(outcome.already_stored)}")
    reason = outcome.rejects.describe() or outcome.error
    if reason:
        parts.append(str(reason))
    return " | ".join(parts)


def parse_file_log_message(message):
    """
    (المكرر، الموجود بالفعل) من نص السجل، أو (None, None) لو مش مكتوبين.

    السطور القديمة (قبل ما الأرقام دي تتكتب) بترجع (None, None) — مش صفر،
    عشان الشاشة تفرّق بين «مفيش تكرار» و«مفيش رقم متسجل».
    """
    text = "" if message is None else str(message)
    duplicates = re.search(DUPLICATE_MARKER + r"\s*(\d+)", text)
    already = re.search(ALREADY_STORED_MARKER + r"\s*(\d+)", text)
    return (
        int(duplicates.group(1)) if duplicates else None,
        int(already.group(1)) if already else None,
    )


def duplicate_cell_text(message):
    """
    نص خلية «المكرر» في شاشة سجل الملفات.

    السطور القديمة اللي مافيهاش أرقام بترجع «-» (مش صفر)، عشان محدش يفتكر
    إن الصفر معناه إن مفيش تكرار اتسجل.
    """
    duplicates, already = parse_file_log_message(message)
    if duplicates is None:
        return "-"
    if already:
        return f"{duplicates} (+{already} موجود)"
    return str(duplicates)
