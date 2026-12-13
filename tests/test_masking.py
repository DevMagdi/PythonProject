# -*- coding: utf-8 -*-
"""
اختبارات تقنيع القيم في سجل الخطوات.

الفكرتين اللي بنثبتهم هنا:

1. البصمة مبنية على **مفتاح واحد للتثبيت** موجود على الشير جنب الكونفج المشترك
   (HMAC-SHA256)، مش على سر ثابت في الكود ومش مفتاح لكل جهاز. نفس رقم الحساب
   بيدي نفس البصمة عند كل المستخدمين.
2. كل الأرقام بتتقنع جوه نص الـ SQL، مش ٥ خانات وأكثر بس.
"""
import hashlib
import os

import pytest

import audit_log


@pytest.fixture
def key_path(tmp_path):
    """مفتاح مشترك على "شير" مؤقت — من غير مفتاح conftest الافتراضي."""
    path = str(tmp_path / "share" / "mask_key.bin")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if os.path.exists(path):
        os.remove(path)
    audit_log.reset_mask_key_cache(path)
    yield path
    audit_log.reset_mask_key_cache(None)


def _write_key(path, size=audit_log._MASK_KEY_BYTES):
    with open(path, "wb") as handle:
        handle.write(b"k" * size)


class FakeLogger:
    """بديل StepLogger: بيسجل الخطوات بدل ما يكتبها."""

    def __init__(self):
        self.steps = []

    def step(self, **kwargs):
        self.steps.append(kwargs)


# --------------------------------------------------------------------------
# مكان المفتاح: على الشير، من نفس مكان الكونفج المشترك
# --------------------------------------------------------------------------
def test_key_path_is_next_to_the_shared_config(monkeypatch, tmp_path):
    share = tmp_path / "share"
    share.mkdir()
    monkeypatch.setattr(audit_log, "shared_config_dir", lambda: str(share))
    audit_log.reset_mask_key_cache(None)

    assert audit_log.mask_key_path() == str(share / audit_log.MASK_KEY_FILENAME)
    audit_log.reset_mask_key_cache(None)


def test_no_key_path_when_the_shared_config_is_unknown(monkeypatch):
    monkeypatch.setattr(audit_log, "shared_config_dir", lambda: None)
    audit_log.reset_mask_key_cache(None)

    assert audit_log.mask_key_path() is None
    assert audit_log.mask_value("Mohamed") == "text(7):nokey"
    assert "INSTALL.md" in audit_log.mask_key_warning()
    audit_log.reset_mask_key_cache(None)


def test_the_admin_creates_the_key_and_it_is_readable_by_the_group(key_path):
    path, status = audit_log.ensure_mask_key(create=True)

    assert (path, status) == (key_path, "created")
    with open(key_path, "rb") as handle:
        assert len(handle.read()) == audit_log._MASK_KEY_BYTES
    if os.name == "posix":
        assert os.stat(key_path).st_mode & 0o777 == 0o640


def test_a_normal_user_never_creates_a_second_key(tmp_path, monkeypatch):
    """
    الشير مش قابل للكتابة: مفيش مفتاح بديل، وفيه تحذير واضح.

    الفشل متعمّد (المفتاح مش موجود + الكتابة مرفوضة) بدل الاعتماد على صلاحيات
    ملفات النظام، عشان السلوك يبقى واحد على ويندوز ولينكس.
    """
    path = str(tmp_path / "share" / audit_log.MASK_KEY_FILENAME)
    audit_log.reset_mask_key_cache(path)

    def missing(_path):
        raise FileNotFoundError(2, "No such file")

    def denied(*_args, **_kwargs):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(audit_log, "_read_mask_key", missing)
    monkeypatch.setattr(audit_log.os, "makedirs", denied)

    resolved, status = audit_log.ensure_mask_key(create=True)

    assert status == "missing"
    assert not os.path.exists(resolved)
    assert audit_log.mask_value("Mohamed") == "text(7):nokey"
    assert "الأدمن" in audit_log.mask_key_warning()
    audit_log.reset_mask_key_cache(None)


def test_a_short_key_file_is_refused(key_path):
    _write_key(key_path, size=4)
    assert audit_log.ensure_mask_key(create=False) == (key_path, "unreadable")
    assert audit_log.mask_value("x") == "text(1):nokey"


