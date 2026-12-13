# -*- coding: utf-8 -*-
"""
إعادة محاولة تحميل الفروع: محدودة، وبعدها تقف.

قبل كده كل شاشة كانت بتعمل:

    else:
        self.nuwairy_load_branches()
        self.after(500, load_branches_to_combo)

من غير أي حد. لو قاعدة البيانات واقعة، `nuwairy_load_branches` بيفتح مودال في
كل نداء، فالنتيجة 12 مودال في 6 ثواني و29 مودال مستني في الطابور بعد ما تفتح
25 شاشة — والمستخدم مش قادر يقفل البرنامج.

دلوقتي كل شاشة بتسأل `retry_later`: لو خلصت المحاولات المسموحة، مابيتجدولش
حاجة تانية، والمحاولة الجديدة بتحصل لما المستخدم يعيد فتح الشاشة أو يدوس بحث.
"""

MAX_ATTEMPTS = 3
COUNTER_ATTR = "_branch_retry_counts"


def _counters(owner):
    counters = getattr(owner, COUNTER_ATTR, None)
    if counters is None:
        counters = {}
        setattr(owner, COUNTER_ATTR, counters)
    return counters


def attempts_used(owner, key="branches"):
    return _counters(owner).get(key, 0)


def may_retry(owner, key="branches", max_attempts=MAX_ATTEMPTS):
    """هل لسه مسموح بمحاولة؟ بيعدّ المحاولة لو الجواب آه."""
    counters = _counters(owner)
    used = counters.get(key, 0)
    if used >= max_attempts:
        return False
    counters[key] = used + 1
    return True


def loader_in_flight(page):
    """هل فيه تحميل فروع شغال دلوقتي؟ (القراءة بقت في خيط، فبنجيبها من التطبيق)."""
    app = getattr(page, "app", None)
    if app is None:
        return False
    return bool(getattr(app, "_branches_loading", False))


def retry_later(owner, delay_ms, callback, key="branches", max_attempts=MAX_ATTEMPTS,
                in_flight=None):
    """
    يبعت المحاولة الجاية بعد `delay_ms`، أو يقف لو المحاولات خلصت.

    المحاولة مابتتحسبش غير لما تكون فاشلة فعلاً: طول ما التحميل شغال في الخيط
    بنعيد الجدولة من غير ما نعدّ. من غير كده، تحميل سليم بس بطيء (2-3 ثواني
    على شبكة بنك) كان بيخلّص العدّاد ويظهر «استسلمنا» وزرار محاولة تانية
    لمستخدم النظام شغال عنده تمام.

    بيرجع نتيجة `after` (معرّف المؤقت) أو None لو وقفنا.
    """
    if in_flight is None:
        in_flight = lambda: loader_in_flight(owner)      # noqa: E731 - بسيطة ومقروءة
    if in_flight():
        # لسه بيحمّل: بنلف تاني من غير ما نعدّ محاولة
        return owner.after(delay_ms, callback)
    if not may_retry(owner, key, max_attempts):
        return None
    return owner.after(delay_ms, callback)


def reset(owner, key="branches"):
    """تصفير العدّاد — بيتنادى لما التحميل ينجح."""
    _counters(owner)[key] = 0


def give_up_text(what="الفروع"):
    return f"- مش قادر أوصل لـ{what}، جرّب تاني -"


def offer_retry(owner, combo, callback, key="branches", text="🔄 حاول تاني"):
    """
    بعد ما المحاولات تخلص: بيحط زرار جانب الكومبو يجرّب تاني لما المستخدم يدوسه.

    المستخدم اللي الـVPN بتاعه رجع مش لازم يقفل الشاشة ويفتحها عشان يعرف.
    بيرجّع الزرار، أو None لو الواجهة مش متاحة (زي وقت الاختبارات).
    """
    reset(owner, key)
    try:
        import customtkinter as ctk
    except Exception:
        return None

    master = getattr(combo, "master", None)
    if master is None:
        return None

    try:
        button = ctk.CTkButton(
            master, text=text, width=120, height=30, corner_radius=8,
            fg_color="#005C34", hover_color="#00452A", text_color="white",
            font=("Segoe UI", 12, "bold"),
            command=lambda: (button.destroy(), callback()),
        )
        button.pack(side="left", padx=6)
    except Exception:
        return None
    return button


DB_DIALOG_WINDOW_SECONDS = 10


def dialog_is_duplicate(last, message, now, window_seconds=DB_DIALOG_WINDOW_SECONDS):
    """
    هل نفس رسالة الفشل اتعرضت قريب؟

    شاشة الحسابات بتنادي تحميل الفروع مرتين عند الفتح (بناء الشاشة + on_show)،
    وكل نداء بيوصل لنفس الفشل، فالنتيجة كانت مودالين متطابقين فوق بعض في أقل
    من ثانية. `last` هو (الرسالة، الوقت) آخر مرة اتعرض فيها.
    """
    if not last:
        return False
    last_message, last_time = last
    if last_message != message:
        return False
    return (now - last_time) < window_seconds
