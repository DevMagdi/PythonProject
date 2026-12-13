# -*- coding: utf-8 -*-
"""
هوية المستخدم في السجل بتيجي من النظام، مش من متغيرات البيئة.

`getpass.getuser()` بيقرا USERNAME من البيئة، وأي حد يقدر يغيّرها، فالسجل
كان ممكن يقول اسم حد تاني.
"""
import importlib

import identity


def test_a_windows_identity_wins_over_the_environment(monkeypatch):
    monkeypatch.setenv("USERNAME", "someone-else")
    monkeypatch.setattr(identity, "_windows_identity", lambda: "BANK\\mo.migo")
    who = identity.current_identity()
    assert who["user"] == "BANK\\mo.migo"
    assert who["source"] == identity.SOURCE_WINDOWS


def test_it_falls_back_to_the_environment_and_says_so(monkeypatch):
    monkeypatch.setenv("USERNAME", "fallback-user")
    monkeypatch.setattr(identity, "_windows_identity", lambda: "")
    who = identity.current_identity()
    assert who["user"] == "fallback-user"
    assert who["source"] == identity.SOURCE_ENV


def test_it_never_returns_an_empty_user(monkeypatch):
    monkeypatch.setattr(identity, "_windows_identity", lambda: "")
    monkeypatch.setattr(identity, "_env_identity", lambda: "")
    who = identity.current_identity()
    assert who["user"] == "Unknown_User"
    assert who["source"] == identity.SOURCE_UNKNOWN


def test_it_reports_the_citrix_session_and_client(monkeypatch):
    monkeypatch.setattr(identity, "_windows_identity", lambda: "BANK\\mo")
    monkeypatch.setenv("SESSIONNAME", "RDP-Tcp#7")
    monkeypatch.setenv("CLIENTNAME", "KIOSK-12")
    who = identity.current_identity()
    assert who["session"] == "RDP-Tcp#7"
    assert who["client"] == "KIOSK-12"


def test_the_logger_uses_the_system_identity():
    import io
    import os

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    source = io.open(os.path.join(root, "utils.py"), encoding="utf-8").read()
    assert "identity.current_identity()" in source
    assert "self.current_user = self.identity[\"user\"]" in source
