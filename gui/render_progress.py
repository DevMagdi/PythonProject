# -*- coding: utf-8 -*-
"""
render_progress — منطق العرض التدريجي للنتائج الكبيرة.

المشكلة: كل شاشة بتبني كارت لكل صف. لو النتيجة ٢٠٠٠ صف، بناء الكروت بيقفل
الواجهة ثواني، والمستخدم شايف "جاري البحث" مع إن البيانات وصلت خلاص.

الحل: نعرض أول دفعة فوراً (أول صفوف تظهر في أقل من ثانية)، وبعدها نوسّع
العرض دفعة ورا دفعة (60 ← 120 ← 240 ...) وكل دفعة في دورة أحداث لوحدها،
فالواجهة بترد على المستخدم بين الدفعات.

المنطق هنا نقي (مفيش tkinter) عشان يتختبر من غير شاشة.
"""


class ProgressivePlan:
    """
    بيقول للشاشة: اعرض كام صف دلوقتي، وهل فيه دفعة بعدها.

    - ``decide`` بيرجع ``None`` معناها «اعرض الكل دلوقتي».
    - أول مكالمة لمجموعة بيانات جديدة (مفتاح مختلف) بتبدأ من ``first_batch``.
    - كل مكالمة بعدها بتضاعف العدد لحد ما توصل للكل.
    """

    def __init__(self, first_batch=60, factor=2):
        self.first_batch = max(1, int(first_batch))
        self.factor = max(2, int(factor))
        self._state = None

    def reset(self):
        self._state = None

    @property
    def state(self):
        return dict(self._state) if self._state else None

    def decide(self, total, key):
        """
        يرجّع عدد الصفوف اللي تتعرض دلوقتي، أو None لو المفروض يتعرض الكل.
        """
        total = int(total or 0)
        if total <= self.first_batch:
            self._state = None
            return None

        if self._state is None or self._state.get("key") != key:
            shown = self.first_batch
            self._state = {"key": key, "shown": shown, "total": total}
            return shown

        state = self._state
        shown = min(total, max(state["shown"] + 1, int(state["shown"] * self.factor)))
        if shown >= total:
            self._state = None
            return None
        state["shown"] = shown
        state["total"] = total
        return shown


def batch_sequence(total, first_batch=60, factor=2):
    """تسلسل الدفعات لعرض كامل (للتشخيص والاختبار). آخر عنصر هو الإجمالي."""
    plan = ProgressivePlan(first_batch=first_batch, factor=factor)
    batches = []
    limit = plan.decide(total, key=("test", total))
    while limit is not None:
        batches.append(limit)
        limit = plan.decide(total, key=("test", total))
    batches.append(total)
    return batches
