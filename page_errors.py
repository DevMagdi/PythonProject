# -*- coding: utf-8 -*-
"""
تبليغ الواجهة بفشل استعلام اشتغل في الخلفية.

الصفحات بتقرا من الداتابيز في thread، وبترجع النتيجة للواجهة بـ `after(0, ...)`.
لو الكولباك اتبنى جوّه `except Exception as exc:` وقرا `exc` جوّاه، بايثون
بيمسح الاسم بعد نهاية البلوك، فالكولباك بيرمي:

    NameError: free variable 'exc' referenced before assignment

والمستخدم مابيشوفش رسالة الخطأ خالص، الشاشة بتفضل فاضية. الدالة دي بتاخد
الاستثناء كقيمة، بتحوّله لنص على طول، وبعدين تبعت الكولباك.
"""


def show_failure(after, render, exc, *args, **kwargs):
    """
    تعرض فشل الاستعلام في الواجهة: `render(*args, error=نص الخطأ, **kwargs)`.

    `after` هي `widget.after` بتاعة Tk، و`render` هي دالة عرض النتائج في الصفحة.
    """
    message = str(exc)

    def callback():
        render(*args, error=message, **kwargs)

    return after(0, callback)
