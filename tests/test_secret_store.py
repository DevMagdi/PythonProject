# -*- coding: utf-8 -*-
"""
اختبارات secret_store — تشفير باسورد قاعدة البيانات بـ Windows DPAPI.

الاختبارات بتشتغل على لينكس كمان: كل اللي محتاج ويندوز بيتخطى، والباقي
(الشكل، الترتيب، رفض الرجوع لنص صريح) بيتأكد في كل بيئة.
"""
import base64
import os
import sys

import pytest

import config_store
import secret_store


windows_only = pytest.mark.skipif(
    not secret_store.is_available(),
    reason="Windows DPAPI مش متاح على الجهاز ده",
)


class TestTokenShape:
    def test_plain_text_is_not_a_token(self):
        assert secret_store.is_protected("hunter2") is False
        assert secret_store.is_protected("") is False
        assert secret_store.is_protected(None) is False

    def test_a_token_is_recognised(self):
        assert secret_store.is_protected("dpapi:machine:YWJj") is True
        assert secret_store.is_protected("  dpapi:user:YWJj  ") is True

    def test_parse_token_returns_scope_and_bytes(self):
        scope, raw = secret_store.parse_token("dpapi:machine:" + base64.b64encode(b"secret").decode())
        assert scope == secret_store.SCOPE_MACHINE
        assert raw == b"secret"

    @pytest.mark.parametrize("value", [
        "dpapi:",
        "dpapi:machine",
        "dpapi:machine:",
        "dpapi:banana:YWJj",
        "dpapi:machine:not base64!!",
        "hunter2",
        "",
    ])
    def test_broken_tokens_are_rejected_clearly(self, value):
        with pytest.raises(secret_store.SecretError):
            secret_store.parse_token(value)

    def test_an_empty_payload_is_rejected(self):
        with pytest.raises(secret_store.SecretError):
            secret_store.parse_token("dpapi:machine:" + base64.b64encode(b"").decode())


class TestResolve:
    def test_plain_text_is_returned_and_flagged(self, tmp_path):
        result = secret_store.resolve("hunter2", machine_file=str(tmp_path / "none.dat"))
        assert result.password == "hunter2"
        assert result.is_plaintext is True
        assert result.source == "config-plaintext"
        assert result.error is None

    def test_nothing_configured(self, tmp_path):
        result = secret_store.resolve("", machine_file=str(tmp_path / "none.dat"))
        assert result.password == ""
        assert result.source == "none"
        assert result.error is None

    def test_a_dpapi_value_that_cannot_be_read_never_falls_back_to_plain_text(self, tmp_path):
        """
        القاعدة الأهم: القيمة متشفّرة ومش مقروءة → مفيش باسورد ورسالة واضحة.

        ممنوع نرجّع النص المشفّر نفسه ولا نحاول نستخدمه.
        """
        token = "dpapi:machine:" + base64.b64encode(b"not really encrypted").decode()
        result = secret_store.resolve(token, machine_file=str(tmp_path / "none.dat"))
        assert result.password == ""
        assert result.error
        assert result.is_plaintext is False
        assert result.ok is False

    def test_a_machine_secret_wins_over_the_config_value(self, tmp_path):
        secret_file = tmp_path / "db_secret.dat"
        secret_file.write_text("dpapi:machine:" + base64.b64encode(b"x").decode(), encoding="utf-8")
        result = secret_store.resolve("config-value", machine_file=str(secret_file))
        # الملف موجود، والقيمة فيه مش قابلة للفك على الجهاز ده → خطأ، مش رجوع للنص
        assert result.source == "machine-file"
        assert result.error
        assert result.password == ""

    def test_a_machine_file_with_a_plain_password_is_an_error(self, tmp_path):
        secret_file = tmp_path / "db_secret.dat"
        secret_file.write_text("hunter2", encoding="utf-8")
        result = secret_store.resolve("", machine_file=str(secret_file))
        assert result.password == ""
        assert "مش باسورد مشفّر" in result.error

    def test_resolve_never_raises(self, tmp_path):
        """أي مدخل — حتى التالف — بيرجع نتيجة، مش استثناء."""
        for value in (None, "", " ", "dpapi:", "dpapi:machine:!!!", "plain"):
            result = secret_store.resolve(value, machine_file=str(tmp_path / "none.dat"))
            assert isinstance(result, secret_store.ResolvedSecret)


class TestUnavailableDpapi:
    def test_protect_fails_with_a_clear_message_when_dpapi_is_missing(self):
        if secret_store.is_available():
            pytest.skip("DPAPI متاح — الاختبار ده للحالة اللي مش متاح فيها")
        with pytest.raises(secret_store.SecretError) as error:
            secret_store.protect("hunter2")
        assert "DPAPI" in str(error.value)

    def test_protect_refuses_an_empty_secret(self):
        with pytest.raises(secret_store.SecretError):
            secret_store.protect("")

    def test_protect_refuses_an_unknown_scope(self):
        with pytest.raises(secret_store.SecretError):
            secret_store.protect("hunter2", scope="banana")

    def test_protect_refuses_an_absurdly_long_secret(self):
        with pytest.raises(secret_store.SecretError):
            secret_store.protect("x" * (secret_store.MAX_SECRET_LENGTH + 1))