def test_existing_key_is_used_and_not_regenerated(key_path):
    _write_key(key_path)
    audit_log.mask_value("أحمد")
    with open(key_path, "rb") as handle:
        first = handle.read()

    audit_log.reset_mask_key_cache(key_path)
    assert audit_log.ensure_mask_key(create=True) == (key_path, "ok")
    with open(key_path, "rb") as handle:
        assert handle.read() == first


# --------------------------------------------------------------------------
# البصمة
# --------------------------------------------------------------------------
def test_same_value_same_fingerprint_and_different_values_differ(key_path):
    _write_key(key_path)
    assert audit_log.mask_value("300083") == audit_log.mask_value("300083")
    assert audit_log.mask_value("300083") != audit_log.mask_value("300084")


def test_fingerprint_is_not_the_old_public_salt_digest(key_path):
    _write_key(key_path)
    value = "Mohamed Magdy"
    public_digest = hashlib.sha256(("FGS_AUDIT_V1" + value).encode("utf-8")).hexdigest()[:8]
    assert audit_log._token(value) != public_digest


def test_the_same_value_gives_the_same_fingerprint_on_another_machine(key_path, tmp_path):
    """المفتاح واحد للتثبيت: جهاز تاني بنفس المفتاح بيطلع نفس البصمة."""
    _write_key(key_path)
    first = audit_log.mask_value("300083")

    copy_path = str(tmp_path / "copy" / "mask_key.bin")
    os.makedirs(os.path.dirname(copy_path), exist_ok=True)
    _write_key(copy_path)
    audit_log.reset_mask_key_cache(copy_path)

    assert audit_log.mask_value("300083") == first


# --------------------------------------------------------------------------
# التبليغ في السجل (R4)
# --------------------------------------------------------------------------
def test_the_warning_is_written_to_the_step_log_once(tmp_path, monkeypatch):
    """
    التحذير بيتبعت مرة واحدة لما المفتاح مش مقروء.

    الفشل هنا متعمّد بـ PermissionError من قراءة المفتاح، مش بحركة على نظام
    الملفات: محاكاة "مجلد مش قابل للكتابة" بمسار أبوه ملف سلوكها بيختلف بين
    ويندوز ولينكس، والاختبار القديم كان بيفشل على ويندوز بسبب كده مش بسبب الكود.
    """
    path = str(tmp_path / "share" / audit_log.MASK_KEY_FILENAME)
    audit_log.reset_mask_key_cache(path)

    def denied(_path):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(audit_log, "_read_mask_key", denied)
    logger = FakeLogger()

    first = audit_log.report_mask_key_warning(logger)
    second = audit_log.report_mask_key_warning(logger)

    assert first and "الأدمن" in first
    assert second == ""  # مبيتكررش كل مرة
    assert len(logger.steps) == 1
    step = logger.steps[0]
    assert step["screen"] == "startup"
    assert step["step"] == "mask_key"
    assert step["status"] == "WARNING"
    assert "INSTALL.md" in step["description"]
    audit_log.reset_mask_key_cache(None)


def test_a_created_key_is_reported_as_a_step(key_path):
    logger = FakeLogger()
    assert audit_log.report_mask_key_warning(logger) == ""
    assert logger.steps and logger.steps[0]["status"] == "OK"
    assert "mask_key.bin" in logger.steps[0]["description"]


# --------------------------------------------------------------------------
# الأرقام
# --------------------------------------------------------------------------
@pytest.mark.parametrize("sql, secret", [
    ("SELECT * FROM T WHERE BR = 12", "12"),
    ("SELECT * FROM T WHERE YEAR = 2026", "2026"),
    ("SELECT * FROM T WHERE AMT = 9999", "9999"),
    ("SELECT * FROM T WHERE AMT = 9999.75", "9999.75"),
    ("SELECT * FROM T WHERE ACCT = 300083", "300083"),
    ("SELECT * FROM T WHERE FLAG = 0", "0"),
])
def test_every_number_in_sql_text_is_masked(key_path, sql, secret):
    _write_key(key_path)
    assert secret not in audit_log.mask_sql(sql)


