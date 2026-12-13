# -*- coding: utf-8 -*-
"""
فحص الترخيص — الاتجاهين، بنفس الجدية.

القاعدة اللي الاختبارات دي بتحميها: **ترخيص سليم ممنوع يتقفل**، والترخيص
الناقص/المنتهي/المتلاعب فيه ممنوع يفتح. لو اختبار هنا فشل، يا إما عميل سليم
اتقفل، يا إما نسخة مقرصنة فتحت — الاتنين مش مقبولين.
"""
import base64
import datetime
import json
import pathlib
import time

import pytest

import license_verify

FIXTURE = pathlib.Path(__file__).parent / "fixtures" / "license_test_key.json"
DATA = json.loads(FIXTURE.read_text(encoding="utf-8"))
PUBLIC = bytes.fromhex(DATA["public_key_hex"])
OTHER_PUBLIC = bytes.fromhex(DATA["other_public_key_hex"])
NOW = datetime.datetime(2026, 12, 14, 12, 0, tzinfo=datetime.timezone.utc)
UTC = datetime.timezone.utc


def _document(which="good", payload=None, signature=None):
    entry = DATA["licences"][which]
    return {
        "format": license_verify.FORMAT,
        "payload": entry["payload"] if payload is None else payload,
        "signature": entry["signature"] if signature is None else signature,
    }


def _write(tmp_path, which="good", payload=None, signature=None, name="fgs_license.json", text=None):
    path = tmp_path / name
    if text is None:
        text = json.dumps(_document(which, payload, signature), ensure_ascii=False, indent=2)
    path.write_text(text, encoding="utf-8")
    return str(path)


def _check(tmp_path, which="good", now=NOW, use_cache=False, **kwargs):
    path = kwargs.pop("path", None)
    if path is None:
        path = _write(
            tmp_path, which,
            payload=kwargs.pop("payload", None),
            signature=kwargs.pop("signature", None),
            text=kwargs.pop("text", None),
        )
    kwargs.setdefault("public_key", PUBLIC)
    return license_verify.check_license(
        path=path,
        now=now,
        state_file=str(tmp_path / "state.txt"),
        cache_file=str(tmp_path / "cache.json"),
        use_cache=use_cache,
        **kwargs,
    )


# --------------------------------------------------------------------------
# الترخيص السليم بيفتح
# --------------------------------------------------------------------------
def test_a_valid_licence_opens(tmp_path):
    status = _check(tmp_path)
    assert status.ok, status
    assert status.reason == "ok"
    assert status.client == "بنك اختبار — فرع القاهرة"
    assert status.client_id == "FIB-CAIRO"
    assert status.license_id == "FGS-20261201-0001"
    assert status.expires_text == "2027-12-31"


def test_a_licence_expiring_today_still_opens(tmp_path):
    status = _check(tmp_path, which="today")
    assert status.ok, status
    assert status.expires_text == "2026-12-14"


def test_a_licence_expiring_tomorrow_opens(tmp_path):
    status = _check(tmp_path, now=NOW - datetime.timedelta(days=1))
    assert status.ok, status


def test_an_extra_signed_field_does_not_break_a_valid_licence(tmp_path):
    status = _check(tmp_path, which="extra_field")
    assert status.ok, status


def test_an_arabic_client_name_survives_the_round_trip(tmp_path):
    status = _check(tmp_path)
    assert "بنك اختبار" in status.client


def test_signature_with_whitespace_is_accepted(tmp_path):
    entry = DATA["licences"]["good"]
    spaced = "\n".join(
        [entry["signature"][:40], entry["signature"][40:80], entry["signature"][80:]]
    )
    status = _check(tmp_path, signature=spaced)
    assert status.ok, status


def test_an_unbound_licence_opens_on_any_machine(tmp_path):
    status = _check(tmp_path, machine="ANY-MACHINE")
    assert status.ok, status


def test_a_bound_licence_opens_on_its_own_machine(tmp_path):
    assert _check(tmp_path, which="bound", machine="MACHINE-A").ok
    assert _check(tmp_path, which="bound", machine="machine-a").ok


# --------------------------------------------------------------------------
# اللي مش سليم بيتقفل
# --------------------------------------------------------------------------
def test_an_expired_licence_is_blocked(tmp_path):
    status = _check(tmp_path, which="expired")
    assert not status.ok
    assert status.reason == "expired"
    assert status.expires_text == "2026-12-01"


def test_the_day_after_expiry_is_blocked(tmp_path):
    status = _check(tmp_path, which="today", now=NOW + datetime.timedelta(days=1))
    assert not status.ok and status.reason == "expired"


