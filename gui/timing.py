# -*- coding: utf-8 -*-
"""
قياس زمن بناء الشاشات — مقفول افتراضياً ومابيكلفش حاجة وهو مقفول.

الهدف: أرقام حقيقية من جهاز المستخدم (سيتركس/ويندوز) بدل تخمين. لما الخيار
يتفتح، كل شاشة بتتفتح بتسجّل سطر واحد في السجل المركزي فيه:

- زمن بناء الشاشة بالمللي ثانية (من أول ما الواجهة تبدأ تبني لحد ما تتعرض)
- عدد الصفوف اللي الشاشة عرضتها (لو الشاشة بتقولها)
- عدد عناصر الواجهة اللي اتبنت (وده الرقم اللي بيحدد زمن الرسم)

التشغيل:
- متغير بيئة: FIB_UI_TIMING=1
- أو في الإعدادات المشتركة: app_settings.ui_timing = true

الوحدة دي من غير tkinter عشان تتختبر من غير شاشة.
"""
import os
import time

ENV_FLAG = "FIB_UI_TIMING"
_TRUE = {"1", "true", "yes", "on", "y"}

# أسماء الشاشات بتتحط في وصف السطر عشان يبقى سهل تفلترها في السجل
STEP_NAME = "ui_timing"


def _as_bool(value):
    return str(value if value is not None else "").strip().lower() in _TRUE


def enabled(settings=None):
    """
    هل القياس مفتوح؟

    ``settings`` هو القاموس الفعّال من config_store (shared + user). لو
    متبعتش، بنبص على متغير البيئة بس.
    """
    if _as_bool(os.environ.get(ENV_FLAG)):
        return True
    if isinstance(settings, dict):
        app_settings = settings.get("app_settings")
        if isinstance(app_settings, dict) and _as_bool(app_settings.get("ui_timing")):
            return True
    return False


def start():
    """بداية القياس — بيرجع نقطة زمن."""
    return time.perf_counter()


def elapsed_ms(started):
    """الفرق بالمللي ثانية من نقطة بداية."""
    if started is None:
        return 0.0
    return (time.perf_counter() - started) * 1000.0


def count_widgets(widget):
    """
    عدد عناصر الواجهة تحت الـ widget (بما فيهم نفسه).

    أي عنصر بيرفض winfo_children بيتحسب بواحد وبس، ومفيش استثناء بيطلع منها.
    """
    if widget is None:
        return 0
    total = 1
    try:
        children = widget.winfo_children()
    except Exception:
        return total
    for child in children:
        total += count_widgets(child)
    return total


def row_count_of(page):
    """
    عدد الصفوف اللي الشاشة عرضتها، لو الشاشة بتقول.

    الشاشة بتحط ``self._timing_rows`` بعد ما تعرض النتائج.
    """
    if page is None:
        return 0
    try:
        return int(getattr(page, "_timing_rows", 0) or 0)
    except (TypeError, ValueError):
        return 0


def describe(page_key, build_ms, rows=0, widgets=0):
    """السطر اللي بيتكتب في السجل — نفس الشكل لكل الشاشات."""
    return (
        f"بناء شاشة [{page_key}] في {build_ms:.0f} مللي | "
        f"صفوف: {int(rows):,} | عناصر واجهة: {int(widgets):,}"
    )


def log_page(page_key, build_ms, rows=0, widgets=0, logger=None):
    """
    يسجّل سطر واحد في السجل المركزي.

    لو السجل مش متاح، بيرجع النص من غير ما يرمي استثناء — القياس مايكسرش
    الشاشة أبداً.
    """
    text = describe(page_key, build_ms, rows, widgets)
    if logger is None:
        try:
            from audit_log import get_step_logger

            logger = get_step_logger()
        except Exception:
            return text
    try:
        logger.step(
            screen=page_key,
            step=STEP_NAME,
            description=text,
            detail=f"build_ms={build_ms:.1f};rows={int(rows)};widgets={int(widgets)}",
        )
    except Exception:
        pass
    return text
