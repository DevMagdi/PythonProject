# -*- coding: utf-8 -*-
"""
إعادة محاولة تحميل الفروع محدودة.

الباج اللي بيحميه الاختبار: حلقة `self.after(500, load_branches_to_combo)`
كانت بتفضل تشتغل للأبد، وكل لفة بتفتح مودال، فلما الداتابيز تقع المستخدم
بيغرق في مودالات ومش قادر يقفل البرنامج.
"""
import gui.branch_loader as branch_loader


class FakeWidget:
    """بديل بسيط: بيسجل كل مؤقت اتعمل بدل ما يشغّله."""

    def __init__(self):
        self.scheduled = []

    def after(self, delay, callback):
        self.scheduled.append((delay, callback))
        return f"timer-{len(self.scheduled)}"


def _run_loop(widget, loop, key="branches", max_attempts=3):
    """يشغّل نفس اللي بيحصل في الشاشة: المحاولة الأولى + إعادة الجدولة."""
    calls = 0
    while True:
        calls += 1
        timer = branch_loader.retry_later(widget, 500, loop, key, max_attempts)
        if timer is None:
            break
        if len(widget.scheduled) > 50:      # حماية من حلقة لا نهائية في الاختبار
            break
        delay, callback = widget.scheduled[-1]
        callback()
    return calls


def test_the_retry_loop_stops_after_the_allowed_attempts():
    widget = FakeWidget()
    calls = _run_loop(widget, lambda: None)
    assert calls == branch_loader.MAX_ATTEMPTS + 1     # المحاولة الأولى + المسموح
    assert len(widget.scheduled) == branch_loader.MAX_ATTEMPTS


def test_it_stops_scheduling_and_never_runs_forever():
    widget = FakeWidget()
    loop = lambda: None
    for _ in range(20):
        branch_loader.retry_later(widget, 500, loop)
    assert len(widget.scheduled) == branch_loader.MAX_ATTEMPTS


def test_a_successful_load_resets_the_counter():
    widget = FakeWidget()
    loop = lambda: None
    _run_loop(widget, loop)
    assert branch_loader.attempts_used(widget) == branch_loader.MAX_ATTEMPTS

    branch_loader.reset(widget)
    assert branch_loader.attempts_used(widget) == 0
    assert branch_loader.retry_later(widget, 500, loop) is not None


def test_each_screen_has_its_own_counter():
    first, second = FakeWidget(), FakeWidget()
    loop = lambda: None
    for _ in range(10):
        branch_loader.retry_later(first, 500, loop)
    assert branch_loader.retry_later(second, 500, loop) is not None


def test_the_give_up_text_is_arabic_and_says_what_to_do():
    text = branch_loader.give_up_text()
    assert "مش قادر" in text
    assert "جرّب" in text