def test_a_missing_file_is_blocked(tmp_path):
    status = license_verify.check_license(
        path=str(tmp_path / "nothing.json"), now=NOW, public_key=PUBLIC,
        state_file=str(tmp_path / "state.txt"), cache_file=str(tmp_path / "cache.json"),
        use_cache=False,
    )
    assert not status.ok and status.reason == "missing"


@pytest.mark.parametrize("text", [
    "",
    "   \n",
    "not json at all",
    "[]",
    json.dumps({"payload": {}, "signature": "AAAA"}),
    json.dumps({"format": "other-format", "payload": {}, "signature": "AAAA"}),
    json.dumps({"format": license_verify.FORMAT, "payload": {}, "signature": ""}),
    json.dumps({"format": license_verify.FORMAT, "payload": []}),
])
def test_a_malformed_file_is_blocked(tmp_path, text):
    status = license_verify.check_license(
        path=_write(tmp_path, text=text), now=NOW, public_key=PUBLIC,
        state_file=str(tmp_path / "state.txt"), cache_file=str(tmp_path / "cache.json"),
        use_cache=False,
    )
    assert not status.ok
    assert status.reason == "bad_format"


@pytest.mark.parametrize("change", [
    {"client": ""},
    {"license_id": ""},
    {"expires": "31-12-2027"},
    {"expires": ""},
    {"issued": "2028-01-01"},
])
def test_a_payload_with_broken_fields_is_blocked(tmp_path, change):
    payload = dict(DATA["licences"]["good"]["payload"])
    payload.update(change)
    status = license_verify.check_license(
        path=_write(tmp_path, payload=payload), now=NOW, public_key=PUBLIC,
        state_file=str(tmp_path / "state.txt"), cache_file=str(tmp_path / "cache.json"),
        use_cache=False,
    )
    assert not status.ok and status.reason == "bad_format"


def test_a_tampered_expiry_is_blocked(tmp_path):
    payload = dict(DATA["licences"]["good"]["payload"])
    payload["expires"] = "2099-12-31"
    status = license_verify.check_license(
        path=_write(tmp_path, payload=payload), now=NOW, public_key=PUBLIC,
        state_file=str(tmp_path / "state.txt"), cache_file=str(tmp_path / "cache.json"),
        use_cache=False,
    )
    assert not status.ok and status.reason == "bad_signature"


def test_one_flipped_byte_in_the_signature_is_blocked(tmp_path):
    signature = bytearray(base64.b64decode(DATA["licences"]["good"]["signature"]))
    signature[10] ^= 0x01
    status = license_verify.check_license(
        path=_write(tmp_path, signature=base64.b64encode(bytes(signature)).decode()),
        now=NOW, public_key=PUBLIC, state_file=str(tmp_path / "state.txt"),
        cache_file=str(tmp_path / "cache.json"), use_cache=False,
    )
    assert not status.ok and status.reason == "bad_signature"


def test_one_flipped_byte_in_the_payload_text_is_blocked(tmp_path):
    text = json.dumps(_document("good"), ensure_ascii=False, indent=2)
    assert "2027-12-31" in text
    status = license_verify.check_license(
        path=_write(tmp_path, text=text.replace("2027-12-31", "2027-12-30")),
        now=NOW, public_key=PUBLIC, state_file=str(tmp_path / "state.txt"),
        cache_file=str(tmp_path / "cache.json"), use_cache=False,
    )
    assert not status.ok and status.reason == "bad_signature"


def test_a_licence_signed_by_another_key_is_blocked(tmp_path):
    status = _check(tmp_path, which="other_key")
    assert not status.ok and status.reason == "bad_signature"


def test_a_licence_bound_to_another_machine_is_blocked(tmp_path):
    status = _check(tmp_path, which="bound", machine="MACHINE-B")
    assert not status.ok and status.reason == "wrong_machine"


def test_a_bound_licence_with_no_local_machine_id_is_blocked(tmp_path):
    status = _check(tmp_path, which="bound", machine="")
    assert not status.ok and status.reason == "wrong_machine"


def test_a_build_without_a_public_key_is_blocked(tmp_path):
    status = license_verify.check_license(
        path=_write(tmp_path), now=NOW, public_key=None,
        state_file=str(tmp_path / "state.txt"), cache_file=str(tmp_path / "cache.json"),
        use_cache=False,
    )
    assert not status.ok and status.reason == "no_key"


