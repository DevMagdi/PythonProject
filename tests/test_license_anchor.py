# -*- coding: utf-8 -*-
"""
مرجع الساعة: تاريخ آخر تعديل لملف الترخيص على الشير.

الاختبارات دي بتحاكي أوضاع الشير الحقيقية اللي بتخلي التاريخ غريب، والسؤال
في كل حالة واحد: ده بيقفل عميل سليم ولا لأ؟

القاعدة: غياب المرجع أو قيمة مستحيلة → مفيش مقارنة، والبرنامج بيكمل بفحص
الانتهاء. القفل بيحصل بس لما يكون فيه مرجع سليم وساعة الجهاز وراه بأكتر من
يوم — وده الفرق بين عطل في الشير وبين حد رجّع ساعته.
"""
import datetime
import json
import os
import pathlib

import pytest

import license_verify

FIXTURE = pathlib.Path(__file__).parent / "fixtures" / "license_test_key.json"
DATA = json.loads(FIXTURE.read_text(encoding="utf-8"))
PUBLIC = bytes.fromhex(DATA["public_key_hex"])
NOW = datetime.datetime(2026, 12, 14, 12, 0, tzinfo=datetime.timezone.utc)
UTC = datetime.timezone.utc


def _licence(tmp_path, which="good", mtime=NOW):
    entry = DATA["licences"][which]
    path = tmp_path / "fgs_license.json"
    path.write_text(json.dumps({
        "format": license_verify.FORMAT,
        "payload": entry["payload"],
        "signature": entry["signature"],
    }, ensure_ascii=False), encoding="utf-8")
    stamp = mtime.timestamp()
    os.utime(path, (stamp, stamp))
    return str(path)


def _check(path, now=NOW):
    return license_verify.check_license(path=path, now=now, public_key=PUBLIC)


# --------------------------------------------------------------------------
# الحالة السليمة
# --------------------------------------------------------------------------
def test_a_matching_file_time_opens(tmp_path):
    assert _check(_licence(tmp_path)).ok


def test_the_anchor_is_the_file_time(tmp_path):
    path = _licence(tmp_path, mtime=NOW)
    anchor = license_verify._file_anchor(path)
    assert anchor == NOW


# --------------------------------------------------------------------------
# ساعة السيرفر مقدمة — الفشل الواقعي، مش المهاجم
# --------------------------------------------------------------------------
@pytest.mark.parametrize("ahead", [
    datetime.timedelta(minutes=1),
    datetime.timedelta(minutes=30),
    datetime.timedelta(hours=6),
    datetime.timedelta(hours=23),
])
def test_a_server_clock_ahead_by_hours_does_not_block(tmp_path, ahead):
    """ساعة السيرفر مقدمة شوية حالة عادية. مش سبب لقفل بنك."""
    path = _licence(tmp_path, mtime=NOW + ahead)
    status = _check(path)
    assert status.ok, status


def test_a_file_time_more_than_a_day_ahead_blocks(tmp_path):
    """
    مقدمة بأكتر من يوم يعني إما ساعة السيرفر بايظة بشكل خطير، أو ساعة العميل
    رجعت لورا. التانية هي الهجوم، فبنقفل — والرسالة بتقول للمستخدم يظبط الساعة.
    """
    path = _licence(tmp_path, mtime=NOW + datetime.timedelta(hours=25))
    status = _check(path)
    assert not status.ok and status.reason == "clock_rollback", status


def test_the_client_clock_behind_by_a_day_still_opens(tmp_path):
    path = _licence(tmp_path, mtime=NOW)
    assert _check(path, now=NOW - datetime.timedelta(hours=23)).ok


def test_the_client_clock_behind_by_two_days_blocks(tmp_path):
    path = _licence(tmp_path, mtime=NOW)
    status = _check(path, now=NOW - datetime.timedelta(days=2))
    assert not status.ok and status.reason == "clock_rollback", status


# --------------------------------------------------------------------------
# تاريخ مستحيل أو مش مقروء
# --------------------------------------------------------------------------
def test_an_epoch_file_time_is_ignored(tmp_path):
    path = _licence(tmp_path, mtime=datetime.datetime(1970, 1, 1, tzinfo=UTC))
    assert license_verify._file_anchor(path) is None
    assert _check(path).ok


def test_a_zero_file_time_is_ignored(tmp_path):
    path = _licence(tmp_path)
    os.utime(path, (0, 0))
    assert license_verify._file_anchor(path) is None
    assert _check(path).ok


def test_a_file_time_before_2000_is_ignored(tmp_path):
    path = _licence(tmp_path, mtime=datetime.datetime(1999, 6, 1, tzinfo=UTC))
    assert license_verify._file_anchor(path) is None
    assert _check(path).ok


def test_an_unreadable_file_time_does_not_block(tmp_path, monkeypatch):
    path = _licence(tmp_path)

    def broken(_path):
        raise OSError("stat failed")

    monkeypatch.setattr(license_verify.os.path, "getmtime", broken)
    assert license_verify._file_anchor(path) is None
    assert _check(path).ok


def test_a_permission_error_on_stat_does_not_block(tmp_path, monkeypatch):
    path = _licence(tmp_path)

    def denied(_path):
        raise PermissionError("access denied")

    monkeypatch.setattr(license_verify.os.path, "getmtime", denied)
    assert _check(path).ok


def test_a_missing_file_has_no_anchor(tmp_path):
    assert license_verify._file_anchor(str(tmp_path / "nothing.json")) is None


def test_a_broken_file_time_value_is_ignored(tmp_path, monkeypatch):
    """قيمة مش رقم خالص (نظام ملفات غريب): بتتجاهل، مابتوقعش البرنامج."""
    path = _licence(tmp_path)
    monkeypatch.setattr(license_verify.os.path, "getmtime", lambda _p: float("nan"))
    assert license_verify._file_anchor(path) is None
    assert _check(path).ok


# --------------------------------------------------------------------------
# من غير مرجع، فحص الانتهاء لسه شغال
# --------------------------------------------------------------------------
def test_an_expired_licence_is_still_blocked_without_an_anchor(tmp_path, monkeypatch):
    path = _licence(tmp_path, "expired")
    monkeypatch.setattr(license_verify.os.path, "getmtime", lambda _p: (_ for _ in ()).throw(OSError("no stat")))
    status = _check(path)
    assert not status.ok and status.reason == "expired", status


def test_a_valid_licence_opens_without_an_anchor(tmp_path, monkeypatch):
    path = _licence(tmp_path)
    monkeypatch.setattr(license_verify.os.path, "getmtime", lambda _p: (_ for _ in ()).throw(OSError("no stat")))
    assert _check(path).ok


# --------------------------------------------------------------------------
# نفس المرجع بيحكم على الملف المنسوخ بعد الانتهاء
# --------------------------------------------------------------------------
def test_an_expired_file_copied_on_today_is_blocked(tmp_path):
    path = _licence(tmp_path, "expired", mtime=NOW)
    status = _check(path)
    assert not status.ok and status.reason == "expired", status
    assert "بعد تاريخ الانتهاء" in status.detail


def test_an_expired_file_written_before_its_expiry_is_blocked_too(tmp_path):
    path = _licence(tmp_path, "expired", mtime=NOW - datetime.timedelta(days=30))
    status = _check(path)
    assert not status.ok and status.reason == "expired", status