def test_decimal_amount_is_masked_as_one_piece(key_path):
    _write_key(key_path)
    masked = audit_log.mask_sql("WHERE AMT = 1234.56")
    assert "1234" not in masked
    assert "56" not in masked


def test_identifiers_containing_digits_are_kept(key_path):
    _write_key(key_path)
    masked = audit_log.mask_sql("SELECT LGAMT1 FROM TBL_clients2 WHERE CNAME = 'x'")
    assert "TBL_clients2" in masked
    assert "LGAMT1" in masked


def test_short_numeric_parameter_is_masked(key_path):
    _write_key(key_path)
    masked = audit_log.mask_value("1234")
    assert "1234" not in masked
    assert masked.startswith("text(4)")


def test_quoted_strings_and_passwords_are_still_masked(key_path):
    _write_key(key_path)
    masked = audit_log.mask_sql("SELECT * FROM TBL_Clients WHERE CNAME = 'محمد' AND PWD=secret;SERVER=x")
    assert "محمد" not in masked
    assert "secret" not in masked
    assert "WHERE CNAME = '***'" in masked


def test_the_local_fallback_config_is_never_used_for_the_key(monkeypatch):
    """مفيش شير معروف: مفيش مفتاح جنب البرنامج (الكتابة جنب الـ exe ممنوعة)."""
    import config_store

    monkeypatch.setattr(config_store, "resolve_config_source",
                        lambda *a, **k: config_store.ConfigSource("fallback", "/install/config.json"))
    monkeypatch.setattr(audit_log, "_mask_key_path_override", None)
    audit_log.reset_mask_key_cache(None)

    assert audit_log.mask_key_path() is None
    audit_log.reset_mask_key_cache(None)


def share_style_path(*parts):
    """مسار شير صالح على النظام الحالي: UNC على ويندوز، مسار مطلق على لينكس."""
    if os.name == "nt":
        return "\\\\" + "\\".join(parts)
    return os.path.join(os.sep, *parts)


def test_an_unreadable_share_still_points_the_key_at_the_share(monkeypatch):
    """الشير متعرف عليه بس مش مقروء: المفتاح بيتدور عليه في الشير مش جنب البرنامج."""
    import config_store

    share_config = share_style_path("fileserver", "share", "FGS", "config.json")
    monkeypatch.setattr(
        config_store, "resolve_config_source",
        lambda *a, **k: config_store.ConfigSource(
            "fallback", share_style_path("install", "config.json"), share_config))
    audit_log.reset_mask_key_cache(None)

    assert audit_log.mask_key_path() == os.path.join(
        os.path.dirname(share_config), audit_log.MASK_KEY_FILENAME)
    audit_log.reset_mask_key_cache(None)


# --------------------------------------------------------------------------
# R2a: مفيش مفتاح في مسار نسبي ولا جنب الكود
# --------------------------------------------------------------------------
def test_a_relative_share_path_never_gets_a_key(monkeypatch, tmp_path):
    """المسار النسبي بيتحسب من مجلد التشغيل — ودي كانت الثغرة اللي عملت مفتاح جنب الكود."""
    monkeypatch.setattr(audit_log, "shared_config_dir", lambda: "share/FGS")
    audit_log.reset_mask_key_cache(None)
    monkeypatch.chdir(tmp_path)

    assert audit_log.mask_key_path() is None
    path, status = audit_log.ensure_mask_key(create=True)

    assert path is None and status == "no_shared_config"
    assert not (tmp_path / audit_log.MASK_KEY_FILENAME).exists()
    assert "مسار شير صالح" in audit_log.mask_key_warning()
    audit_log.reset_mask_key_cache(None)


def test_the_program_folder_is_never_used_for_the_key(monkeypatch):
    """الكتابة جنب البرنامج ممنوعة على سيتركس — حتى لو المسار جه منها."""
    import app_paths

    monkeypatch.setattr(audit_log, "shared_config_dir", lambda: app_paths.install_dir())
    audit_log.reset_mask_key_cache(None)

    assert audit_log.mask_key_path() is None
    assert audit_log.ensure_mask_key(create=True) == (None, "no_shared_config")
    audit_log.reset_mask_key_cache(None)