def test_load_public_key_returns_none_when_unset(monkeypatch):
    import license_public_key

    monkeypatch.setattr(license_public_key, "PUBLIC_KEY_HEX", "", raising=False)
    assert license_verify.load_public_key() is None


def test_load_public_key_reads_the_shipped_key(monkeypatch):
    import license_public_key

    monkeypatch.setattr(license_public_key, "PUBLIC_KEY_HEX", PUBLIC.hex().upper(), raising=False)
    assert license_verify.load_public_key() == PUBLIC


# --------------------------------------------------------------------------
# الساعة وملف الحالة
# --------------------------------------------------------------------------
def test_a_clock_rollback_beyond_the_tolerance_is_blocked(tmp_path):
    (tmp_path / "state.txt").write_text("2026-12-14", encoding="utf-8")
    status = _check(tmp_path, now=NOW - datetime.timedelta(days=10))
    assert not status.ok and status.reason == "clock_rollback"


def test_a_small_clock_difference_is_ignored(tmp_path):
    (tmp_path / "state.txt").write_text("2026-12-14", encoding="utf-8")
    status = _check(tmp_path, now=NOW - datetime.timedelta(days=2))
    assert status.ok, status


def test_a_corrupt_state_file_does_not_block_a_valid_licence(tmp_path):
    (tmp_path / "state.txt").write_text("مش تاريخ", encoding="utf-8")
    assert _check(tmp_path).ok


def test_the_state_file_advances_after_a_successful_check(tmp_path):
    _check(tmp_path)
    data = json.loads((tmp_path / "state.txt").read_text(encoding="utf-8"))
    assert data["highest_seen"] == "2026-12-14"
    assert data["last_verified"].startswith("2026-12-14T12:00")


def test_an_old_state_file_with_a_plain_date_still_works(tmp_path):
    (tmp_path / "state.txt").write_text("2026-12-14", encoding="utf-8")
    assert _check(tmp_path).ok


def test_an_unwritable_state_path_does_not_block(tmp_path):
    blocker = tmp_path / "blocker"
    blocker.write_text("x", encoding="utf-8")
    status = license_verify.check_license(
        path=_write(tmp_path), now=NOW, public_key=PUBLIC,
        state_file=str(blocker / "state.txt"), cache_file=str(tmp_path / "cache.json"),
        use_cache=False,
    )
    assert status.ok, status


# --------------------------------------------------------------------------
# الشير: الحالات اللي اتطلبت صريحة
# --------------------------------------------------------------------------
def _good_with_cache(tmp_path):
    assert _check(tmp_path, use_cache=True).ok
    assert (tmp_path / "cache.json").is_file()
    return str(tmp_path / "gone.json")


def test_share_unreachable_with_a_cached_licence_opens(tmp_path):
    missing = _good_with_cache(tmp_path)
    status = license_verify.check_license(
        path=missing, now=NOW, public_key=PUBLIC, state_file=str(tmp_path / "state.txt"),
        cache_file=str(tmp_path / "cache.json"), use_cache=True,
    )
    assert status.ok, status
    assert status.reason == "ok_cached"
    assert status.source == "cache"
    assert status.expires_text == "2027-12-31"


def test_share_unreachable_without_a_cache_is_blocked(tmp_path):
    status = license_verify.check_license(
        path=str(tmp_path / "nofolder" / "fgs_license.json"), now=NOW, public_key=PUBLIC,
        state_file=str(tmp_path / "state.txt"), cache_file=str(tmp_path / "cache.json"),
        use_cache=True,
    )
    assert not status.ok and status.reason == "unreachable"


def test_a_missing_file_with_a_cached_licence_opens(tmp_path):
    missing = _good_with_cache(tmp_path)
    status = license_verify.check_license(
        path=missing, now=NOW, public_key=PUBLIC, state_file=str(tmp_path / "state.txt"),
        cache_file=str(tmp_path / "cache.json"), use_cache=True,
    )
    assert status.ok and status.reason == "ok_cached"


def test_a_missing_file_with_an_expired_cache_is_blocked(tmp_path):
    _good_with_cache(tmp_path)
    later = datetime.datetime(2028, 6, 1, tzinfo=UTC)
    status = license_verify.check_license(
        path=str(tmp_path / "gone.json"), now=later, public_key=PUBLIC,
        state_file=str(tmp_path / "state.txt"), cache_file=str(tmp_path / "cache.json"),
        use_cache=True,
    )
    assert not status.ok


