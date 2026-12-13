# -*- coding: utf-8 -*-
"""
لوجات نصية بحجم محدود ودوران.

المشكلة (M2): `ETLOrchestrator._log` و`EnterpriseLogger.log` و`AccessLog.log`
بيفتحوا الملف ويقفلوه على كل سطر، ومفيش حد أقصى للحجم. على بروفايل سيتركس
طويل العمر الملف بيكبر بلا نهاية.

الحل: كتابة سطر واحد بدالة واحدة بتدور الملف لما يوصل للحد، بنفس فكرة لوج
الخطوات في `audit_log.FileSink` (حجم أقصى + عدد ملفات محدد).
"""
import os

MAX_BYTES = 5 * 1024 * 1024   # 5 ميجا للملف الواحد
KEEP = 3                      # عدد الملفات القديمة اللي بتتحفظ


def _rotate(path, keep=KEEP):
    """ينقل الملف الحالي لـ `.1` ويزحزح القديم، ويمسح الأقدم من `keep`."""
    for index in range(keep - 1, 0, -1):
        source = f"{path}.{index}"
        if os.path.exists(source):
            try:
                os.replace(source, f"{path}.{index + 1}")
            except OSError:
                pass
    try:
        os.replace(path, f"{path}.1")
    except OSError:
        pass
    # أي ملفات أقدم من العدد المسموح بتتشال
    for name in os.listdir(os.path.dirname(path) or "."):
        if name.startswith(os.path.basename(path) + "."):
            suffix = name[len(os.path.basename(path)) + 1:]
            if suffix.isdigit() and int(suffix) > keep:
                try:
                    os.remove(os.path.join(os.path.dirname(path) or ".", name))
                except OSError:
                    pass


def append_line(path, text, max_bytes=MAX_BYTES, keep=KEEP):
    """
    يضيف سطر للوج، وبيدور الملف لو حجمه هيعدي الحد.

    يرجّع True لو اتكتب، False لو الكتابة فشلت (مفيش صلاحية مثلاً) — المتصل
    بيتجاهل الفشل زي الأول، اللوج مبيوقفش البرنامج.
    """
    line = text if str(text).endswith("\n") else f"{text}\n"
    try:
        if os.path.exists(path) and os.path.getsize(path) + len(line.encode("utf-8")) > max_bytes:
            _rotate(path, keep)
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(line)
        return True
    except OSError:
        return False
