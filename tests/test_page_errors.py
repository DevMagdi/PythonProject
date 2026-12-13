# -*- coding: utf-8 -*-
"""
مسار فشل الاستعلام: رسالة الخطأ لازم توصل للواجهة.

الباج اللي الاختبار ده بيحميه: الكولباكات كانت بتتبني كـ
`lambda: update_results_ui(..., error=str(e))` جوّه `except ... as e:`، وبايثون
بيمسح `e` بعد نهاية البلوك، فالكولباك كان بيقع بـ NameError والمستخدم مايشوفش
رسالة الخطأ.
"""
import page_errors


def test_the_error_message_survives_the_end_of_the_except_block():
    scheduled = []
    shown = {}

    def after(delay, callback):
        scheduled.append((delay, callback))
        return "after-id"

    def render(*args, **kwargs):
        shown["args"] = args
        shown["kwargs"] = kwargs

    try:
        raise RuntimeError("انقطع الاتصال بقاعدة البيانات")
    except RuntimeError as exc:
        page_errors.show_failure(after, render, exc, "df", "اسم العميل")

    # هنا بايثون مسح `exc` خلاص: أي كولباك بيقراه من جوّه هيقع
    assert "exc" not in locals()

    assert len(scheduled) == 1
    delay, callback = scheduled[0]
    assert delay == 0, "الفشل لازم يظهر في أقرب دورة أحداث للواجهة"

    callback()
    assert shown["kwargs"]["error"] == "انقطع الاتصال بقاعدة البيانات"
    assert shown["args"] == ("df", "اسم العميل")


def test_the_message_is_the_exception_text_not_its_repr():
    scheduled = []
    shown = {}

    def after(delay, callback):
        scheduled.append(callback)

    def render(*args, **kwargs):
        shown.update(kwargs)

    try:
        raise ValueError("اسم العميل مطلوب")
    except ValueError as exc:
        page_errors.show_failure(after, render, exc)

    scheduled[0]()
    assert shown["error"] == "اسم العميل مطلوب"
    assert "ValueError" not in shown["error"]


def test_it_returns_whatever_after_returns():
    assert page_errors.show_failure(lambda delay, cb: "id-1", lambda **kw: None,
                                    RuntimeError("x")) == "id-1"
