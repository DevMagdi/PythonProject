# -*- coding: utf-8 -*-
"""
مسبار تشخيصي مؤقت (ويندوز فقط) — بيتشال بعد ما نعرف السبب.

السؤال: ليه `test_the_warning_is_written_to_the_step_log_once` على ويندوز رجّع
تحذير فاضي، والسيناريو نفسه (مسار أبوه ملف) في اختبار تاني بيرجّع تحذير؟
المسبار بيطبع الخطأ الحقيقي من القراءة والكتابة وناتج الدالة، في شكل تحذير
pytest، عشان يبان في لوج الـ CI من غير ما يحوّل التشغيل لأحمر.
"""
import os
import warnings

import pytest

import audit_log

pytestmark = pytest.mark.skipif(os.name != "nt", reason="تشخيص ويندوز فقط")


class _NullLogger:
    def step(self, **kwargs):
        pass


def test_probe_old_scenario_on_windows(tmp_path):
    blocker = tmp_path / "share"
    blocker.write_text("x", encoding="utf-8")
    path = str(blocker / audit_log.MASK_KEY_FILENAME)

    read_error = write_error = makedirs_error = None
    try:
        with open(path, "rb") as handle:
            handle.read()
    except OSError as exc:
        read_error = f"{type(exc).__name__}: {exc}"

    try:
        with open(path + ".tmp", "wb") as handle:
            handle.write(b"x")
    except OSError as exc:
        write_error = f"{type(exc).__name__}: {exc}"

    try:
        os.makedirs(str(blocker), exist_ok=True)
    except OSError as exc:
        makedirs_error = f"{type(exc).__name__}: {exc}"

    audit_log.reset_mask_key_cache(path)
    first = audit_log.report_mask_key_warning(_NullLogger())
    warning_after = audit_log.mask_key_warning()
    status_after = audit_log.ensure_mask_key(create=False)

    warnings.warn(
        "KEYPROBE "
        f"read={read_error!r} write={write_error!r} makedirs={makedirs_error!r} "
        f"first={first!r} warning={warning_after!r} status={status_after!r} "
        f"key_exists={os.path.exists(path)!r} blocker_isdir={os.path.isdir(str(blocker))!r}",
        stacklevel=1,
    )
    audit_log.reset_mask_key_cache(None)
