# -*- coding: utf-8 -*-
"""
اختبارات تقنيع القيم في سجل الخطوات.

الفكرتين اللي بنثبتهم هنا:

1. البصمة مبنية على مفتاح سري خاص بالتثبيت (HMAC) مش على سر ثابت في الكود،
   فمفيش طريقة ترجع القيمة الأصلية من البصمة.
2. كل الأرقام بتتقنع جوه نص الـ SQL، مش ٥ خانات وأكثر بس.
"""
import hashlib
import os

import pytest

import audit_log


@pytest.fixture
def key_path(tmp_path):
    path = str(tmp_path / "mask_key.bin")
    audit_log.reset_mask_key_cache(path)
    yield path
    audit_log.reset_mask_key_cache(None)


def test_key_file_is_created_once_with_owner_only_permissions(key_path):
    audit_log.mask_value("أحمد")
    assert os.path.exists(key_path)
    with open(key_path, "rb") as fh:
        assert len(fh.read()) == audit_log._MASK_KEY_BYTES
    if os.name == "posix":
        assert os.stat(key_path).st_mode & 0o777 == 0o600


def test_key_is_reused_not_regenerated(key_path):
    audit_log.mask_value("أحمد")
    with open(key_path, "rb") as fh:
        first = fh.read()
    audit_log.reset_mask_key_cache(key_path)
    audit_log.mask_value("أحمد")
    with open(key_path, "rb") as fh:
        assert fh.read() == first


def test_same_value_gets_the_same_fingerprint(key_path):
    assert audit_log.mask_value("Mohamed Magdy") == audit_log.mask_value("Mohamed Magdy")


def test_different_values_get_different_fingerprints(key_path):
    assert audit_log.mask_value("300083") != audit_log.mask_value("300084")


def test_fingerprint_is_not_the_old_public_salt_digest(key_path):
    """السر القديم كان ثابت في الكود: sha256("FGS_AUDIT_V1" + value)."""
    value = "Mohamed Magdy"
    public_digest = hashlib.sha256(("FGS_AUDIT_V1" + value).encode("utf-8")).hexdigest()[:8]
    assert audit_log._token(value) != public_digest


def test_fingerprint_changes_when_the_install_key_changes(key_path, tmp_path):
    first = audit_log._token("Mohamed Magdy")

    other_path = str(tmp_path / "another_key.bin")
    audit_log.reset_mask_key_cache(other_path)
    second = audit_log._token("Mohamed Magdy")

    assert first != second  # المفتاح هو اللي بيحدد البصمة


def test_masking_still_works_when_the_key_cannot_be_saved(tmp_path):
    """لو مفيش مساحة كتابة: مفتاح للجلسة + تحذير، والتقنيع بيفضل شغال."""
    blocker = tmp_path / "not_a_directory"
    blocker.write_text("x", encoding="utf-8")
    audit_log.reset_mask_key_cache(str(blocker / "mask_key.bin"))

    masked = audit_log.mask_value("Mohamed Magdy")
    assert "Mohamed" not in masked
    assert masked.startswith("text(13)")
    assert audit_log.mask_key_warning()


def test_corrupt_key_file_is_replaced(key_path):
    with open(key_path, "wb") as fh:
        fh.write(b"short")
    audit_log.reset_mask_key_cache(key_path)
    audit_log.mask_value("x")
    with open(key_path, "rb") as fh:
        assert len(fh.read()) == audit_log._MASK_KEY_BYTES


# --------------------------------------------------------------------------
# الأرقام القصيرة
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
    assert secret not in audit_log.mask_sql(sql)


def test_decimal_amount_is_masked_as_one_piece(key_path):
    masked = audit_log.mask_sql("WHERE AMT = 1234.56")
    assert "1234" not in masked
    assert "56" not in masked


def test_identifiers_containing_digits_are_kept(key_path):
    masked = audit_log.mask_sql("SELECT LGAMT1 FROM TBL_clients2 WHERE CNAME = 'x'")
    assert "TBL_clients2" in masked
    assert "LGAMT1" in masked


def test_short_numeric_parameter_is_masked(key_path):
    masked = audit_log.mask_value("1234")
    assert "1234" not in masked
    assert masked.startswith("text(4)")


def test_quoted_strings_and_passwords_are_still_masked(key_path):
    masked = audit_log.mask_sql("SELECT * FROM TBL_Clients WHERE CNAME = 'محمد' AND PWD=secret;SERVER=x")
    assert "محمد" not in masked
    assert "secret" not in masked
    assert "WHERE CNAME = '***'" in masked
