# -*- coding: utf-8 -*-
"""
سطرين الترخيص في السايد بار — منطق خالص، بيتنفّذ على أي جهاز من غير شاشة.
"""
import datetime

import pytest

import license_footer

TODAY = datetime.date(2026, 12, 14)


def _data(expiry, active=True):
    return {"active": active, "expiry": expiry}


def test_a_valid_licence_shows_the_date_and_the_days_left():
    expiry, days, state = license_footer.footer_lines(_data("2027-12-31"), today=TODAY)
    assert expiry == "ينتهي في 2027-12-31"
    assert days == "باقي 382 يوم"
    assert state == license_footer.NORMAL


@pytest.mark.parametrize("days_left", [0, 1, 10, 29])
def test_under_thirty_days_is_a_warning(days_left):
    expires = TODAY + datetime.timedelta(days=days_left)
    _expiry, _days, state = license_footer.footer_lines(
        _data(expires.isoformat()), today=TODAY)
    assert state == license_footer.WARNING


@pytest.mark.parametrize("days_left", [30, 31, 400])
def test_thirty_days_or_more_is_normal(days_left):
    expires = TODAY + datetime.timedelta(days=days_left)
    _expiry, _days, state = license_footer.footer_lines(
        _data(expires.isoformat()), today=TODAY)
    assert state == license_footer.NORMAL


def test_the_warning_threshold_is_thirty_days():
    assert license_footer.WARNING_DAYS == 30


@pytest.mark.parametrize("days,expected", [
    (0, "0 يوم"),
    (1, "يوم واحد"),
    (2, "يومين"),
    (3, "3 أيام"),
    (10, "10 أيام"),
    (11, "11 يوم"),
    (30, "30 يوم"),
    (382, "382 يوم"),
])
def test_the_arabic_plural_is_right(days, expected):
    assert license_footer.days_in_arabic(days) == expected


def test_an_inactive_licence_shows_nothing():
    assert license_footer.footer_lines(_data("2027-12-31", active=False), today=TODAY) == \
        ("", "", license_footer.NORMAL)


@pytest.mark.parametrize("expiry", ["", "N/A", None, "31/12/2027", "2027-13-01"])
def test_an_unreadable_expiry_shows_nothing(expiry):
    assert license_footer.footer_lines(_data(expiry), today=TODAY) == \
        ("", "", license_footer.NORMAL)


def test_no_data_at_all_does_not_crash():
    assert license_footer.footer_lines(None, today=TODAY) == ("", "", license_footer.NORMAL)


def test_it_reads_nothing_from_disk(tmp_path, monkeypatch):
    """
    السطرين بيتحسبوا من القاموس اللي في الذاكرة بس.

    بنمنع أي قراءة ملف في الوحدة دي كلها ونتأكد إن النتيجة لسه بتطلع.
    """
    import builtins

    real_open = builtins.open

    def no_open(*args, **kwargs):
        raise AssertionError("license_footer قرأ ملف — المفروض مفيش أي قراءة")

    monkeypatch.setattr(builtins, "open", no_open)
    try:
        expiry, days, state = license_footer.footer_lines(_data("2027-12-31"), today=TODAY)
    finally:
        monkeypatch.setattr(builtins, "open", real_open)
    assert expiry and days and state == license_footer.NORMAL
