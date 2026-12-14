# -*- coding: utf-8 -*-
"""
FIB Data Integration Hub — حزمة الواجهة الرسومية (CustomTkinter).

تم تحويل gui.py (~11,800 سطر) إلى هذه الحزمة:

- constants.py         : الألوان والثوابت ومسارات الموارد.
- popup.py             : PremiumSearchPopup.
- base_inquiry_page.py : BaseInquiryPage — الكلاس الأساسي لكل شاشات الاستعلام.
- legacy_page.py       : LegacyInquiryPage — جسر ترحيل للشاشات القديمة.
- main_window.py       : MainWindow (المعروفة سابقاً بـ FGSApp) — النافذة الرئيسية والتنقل.
- pages/               : ملف مستقل لكل شاشة + PAGE_REGISTRY (Lazy Loading).
"""
from version import __version__

__all__ = ["FGSApp", "MainWindow", "__version__"]


def __getattr__(name):
    """
    استيراد كسول للنافذة الرئيسية.

    `from gui import FGSApp` بيفضل شغال زي الأول، لكن استيراد أي وحدة مساعدة
    في الحزمة (زي `gui.render_progress` أو `gui.constants`) مبقى مش محتاج
    tkinter — وده اللي بيخلي المنطق النقي قابل للاختبار على أي جهاز.

    الاسم الحقيقي في `gui.main_window` هو `MainWindow`، و`FGSApp` اسم قديم
    بيفضل شغال كـalias لنفس الكلاس. قبل كده كان الكود هنا بيعمل
    `from gui.main_window import FGSApp, MainWindow`، ولما الـalias اتشال من
    `main_window` في 9a2f7b3 (13 ديسمبر) بقى الاستيراد ده بيرمي
    `cannot import name 'FGSApp'`، والتطبيق مابقاش يفتح خالص — والسويت فضلت
    خضرا لأن ولا اختبار كان بيستورد نقطة الدخول الحقيقية.
    """
    if name in ("FGSApp", "MainWindow"):
        from gui.main_window import MainWindow

        return MainWindow
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
