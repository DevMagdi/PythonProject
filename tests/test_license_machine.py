# -*- coding: utf-8 -*-
"""
الربط بالجهاز — سلوك محاكى لقراءة الريجستري، من غير ما نكون على ويندوز.

القاعدة اللي الاختبارات دي بتحميها:

- **الجهاز مختلف ومعروف** → قفل. الربط بيمنع.
- **الجهاز مش معروف** (مفتاح ناقص، صلاحيات، قيمة فاضية، مش ويندوز) → فتح،
  وبنتسجل إن المقارنة ماحصلتش.

الفرق ده هو اللي بيمنع عطل في قراءة الريجستري إنه يقفل بنك كامل.
"""
import datetime
import json
import pathlib
import sys
import types

import pytest

import license_verify

FIXTURE = pathlib.Path(__file__).parent / "fixtures" / "license_test_key.json"
DATA = json.loads(FIXTURE.read_text(encoding="utf-8"))
PUBLIC = bytes.fromhex(DATA["public_key_hex"])
NOW = datetime.datetime(2026, 12, 14, 12, 0, tzinfo=datetime.timezone.utc)

BOUND = "MACHINE-A"  # نفس القيمة اللي في ترخيص الاختبار المربوط


# --------------------------------------------------------------------------
# ريجستري مزيف — نفس الواجهة اللي الكود بيستخدمها بالظبط
# --------------------------------------------------------------------------
class FakeKey:
    def __init__(self, value, error):
        self.value = value
        self.error = error

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def fake_winreg(value=BOUND, open_error=None, query_error=None):
    module = types.ModuleType("winreg")
    module.HKEY_LOCAL_MACHINE = "HKLM"
    module.KEY_READ = 1
    module.KEY_WOW64_64KEY = 256

    def open_key(*args, **kwargs):
        if open_error is not None:
            raise open_error
        return FakeKey(value, query_error)

    def query_value_ex(key, name):
        if key.error is not None:
            raise key.error
        return key.value, 1

    module.OpenKey = open_key
    module.QueryValueEx = query_value_ex
    return module


@pytest.fixture
def registry(monkeypatch):
    """بيدّي طريقة تركيب ريجستري مزيف، وبيرجّع الريجستري لويندوز مكانه."""
    real = sys.modules.get("winreg")

    def install(**kwargs):
        sys.modules["winreg"] = fake_winreg(**kwargs)

    yield install

    if real is not None:
        sys.modules["winreg"] = real
    else:
        sys.modules.pop("winreg", None)


def _licence(tmp_path, which="bound"):
    entry = DATA["licences"][which]
    path = tmp_path / "fgs_license.json"
    path.write_text(json.dumps({
        "format": license_verify.FORMAT,
        "payload": entry["payload"],
        "signature": entry["signature"],
    }, ensure_ascii=False), encoding="utf-8")
    stamp = NOW.timestamp()
    import os
    os.utime(path, (stamp, stamp))
    return str(path)


def _check(tmp_path, which="bound", **kwargs):
    return license_verify.check_license(
        path=_licence(tmp_path, which), now=NOW, public_key=PUBLIC, **kwargs)


# --------------------------------------------------------------------------
# الحالة العادية
# --------------------------------------------------------------------------
def test_a_normal_machine_guid_matches_and_opens(tmp_path, registry):
    registry(value=BOUND)
    status = _check(tmp_path)
    assert status.ok, status
    assert status.detail == ""


def test_a_different_machine_is_identified_and_blocked(tmp_path, registry):
    registry(value="11111111-2222-3333-4444-555555555555")
    status = _check(tmp_path)
    assert not status.ok and status.reason == "wrong_machine", status
    assert "11111111-2222-3333-4444-555555555555" in status.detail


def test_the_comparison_ignores_case(tmp_path, registry):
    registry(value=BOUND.upper())
    assert _check(tmp_path).ok


def test_a_value_with_spaces_around_it_still_matches(tmp_path, registry):
    registry(value=f"  {BOUND}  ")
    assert _check(tmp_path).ok