class TestMachineSecretFile:
    def test_missing_file_is_not_an_error(self, tmp_path):
        password, error = secret_store.read_machine_secret(str(tmp_path / "none.dat"))
        assert password == ""
        assert error is None

    def test_empty_file_is_not_an_error(self, tmp_path):
        target = tmp_path / "db_secret.dat"
        target.write_text("", encoding="utf-8")
        password, error = secret_store.read_machine_secret(str(target))
        assert password == ""
        assert error is None

    def test_the_path_is_under_programdata_on_windows(self):
        if os.name != "nt":
            pytest.skip("مسار PROGRAMDATA على ويندوز بس")
        assert secret_store.machine_secret_path().startswith(
            os.environ.get("PROGRAMDATA", "C:\\ProgramData")
        )

    def test_the_path_always_ends_with_the_secret_file_name(self):
        assert secret_store.machine_secret_path().endswith(secret_store.SECRET_FILE_NAME)


@windows_only
class TestRoundTripOnWindows:
    def test_machine_scope_round_trip(self):
        token = secret_store.protect("Xy9!pass", scope=secret_store.SCOPE_MACHINE)
        assert token.startswith("dpapi:machine:")
        assert secret_store.unprotect(token) == "Xy9!pass"

    def test_user_scope_round_trip(self):
        token = secret_store.protect("Xy9!pass", scope=secret_store.SCOPE_USER)
        assert token.startswith("dpapi:user:")
        assert secret_store.unprotect(token) == "Xy9!pass"

    def test_two_encryptions_of_the_same_secret_differ(self):
        """DPAPI بيحط salt — نفس الباسورد مش بيطلع نفس التوكن."""
        first = secret_store.protect("Xy9!pass")
        second = secret_store.protect("Xy9!pass")
        assert first != second
        assert secret_store.unprotect(first) == secret_store.unprotect(second) == "Xy9!pass"

    def test_write_then_read_the_machine_file(self, tmp_path):
        target = tmp_path / "db_secret.dat"
        secret_store.write_machine_secret("Xy9!pass", path=str(target))
        on_disk = target.read_text(encoding="utf-8")
        assert "Xy9!pass" not in on_disk          # مفيش نص صريح في الملف
        assert on_disk.strip().startswith("dpapi:")
        assert secret_store.read_machine_secret(str(target)) == ("Xy9!pass", None)

    def test_a_tampered_file_is_reported_not_used(self, tmp_path):
        target = tmp_path / "db_secret.dat"
        secret_store.write_machine_secret("Xy9!pass", path=str(target))
        token = target.read_text(encoding="utf-8").strip()
        broken = token[:-6] + "AAAAAA"
        target.write_text(broken, encoding="utf-8")
        password, error = secret_store.read_machine_secret(str(target))
        assert password == ""
        assert error


class TestConfigStoreIntegration:
    """config_store.SharedConfig — الباسورد بيمر على secret_store."""

    def _shared(self, password, tmp_path, monkeypatch):
        monkeypatch.setattr(secret_store, "machine_secret_path",
                            lambda: str(tmp_path / "no_local_secret.dat"))
        data = {"database": {"server": "srv", "db_name": "db", "user": "u",
                             "password": password}}
        source = config_store.ConfigSource("shared", path="x")
        return config_store.SharedConfig(data, source)

    def test_plain_text_password_is_returned_and_flagged(self, tmp_path, monkeypatch):
        shared = self._shared("hunter2", tmp_path, monkeypatch)
        assert shared.database["password"] == "hunter2"
        assert shared.password_is_plaintext is True
        assert shared.password_error is None

    def test_an_unreadable_encrypted_password_yields_no_password_and_an_error(
            self, tmp_path, monkeypatch):
        token = "dpapi:machine:" + base64.b64encode(b"nope").decode()
        shared = self._shared(token, tmp_path, monkeypatch)
        assert shared.database["password"] == ""
        assert shared.password_error
        assert shared.password_is_plaintext is False
        # القيمة المشفّرة نفسها مابتتسرّبش كأنها باسورد
        assert shared.database["password"] != token

    def test_the_password_state_is_computed_once(self, tmp_path, monkeypatch):
        shared = self._shared("hunter2", tmp_path, monkeypatch)
        calls = []
        original = secret_store.resolve

        def counting(*args, **kwargs):
            calls.append(1)
            return original(*args, **kwargs)

        monkeypatch.setattr(secret_store, "resolve", counting)
        shared.database
        shared.database
        shared.password_error
        assert len(calls) == 1

    def test_other_fields_are_unaffected(self, tmp_path, monkeypatch):
        shared = self._shared("hunter2", tmp_path, monkeypatch)
        assert shared.database["server"] == "srv"
        assert shared.database["db_name"] == "db"
        assert shared.database["user"] == "u"
