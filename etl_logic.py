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

# صفوف مش بيانات: سطور إعدادات Excel أو ترويسة فارغة أو صفوف تجميع
GARBAGE_PATTERN = r'^[dD],[fF]|[fF][dD][wW]|^\?+|Code|^0$|^0\.0'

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
    """ماسك للصفوف اللي مش بيانات (سطور إعدادات Excel وغيرها)."""
    return first_column.astype(str).str.contains(GARBAGE_PATTERN, case=False, na=False)


def _text_value(value):
    """تحويل قيمة لتمثيل نصي ثابت للهاش (الفراغ ليه رمز خاص)."""
    if value is None:
        return NULL_SENTINEL
    if isinstance(value, float) and math.isnan(value):
        return NULL_SENTINEL
    if value is pd.NaT:
        return NULL_SENTINEL
    return str(value)


def prepare_chunk(df, columns):
    """
    تطبيع الشيت مع الاحتفاظ بالقيم كما هي.

    - كل الأعمدة بتفضل نص زي ما هي: مفيش تخمين أرقام ولا round،
      فأرقام المستندات وأكواد العملاء بتحتفظ بالأصفار البادئة (000123).
    - أعمدة التاريخ بس بتتوحد على YYYY-MM-DD، والقيمة الأصلية بتفضل
      زي ما هي لو مش تاريخ صالح.
    """
    if df is None or df.empty:
        return df

    out = df.copy()
    for col in list(out.columns):
        if not is_date_column(col):
            continue
        series = out[col]
        try:
            parsed = pd.to_datetime(series, errors='coerce')
        except (ValueError, TypeError):
            continue
        formatted = parsed.dt.strftime('%Y-%m-%d')
        # بنستبدل بس الصفوف اللي اتقرأت كتاريخ فعلاً
        out[col] = formatted.where(parsed.notna(), series)
    return out


def frame_field(value):
    """تغليف قيمة بطولها عشان مايحصلش تداخل بين القيم (framing)."""
    text = _text_value(value)
    return f"{len(text)}:{text}"


def compute_row_hashes(df, destination, columns):
    """
    هاش SHA-256 لكل صف، مبني على:

    - اسم جدول الوجهة (عشان نفس الصف في جدولين مختلفين مالوش نفس الهاش)
    - أسماء الأعمدة وقيمها، كل واحدة ملفوفة بطولها

    التغليف بالطول بيمنع إن قيمتين مختلفتين يطلعوا نفس النص المدموج
    (مثال: ['AB','C'] و ['A','BC'] زمان كانوا بيطلعوا نفس الهاش).
    """
    if df is None or df.empty:
        return []

    cols = [c for c in columns if c in df.columns]
    dest_part = f"dest={frame_field(destination)}"
    name_parts = "|".join(f"{len(str(c))}:{c}" for c in cols)

    hashes = []
    for row in df[cols].itertuples(index=False, name=None):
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
    def failed_files(self):
        return [f for f in self.files if f.is_failure]

    @property
    def files_with_rejects(self):
        return [f for f in self.files if f.rejects.count]

    @property
    def ok(self):
        """العملية ناجحة بس لو مفيش ملف فشل ومفيش صفوف مرفوضة."""
        return not self.fatal_error and not self.stopped and not self.failed_files and not self.files_with_rejects

    def summary_lines(self):
        lines = [
            f"ملفات: {len(self.files)} | صفوف جديدة: {self.total_new} | "
            f"مكرر: {self.total_duplicates} | موجود بالفعل: {self.total_already_stored} | "
            f"مرفوض: {self.total_rejects}"
        ]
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
