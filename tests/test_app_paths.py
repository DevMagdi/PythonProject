# -*- coding: utf-8 -*-
"""اختبارات مسارات الملفات — كل كتابة في مساحة المستخدم، مش مجلد التثبيت."""
import os

import app_paths


class TestUserDataDir:
    def test_uses_localappdata(self, tmp_path, monkeypatch):
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
        monkeypatch.delenv(app_paths.ENV_USER_DATA_DIR, raising=False)
        result = app_paths.user_data_dir()
        assert result == str(tmp_path / app_paths.APP_DIR_NAME)
        assert os.path.isdir(result)

    def test_explicit_override_wins(self, tmp_path, monkeypatch):
        monkeypatch.setenv(app_paths.ENV_USER_DATA_DIR, str(tmp_path / "custom"))
        assert app_paths.user_data_dir() == str(tmp_path / "custom")

    def test_falls_back_when_localappdata_is_unusable(self, tmp_path, monkeypatch):
        # مسار مستحيل الإنشاء (ملف موجود مكان المجلد)
        blocker = tmp_path / "blocked"
        blocker.write_text("x", encoding="utf-8")
        monkeypatch.setenv("LOCALAPPDATA", str(blocker))
        monkeypatch.delenv(app_paths.ENV_USER_DATA_DIR, raising=False)
        monkeypatch.setenv("HOME", str(tmp_path / "home"))
        result = app_paths.user_data_dir()
        assert os.path.isdir(result)
        assert not result.startswith(str(blocker))

    def test_is_per_user(self, tmp_path, monkeypatch):
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
        monkeypatch.setenv(app_paths.ENV_USER_DATA_DIR, str(tmp_path / "u1"))
        first = app_paths.user_data_dir()
        monkeypatch.setenv(app_paths.ENV_USER_DATA_DIR, str(tmp_path / "u2"))
        second = app_paths.user_data_dir()
        assert first != second


class TestInstallDir:
    def test_override(self, tmp_path, monkeypatch):
        monkeypatch.setenv(app_paths.ENV_INSTALL_DIR, str(tmp_path / "app"))
        assert app_paths.install_dir() == str(tmp_path / "app")

    def test_dev_mode_is_project_root(self, monkeypatch):
        monkeypatch.delenv(app_paths.ENV_INSTALL_DIR, raising=False)
        assert app_paths.install_dir() == os.path.dirname(os.path.abspath(app_paths.__file__))


class TestWritableTargets:
    def test_every_write_target_is_under_user_data(self, tmp_path, monkeypatch):
        monkeypatch.setenv(app_paths.ENV_USER_DATA_DIR, str(tmp_path))
        root = app_paths.user_data_dir()
        targets = [
            app_paths.user_settings_path(),
            app_paths.user_log_file("FIB_ETL_logs"),
            app_paths.crash_log_path(),
            app_paths.step_log_dir(),
            app_paths.user_temp_dir(),
            app_paths.user_export_dir(),
        ]
        for target in targets:
            assert os.path.abspath(target).startswith(os.path.abspath(root)), target

    def test_install_dir_is_never_a_write_target(self, tmp_path, monkeypatch):
        monkeypatch.setenv(app_paths.ENV_USER_DATA_DIR, str(tmp_path / "user"))
        monkeypatch.setenv(app_paths.ENV_INSTALL_DIR, str(tmp_path / "install"))
        os.makedirs(str(tmp_path / "install"), exist_ok=True)
        for target in (app_paths.user_settings_path(), app_paths.crash_log_path(),
                       app_paths.step_log_dir(), app_paths.user_export_dir()):
            assert not os.path.abspath(target).startswith(str(tmp_path / "install"))

    def test_safe_name_strips_separators(self):
        assert app_paths.safe_name(r"DOMAIN\mo:migo*") == "DOMAIN_mo_migo"
        assert app_paths.safe_name("") == "user"

    def test_is_writable(self, tmp_path):
        assert app_paths.is_writable(str(tmp_path)) is True
        assert app_paths.is_writable(str(tmp_path / "missing")) is False
