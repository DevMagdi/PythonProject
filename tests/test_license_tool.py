# -*- coding: utf-8 -*-
"""
أداة الترخيص (tools/license.py) — المطوّر مايلمّش ملف بإيده أبداً.
"""
import datetime
import importlib.util
import json
import pathlib

import pytest

import license_verify

REPO_ROOT = pathlib.Path(__file__).parents[1]
TOOL_PATH = REPO_ROOT / "tools" / "license.py"
BUILD_PATH = REPO_ROOT / "build" / "build.py"


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def tool():
    return _load(TOOL_PATH, "fgs_license_tool")


@pytest.fixture(scope="module")
def build_script():
    return _load(BUILD_PATH, "fgs_build_script_for_license")


def _keypair(tool, tmp_path, name="private.json"):
    seed, public = tool.generate_keypair(str(tmp_path / name))
    return seed, public, str(tmp_path / name)


def test_keygen_writes_the_private_key_and_derives_the_public_one(tool, tmp_path):
    seed, public, path = _keypair(tool, tmp_path)
    document = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    assert document["format"] == tool.PRIVATE_KEY_FORMAT
    assert document["algorithm"] == "ed25519"
    assert bytes.fromhex(document["seed_hex"]) == seed
    assert bytes.fromhex(document["public_key_hex"]) == public
    assert license_verify.public_key_from_seed(seed) == public
    assert tool.key_id_for(public) == document["key_id"]


def test_keygen_refuses_to_put_the_private_key_inside_the_repo(tool):
    with pytest.raises(tool.LicenseToolError):
        tool.generate_keypair(str(REPO_ROOT / "license-private.json"))


def test_keygen_refuses_to_overwrite_an_existing_key(tool, tmp_path):
    _keypair(tool, tmp_path)
    with pytest.raises(tool.LicenseToolError):
        tool.generate_keypair(str(tmp_path / "private.json"))


def test_issue_produces_a_file_that_opens(tool, tmp_path):
    _seed, public, private = _keypair(tool, tmp_path)
    expires = (datetime.date.today() + datetime.timedelta(days=30)).isoformat()
    payload, path = tool.issue(_args(tool, private, tmp_path, expires=expires))
    status = license_verify.check_license(
        path=str(path), public_key=public, track_time=False, use_cache=False
    )
    assert status.ok, status
    assert status.client == "بنك اختبار"
    assert status.client_id == "FIB-CAIRO"
    assert status.license_id == payload["license_id"]
    assert status.expires_text == expires


def _args(tool, private, tmp_path, **overrides):
    values = {
        "private_key": private,
        "client": "بنك اختبار",
        "client_id": "FIB-CAIRO",
        "expires": (datetime.date.today() + datetime.timedelta(days=30)).isoformat(),
        "issued": None,
        "license_id": None,
        "machine": None,
        "out": str(tmp_path / "fgs_license.json"),
    }
    values.update(overrides)
    return type("Args", (), values)


@pytest.mark.parametrize("overrides", [
    {"expires": "2020-01-01"},
    {"client": "   "},
    {"client_id": ""},
    {"expires": "31-12-2027"},
])
def test_issue_refuses_bad_input(tool, tmp_path, overrides):
    _seed, _public, private = _keypair(tool, tmp_path)
    with pytest.raises(tool.LicenseToolError):
        tool.issue(_args(tool, private, tmp_path, **overrides))


def test_issue_refuses_a_missing_private_key(tool, tmp_path):
    with pytest.raises(tool.LicenseToolError):
        tool.issue(_args(tool, str(tmp_path / "nothing.json"), tmp_path))


def test_verify_rejects_a_licence_for_another_client(tool, tmp_path):
    _seed, _public, private = _keypair(tool, tmp_path)
    _payload, path = tool.issue(_args(tool, private, tmp_path))
    assert tool.verify_file(str(path), expect_client_id="FIB-CAIRO", private_key=private).ok
    with pytest.raises(tool.LicenseToolError):
        tool.verify_file(str(path), expect_client_id="OTHER-BANK", private_key=private)


def test_a_tampered_file_fails_verification(tool, tmp_path):
    _seed, _public, private = _keypair(tool, tmp_path)
    _payload, path = tool.issue(_args(tool, private, tmp_path))
    document = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    document["payload"]["expires"] = "2099-12-31"
    pathlib.Path(path).write_text(json.dumps(document), encoding="utf-8")
    assert not tool.verify_file(str(path), private_key=private).ok


def test_the_self_test_passes(tool):
    assert tool.self_test() == 0


def test_the_cli_runs_end_to_end(tool, tmp_path, capsys):
    private = str(tmp_path / "cli-private.json")
    assert tool.main(["keygen", "--private-key", private]) == 0
    out = str(tmp_path / "cli-licence.json")
    assert tool.main([
        "issue", "--private-key", private, "--client", "بنك اختبار",
        "--client-id", "FIB-CAIRO", "--expires",
        (datetime.date.today() + datetime.timedelta(days=10)).isoformat(), "--out", out,
    ]) == 0
    assert tool.main(["verify", out, "--private-key", private]) == 0
    assert tool.main(["verify", out, "--private-key", private,
                      "--expect-client-id", "OTHER-BANK"]) == 1
    assert tool.main(["self-test"]) == 0
    assert tool.main(["machine-id"]) in (0, 1)


def test_write_public_key_updates_the_module(tool, tmp_path, monkeypatch):
    module_copy = tmp_path / "license_public_key.py"
    module_copy.write_text(
        'PUBLIC_KEY_HEX = ""\nKEY_ID = ""\n', encoding="utf-8"
    )
    monkeypatch.setattr(tool, "PUBLIC_KEY_FILE", module_copy)
    _seed, public, _private = _keypair(tool, tmp_path)
    key_id = tool.write_public_key(public)
    text = module_copy.read_text(encoding="utf-8")
    assert public.hex() in text
    assert key_id in text


def test_the_build_refuses_to_ship_without_a_public_key(build_script, tmp_path):
    (tmp_path / "license_public_key.py").write_text('PUBLIC_KEY_HEX = ""\n', encoding="utf-8")
    configured, why = build_script.public_key_configured(root=tmp_path)
    assert configured is False and "فاضي" in why

    (tmp_path / "license_public_key.py").write_text(
        'PUBLIC_KEY_HEX = "' + "ab" * 32 + '"\n', encoding="utf-8"
    )
    configured, why = build_script.public_key_configured(root=tmp_path)
    assert configured is True, why

    (tmp_path / "license_public_key.py").write_text('PUBLIC_KEY_HEX = "abc"\n', encoding="utf-8")
    configured, why = build_script.public_key_configured(root=tmp_path)
    assert configured is False and "64" in why


def test_the_tool_needs_no_third_party_packages():
    source = TOOL_PATH.read_text(encoding="utf-8")
    for forbidden in ("import cryptography", "import nacl", "import requests"):
        assert forbidden not in source