def test_the_startup_report_says_the_share_path_is_wrong(monkeypatch, tmp_path):
    """configure() بيبلّغ بالتحذير، ومبينشئش مفتاح في أي مكان محلي."""
    monkeypatch.setattr(audit_log, "shared_config_dir", lambda: "share/FGS")
    audit_log.reset_mask_key_cache(None)
    monkeypatch.chdir(tmp_path)
    logger = FakeLogger()

    warning = audit_log.report_mask_key_warning(logger)

    assert "مسار شير صالح" in warning
    assert logger.steps and logger.steps[0]["status"] == "WARNING"
    assert not (tmp_path / audit_log.MASK_KEY_FILENAME).exists()
    audit_log.reset_mask_key_cache(None)


def test_a_relative_config_env_path_is_rejected_before_it_is_absolutised(monkeypatch):
    """
    config_store بيعمل abspath للقيمة، فلو FGS_CONFIG_PATH نسبي كان بيتحول
    لمجلد التشغيل. لازم نرفض القيمة الخام نفسها.
    """
    monkeypatch.setenv(audit_log.CONFIG_ENV_VAR, "share/FGS/config.json")
    audit_log.reset_mask_key_cache(None)

    assert audit_log.mask_key_path() is None
    assert audit_log.CONFIG_ENV_VAR in audit_log.mask_key_warning()
    assert audit_log.ensure_mask_key(create=True) == (None, "no_shared_config")
    audit_log.reset_mask_key_cache(None)


def test_an_absolute_config_env_path_is_accepted(monkeypatch, tmp_path):
    """
    متغير البيئة المطلق مقبول.

    على ويندوز لازم يكون UNC، فبنستخدم مسار UNC ونتأكد إن المسار اتحسب صح من
    غير ما نجرّب نعمل ملف على شير مش موجود في بيئة الاختبار.
    """
    if os.name == "nt":
        share_config = share_style_path("fileserver", "share", "FGS", "config.json")
        monkeypatch.setenv(audit_log.CONFIG_ENV_VAR, share_config)
        audit_log.reset_mask_key_cache(None)

        assert audit_log.mask_key_path() == os.path.join(
            os.path.dirname(share_config), audit_log.MASK_KEY_FILENAME)
        audit_log.reset_mask_key_cache(None)
        return

    share = tmp_path / "share"
    share.mkdir()
    monkeypatch.setenv(audit_log.CONFIG_ENV_VAR, str(share / "config.json"))
    audit_log.reset_mask_key_cache(None)

    path, status = audit_log.ensure_mask_key(create=True)

    assert path == str(share / audit_log.MASK_KEY_FILENAME)
    assert status == "created"
    audit_log.reset_mask_key_cache(None)


def test_a_denied_create_warns_at_startup_before_any_masking(tmp_path, monkeypatch):
    """
    المفتاح مش موجود والإنشاء مرفوض: التحذير لازم يتسجل عند بدء التشغيل.

    التحذير كان بيضيع لأن ``ensure_mask_key`` كانت بتكتب ``_mask_key_warning``
    من غير ما تعلنها ``global``، فالرسالة كانت بتتخزن في متغير محلي ويترمي مع
    الخروج من الدالة، و``report_mask_key_warning`` كانت تشوف تحذير فاضي ومتسجلش
    حاجة. الاختبار بيقرأ التحذير قبل أي ``mask_value`` عشان يتأكد إن
    ``mask_value`` مش هي اللي بتظهر النص.
    """
    path = str(tmp_path / "share" / audit_log.MASK_KEY_FILENAME)
    audit_log.reset_mask_key_cache(path)

    def missing(_path):
        raise FileNotFoundError(2, "No such file")

    def denied(*_args, **_kwargs):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(audit_log, "_read_mask_key", missing)
    monkeypatch.setattr(audit_log.os, "makedirs", denied)

    logger = FakeLogger()
    first = audit_log.report_mask_key_warning(logger)

    assert first, "التحذير لازم يتسجل من غير ما حد ينادي mask_value"
    assert "الأدمن" in first
    assert "تعذر إنشاء الملف" in first
    assert audit_log.mask_key_warning() == first
    assert len(logger.steps) == 1
    assert logger.steps[0]["status"] == "WARNING"
    assert logger.steps[0]["description"] == first
    audit_log.reset_mask_key_cache(None)
