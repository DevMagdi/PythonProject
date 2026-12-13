# -*- coding: utf-8 -*-
"""
اختبارات M8: فحص الشير وإعادة المحاولة حوالين قراءة مجلد المصدر.

من غير الفحص ده، شير بيقطع بيتحول لفشل لكل ملف على حدة أو لـ "مفيش ملفات"
كذّاب، لأن os.walk بيسكت عن أخطاء القراءة افتراضياً.
"""
import os

import pytest

import etl


class QuietLogger:
    def __init__(self):
        self.messages = []

    def log(self, message, level="INFO", **kwargs):
        self.messages.append((level, message))


def make_orchestrator(folder):
    orchestrator = etl.ETLOrchestrator.__new__(etl.ETLOrchestrator)
    orchestrator.root_folder = folder
    orchestrator.logger = QuietLogger()
    orchestrator.SOURCE_ATTEMPTS = 3
    orchestrator.SOURCE_RETRY_DELAY = 0
    return orchestrator


def test_a_missing_source_folder_fails_before_any_file_work(tmp_path):
    orchestrator = make_orchestrator(str(tmp_path / "does_not_exist"))

    with pytest.raises(etl.ETLConnectionError) as error:
        orchestrator._collect_files()
    assert "مش موجود" in str(error.value)


def test_an_empty_source_path_is_reported_plainly():
    orchestrator = make_orchestrator("   ")
    with pytest.raises(etl.ETLConnectionError):
        orchestrator._check_source_available()


def test_a_readable_folder_is_walked(tmp_path):
    (tmp_path / "sub").mkdir()
    (tmp_path / "a.csv").write_text("x\n1\n", encoding="utf-8")
    (tmp_path / "sub" / "b.xlsx").write_bytes(b"")
    (tmp_path / "notes.txt").write_text("ignore me", encoding="utf-8")

    files = make_orchestrator(str(tmp_path))._collect_files()

    assert sorted(os.path.basename(f) for f in files) == ["a.csv", "b.xlsx"]


def test_a_failing_walk_is_retried_and_then_reported(monkeypatch, tmp_path):
    orchestrator = make_orchestrator(str(tmp_path))
    attempts = {"count": 0}

    def broken_walk(folder, onerror=None):
        attempts["count"] += 1
        if onerror is not None:
            onerror(OSError("share dropped"))
        return iter(())

    monkeypatch.setattr(etl.os, "walk", broken_walk)

    with pytest.raises(etl.ETLConnectionError) as error:
        orchestrator._walk_source()

    assert attempts["count"] == orchestrator.SOURCE_ATTEMPTS
    assert "share dropped" in str(error.value)
    # كل محاولة فاشلة بتتكتب في اللوج كتحذير
    assert sum(1 for level, _ in orchestrator.logger.messages if level == "WARNING") == 2


def test_a_walk_that_recovers_on_retry_returns_the_files(monkeypatch, tmp_path):
    orchestrator = make_orchestrator(str(tmp_path))
    calls = {"count": 0}

    def flaky_walk(folder, onerror=None):
        calls["count"] += 1
        if calls["count"] == 1:
            if onerror is not None:
                onerror(OSError("share blinked"))
            return iter(())
        return iter([(str(tmp_path), [], ["a.csv"])])

    monkeypatch.setattr(etl.os, "walk", flaky_walk)

    entries = orchestrator._walk_source()

    assert entries == [(str(tmp_path), [], ["a.csv"])]
    assert calls["count"] == 2
