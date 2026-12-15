# -*- coding: utf-8 -*-
"""
arabic_render — تشكيل العربية وترتيبها وقت التصوير على لينكس.

المشكلة: Tk على لينكس مابيشكّلش الحروف العربية ولا بيرتّبها من اليمين للشمال،
فالنص بيطلع مقطّع ومقلوب (شوف الصور الأولى). على ويندوز النظام بيعمل ده،
والموظف بيشوف النص سليم.

الحل هنا للتصوير بس: كل نص بيتكتب على ويدجت بيتشكّل ويتّرتب قبل ما يوصل لـTk،
باستخدام نفس المكتبتين اللي البرنامج بيستخدمهم أصلاً (arabic_reshaper وbidi)،
وبخط عربي حقيقي بدل «Segoe UI» اللي مش موجود على لينكس.

ده مابيغيّرش البرنامج: الدالة بتتركّب في عملية التصوير، وبتتشال مع نهايتها.
النص اللي بيتشكّل مرة (فيه محارف presentation forms) مابيتشكّلش تاني.
"""
import tkinter

import arabic_reshaper
from bidi.algorithm import get_display

# الخيارات اللي قيمتها نص بيتعرض للمستخدم
TEXT_OPTIONS = {"-text", "-values", "-title", "-message", "-label", "-tabs"}
FONT_OPTIONS = {"-font"}

FONT_MAP = {
    "Segoe UI": "Noto Sans Arabic",
    "Segoe UI Semibold": "Noto Sans Arabic",
    "Arial": "Noto Sans Arabic",
    "Tahoma": "Noto Sans Arabic",
}

_PRESENTATION = range(0xFE70, 0xFEFF)


def _has_arabic(text):
    return any("\u0600" <= ch <= "\u06FF" for ch in text)


def _already_shaped(text):
    return any(ord(ch) in _PRESENTATION for ch in text)


def shape(text):
    """يشكّل النص العربي ويرتّبه زي ما ويندوز بيعرضه، ويسيب الباقي زي ما هو."""
    if not isinstance(text, str) or not text or not _has_arabic(text):
        return text
    if _already_shaped(text):
        return text
    try:
        return get_display(arabic_reshaper.reshape(text))
    except Exception:
        return text


def _fix_font(value):
    if not isinstance(value, str):
        return value
    for source, target in FONT_MAP.items():
        if source.lower() in value.lower():
            return value.replace(source, target)
    return value


def _transform_options(pairs):
    """(('-text', 'مرحبا'), ...) بعد التشكيل وتبديل الخط."""
    result = []
    for key, value in pairs:
        lowered = str(key).lower()
        if lowered in TEXT_OPTIONS:
            if isinstance(value, (list, tuple)):
                value = [shape(item) if isinstance(item, str) else item for item in value]
            else:
                value = shape(value)
        elif lowered in FONT_OPTIONS:
            value = _fix_font(value)
        result.append((key, value))
    return result


def _pairs(flat):
    return list(zip(flat[0::2], flat[1::2]))


def _restyle_bound_widgets(variable_name, shaped):
    """بيحط النص المشكّل على كل ويدجت مربوط بالمتغير، من غير ما يلمس قيمته."""
    root = tkinter._default_root
    if root is None:
        return
    stack = [root]
    while stack:
        widget = stack.pop()
        try:
            stack.extend(widget.winfo_children())
        except Exception:
            continue
        try:
            bound = str(widget.cget("textvariable"))
        except Exception:
            continue
        if bound and bound == variable_name:
            try:
                widget.configure(textvariable="", text=shaped)
            except Exception:
                pass


def install():
    """بيركّب التشكيل على كل الويدجت. بيرجّع دالة ترجّع الحالة زي ما كانت."""
    import tkinter

    original_options = tkinter.Misc._options
    original_entry_insert = tkinter.Entry.insert
    original_text_insert = tkinter.Text.insert
    original_variable_set = tkinter.Variable.set

    def _options(self, cnf, kw=None):
        flat = original_options(self, cnf, kw)
        pairs = _transform_options(_pairs(flat))
        rebuilt = []
        for key, value in pairs:
            rebuilt.extend([key, value])
        return tuple(rebuilt)

    def entry_insert(self, index, string):
        return original_entry_insert(self, index, shape(string))

    def text_insert(self, index, chars, *args):
        return original_text_insert(self, index, shape(chars), *args)

    def variable_set(self, value):
        # المتغير بيفضل زي ما هو: الكود بيقرا القيمة منه بـget()، وقيم الفروع
        # بتتقارن بالاسم العربي الخام. تشكيل القيمة بيحصل في set_dropdown بس.
        return original_variable_set(self, value)

    tkinter.Misc._options = _options
    tkinter.Entry.insert = entry_insert
    tkinter.Text.insert = text_insert
    tkinter.Variable.set = variable_set

    def uninstall():
        tkinter.Misc._options = original_options
        tkinter.Entry.insert = original_entry_insert
        tkinter.Text.insert = original_text_insert
        tkinter.Variable.set = original_variable_set

    return uninstall

def style_dropdown(proxy, value):
    """
    يخلي القائمة المنسدلة ترسم القيمة العربية صح، والقيمة الخام تفضل متاحة.

    قوائم الشاشة بترسم من textvariable مباشرة، فمابتعديش على دالة التشكيل.
    بنكتب الشكل في المتغير عشان الويدجت يرسمه، وبنخلي get() ترجّع القيمة
    الخام، لأن البرنامج بيقارنها بأسماء الفروع وبيرسلها للاستعلام.
    """
    shaped = shape(value)
    proxy.set(shaped)
    try:
        proxy.get = lambda: value
    except Exception:
        pass
    return shaped

def style_premium_select(proxy, value):
    """
    نفس style_dropdown بس للقوائم المركبة (_PremiumSelectProxy).

    الليبل جوه الصندوق مربوط بـtextvariable، والتشكيل بيلغي الربط وقت الإنشاء،
    فبنكتب النص المشكّل على الليبل نفسه. get() بترجع القيمة الخام زي ما الكود بيتوقع.
    """
    shaped = shape(value)
    try:
        proxy.set(shaped)
    except Exception:
        pass
    try:
        proxy.get = lambda: value
    except Exception:
        pass
    box = getattr(proxy, "_box", None) or getattr(proxy, "_anchor", None)
    if box is not None:
        try:
            children = box.winfo_children()
        except Exception:
            children = []
        for child in children:
            if "Label" in type(child).__name__:
                try:
                    child.configure(text=shaped)
                except Exception:
                    pass
    return shaped
