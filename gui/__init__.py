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
    """
    if name in ("FGSApp", "MainWindow"):
        from gui.main_window import FGSApp, MainWindow

        return {"FGSApp": FGSApp, "MainWindow": MainWindow}[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
