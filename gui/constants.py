# -*- coding: utf-8 -*-
"""
ثوابت الألوان ومسارات الموارد المشتركة في كل أجزاء التطبيق.

كانت هذه القيم مكررة داخل كل شاشة على حدة؛ هنا نعرّفها مرة واحدة فقط.
"""
import os
import sys

import customtkinter

# ========================================================
# 🎨 BRANDING & THEME
# ========================================================
customtkinter.set_appearance_mode("Light")
customtkinter.set_default_color_theme("green")

FIB_GREEN = "#005C34"        # الأخضر المعتمد — نفس القيمة في كل الشاشات
FIB_GREEN_DARK = "#004426"   # Hover / emphasis green
FIB_GOLD = "#C5A059"         # Gold Accent — تعبئة وخطوط فقط، مش نص
FIB_GOLD_DARK = "#8A6A2F"    # ذهبي للنص أو لخلفية تحتها نص أبيض: تباين 5.02:1
FIB_GOLD_TEXT = FIB_GOLD_DARK  # الاسم اللي الشاشات بتستخدمه للنص الذهبي
COLOR_BG = "#F4F6F8"         # Light Gray Background
COLOR_WHITE = "#FFFFFF"
COLOR_TEXT_MAIN = "#2D3436"

# ألوان الوضع الليلي للداتا (Monitor & History)
COLOR_DARK_BG = "#1A1A1A"    # خلفية قريبة من الأسود عشان الأخضر يبان
COLOR_TEXT_LITE = "#00FF41"  # أخضر Matrix

# أحمر واحد للتطبيق: 4.83:1 على أبيض (القديم E74C3C كان 3.82 و EF4444 كان 3.76)
ERROR_RED = "#DC2626"
COLOR_RED_ALERT = ERROR_RED
# تحذير (شيك موقوف، إعدادات بديلة، متأخرات): 5.02:1 على أبيض
COLOR_WARNING = "#B45309"
# نص ثانوي على أبيض: 4.83:1 (كان CCC بـ 1.61)
COLOR_TEXT_FOOTER = "#6B7280"

# رسالة واحدة لما قاعدة البيانات مش متاحة — مفيش كلام مبرمجين في وش المستخدم
DB_UNAVAILABLE_MESSAGE = "مش قادر أوصل لبيانات قاعدة البيانات. راجع إعدادات الاتصال أو كلّم الأدمن."


# ========================================================
# 🎨 Premium palette (used by all inquiry screens)
# كانت مكررة بداخل كل setup_xxx_ui — أصبحت هنا مرة واحدة
# ========================================================
BG_MAIN = "#F8FAFC"
CARD_BG = "#FFFFFF"
BOX_BG = "#F1F5F9"
TEXT_DARK = "#0F172A"
TEXT_MUTED = "#64748B"
# نص السايد بار: أغمق من TEXT_MUTED عشان يقرا براحة على خلفية فاتحة
# (طلب العميل: «السطر مش واضح كفاية» — التباين يرتفع، والنص يفضل رمادي هادي)
TEXT_SIDEBAR_BODY = "#334155"
TEXT_SIDEBAR_SOFT = "#374151"
STOP_COLOR = COLOR_WARNING   # نفس توكن التحذير، مستخدم للشيكات الموقوفة
SECTION_GREEN = FIB_GREEN    # كان #005C34 مكرر — بقى نفس الأخضر المعتمد


# محاولة استدعاء pandas لتصدير الإكسل
try:
    import pandas  # noqa: F401
    HAS_PANDAS = True
except ImportError:
    HAS_PANDAS = False


def resource_path(relative_path):
    """Get absolute path to resource, works for dev and for Nuitka standalone/onefile."""
    if getattr(sys, 'frozen', False) or hasattr(sys, '__compiled__') or '__compiled__' in globals():
        # في حالة Nuitka standalone: الملفات بتكون جنب الـ exe
        base_path = os.path.dirname(os.path.abspath(sys.argv[0]))
    else:
        base_path = os.path.abspath(".")
    return os.path.join(base_path, relative_path)


# ✅ الاستخدام الصحيح داخل الكود:
my_logo_path = resource_path("logo.png")
my_font_path = resource_path("Amiri-Regular.ttf")


def get_config_path(filename="config.json"):
    """
    مسار ملف الإعدادات للقراءة (كونفج مشترك على الـ share أو نسخة بديلة).

    الكتابة وقت التشغيل بتروح لملف المستخدم — شوف config_store.UserSettings.
    """
    import config_store

    if filename == config_store.CONFIG_FILENAME:
        source = config_store.resolve_config_source()
        if source.path:
            return source.path
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), filename)


def get_resource_path(filename):
    """
    دي للملفات الثابتة زي الصور (للقراءة فقط)
    """
    if getattr(sys, 'frozen', False):
        base_path = sys._MEIPASS  # مسار الـ Temp بتاع PyInstaller
    else:
        base_path = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base_path, filename)
