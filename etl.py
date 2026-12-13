import hashlib
import os
import shutil
import threading
import time
import datetime
import gc
import re
import uuid

import pandas as pd
import warnings

from sqlalchemy import event
from utils import EnterpriseLogger
from database import DatabaseEngine
from etl_db import SqlTarget
from etl_logic import (
    FileOutcome,
    RunReport,
    align_columns,
    blank_row_mask,
    clean_header,
    compute_row_hashes,
    detect_header_row,
    file_log_message,
    garbage_mask,
    prepare_chunk,
    staging_table_name,
)



def _first_row_text(frame, limit=2000):
    """أول صف من الـ DataFrame كنص — بيتحفظ مع الرفض عشان الصف نفسه يتشاف."""
    try:
        if frame is None or len(frame) == 0:
            return None
        values = frame.iloc[0].tolist()
        return (" | ".join(str(value) for value in values))[:limit]
    except Exception:
        return None


class ETLConnectionError(RuntimeError):
    """اتصال قاعدة البيانات فشل — الرسالة بتظهر للمستخدم بدل ما البرنامج يكمل ويقع."""


class ETLOrchestrator:
    # اسم فولدر الأرشيف جوه مجلد المصدر — بيتستخدم بس لو الخيار مفتوح
    ARCHIVE_FOLDER = "Processed"
    # الافتراضي على مستوى الكلاس كمان: أي كائن اتعمل بـ __new__ (زي الاختبارات)
    # بيتصرف كإن الخيار مقفول، مش يوقع بـ AttributeError.
    archive_processed = False

    def __init__(self, server, db, user, password, root_folder, gui_log_callback, target=None,
                 archive_processed=False):
        """
        ``archive_processed``: أرشفة الملفات المعالجة ونقلها لفولدر ``Processed``.

        مقفول افتراضياً: لما يكون مقفول مفيش أي قراءة أو نقل أو استثناء ملفات —
        السلوك هو نفسه بالحرف. لما يكون مفتوح: الملف اللي بينجح بيتنقل، وفولدر
        الأرشيف مبيتقراش، ونسخة مطابقة لملف معالج قبل كده بتتخطى.
        """
        self.logger = EnterpriseLogger(gui_log_callback)
        self.root_folder = root_folder
        self.archive_processed = bool(archive_processed)

        self.global_schema_map = {}
        self.table_name = ""
        self.stop_event = threading.Event()
        self.run_id = datetime.datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:6]
        self._staging_tables = []

        if target is not None:
            # مستهدف جاهز (بيستخدم في الاختبارات أو من برّه)
            self.db = None
            self.engine = getattr(target, "engine", None)
            self.target = target
        else:
            self.db = DatabaseEngine(server, db, user, password, self.logger)
            self.engine = self.db.engine
            if self.engine is None:
                raise ETLConnectionError(
                    self.db.last_error or "فشل الاتصال بقاعدة البيانات. راجع بيانات الاتصال."
                )
            self.target = SqlTarget(self.engine)

        self._enable_fast_execution(self.engine)
        self._init_system_tables()
    # ---------------------------------------------------------
        # ---------------------------------------------------------
    # الدالة المساعدة للطباعة وتسجيل اللوج في ملف
    # ---------------------------------------------------------
    def _log(self, msg, level="INFO"):
        # 1. بيبعت الرسايل للشاشة (الواجهة)
        self.logger.log(msg)

        # 2. 🔥 التعديل الجديد: يكتب في ملف اللوج عشان العميل يلاقيه
        try:
            # 🧭 ملف اللوج في مساحة المستخدم (مجلد التثبيت على سيتركس للقراءة فقط)
            import app_paths
            log_path = app_paths.user_log_file("FibLogSystem")

            # نجيب الوقت الحالي
            timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

            # سطر واحد بحجم محدود ودوران (الملف ميكبرش بلا نهاية)
            from log_rotation import append_line
            append_line(log_path, f"[{timestamp}] [{level}] {msg}")
        except Exception:
            pass  # نتجاهل الخطأ لو مقدرش يكتب عشان ميوقفش البرنامج

    def _enable_fast_execution(self, engine):
        if engine is None:
            return

        @event.listens_for(engine, "before_cursor_execute")
        def receive_before_cursor_execute(conn, cursor, statement, params, context, executemany):
            if executemany:
                cursor.fast_executemany = True

    def _init_system_tables(self):
        self.target.init_system_tables()

    def _clean_header(self, val):
        return clean_header(val)

    def read_file_chunks(self, file_path, chunk_size=100000, rejects=None):
        """
        قراءة الملف على دفعات.

        بيرفع استثناء لو الملف مقروءش خالص (بدل ما يعدّي ويقول "تم")،
        وكل سطر تالف بيتسجل في reject log بعدده وسببه.
        """
        ext = os.path.splitext(file_path)[1].lower().lstrip('.')

        # 1. Excel
        if ext in ('xlsx', 'xls', 'xlsm'):
            df = self._read_excel(file_path)
            total_rows = len(df)
            if total_rows == 0:
                return
            for start in range(0, total_rows, chunk_size):
                time.sleep(0.01)
                yield df.iloc[start:start + chunk_size].copy()
            del df
            gc.collect()
            return

        # 2. CSV
        if ext == 'csv':
            yield from self._read_csv_chunks(file_path, chunk_size, rejects)
            return

        raise ValueError(f"صيغة ملف غير مدعومة: {os.path.basename(file_path)}")

    def _read_excel(self, file_path):
        """قراءة ملف إكسل بأول محرك متاح، مع رسالة واضحة لو مفيش محرك."""
        ext = os.path.splitext(file_path)[1].lower()
        engines = ['xlrd', 'calamine'] if ext == '.xls' else ['calamine', 'openpyxl']
        last_error = None
        for engine in engines:
            try:
                return pd.read_excel(file_path, header=None, dtype=str,
                                     keep_default_na=False, engine=engine)
            except Exception as exc:  # محرك مش موجود أو الملف مش متوافق
                last_error = exc
                continue
        raise ValueError(
            f"تعذر قراءة ملف الإكسل {os.path.basename(file_path)}: {last_error}"
        )

    def _read_csv_chunks(self, file_path, chunk_size, rejects):
        """قراءة CSV مع تجربة أكثر من ترميز، والتحقق من الترميز قبل إخراج أي صف."""
        encodings = ['utf-8', 'utf-8-sig', 'cp1256', 'latin1']
        last_error = None
        for enc in encodings:
            try:
                reader = self._open_csv(file_path, chunk_size, enc, rejects)
                first_chunk = next(iter(reader))
            except StopIteration:
                return
            except Exception as exc:
                last_error = exc
                continue

            time.sleep(0.01)
            yield first_chunk
            for chunk in reader:
                time.sleep(0.01)
                yield chunk
            return

        raise ValueError(
            f"تعذر قراءة ملف CSV {os.path.basename(file_path)}: {last_error}"
        )

    def _open_csv(self, file_path, chunk_size, encoding, rejects):
        kwargs = dict(header=None, chunksize=chunk_size, encoding=encoding,
                      dtype=str, keep_default_na=False)
        try:
            # محرك python هو اللي بيدعم callable بيعد السطور التالفة
            return pd.read_csv(file_path, engine='python',
                               on_bad_lines=self._bad_line_handler(rejects), **kwargs)
        except TypeError:
            # نسخة pandas قديمة مابتدعمش callable: بنقرأ مع تخطي، وبنقول بصراحة
            # إن عدّ السطور التالفة مش متاح على النسخة دي (بدل ما نعدّها غلط)
            self._log(
                "⚠️ نسخة pandas قديمة: السطور التالفة هتتخطى بدون عدّ. حدّث pandas لـ 2.1 أو أحدث.",
                "WARNING",
            )
            return pd.read_csv(file_path, on_bad_lines='skip', **kwargs)

    @staticmethod
    def _bad_line_handler(rejects):
        def _handle(bad_line):
            if rejects is not None:
                rejects.add(1, "سطر تالف في الملف (عدد أعمدة غير متسق)", sample=bad_line)
            return None
        return _handle

    # ---------------------------------------------------------
    # القارئ الموحد (بيستخدم في مسح الهيدر)
    # ---------------------------------------------------------
    def _read_file_unified(self, file_path, nrows=None, skiprows=None, header=None):
        ext = os.path.splitext(file_path)[1].lower().lstrip('.')
        try:
            if ext in ('xlsx', 'xlsm'):
                return pd.read_excel(file_path, nrows=nrows, skiprows=skiprows, header=header,
                                     dtype=str, keep_default_na=False, engine='openpyxl')
            if ext == 'xls':
                return pd.read_excel(file_path, nrows=nrows, skiprows=skiprows, header=header,
                                     dtype=str, keep_default_na=False, engine='xlrd')
            if ext == 'csv':
                encodings = ['utf-8', 'utf-8-sig', 'cp1256', 'latin1']
                last_error = None
                for enc in encodings:
                    try:
                        return pd.read_csv(file_path, nrows=nrows, skiprows=skiprows, header=header,
                                           encoding=enc, dtype=str, keep_default_na=False,
                                           on_bad_lines='skip')
                    except Exception as exc:
                        last_error = exc
                        continue
                self._log(f"⚠️ تعذر قراءة {os.path.basename(file_path)}: {last_error}", "WARNING")
                return pd.DataFrame()
            return pd.DataFrame()
        except Exception as exc:
            self._log(f"⚠️ تعذر قراءة {os.path.basename(file_path)}: {exc}", "WARNING")
            return pd.DataFrame()

    # ---------------------------------------------------------
    # المرحلة 1: المسح الشامل
    # ---------------------------------------------------------
    def _phase_1_global_scan(self):
        self.logger.log("🔍 PHASE 1: Global Scan (Reading schema from ALL files)...")

        all_files = []
        try:
            for root, dirs, files in self._walk_source():
                for f in files:
                    if f.lower().endswith(('.xlsx', '.xls', '.csv')) and not f.startswith('~$'):
                        all_files.append(os.path.join(root, f))
        except ETLConnectionError as exc:
            self.logger.log(f"❌ {exc}", "ERROR")
            return False

        if not all_files:
            self.logger.log("❌ No files found!", "ERROR")
            return False

        files_scanned = 0
        for f_path in all_files:
            try:
                df_head = self._read_file_unified(f_path, nrows=2, header=None)
                if len(df_head) < 2: continue

                row_0 = df_head.iloc[0].tolist()
                row_1 = df_head.iloc[1].tolist()

                text_0 = "".join([str(x) for x in row_0])
                text_1 = "".join([str(x) for x in row_1])

                if len(re.findall(r'[a-zA-Z]', text_1)) > len(re.findall(r'[a-zA-Z]', text_0)):
                    cols_en = row_1
                    cols_ar = row_0
                else:
                    cols_en = row_0
                    cols_ar = row_1

                for i, en_col in enumerate(cols_en):
                    clean_en = self._clean_header(en_col)
                    ar_val = str(cols_ar[i]).strip() if i < len(cols_ar) else ""
                    if clean_en not in self.global_schema_map:
                        self.global_schema_map[clean_en] = ar_val

                files_scanned += 1
            except Exception as exc:
                self._log(f"⚠️ تعذر مسح {os.path.basename(f_path)}: {exc}", "WARNING")
                continue

        if not self.global_schema_map:
            self.logger.log("❌ Could not detect schema from any file.", "ERROR")
            return False

        folder_clean = re.sub(r'[^\w]+', '_', os.path.basename(self.root_folder))
        self.table_name = f"TBL_{folder_clean}"

        sorted_en_cols = sorted(list(self.global_schema_map.keys()))

        self.logger.log(f"🔨 Creating Master Table: {self.table_name} with {len(sorted_en_cols)} columns.")

        # إنشاء الجدول وتزويد أي عمود جديد اتظهر في الملفات (بدون مسح أي بيانات)
        self.target.ensure_table(self.table_name, sorted_en_cols)

        # تسميات الأعمدة العربية بقت في جدول التسميات، مش صف مزروع في جدول
        # البيانات. صف الترويسة القديم في الجداول الموجودة محتاج ترحيل (شوف
        # INSTALL.md) — الكود مش بيمسح بيانات.
        labels = {en_col: self.global_schema_map.get(en_col, "") for en_col in sorted_en_cols}
        try:
            written = self.target.record_column_labels(self.table_name, labels)
            self.logger.log(f"   🏷️ Column labels: {written}", indent=2)
        except Exception as exc:
            self._log(f"⚠️ تعذر تسجيل تسميات الأعمدة: {exc}", "WARNING")

        return True

    # ---------------------------------------------------------
    # الدالة الناقصة (حطها قبل def run مباشرة)
    # ---------------------------------------------------------
    def check_if_file_processed(self, filename):
        """هل الملف ده اتستورد بنجاح قبل كده؟ (من سجل الملفات)"""
        try:
            return self.target.completed_file_exists(filename)
        except Exception as exc:
            self._log(f"⚠️ تعذر قراءة سجل الملفات: {exc}", "WARNING")
            return False


    # ---------------------------------------------------------
    # الأرشفة (الخيار مقفول افتراضياً)
    # ---------------------------------------------------------
    def _file_sha256(self, path, chunk_size=1024 * 1024):
        """بصمة محتوى الملف — للمقارنة من غير تحميل الملف كله في الذاكرة."""
        digest = hashlib.sha256()
        with open(path, "rb") as handle:
            for block in iter(lambda: handle.read(chunk_size), b""):
                digest.update(block)
        return digest.hexdigest()

    def _archived_copies(self, file_path):
        """نسخ الملف في فولدر الأرشيف: نفس الاسم، أو الاسم + طابع زمني."""
        folder = os.path.join(str(self.root_folder), self.ARCHIVE_FOLDER)
        name = os.path.basename(file_path)
        stem, ext = os.path.splitext(name)
        try:
            entries = os.listdir(folder)
        except OSError:
            return []
        return [
            os.path.join(folder, entry) for entry in entries
            if entry == name or (entry.startswith(stem + "_") and entry.endswith(ext))
        ]

    def _is_already_processed_copy(self, file_path):
        """
        الملف ده نسخة من ملف اتعالج قبل كده؟

        السجل بيتعرّف على الملف بالاسم بس، والاسم لوحده مش دليل: ملف بينزل بنفس
        الاسم كل شهر بمحتوى جديد. عشان كده بنطلب الاتنين: سجل COMPLETED للاسم،
        **و**نسخة في الأرشيف بنفس المحتوى (sha256). غير كده الملف بيتقرا عادي.
        """
        if not self.check_if_file_processed(os.path.basename(file_path)):
            return False
        try:
            size = os.path.getsize(file_path)
            digest = self._file_sha256(file_path)
        except OSError:
            return False
        for candidate in self._archived_copies(file_path):
            try:
                if os.path.getsize(candidate) != size:
                    continue
                if self._file_sha256(candidate) == digest:
                    return True
            except OSError:
                continue
        return False

    def _without_archive_folder(self, entries):
        """يشيل فولدر الأرشيف من نتيجة المشي — عشان الملفات المعالجة متتقراش تاني."""
        archive = os.path.normcase(os.path.join(str(self.root_folder), self.ARCHIVE_FOLDER))
        kept = []
        for root, dirs, files in entries:
            current = os.path.normcase(root)
            if current == archive or current.startswith(archive + os.sep):
                continue
            kept.append((root, dirs, files))
        return kept

    def _archive_if_processed(self, outcome, file_path):
        """
        ينقل الملف لفولدر الأرشيف بعد ما ينجح — بس لو الخيار مفتوح.

        FAILED و STOPPED و EMPTY مبتتحركش: لازم تفضل في الفولدر عشان حد يشوفها.
        """
        if not self.archive_processed:
            return
        if outcome.status not in (FileOutcome.COMPLETED, FileOutcome.COMPLETED_WITH_REJECTS):
            return
        source = outcome.path or file_path
        destination = self.archive_file(source, self.ARCHIVE_FOLDER)
        if destination:
            self._log(f"📦 {outcome.name} → {self.ARCHIVE_FOLDER}/{os.path.basename(destination)}", "INFO")

    # ---------------------------------------------------------
    # الدالة الناقصة (حطها قبل def run مباشرة)
    # ---------------------------------------------------------
    def _read_file_head(self, file_path, nrows=2):
        ext = file_path.lower().split('.')[-1]
        try:
            if ext in ['xlsx', 'xls']:
                return pd.read_excel(file_path, nrows=nrows, header=None, dtype=str)
            return pd.read_csv(file_path, nrows=nrows, header=None, dtype=str, encoding='utf-8-sig')
        except Exception:
            return pd.DataFrame()

        # ---------------------------------------------------------
    # دالة الأرشفة الناقصة (حطها قبل def run مباشرة)
    # ---------------------------------------------------------
    def archive_file(self, file_path, status_folder):
        """
        نقل ملف لفولدر حالة (مثلاً ``Processed``) جوه مجلد المصدر.

        بيرجّع المسار الجديد لو النقل نجح، وNone لو فشل (والفشل بيتكتب في اللوج).
        """
        try:
            # نحدد اسم الفولدر (مثلاً Processed)
            dest_dir = os.path.join(self.root_folder, status_folder)

            # لو الفولدر مش موجود نعمله
            if not os.path.exists(dest_dir):
                os.makedirs(dest_dir)

            # نحدد المسار الجديد للملف
            file_name = os.path.basename(file_path)
            dest_path = os.path.join(dest_dir, file_name)

            # لو الملف موجود هناك، نزود عليه التاريخ عشان ميمسحش القديم
            if os.path.exists(dest_path):
                name, ext = os.path.splitext(file_name)
                timestamp = int(time.time())
                dest_path = os.path.join(dest_dir, f"{name}_{timestamp}{ext}")

            # نقل الملف
            shutil.move(file_path, dest_path)
            return dest_path

        except Exception as e:
            self._log(f"⚠️ Archive Warning: {e}", "WARNING")
            return None

    #

    #
    def run(self):
        """
        تشغيل الـ ETL بالكامل.

        يرجّع RunReport فيه حالة كل ملف وعدد الصفوف الجديدة والمكررة والمرفوضة.
        مفيش JOB DONE غير لما كل حاجة تنجح فعلاً.
        """
        report = RunReport(self.run_id)

        if not self._phase_1_global_scan():
            report.fatal_error = "مفيش ملفات في الفولدر أو مفيش أعمدة معروفة."
            report.close()
            self._log_summary(report)
            return report

        report.destination = self.table_name
        try:
            self.target.start_run(self.run_id, self.root_folder, self.table_name)
        except Exception as exc:
            self._log(f"⚠️ تعذر تسجيل بداية التشغيل في السجل: {exc}", "WARNING")

        self.logger.log("=" * 60)
        self.logger.log("🚀 PHASE 2: Importing Data & Smart Name Splitting (V11)...")

        all_files = self._collect_files()
        known_schema_cols = set(self.global_schema_map.keys())

        # =====================================================
        # 1. القائمة القياسية
        # =====================================================
        standard_ordered_cols = [
            "CBR", "CNO", "CCER", "CGL", "CSB", "CDATT", "CCLNT", "CTYP", "CNAME", "CAMT",
            "CDAT1", "CSEQ", "CCOD2", "CSNO1", "CDAT2", "CCOD3", "CCOD4", "CCOD5", "CDAT3",
            "CCOD6", "CCOD7", "CDAT4", "CDAT7", "CDAT8", "CCOD8", "CDAT5", "CDAT9", "CBRT",
            "CCLNTT", "CAMT1", "CAMT2", "CAMT3", "CDAT12", "CCOD10", "CDAT6", "CAMT4",
            "CAMT5", "CMCOD", "CCOD9", "CEE", "CDAT10", "CDAT11", "CFLR"
        ]

        import re

        def separate_stuck_names(text):
            if not text:
                return text
            text = str(text)

            # 1️⃣ توحيد المسافات (عشان نشتغل على نظافة)
            text = re.sub(r'\s+', ' ', text).strip()

            # =========================================================
            # 2️⃣ (الحل النهائي) فصل "تبرع من" و "ق" بالقوة
            # =========================================================

            # أولاً: نفصل حرف (ق) أو (م) لو جه قبل تبرع
            # بيحول "ق تبرع" أو "ق/تبرع" أو "ق/ تبرع" لشكل موحد ونظيف
            text = re.sub(r'(?<!\w)(ق|م)\s*(?=/|تبرع)', r'\1 ', text)
            text = re.sub(r'/\s*(ق|م)\s*تبرع', r'/ \1 تبرع', text)

            # ثانياً: المعادلة الشرسة لفصل "من" عن الاسم اللي بعدها
            # دي بتقول: لو لقيت "تبرع" + "من" + "حرف"، افصل الحرف عن "من"
            # بتعالج: "تبرع منجمال"، "تبرع منهبه"، "تبرع منرضا"
            text = re.sub(r'(تبرع)\s*(من)([ا-ي])', r'\1 \2 \3', text)

            # =========================================================
            # 3️⃣ المرحلة 8 (الجوكر): تصليح الألف قبل أي حاجة
            # =========================================================
            text = re.sub(r'([ا-ي]|^)\s*ا\s+([ا-ي]{3})(?=\s|/|:|$)', r'\1 ا\2', text)
            text = re.sub(r'(ة|ى)\s*ا\s+([ا-ي]{3})(?=\s|/|:|$)', r'\1 ا\2', text)

            text = re.sub(r'\s+', ' ', text).strip()

            # =========================================================
            # 4️⃣ التنظيفات الأساسية
            # =========================================================
            text = re.sub(r'\b([ا-ي]+)\s+(ة|ى)\b', r'\1\2', text)
            text = re.sub(r'منهالله', 'منه الله', text)
            text = re.sub(r'عبد\s+الله', 'عبدالله', text)
            text = re.sub(r'عبد\s+ال([ا-ي])', r'عبدال\1', text)

            # =========================================================
            # 5️⃣ قوائم الفصل الآمن (شغالة زي ما هي)
            # =========================================================
            names_to_split_after = [
                "منة", "علا", "منى", "سهى", "نهى", "مها", "رشا", "دنا", "جنا", "حلا",
                "منال", "جمال", "كمال", "نوال", "هلال", "دلال", "امال", "بلال", "جلال",
                "طلال", "نضال", "نهال", "ابتهال", "عبدالعال", "مثال", "وصال",
                "طلب", "حسن", "رابح", "اسماعيل", "كريم", "يامن", "سيف", "يحيي",
                "يوسف", "ابراهيم", "احمد", "محمد", "محمود", "مصطفى", "علي", "عبدالرحمن",
                "حسين", "سعيد", "عبدالله", "عبدالمنعم", "حساب", "خديجه", "فاطمه",
                "نسرين", "رضوان", "سهيله", "مروه", "تسنيم", "نادر",
                "عارف", "السايح", "عزب", "الفاتح", "رضوى", "عثمان", "حبيبه", "ياسين",
                "همام", "جنه", "اريج", "مرفت", "ساميه", "لطفى", "نفيسه", "سندس", "امام",
                "عبدالحكم", "صالح", "عبده", "رقيه", "منار", "مهاب", "كرم", "ياسمين",
                "فؤاد", "نصره", "سنا", "اسامه", "نجاه", "سيلفيا", "روضه", "منه الله",
                "الهام", "مريم", "صباح", "سلسبيل", "شحاته", "فهمى", "مياده", "قاصر",
                "تبرع", "اسراء", "فيفى", "كاشف", "سالم", "كنزى", "رباب", "اياد", "دنيا",
                "ريناد", "صهيب", "عاطف", "خلف", "طايع", "شاهين", "فضل", "فيروز", "شيرين",
                "نيفين", "امتثال", "عزه", "عبدالفتاح", "عليه", "خليل", "فاروق", "صلاح",
                "عبدالوهاب", "عبدالسلام", "عبدالمنعم", "عبدالعظيم", "عبدالغفار", "عبدالباقي",
                "عبدالخالق", "عبدالرحيم", "عبدالرحمن", "عبدالله", "عبدالعزيز", "عبدالقادر",
                "عبدالمجيد", "عبدالحليم", "عبدالحميد", "عبدالرزاق", "عبداللطيف", "عبدالمعطي",
                "عبدالهادي", "عبدالواحد", "عبدالصبور", "عبدالحكيم", "عبدالحفيظ", "عبدالمقصود",
                "طاهر", "اسلام", "وليد", "ياسر", "عمرو", "عمر", "السيد", "عادل", "طارق",
                "ماجد", "سامح", "ايهاب", "هاني", "هشام", "وائل", "رامي", "مجدي",
                "عصام", "جابر", "حامد", "رمضان", "شعبان", "عيد", "سليمان", "يحيى", "امين",
                "رزق", "منصور", "علاء", "عماد", "ممدوح", "حمدي", "حلمي", "رضا", "رجب",
                "عزت", "عوض", "فوزي", "فكري", "ايمن", "ادهم", "اكرم", "انور",
                "امير", "محسن", "مختار", "مدحت", "مراد", "مرسي", "معتز", "منتصر", "محفوظ",
                "مؤمن", "خالد", "زكريا", "طه", "سعد", "فرج", "نبيل", "حازم", "حسام", "جاد",
                "الدين", "سيد", "حافظ", "غريب", "مروان", "مازن", "فخرى", "نوير", "تامر",
                "هالة", "سارة", "نادية", "ايمان", "اسماء", "امينة", "عائشة", "زينب",
                "هدى", "وفاء", "حنان", "دعاء", "شيماء", "رانيا", "عبير", "داليا", "دينا",
                "ريهام", "غادة", "بسنت", "ايه", "جهاد", "منةالله", "سندس", "نورهان",
                "ساره", "رنا", "بسمه", "نجلاء", "هانم", "نادين", "رياب", "هدير",
                "هبه", "رحمه", "سوسن", "رابحه", "عين", "نوران", "ريتال", "ريماس"
            ]
            names_to_split_after.sort(key=len, reverse=True)
            pattern_after = r'(' + '|'.join(map(re.escape, names_to_split_after)) + r')(?=[^\s:،\.])'
            text = re.sub(pattern_after, r'\1 ', text)

            names_to_split_before = [
                "يوسف", "ابراهيم", "احمد", "محمد", "محمود", "مصطفى", "علي", "على", "السيد",
                "عبدالرحمن", "حسين", "حسنين", "عبدالله", "عبدالمنعم", "اسماعيل", "فرحات", "عثمان",
                "عرفات", "عبدالمطلب", "ابوالحسن", "الزغبى", "بشارى", "الجمال", "عبدالتواب",
                "بدوي", "زكي", "نصار", "مغربي", "بهنساوي", "عطية", "النيل", "السمان",
                "يونس", "ياقوت", "الجندي", "بدران", "حافظ", "غانم", "ابوجبل", "ابوالنيل",
                "ابوغانم", "راضي", "جاد", "وهبة", "ناصف", "بركات", "بكري", "بيومي", "توفيق",
                "ثابت", "جودة", "حجازي", "حرب", "حسني", "حقي", "حماد", "حمدان", "حنفي",
                "حيدر", "خيري", "درويش", "دياب", "راشد", "راغب", "رأفت", "رمزي", "زهران",
                "زيدان", "زاهر", "سرور", "سرحان", "سلطان", "سلامة", "سليم", "شادي", "شاهين",
                "شفيق", "شكري", "شلبي", "شوقي", "صادق", "صقر", "ضاحي", "طايل", "طلعت",
                "طلبة", "ظريف", "عامر", "عاشور", "عباس", "عدلي", "عربي", "عزام", "عزيز",
                "عساف", "عفيفي", "علام", "عليوة", "عمار", "عنتر", "عيسى", "غالي", "غريب",
                "فؤاد", "فايز", "فهمي", "قاسم", "قرني", "قنديل", "كامل", "كرم", "كريم",
                "لطفي", "لطفى", "لمعي", "لبيب", "ماهر", "مبارك", "متولي", "مخيمر", "مرعي", "مسعد",
                "مسلم", "مشرف", "مصباح", "مصلح", "مطاوع", "مظهر", "معوض", "مكرم", "مكي",
                "منير", "موسى", "ناجى", "نافع", "نحاس", "نديم", "نصر", "نصي", "نظمي", "نعيم",
                "هاشم", "هلال", "هيكل", "وصفي", "وطني", "وفيق", "وهبي", "يعقوب",
                "السنوسى", "السنوسي", "المتولى", "المتولي", "خلف", "خطيب", "موافي",
                "صالح", "غراب", "مهدى", "مهدي", "عادل", "طارق", "عيسى",
                "سعيد", "طلب", "حسن", "هنداوي", "الشرقاوي", "الشهاوي", "عصام"
            ]
            names_to_split_before.sort(key=len, reverse=True)
            pattern_before = r'(?<!\s)(?<!\u0627\u0644)(?<!\u0639\u0628\u062f)(?<!\u0627\u0628\u0648)(' + '|'.join(
                map(re.escape, names_to_split_before)) + r')'
            text = re.sub(pattern_before, r' \1', text)

            # =========================================================
            # 6️⃣ التظبيط النهائي
            # =========================================================
            text = re.sub(r'/', ' / ', text)
            text = re.sub(r':', ' : ', text)
            text = re.sub(r'\s+/\s+', ' / ', text)
            text = re.sub(r'(تبرع)', r' \1 ', text)
            text = re.sub(r'(قاصر)', r' \1', text)
            text = re.sub(r'(?<!\s)ال\s+([ا-ي])', r'ال\1', text)

            # تنظيف جمالي أخير
            text = re.sub(r'\s+/\s+ق\s+', ' / ق ', text)

            return re.sub(r'\s+', ' ', text).strip()


        def fix_and_split(text):
            if pd.isna(text) or str(text).strip() == '': return text
            original_text = str(text)

            # 1. لو هو أصلاً عربي، عالجه ورجعه
            if re.search(r'[\u0600-\u06FF]', original_text):
                return separate_stuck_names(original_text)

            # 2. لو مش عربي، حاول تفك التشفير
            decoded_text = original_text  # 🔥 (الإصلاح: عرفنا المتغير بقيمة افتراضية)
            try:
                try:
                    raw_bytes = original_text.encode('latin1')
                except Exception:
                    raw_bytes = original_text.encode('cp1252')

                candidate = raw_bytes.decode('cp1256')

                # لو فك التشفير طلع عربي، اعتمد النتيجة الجديدة
                if re.search(r'[\u0600-\u06FF]', candidate):
                    decoded_text = candidate
            except Exception:
                pass

            # 3. لو النتيجة النهائية (سواء الأصلية أو المفكوكة) فيها عربي، طبق المقص
            if re.search(r'[\u0600-\u06FF]', decoded_text):
                return separate_stuck_names(decoded_text)

            # 4. لو مفيش عربي خالص، رجع النص زي ما هو (إنجليزي أو أرقام)
            return decoded_text

        # =====================================================
        # 4. اللوب الرئيسي
        # =====================================================
        self._fix_and_split = fix_and_split
        total_files = len(all_files)
        try:
            for i, f_path in enumerate(all_files, start=1):
                if self.stop_event.is_set():
                    report.stopped = True
                    self._log("⏹️ تم إيقاف التشغيل بطلب من المستخدم.", "WARNING")
                    break

                outcome = self._process_file(f_path, i, total_files, known_schema_cols,
                                             standard_ordered_cols)
                report.add(outcome)
                self._record_outcome(outcome)
                self._archive_if_processed(outcome, f_path)
        except Exception as exc:
            report.fatal_error = str(exc)
            self._log(f"❌ خطأ عام أثناء التشغيل: {exc}", "ERROR")
        finally:
            self._cleanup_staging()
            report.close()
            self._finish_run(report)
            self._log_summary(report)

        return report

    # =====================================================
    # 🧩 خطوات التشغيل (قابلة للاختبار لوحدها)
    # =====================================================
    # عدد محاولات الوصول للشير والانتظار بينهم
    SOURCE_ATTEMPTS = 3
    SOURCE_RETRY_DELAY = 2.0

    def _check_source_available(self):
        """
        فحص سريع قبل أي شغل: مجلد المصدر موجود ومقروء؟

        من غير الفحص ده، شير بيقطع بيتحول لفشل لكل ملف على حدة.
        """
        folder = str(self.root_folder or "").strip()
        if not folder:
            raise ETLConnectionError("مسار مجلد المصدر فاضي — اختار الفولدر الأول.")
        if not os.path.isdir(folder):
            raise ETLConnectionError(f"مجلد المصدر مش موجود أو الشير مش متاح: {folder}")
        if not os.access(folder, os.R_OK):
            raise ETLConnectionError(f"مفيش صلاحية قراءة على مجلد المصدر: {folder}")
        return folder

    def _walk_source(self):
        """
        كل ملفات البيانات تحت مجلد المصدر — بمحاولات متكررة.

        os.walk بيسكت عن أخطاء القراءة افتراضياً، فشير بيقطع بيطلع "مفيش ملفات"
        أو نص القايمة بدل ما يقول إن فيه مشكلة. هنا بنجمع الأخطاء ونعيد المحاولة.
        """
        folder = self._check_source_available()
        last_error = None
        for attempt in range(1, self.SOURCE_ATTEMPTS + 1):
            errors = []
            try:
                entries = list(os.walk(folder, onerror=errors.append))
            except OSError as exc:  # نادر، لكن مش مستحيل
                entries, errors = [], errors + [exc]
            if not errors:
                if self.archive_processed:
                    entries = self._without_archive_folder(entries)
                return entries
            last_error = errors[0]
            if attempt < self.SOURCE_ATTEMPTS:
                self.logger.log(
                    f"⚠️ تعذر قراءة مجلد المصدر (محاولة {attempt}/{self.SOURCE_ATTEMPTS}): "
                    f"{last_error} — إعادة المحاولة بعد {self.SOURCE_RETRY_DELAY:g} ثانية",
                    "WARNING",
                )
                time.sleep(self.SOURCE_RETRY_DELAY)
        raise ETLConnectionError(f"تعذر الوصول لمجلد المصدر بعد {self.SOURCE_ATTEMPTS} محاولات: {last_error}")

    def _collect_files(self):
        """كل ملفات البيانات في الفولدر (بما فيها الفولدرات الفرعية)."""
        all_files = []
        for root, dirs, files in self._walk_source():
            for f in sorted(files):
                if f.lower().endswith(('.xlsx', '.xls', '.csv')) and not f.startswith('~$'):
                    all_files.append(os.path.join(root, f))
        if not self.archive_processed:
            return all_files
        fresh = []
        for path in all_files:
            if self._is_already_processed_copy(path):
                self._log(
                    f"⏭️ {os.path.basename(path)}: نسخة مطابقة لملف اتعالج قبل كده — مش هتتقرا",
                    "INFO",
                )
                continue
            fresh.append(path)
        return fresh

    def _fallback_columns(self, column_count):
        """لو الهيدر مش معروف: نستخدم ترتيب الأعمدة القياسي بنفس عدد الأعمدة."""
        fallback = list(self._standard_ordered_cols or [])
        if column_count > len(fallback):
            return fallback
        return fallback[:column_count]

    def _process_file(self, f_path, index, total, known_schema_cols, standard_ordered_cols):
        """
        معالجة ملف واحد وإرجاع نتيجته الحقيقية.

        - مفيش صف بيتخطى بصمت: كل رفض بيتعدّ وسببه بيتسجل.
        - أي فشل في الكتابة بيخلي الملف FAILED وبيوقف باقي الملف.
        """
        self._standard_ordered_cols = standard_ordered_cols
        fname = os.path.basename(f_path)
        outcome = FileOutcome(fname, f_path)
        self._log(f"[{index}/{total}] 📂 {fname}")

        file_columns = None
        # ترتيب التاريخ بيتقرر مرة لكل عمود في الملف، ويفضل ثابت بين الدفعات
        date_orders = {}
        staging = staging_table_name(self.table_name, self.run_id)
        if staging not in self._staging_tables:
            self._staging_tables.append(staging)

        try:
            for df_chunk in self.read_file_chunks(f_path, chunk_size=100000, rejects=outcome.rejects):
                if df_chunk is None or df_chunk.empty:
                    continue

                outcome.chunks += 1

                # -----------------------------------------------------
                # منطق الهيدر (Header) والفلترة (Garbage Filter)
                # -----------------------------------------------------
                if file_columns is None:
                    header_index, header_cols = detect_header_row(df_chunk, known_schema_cols)
                    if header_index is not None:
                        file_columns = header_cols
                        df_chunk = df_chunk.iloc[header_index + 1:].copy()
                        if df_chunk.empty:
                            continue
                    else:
                        file_columns = self._fallback_columns(len(df_chunk.columns))
                        # سطور إعدادات Excel: مطابقة على القيمة الكاملة في العمود
                        # الأول، والصفوف اللي كلها فاضية/أصفار بتتشال كمان.
                        # الاتنين بيتعدّوا في filtered_rows، فالشيل بيبان في التقرير.
                        mask = garbage_mask(df_chunk.iloc[:, 0]) | blank_row_mask(df_chunk)
                        outcome.filtered_rows += int(mask.sum())
                        df_chunk = df_chunk[~mask]
                        if df_chunk.empty:
                            continue

                aligned, reason = align_columns(df_chunk, file_columns)
                if aligned is None:
                    outcome.rejects.add(len(df_chunk), reason,
                                        sample=_first_row_text(df_chunk))
                    self._log(f"    ⚠️ {reason} — {len(df_chunk)} صف اترفض", "WARNING")
                    continue

                # تنظيف الأسماء العربية زي الأول، وبعده تطبيع التواريخ
                df_work = aligned.map(self._fix_and_split) if hasattr(aligned, 'map') \
                    else aligned.applymap(self._fix_and_split)
                df_work = prepare_chunk(df_work, file_columns, resolved=date_orders)

                valid_cols = [c for c in df_work.columns if c in self.global_schema_map]
                if not valid_cols:
                    outcome.rejects.add(len(df_work), "مفيش أي عمود مطابق للأعمدة المعروفة",
                                        sample=_first_row_text(df_work))
                    continue

                df_final = df_work[valid_cols].copy()
                # الهاش على أعمدة الوجهة الكاملة مش على أعمدة الملف: نفس الصف
                # اللي جاي من ملف ناقص عمود لازم ياخد نفس الهاش، وإلا بيتكتب مرتين.
                df_final['SYS_HASH'] = compute_row_hashes(
                    df_final, self.table_name, valid_cols,
                    schema=sorted(self.global_schema_map),
                )
                df_final['SYS_FOLDER'] = os.path.basename(os.path.dirname(f_path))
                df_final['SYS_FILE'] = fname
                df_final['SYS_CREATED'] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

                # مفيش drop_duplicates هنا بقصد: الصفوف المتطابقة بتتشال في SQL
                # (SELECT DISTINCT)، والعدد اللي اتشال بيتحسب في نفس الترانزاكشن
                # ويرجع في ``PublishResult.collapsed``. لو شيلناها بدري في بايثون
                # الرقم ده يفضل صفر ومحدش يعرف كام صف ضاع.
                if df_final.empty:
                    continue

                insert_cols = valid_cols + ['SYS_FOLDER', 'SYS_FILE', 'SYS_CREATED', 'SYS_HASH']

                self.target.stage(df_final, staging)
                # العد والكتابة في ترانزاكشن واحدة: مستخدم تاني مش هيشوف الصفوف
                # "جديدة" قبل القفل فيسجل فروق وهمية
                result = self.target.publish_with_expected(
                    self.table_name, staging, self.table_name, insert_cols)
                inserted = result.written

                outcome.new_rows += inserted
                outcome.duplicate_rows += result.collapsed
                outcome.already_stored += result.already_stored
                self._log(
                    f"    ➕ دفعة: {inserted} صف جديد، {result.collapsed} مكرر اتشال، "
                    f"{result.already_stored} موجود بالفعل"
                )

                if result.inserted is not None and result.inserted != result.expected:
                    self._log(
                        f"    ⚠️ فرق بين المتوقع ({result.expected}) والمكتوب ({result.inserted}) — راجع السجل",
                        "WARNING",
                    )

                gc.collect()

            if outcome.rejects.count:
                outcome.status = FileOutcome.COMPLETED_WITH_REJECTS
            elif outcome.new_rows or outcome.duplicate_rows or outcome.already_stored or outcome.filtered_rows:
                outcome.status = FileOutcome.COMPLETED
            else:
                outcome.status = FileOutcome.EMPTY

            if self.stop_event.is_set():
                outcome.status = FileOutcome.STOPPED

        except Exception as exc:
            outcome.status = FileOutcome.FAILED
            outcome.error = str(exc)
            self._log(f"❌ فشل {fname}: {exc}", "ERROR")
            gc.collect()

        self._log(f"{'✅' if outcome.ok else '❌'} {outcome.status}: {outcome.summary()}",
                  "INFO" if outcome.ok else "ERROR")
        return outcome

    def _record_outcome(self, outcome):
        """تسجيل نتيجة الملف في SYS_FILES_LOG."""
        # عدد الصفوف المتطابقة اللي اتشالت بيتكتب في MESSAGE مع سبب الرفض،
        # فالسجل والشاشة يبينوا كام صف اتشال وليه.
        message = file_log_message(outcome)
        try:
            self.target.record_file(
                self.run_id, outcome.name, outcome.status,
                outcome.new_rows, outcome.rejects.count, message,
            )
        except Exception as exc:
            self._log(f"⚠️ تعذر تسجيل نتيجة الملف في السجل: {exc}", "WARNING")

        # الصفوف المرفوضة نفسها (مش العدد بس). best-effort: جدول جديد وحساب
        # بلا صلاحية عليه ما يوقفش التشغيل.
        samples = getattr(outcome.rejects, "samples", None)
        if samples:
            try:
                self.target.record_rejects(self.run_id, self.table_name, outcome.name, samples)
            except Exception as exc:
                self._log(f"⚠️ تعذر تسجيل الصفوف المرفوضة: {exc}", "WARNING")

    def _cleanup_staging(self):
        """مسح جداول الـ staging اللي اتفتحت في التشغيل ده."""
        for table in getattr(self, '_staging_tables', []):
            try:
                self.target.drop_table_if_exists(table)
            except Exception:
                pass

    def _finish_run(self, report):
        if report.ok:
            status = "OK"
        elif report.stopped:
            status = "STOPPED"
        else:
            status = "PROBLEMS"
        summary = " | ".join(report.summary_lines())
        try:
            self.target.finish_run(self.run_id, status, report.total_new,
                                   report.total_rejects, summary)
        except Exception as exc:
            self._log(f"⚠️ تعذر تحديث سجل التشغيل: {exc}", "WARNING")

    def _log_summary(self, report):
        """ملخص صادق في الآخر — JOB DONE بس لو مفيش مشاكل ولا رفض."""
        for line in report.summary_lines():
            self._log(line, "INFO" if report.ok else "ERROR")

        if report.ok:
            self._log(f"🏁 JOB DONE. صفوف جديدة: {report.total_new}")
        else:
            self._log(
                "⚠️ العملية خلصت وفيها مشاكل — مفيش JOB DONE. "
                f"ملفات فشلت: {len(report.failed_files)}، صفوف مرفوضة: {report.total_rejects}، "
                f"أسطر مش بيانات اتشالت: {report.total_filtered}",
                "ERROR",
            )

