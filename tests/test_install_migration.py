# -*- coding: utf-8 -*-
"""اختبارات الترقية من النسخة القديمة: قراءة فقط، نقل الإعدادات، ورجوع آمن."""
import json
import os

import config_store
import install_migration


def write_json(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


LEGACY_CONFIG = {
    "database": {"server": "OLD-SQL", "db_name": "FIBTest", "user": "fgs", "password": "CHANGEME_TEST_PW"},
    "app_settings": {"root_folder": r"\\oldserver\data"},
    "license_info": {"key": "OLD-KEY"},
}


def make_legacy(tmp_path, name="FGS_Smart_ETL_Old"):
    legacy = tmp_path / name
    legacy.mkdir(parents=True)
    write_json(legacy / "config.json", LEGACY_CONFIG)
    (legacy / "FGS_Smart_ETL.exe").write_bytes(b"MZ")
    return legacy


def make_new_install(tmp_path):
    new = tmp_path / "install"
    new.mkdir()
    return new


class TestDiscovery:
    def test_finds_legacy_folder(self, tmp_path, monkeypatch):
        legacy = make_legacy(tmp_path)
        new = make_new_install(tmp_path)
        monkeypatch.setenv("FGS_LEGACY_DIR", str(legacy))
        found = install_migration.find_legacy_installs(install_directory=str(new), include_parent=False)
        assert [item.path for item in found] == [str(legacy)]
        assert found[0].has_config
        assert found[0].database["server"] == "OLD-SQL"

    def test_ignores_unrelated_folder(self, tmp_path, monkeypatch):
        unrelated = tmp_path / "photos"
        unrelated.mkdir()
        new = make_new_install(tmp_path)
        monkeypatch.delenv("FGS_LEGACY_DIR", raising=False)
        found = install_migration.find_legacy_installs(
            extra_dirs=[str(unrelated)], install_directory=str(new), include_parent=False)
        assert found == []

    def test_sibling_folder_is_scanned(self, tmp_path, monkeypatch):
        legacy = make_legacy(tmp_path)
        new = make_new_install(tmp_path)
        monkeypatch.delenv("FGS_LEGACY_DIR", raising=False)
        found = install_migration.find_legacy_installs(install_directory=str(new), include_parent=True)
        assert str(legacy) in [item.path for item in found]

    def test_legacy_config_beside_new_install(self, tmp_path, monkeypatch):
        new = make_new_install(tmp_path)
        write_json(new / "config.json", LEGACY_CONFIG)
        monkeypatch.delenv("FGS_LEGACY_DIR", raising=False)
        found = install_migration.find_legacy_installs(install_directory=str(new), include_parent=False)
        assert [item.path for item in found] == [str(new)]


class TestPlan:
    def test_plan_moves_database_and_license(self, tmp_path):
        legacy = make_legacy(tmp_path)
        install = install_migration.inspect_folder(str(legacy))
        plan = install_migration.build_migration_plan(legacy=install, shared_data={}, user_data={})
        assert plan["shared_writes"]["database.server"] == "OLD-SQL"
        assert plan["shared_writes"]["database.db_name"] == "FIBTest"
        assert plan["shared_writes"]["license_info.key"] == "OLD-KEY"
        assert plan["user_writes"]["root_folder"] == r"\\oldserver\data"
        assert "audit_log" in plan["shared_data"]
        assert any("FIB_ETL_logs" in item for item in plan["not_read_by_new"])

    def test_existing_shared_values_are_kept_unless_overwrite(self, tmp_path):
        legacy = make_legacy(tmp_path)
        install = install_migration.inspect_folder(str(legacy))
        shared = {"database": {"server": "NEW-SQL", "db_name": "FIBTest"}}
        plan = install_migration.build_migration_plan(install, shared_data=dict(shared), user_data={})
        assert "database.server" not in plan["shared_writes"]
        assert any("database.server" in item for item in plan["shared_kept"])
        assert plan["shared_data"]["database"]["server"] == "NEW-SQL"

        plan2 = install_migration.build_migration_plan(
            install, shared_data=dict(shared), user_data={}, overwrite=True)
        assert plan2["shared_writes"]["database.server"] == "OLD-SQL"

    def test_user_folder_is_not_overwritten(self, tmp_path):
        legacy = make_legacy(tmp_path)
        install = install_migration.inspect_folder(str(legacy))
        plan = install_migration.build_migration_plan(
            install, shared_data={}, user_data={"root_folder": r"\\mine"})
        assert "root_folder" not in plan["user_writes"]


class TestApply:
    def test_writes_shared_config_pointer_and_leaves_legacy_alone(self, tmp_path, monkeypatch):
        legacy = make_legacy(tmp_path)
        new = make_new_install(tmp_path)
        monkeypatch.setenv("FGS_USER_DATA_DIR", str(tmp_path / "user"))
        before = (legacy / "config.json").read_text(encoding="utf-8")

        install = install_migration.inspect_folder(str(legacy))
        shared_path = tmp_path / "share" / "config.json"
        plan = install_migration.build_migration_plan(install, shared_data={}, user_data={})
        report = install_migration.apply_migration(
            plan, str(shared_path), install_directory=str(new))

        assert report["ok"], report
        written = json.loads(shared_path.read_text(encoding="utf-8"))
        assert written["database"]["server"] == "OLD-SQL"
        assert written["license_info"]["key"] == "OLD-KEY"
        assert "audit_log" in written

        pointer = json.loads((new / config_store.LOCATION_FILENAME).read_text(encoding="utf-8"))
        assert pointer["shared_config_path"] == str(shared_path)

        # التثبيت القديم ما اتلمسش
        assert (legacy / "config.json").read_text(encoding="utf-8") == before
        assert (legacy / "FGS_Smart_ETL.exe").exists()

        # إعدادات المستخدم اتكتبت في مساحة المستخدم
        user_settings = json.loads((tmp_path / "user" / "user_settings.json").read_text(encoding="utf-8"))
        assert user_settings["root_folder"] == r"\\oldserver\data"

    def test_dry_run_writes_nothing(self, tmp_path, monkeypatch):
        legacy = make_legacy(tmp_path)
        new = make_new_install(tmp_path)
        monkeypatch.setenv("FGS_USER_DATA_DIR", str(tmp_path / "user"))
        install = install_migration.inspect_folder(str(legacy))
        plan = install_migration.build_migration_plan(install, shared_data={}, user_data={})
        shared_path = tmp_path / "share" / "config.json"
        report = install_migration.apply_migration(
            plan, str(shared_path), install_directory=str(new), dry_run=True)
        assert report["dry_run"] is True
        assert not shared_path.exists()
        assert not (new / config_store.LOCATION_FILENAME).exists()

    def test_missing_shared_path_is_reported(self, tmp_path):
        legacy = make_legacy(tmp_path)
        install = install_migration.inspect_folder(str(legacy))
        plan = install_migration.build_migration_plan(install, shared_data={}, user_data={})
        report = install_migration.apply_migration(plan, None)
        assert report["ok"] is False
        assert "مسار" in report["steps"][0]["message"]

    def test_report_file_is_written(self, tmp_path, monkeypatch):
        legacy = make_legacy(tmp_path)
        new = make_new_install(tmp_path)
        monkeypatch.setenv("FGS_USER_DATA_DIR", str(tmp_path / "user"))
        install = install_migration.inspect_folder(str(legacy))
        plan = install_migration.build_migration_plan(install, shared_data={}, user_data={})
        report = install_migration.apply_migration(plan, str(tmp_path / "share" / "config.json"),
                                                   install_directory=str(new))
        paths = install_migration.write_report(report, install_directory=str(new))
        assert paths
        assert all(os.path.exists(path) for path in paths)


class TestRollback:
    def test_restores_backup_and_removes_pointer(self, tmp_path, monkeypatch):
        new = make_new_install(tmp_path)
        monkeypatch.setenv("FGS_USER_DATA_DIR", str(tmp_path / "user"))
        shared_path = tmp_path / "share" / "config.json"
        write_json(shared_path, {"database": {"server": "CURRENT"}})
        backup = tmp_path / "share" / "config.json.bak_20260101_000000"
        write_json(backup, {"database": {"server": "PREVIOUS"}})
        write_json(new / config_store.LOCATION_FILENAME, {"shared_config_path": str(shared_path)})

        result = install_migration.rollback(str(shared_path), str(backup), install_directory=str(new))
        assert result["ok"], result
        assert json.loads(shared_path.read_text(encoding="utf-8"))["database"]["server"] == "PREVIOUS"
        assert not (new / config_store.LOCATION_FILENAME).exists()
        assert any("النسخة القديمة" in step for step in result["steps"])