def test_a_readable_but_expired_licence_does_not_fall_back_to_the_cache(tmp_path):
    _good_with_cache(tmp_path)
    later = datetime.datetime(2028, 6, 1, tzinfo=UTC)
    status = license_verify.check_license(
        path=_write(tmp_path), now=later, public_key=PUBLIC,
        state_file=str(tmp_path / "state.txt"), cache_file=str(tmp_path / "cache.json"),
        use_cache=True,
    )
    assert not status.ok and status.reason == "expired"


def test_a_tampered_cache_is_not_used(tmp_path):
    _good_with_cache(tmp_path)
    cache = json.loads((tmp_path / "cache.json").read_text(encoding="utf-8"))
    cache["payload"]["expires"] = "2099-12-31"
    (tmp_path / "cache.json").write_text(json.dumps(cache), encoding="utf-8")
    status = license_verify.check_license(
        path=str(tmp_path / "gone.json"), now=NOW, public_key=PUBLIC,
        state_file=str(tmp_path / "state.txt"), cache_file=str(tmp_path / "cache.json"),
        use_cache=True,
    )
    assert not status.ok and status.reason == "missing"


def test_the_offline_grace_is_72_hours():
    assert license_verify.OFFLINE_GRACE == datetime.timedelta(hours=72)


def test_a_cached_licence_inside_the_grace_window_opens(tmp_path):
    assert _check(tmp_path, use_cache=True, now=NOW - datetime.timedelta(hours=71)).ok
    status = license_verify.check_license(
        path=str(tmp_path / "gone.json"), now=NOW, public_key=PUBLIC,
        state_file=str(tmp_path / "state.txt"), cache_file=str(tmp_path / "cache.json"),
        use_cache=True,
    )
    assert status.ok and status.reason == "ok_cached", status


def test_a_cached_licence_older_than_the_grace_window_is_blocked(tmp_path):
    assert _check(tmp_path, use_cache=True, now=NOW - datetime.timedelta(hours=73)).ok
    status = license_verify.check_license(
        path=str(tmp_path / "gone.json"), now=NOW, public_key=PUBLIC,
        state_file=str(tmp_path / "state.txt"), cache_file=str(tmp_path / "cache.json"),
        use_cache=True,
    )
    assert not status.ok and status.reason == "grace_expired"


def test_a_cache_without_a_verification_time_is_blocked(tmp_path):
    _good_with_cache(tmp_path)
    cache = json.loads((tmp_path / "cache.json").read_text(encoding="utf-8"))
    cache.pop("verified_at", None)
    (tmp_path / "cache.json").write_text(json.dumps(cache), encoding="utf-8")
    (tmp_path / "state.txt").unlink()
    status = license_verify.check_license(
        path=str(tmp_path / "gone.json"), now=NOW, public_key=PUBLIC,
        state_file=str(tmp_path / "state.txt"), cache_file=str(tmp_path / "cache.json"),
        use_cache=True,
    )
    assert not status.ok and status.reason == "grace_expired"


def test_editing_the_cache_timestamp_forward_does_not_extend_the_grace(tmp_path):
    old = NOW - datetime.timedelta(hours=73)
    assert _check(tmp_path, use_cache=True, now=old).ok
    cache = json.loads((tmp_path / "cache.json").read_text(encoding="utf-8"))
    cache["verified_at"] = NOW.isoformat()
    (tmp_path / "cache.json").write_text(json.dumps(cache), encoding="utf-8")
    status = license_verify.check_license(
        path=str(tmp_path / "gone.json"), now=NOW, public_key=PUBLIC,
        state_file=str(tmp_path / "state.txt"), cache_file=str(tmp_path / "cache.json"),
        use_cache=True,
    )
    assert not status.ok and status.reason == "grace_expired"


def test_a_slow_share_gives_up_after_the_timeout(tmp_path, monkeypatch):
    def slow(path):
        time.sleep(1.0)
        return "ok", "{}"

    monkeypatch.setattr(license_verify, "_read_text", slow)
    started = time.perf_counter()
    status = license_verify.check_license(
        path=str(tmp_path / "share" / "fgs_license.json"), now=NOW, public_key=PUBLIC,
        state_file=str(tmp_path / "state.txt"), cache_file=str(tmp_path / "cache.json"),
        use_cache=True, timeout=0.1,
    )
    elapsed = time.perf_counter() - started
    assert not status.ok and status.reason == "unreachable"
    assert elapsed < 0.6, f"الانتظار طال: {elapsed:.2f}s"