# --------------------------------------------------------------------------
# الجهاز مش معروف — بيفتح، ومابيقفلش عميل سليم
# --------------------------------------------------------------------------
def test_a_missing_registry_key_does_not_block(tmp_path, registry):
    registry(open_error=FileNotFoundError("no such key"))
    status = _check(tmp_path)
    assert status.ok, status
    assert "مش مقروءة" in status.detail


def test_a_permission_error_does_not_block(tmp_path, registry):
    registry(open_error=PermissionError("access denied"))
    status = _check(tmp_path)
    assert status.ok, status
    assert "مش مقروءة" in status.detail


def test_an_error_reading_the_value_does_not_block(tmp_path, registry):
    registry(query_error=OSError("value read failed"))
    assert _check(tmp_path).ok


def test_an_empty_machine_guid_does_not_block(tmp_path, registry):
    registry(value="")
    status = _check(tmp_path)
    assert status.ok, status
    assert "مش مقروءة" in status.detail


def test_a_whitespace_only_machine_guid_does_not_block(tmp_path, registry):
    registry(value="   ")
    assert _check(tmp_path).ok


def test_no_winreg_module_at_all_does_not_block(tmp_path, monkeypatch):
    """زي أي نظام مش ويندوز، أو بناء ناقص: مفيش وحدة winreg خالص."""
    monkeypatch.setitem(sys.modules, "winreg", None)
    status = _check(tmp_path)
    assert status.ok, status
    assert "مش مقروءة" in status.detail


def test_an_unbound_licence_never_looks_at_the_machine(tmp_path, registry):
    """ترخيص مش مربوط بجهاز: الريجستري بيتقري ولا لأ، النتيجة واحدة."""
    registry(value="anything")
    assert _check(tmp_path, which="good").ok
    registry(open_error=PermissionError("denied"))
    assert _check(tmp_path, which="good").ok


# --------------------------------------------------------------------------
# الفرق المقصود، في اختبار واحد
# --------------------------------------------------------------------------
def test_unknown_is_not_the_same_as_wrong(tmp_path, registry):
    """
    نفس الترخيص ونفس الجهاز:

    - البصمة مقروءة ومختلفة → قفل (الربط بيمنع).
    - البصمة مش مقروءة → فتح (مش دليل على حاجة).
    """
    registry(value="some-other-machine")
    blocked = _check(tmp_path)
    assert not blocked.ok and blocked.reason == "wrong_machine"

    registry(open_error=PermissionError("denied"))
    opened = _check(tmp_path)
    assert opened.ok, opened
    assert opened.detail, "لازم يبان في التفاصيل إن المقارنة ماحصلتش"


# --------------------------------------------------------------------------
# البصمة بتتغيّر بين تشغيلين
# --------------------------------------------------------------------------
def test_a_machine_guid_that_changes_between_launches(tmp_path, registry):
    """
    استنساخ جهاز، أو إعادة تثبيت ويندوز، بيغيّر MachineGuid.

    أول تشغيل: مطابق → بيفتح. تاني تشغيل: البصمة بقت مختلفة → بيتقفل برسالة
    «مربوط بجهاز تاني». مفيش حالة محلية تحفظ البصمة القديمة، فمفيش طريقة
    نعرف إن ده نفس الجهاز اللي اتغيّرت بصمته.
    """
    registry(value=BOUND)
    assert _check(tmp_path).ok

    registry(value="99999999-8888-7777-6666-555555555555")
    second = _check(tmp_path)
    assert not second.ok and second.reason == "wrong_machine"


# --------------------------------------------------------------------------
# machine_identity نفسها
# --------------------------------------------------------------------------
def test_machine_identity_reports_its_source(registry):
    registry(value=BOUND)
    assert license_verify.machine_identity() == (BOUND, "registry")

    registry(open_error=PermissionError("denied"))
    assert license_verify.machine_identity() == ("", "none")


def test_machine_id_is_empty_rather_than_a_hostname(registry):
    """
    مفيش رجوع لاسم الجهاز: الاسم بيتغيّر ومابيطابقش MachineGuid، وكان
    بيرجّع قيمة بتقفل جهاز سليم.
    """
    registry(open_error=PermissionError("denied"))
    assert license_verify.machine_id() == ""
