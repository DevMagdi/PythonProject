# -*- coding: utf-8 -*-
"""
اختبارات هارنس قياس زمن الشاشات.

الهارنس لازم يكون مقفول افتراضياً ومابيكلفش حاجة وهو مقفول، ولما يتفتح
يسجّل سطر واحد فيه زمن البناء وعدد الصفوف وعدد عناصر الواجهة.
"""
import pytest

import gui.timing as timing


class FakeWidget:
    def __init__(self, children=None):
        self._children = children or []

    def winfo_children(self):
        return self._children


class BrokenWidget:
    def winfo_children(self):
        raise RuntimeError("widget gone")


class FakeLogger:
    def __init__(self):
        self.calls = []

    def step(self, **kwargs):
        self.calls.append(kwargs)


class TestEnabled:
    def test_off_by_default(self, monkeypatch):
        monkeypatch.delenv(timing.ENV_FLAG, raising=False)
        assert timing.enabled() is False
        assert timing.enabled({}) is False
        assert timing.enabled({"app_settings": {}}) is False

    def test_env_flag_turns_it_on(self, monkeypatch):
        for value in ("1", "true", "YES", "on"):
            monkeypatch.setenv(timing.ENV_FLAG, value)
            assert timing.enabled() is True

    def test_settings_flag_turns_it_on(self, monkeypatch):
        monkeypatch.delenv(timing.ENV_FLAG, raising=False)
        assert timing.enabled({"app_settings": {"ui_timing": True}}) is True
        assert timing.enabled({"app_settings": {"ui_timing": "false"}}) is False

    def test_bad_settings_do_not_raise(self, monkeypatch):
        monkeypatch.delenv(timing.ENV_FLAG, raising=False)
        assert timing.enabled({"app_settings": "not-a-dict"}) is False
        assert timing.enabled("nonsense") is False


class TestCounting:
    def test_counts_the_tree(self):
        tree = FakeWidget([FakeWidget(), FakeWidget([FakeWidget(), FakeWidget([FakeWidget()])])])
        assert timing.count_widgets(tree) == 6

    def test_none_is_zero(self):
        assert timing.count_widgets(None) == 0

    def test_broken_widget_counts_as_one(self):
        assert timing.count_widgets(BrokenWidget()) == 1

    def test_row_count_reads_the_page_attribute(self):
        class Page:
            _timing_rows = 2500

        assert timing.row_count_of(Page()) == 2500
        assert timing.row_count_of(object()) == 0
        assert timing.row_count_of(None) == 0

    def test_row_count_survives_garbage(self):
        class Page:
            _timing_rows = "كذا"

        assert timing.row_count_of(Page()) == 0


class TestLogging:
    def test_line_has_all_three_numbers(self):
        text = timing.describe("nuwairy", 12.4, rows=1000, widgets=250)
        assert "nuwairy" in text
        assert "12" in text
        assert "1,000" in text
        assert "250" in text

    def test_logs_one_step(self):
        logger = FakeLogger()
        timing.log_page("gl_inquiry", 8.0, rows=10, widgets=40, logger=logger)
        assert len(logger.calls) == 1
        call = logger.calls[0]
        assert call["screen"] == "gl_inquiry"
        assert call["step"] == timing.STEP_NAME
        assert "build_ms=8.0" in call["detail"]
        assert "rows=10" in call["detail"]
        assert "widgets=40" in call["detail"]

    def test_a_broken_logger_does_not_break_the_screen(self):
        class Boom:
            def step(self, **kwargs):
                raise RuntimeError("log down")

        timing.log_page("x", 1.0, logger=Boom())  # مابيرميش

    def test_elapsed_is_monotonic(self):
        started = timing.start()
        assert timing.elapsed_ms(started) >= 0.0
        assert timing.elapsed_ms(None) == 0.0
