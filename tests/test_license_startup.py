# -*- coding: utf-8 -*-
"""
بوابة التشغيل: ترخيص سليم = البرنامج بيفتح، وأي عيب = شاشة واحدة ومفيش أي صفحة.
"""
import datetime
import json
import pathlib
import sys
import types

import pytest

import license_verify
import startup

FIXTURE = pathlib.Path(__file__).parent / "fixtures" / "license_test_key.json"
DATA = json.loads(FIXTURE.read_text(encoding="utf-8"))


class FakeScreen:
    def __init__(self):
        self.shown = []

    def show_blocking(self, status):
        self.shown.append(status)
        return 0


def _fake_gui(record):
    module = types.ModuleType("gui")

    class App:
        def __init__(self, license_data=None):
            record["license_data"] = license_data
            record["built"] = True

        def mainloop(self):
            record["looped"] = True

    module.FGSApp = App
    return module


def _write_licence(tmp_path, which="good"):
    entry = DATA["licences"][which]
    path = tmp_path / "fgs_license.json"
    path.write_text(json.dumps({
        "format": license_verify.FORMAT,
        "payload": entry["payload"],
        "signature": entry["signature"],
    }, ensure_ascii=False), encoding="utf-8")
    return str(path)


def _isolate(monkeypatch, tmp_path):
    """ملفات الحالة والكاش في مجلد الاختبار، والمفتاح العام مفتاح الاختبار."""
    import license_public_key

    monkeypatch.setattr(license_public_key, "PUBLIC_KEY_HEX", DATA["public_key_hex"], raising=False)
    monkeypatch.setattr(license_verify, "state_path", lambda: str(tmp_path / "state.txt"))
    monkeypatch.setattr(license_verify, "cache_path", lambda: str(tmp_path / "cache.json"))


@pytest.mark.parametrize("which,reason", [
    ("expired", "expired"),
    ("other_key", "bad_signature"),
])
def test_a_bad_licence_builds_no_window(monkeypatch, tmp_path, which, reason):
    _isolate(monkeypatch, tmp_path)
    record = {}
    monkeypatch.setitem(sys.modules, "gui", _fake_gui(record))
    screen = FakeScreen()

    code = startup.main(license_path=_write_licence(tmp_path, which), license_screen_module=screen)

    assert code == startup.BLOCKED_EXIT_CODE
    assert screen.shown and screen.shown[0].reason == reason
    assert not record.get("built"), "النافذة الرئيسية اتبنت والترخيص مش سليم"


def test_a_missing_licence_builds_no_window(monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)
    record = {}
    monkeypatch.setitem(sys.modules, "gui", _fake_gui(record))
    screen = FakeScreen()

    code = startup.main(license_path=str(tmp_path / "nothing.json"), license_screen_module=screen)

    assert code == startup.BLOCKED_EXIT_CODE
    assert screen.shown[0].reason == "missing"
    assert not record.get("built")


def test_a_valid_licence_opens_the_app(monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)
    record = {}
    monkeypatch.setitem(sys.modules, "gui", _fake_gui(record))
    screen = FakeScreen()

    code = startup.main(license_path=_write_licence(tmp_path), license_screen_module=screen)

    assert code == 0
    assert record.get("built") and record.get("looped")
    assert not screen.shown
    assert record["license_data"]["active"] is True
    assert record["license_data"]["expiry"] == "2027-12-31"
    assert record["license_data"]["client"].startswith("بنك اختبار")


def test_a_valid_licence_is_used_from_the_cache_when_the_share_is_gone(monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)
    record = {}
    monkeypatch.setitem(sys.modules, "gui", _fake_gui(record))
    screen = FakeScreen()

    good = _write_licence(tmp_path)
    assert startup.main(license_path=good, license_screen_module=screen) == 0
    assert (tmp_path / "cache.json").is_file()

    record.clear()
    pathlib.Path(good).unlink()
    code = startup.main(license_path=good, license_screen_module=screen)

    assert code == 0, "شير وقع قفل البرنامج — ده اللي ممنوع يحصل"
    assert record.get("built")
    assert not screen.shown
