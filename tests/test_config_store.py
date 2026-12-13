# -*- coding: utf-8 -*-
"""اختبارات الكونفج المشترك: الـ share، البديل المحلي، وإعدادات المستخدم."""
import json
import os

import pytest

import app_paths
import config_store


def write_json(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


@pytest.fixture()
def install_dir(tmp_path, monkeypatch):
    directory = tmp_path / "install"
    directory.mkdir()
    monkeypatch.setenv(app_paths.ENV_INSTALL_DIR, str(directory))
    monkeypatch.delenv(app_paths.ENV_CONFIG_PATH, raising=False)
    monkeypatch.setenv(app_paths.ENV_USER_DATA_DIR, str(tmp_path / "user"))
    return directory


class TestConfigResolution:
    def test_shared_config_is_preferred(self, install_dir, tmp_path):
        share = tmp_path / "share" / "config.json"
        write_json(share, {"database": {"server": "SQL1", "db_name": "FIB"}})
        (install_dir / config_store.LOCATION_FILENAME).write_text(
            json.dumps({"shared_config_path": str(share)}), encoding="utf-8")

        config = config_store.SharedConfig.load(str(install_dir))
        assert config.source.kind == "shared"
        assert config.source.path == str(share)
        assert config.database["server"] == "SQL1"
        assert config.source.warnings == []

    def test_env_path_overrides_pointer(self, install_dir, tmp_path, monkeypatch):
        share = tmp_path / "share" / "config.json"
        write_json(share, {"database": {"server": "FROM_ENV"}})
        (install_dir / config_store.LOCATION_FILENAME).write_text(
            json.dumps({"shared_config_path": str(tmp_path / "wrong.json")}), encoding="utf-8")
        monkeypatch.setenv(app_paths.ENV_CONFIG_PATH, str(share))

        config = config_store.SharedConfig.load(str(install_dir))
        assert config.source.kind == "shared"
        assert config.database["server"] == "FROM_ENV"

    def test_unreachable_share_falls_back_with_clear_warning(self, install_dir, tmp_path):
        missing_share = tmp_path / "share" / "gone.json"
        (install_dir / config_store.LOCATION_FILENAME).write_text(
            json.dumps({"shared_config_path": str(missing_share)}), encoding="utf-8")
        write_json(install_dir / "config.json", {"database": {"server": "LOCAL_SQL"}})

        config = config_store.SharedConfig.load(str(install_dir))
        assert config.source.kind == "fallback"
        assert config.source.is_fallback is True
        assert config.database["server"] == "LOCAL_SQL"
        assert any(str(missing_share) in warning for warning in config.source.warnings)
        assert str(missing_share) in config.source.describe()
        assert "النسخة المحلية" in config.source.describe()

    def test_no_share_configured_uses_local_copy_with_warning(self, install_dir):
        write_json(install_dir / "config.json", {"database": {"server": "LOCAL"}})
        config = config_store.SharedConfig.load(str(install_dir))
        assert config.source.kind == "fallback"
        assert config.source.requested_share is None
        assert config.source.warnings

    def test_nothing_available_gives_actionable_error(self, install_dir):
        config = config_store.SharedConfig.load(str(install_dir))
        assert config.source.ok is False
        message = config.source.describe()
        assert "config.json" in message
        assert "أداة الترقية" in message

    def test_invalid_json_does_not_crash(self, install_dir):
        (install_dir / "config.json").write_text("{ not json", encoding="utf-8")
        config = config_store.SharedConfig.load(str(install_dir))
        assert config.source.ok is False
        assert "JSON" in config.source.describe()

    @pytest.mark.skipif(not hasattr(os, "geteuid"), reason="صلاحيات ملفات POSIX فقط")
    def test_unreadable_file_reports_permission_problem(self, install_dir):
        path = install_dir / "config.json"
        write_json(path, {"database": {"server": "X"}})
        os.chmod(path, 0o000)
        try:
            if os.geteuid() == 0:  # root بيقرا أي حاجة — الاختبار مش قابل للتطبيق
                pytest.skip("root can read anything")
            config = config_store.SharedConfig.load(str(install_dir))
            assert config.source.ok is False
            assert "صلاحية" in config.source.describe()
        finally:
            os.chmod(path, 0o600)

    def test_broken_pointer_file_is_reported_not_fatal(self, install_dir):
        (install_dir / config_store.LOCATION_FILENAME).write_text("{broken", encoding="utf-8")
        write_json(install_dir / "config.json", {"database": {"server": "LOCAL"}})
        config = config_store.SharedConfig.load(str(install_dir))
        assert config.source.kind == "fallback"
        assert any("مكان الكونفج" in warning for warning in config.source.warnings)

    def test_pointer_accepts_plain_text_path(self, install_dir, tmp_path):
        share = tmp_path / "share" / "config.json"
        write_json(share, {"database": {"server": "PLAIN"}})
        (install_dir / config_store.LOCATION_FILENAME).write_text(str(share) + "\n", encoding="utf-8")
        config = config_store.SharedConfig.load(str(install_dir))
        assert config.source.kind == "shared"
        assert config.database["server"] == "PLAIN"


class TestAuditSettings:
    def test_defaults_when_absent(self, install_dir):
        write_json(install_dir / "config.json", {"database": {}})
        config = config_store.SharedConfig.load(str(install_dir))
        audit = config.audit_settings
        assert audit["enabled"] is True
        assert audit["table_name"] == "FGS_APP_LOG"
        assert audit["retention_days"] == 30

    def test_bad_values_are_coerced(self, install_dir):
        write_json(install_dir / "config.json", {
            "database": {},
            "audit_log": {"retention_days": "abc", "queue_size": None, "table_name": ""},
        })
        audit = config_store.SharedConfig.load(str(install_dir)).audit_settings
        assert audit["retention_days"] == 30
        assert audit["queue_size"] == 2000
        assert audit["table_name"] == "FGS_APP_LOG"


class TestUserSettings:
    def test_atomic_save_and_reload(self, tmp_path):
        path = tmp_path / "user_settings.json"
        settings = config_store.UserSettings(path)
        ok, error = settings.update({"root_folder": r"\\fileserver\data"})
        assert ok and error is None
        assert not (tmp_path / "user_settings.json.tmp").exists()
        assert config_store.UserSettings.load(path).get("root_folder") == r"\\fileserver\data"

    def test_save_failure_returns_message(self, tmp_path):
        blocker = tmp_path / "blocked"
        blocker.write_text("x", encoding="utf-8")
        settings = config_store.UserSettings(str(blocker / "settings.json"))
        ok, error = settings.set("root_folder", "x")
        assert ok is False
        assert "تعذر" in error

    def test_corrupt_file_reports_load_error(self, tmp_path):
        path = tmp_path / "user_settings.json"
        path.write_text("{oops", encoding="utf-8")
        settings = config_store.UserSettings.load(path)
        assert settings.data == {}
        assert settings.load_error


class TestEffectiveSettings:
    def test_shared_license_wins_and_user_folder_overrides(self, install_dir):
        write_json(install_dir / "config.json", {
            "database": {"server": "S", "db_name": "D", "user": "u", "password": "p"},
            "app_settings": {"root_folder": "\\\\share\\default"},
            "license_info": {"key": "SHARED-KEY"},
        })
        shared = config_store.SharedConfig.load(str(install_dir))
        user = config_store.UserSettings(str(install_dir / "u.json"), {"root_folder": "\\\\mine", "license_key": "MY"})
        effective = config_store.effective_settings(shared, user)
        assert effective["database"]["server"] == "S"
        assert effective["root_folder"] == "\\\\mine"
        assert effective["license_key"] == "SHARED-KEY"
        assert effective["license_from_shared"] is True

    def test_user_license_used_when_shared_has_none(self, install_dir):
        write_json(install_dir / "config.json", {"database": {}})
        shared = config_store.SharedConfig.load(str(install_dir))
        user = config_store.UserSettings(str(install_dir / "u.json"), {"license_key": "MINE"})
        assert config_store.effective_settings(shared, user)["license_key"] == "MINE"

    def test_user_folder_falls_back_to_shared_default(self, install_dir):
        write_json(install_dir / "config.json", {"app_settings": {"root_folder": "\\\\share\\default"}})
        shared = config_store.SharedConfig.load(str(install_dir))
        effective = config_store.effective_settings(shared, config_store.UserSettings(str(install_dir / "u.json"), {}))
        assert effective["root_folder"] == "\\\\share\\default"


class TestSaveSharedConfig:
    def test_writes_with_backup(self, install_dir):
        path = install_dir / "config.json"
        write_json(path, {"database": {"server": "OLD"}})
        shared = config_store.SharedConfig.load(str(install_dir))
        ok, message, backup = config_store.save_shared_config(shared, {"database": {"server": "NEW"}})
        assert ok, message
        assert backup and os.path.exists(backup)
        assert json.loads(path.read_text(encoding="utf-8"))["database"]["server"] == "NEW"
        assert json.loads(open(backup, encoding="utf-8").read())["database"]["server"] == "OLD"

    @pytest.mark.skipif(not hasattr(os, "geteuid"), reason="صلاحيات ملفات POSIX فقط")
    def test_refuses_when_not_writable(self, install_dir):
        path = install_dir / "config.json"
        write_json(path, {"database": {"server": "OLD"}})
        os.chmod(path, 0o400)
        try:
            if os.geteuid() == 0:
                pytest.skip("root can write anything")
            shared = config_store.SharedConfig.load(str(install_dir))
            ok, message, backup = config_store.save_shared_config(shared, {"database": {}})
            assert ok is False
            assert "صلاحية" in message
            assert backup is None
        finally:
            os.chmod(path, 0o600)

    def test_refuses_without_path(self):
        shared = config_store.SharedConfig({}, config_store.ConfigSource("missing"))
        ok, message, _ = config_store.save_shared_config(shared, {})
        assert ok is False
        assert "مسار" in message