# --------------------------------------------------------------------------
# مكان الملف: جنب الكونفج المشترك
# --------------------------------------------------------------------------
def test_the_licence_lives_next_to_the_shared_config(monkeypatch, tmp_path):
    import config_store

    share = str(tmp_path / "share" / "config.json")
    monkeypatch.setattr(config_store, "read_config_location", lambda *a, **k: (share, None))
    monkeypatch.delenv(license_verify.ENV_LICENSE_PATH, raising=False)
    assert license_verify.license_path() == str(tmp_path / "share" / license_verify.LICENSE_FILE_NAME)


def test_the_env_var_wins_over_the_share(monkeypatch, tmp_path):
    import config_store

    monkeypatch.setattr(config_store, "read_config_location",
                        lambda *a, **k: (str(tmp_path / "share" / "config.json"), None))
    override = str(tmp_path / "elsewhere" / "lic.json")
    monkeypatch.setenv(license_verify.ENV_LICENSE_PATH, override)
    assert license_verify.license_path() == str(pathlib.Path(override).resolve())


def test_without_a_share_the_licence_sits_beside_the_program(monkeypatch, tmp_path):
    import config_store

    monkeypatch.setattr(config_store, "read_config_location", lambda *a, **k: (None, None))
    monkeypatch.delenv(license_verify.ENV_LICENSE_PATH, raising=False)
    assert license_verify.license_path() == str(
        pathlib.Path(license_verify.install_dir()) / license_verify.LICENSE_FILE_NAME
    )


# --------------------------------------------------------------------------
# التوقيع نفسه (Ed25519) — متجهات RFC 8032 الرسمية
# --------------------------------------------------------------------------
RFC_VECTORS = [
    ("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60",
     "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a", "",
     "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b"),
    ("4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb",
     "3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c", "72",
     "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00"),
    ("c5aa8df43f9f837bedb7442f31dcb7b166d38535076f094b85ce3a2e0b4458f7",
     "fc51cd8e6218a1a38da47ed00230f0580816ed13ba3303ac5deb911548908025", "af82",
     "6291d657deec24024827e69c3abe01a30ce548a284743a445e3680d7db5ac3ac18ff9b538d16f290ae67f760984dc6594a7c15e9716ed28dc027beceea1ec40a"),
]


@pytest.mark.parametrize("seed_hex,public_hex,message_hex,signature_hex", RFC_VECTORS)
def test_ed25519_matches_the_rfc_vectors(seed_hex, public_hex, message_hex, signature_hex):
    seed = bytes.fromhex(seed_hex)
    message = bytes.fromhex(message_hex)
    assert license_verify.public_key_from_seed(seed).hex() == public_hex
    assert license_verify.sign_message(seed, message).hex() == signature_hex
    assert license_verify.verify_signature(
        message, bytes.fromhex(signature_hex), bytes.fromhex(public_hex)
    )


def test_a_reference_library_signature_is_accepted():
    """توقيع من مكتبة تانية (cryptography) لازم يعدّي من الفاحص بتاعنا."""
    pytest.importorskip("cryptography", reason="مكتبة مرجعية مش متاحة هنا")
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    key = Ed25519PrivateKey.generate()
    public = key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw, format=serialization.PublicFormat.Raw
    )
    message = "ترخيص اختبار".encode("utf-8")
    signature = key.sign(message)
    assert license_verify.verify_signature(message, signature, public)
    assert not license_verify.verify_signature(message + b"!", signature, public)


def test_the_verifier_rejects_garbage_signatures():
    assert not license_verify.verify_signature(b"", b"", PUBLIC)
    assert not license_verify.verify_signature(b"", b"\x00" * 64, PUBLIC)
    assert not license_verify.verify_signature(b"", b"\xff" * 64, b"\xff" * 32)


# --------------------------------------------------------------------------
# خصائص الموديول
# --------------------------------------------------------------------------
def test_the_licence_check_never_touches_the_network_or_a_database():
    source = pathlib.Path(license_verify.__file__).read_text(encoding="utf-8")
    for forbidden in ("urllib", "socket", "http.client", "requests", "pyodbc", "sqlalchemy"):
        assert forbidden not in source, f"{forbidden} في موديول الترخيص"


def test_the_check_is_fast_enough_for_startup(tmp_path):
    path = _write(tmp_path)
    started = time.perf_counter()
    for _ in range(10):
        license_verify.check_license(
            path=path, now=NOW, public_key=PUBLIC, state_file=str(tmp_path / "state.txt"),
            cache_file=str(tmp_path / "cache.json"), use_cache=False,
        )
    average = (time.perf_counter() - started) / 10
    assert average < 0.1, f"فحص الترخيص بطيء: {average * 1000:.1f} ms"
