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


def retry_later(owner, delay_ms, callback, key="branches", max_attempts=MAX_ATTEMPTS):
    """
    يبعت المحاولة الجاية بعد `delay_ms`، أو يقف لو المحاولات خلصت.

    بيرجع نتيجة `after` (معرّف المؤقت) أو None لو وقفنا.
    """
    if not may_retry(owner, key, max_attempts):
        return None
    return owner.after(delay_ms, callback)


def reset(owner, key="branches"):
    """تصفير العدّاد — بيتنادى لما التحميل ينجح."""
    _counters(owner)[key] = 0


def give_up_text(what="الفروع"):
    return f"- مش قادر أوصل لـ{what}، جرّب تاني -"
