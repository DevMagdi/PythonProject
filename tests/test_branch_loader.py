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


def test_offer_retry_resets_the_counter_so_the_next_attempt_is_allowed():
    widget = FakeWidget()
    loop = lambda: None
    _run_loop(widget, loop)
    assert branch_loader.retry_later(widget, 500, loop) is None

    branch_loader.offer_retry(widget, combo=None, callback=loop)   # من غير واجهة: بيتجاهل الزرار
    assert branch_loader.attempts_used(widget) == 0
    assert branch_loader.retry_later(widget, 500, loop) is not None


def test_every_screen_offers_the_retry_after_giving_up():
    """الـ12 شاشة لازم تعرض محاولة تانية لما الحلقة تستسلم."""
    import io
    import os

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    screens = ["sponsors_inquiry", "returned_cheques", "local_recruitment", "defaulted_clients",
               "total_liabilities_inquiry", "customer_collaterals_inquiry", "customer_balance",
               "instructions", "client_history", "creditworthiness", "cancelled_certs", "guarantees"]
    missing = []
    for name in screens:
        source = io.open(os.path.join(root, "gui", "pages", name + ".py"), encoding="utf-8").read()
        if "branch_loader.offer_retry(" not in source:
            missing.append(name)
    assert not missing, "شاشات من غير زرار محاولة تانية: " + ", ".join(missing)


def test_the_same_failure_dialog_is_not_shown_twice_in_a_row():
    """شاشة الحسابات بتنادي التحميل مرتين، فالرسالة كانت بتظهر مرتين."""
    last = None
    assert branch_loader.dialog_is_duplicate(last, "مش قادر أوصل", now=100.0) is False

    last = ("مش قادر أوصل", 100.0)
    assert branch_loader.dialog_is_duplicate(last, "مش قادر أوصل", now=100.4) is True
    assert branch_loader.dialog_is_duplicate(last, "مش قادر أوصل", now=109.0) is True
    assert branch_loader.dialog_is_duplicate(last, "مش قادر أوصل", now=111.0) is False
    assert branch_loader.dialog_is_duplicate(last, "رسالة تانية", now=100.4) is False


def test_the_branch_loader_reports_each_failure_through_one_dialog():
    import io
    import os

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    source = io.open(os.path.join(root, "gui", "main_window.py"), encoding="utf-8").read()
    method = source[source.index("def nuwairy_load_branches"):]
    method = method[:method.index("def start_security_monitor")]
    assert "_show_db_error_once" in method, "مودالات فشل الفروع لازم تمر بالمكرر"
    assert "messagebox.showerror" not in method, "لسه فيه مودال مباشر جوه تحميل الفروع"


class FakeApp:
    def __init__(self):
        self._branches_loading = False


class FakePage:
    def __init__(self):
        self.app = FakeApp()


def test_a_slow_but_healthy_load_does_not_show_the_gave_up_state():
    """
    تحميل سليم بياخد وقت أطول من نافذة المحاولات (2-3 ثواني على شبكة بنك)
    ماخدش يخلي الشاشة تقول «استسلمنا» — المحاولة مابتتحسبش وهو شغال.
    """
    widget = FakeWidget()
    page = FakePage()
    page.after = widget.after
    page.app._branches_loading = True          # التحميل شغال

    loop = lambda: None
    for _ in range(20):                        # 10 ثواني من اللف كل 500ms
        timer = branch_loader.retry_later(page, 500, loop)
        assert timer is not None, "اللف وقف والتحميل لسه شغال"
        delay, callback = widget.scheduled[-1]
        callback()

    assert branch_loader.attempts_used(page) == 0, "المحاولات اتحسبت والتحميل لسه شغال"


def test_failures_are_counted_only_after_the_load_finishes():
    widget = FakeWidget()
    page = FakePage()
    page.after = widget.after
    page.app._branches_loading = False         # التحميل خلص بفشل

    loop = lambda: None
    for _ in range(10):
        timer = branch_loader.retry_later(page, 500, loop)
        if timer is None:
            break
        delay, callback = widget.scheduled[-1]
        callback()

    assert branch_loader.attempts_used(page) == branch_loader.MAX_ATTEMPTS


def test_the_ceiling_still_applies_after_the_load_finishes():
    widget = FakeWidget()
    page = FakePage()
    page.after = widget.after
    page.app._branches_loading = False

    loop = lambda: None
    results = [branch_loader.retry_later(page, 500, loop) for _ in range(6)]
    assert results.count(None) == 6 - branch_loader.MAX_ATTEMPTS
