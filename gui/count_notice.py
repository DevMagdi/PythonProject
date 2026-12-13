# -*- coding: utf-8 -*-
"""
سطر «معروض أول N من M» على أي شاشة.

الشاشات اللي ماعندهاش جدول مشترك بتحتاج سطر واحد يقول للمستخدم إن فيه صفوف
أكتر على السيرفر، وإلا السقف يبقى صامت — وده نفس عيب TOP 5000 اللي بدأنا بيه.
"""
import customtkinter as ctk

from gui.constants import TEXT_MUTED
from gui.query_cap import count_line

LABEL_ATTR = "_count_notice_label"


def announce(parent, shown, more=False, total=None):
    """
    يحط (أو يحدّث) سطر العدد فوق منطقة النتائج.

    بيرجّع الليبل، أو None لو الواجهة مش متاحة (وقت الاختبارات مثلاً).
    """
    if parent is None:
        return None
    text = count_line(shown, total=total, more=more)
    old = getattr(parent, LABEL_ATTR, None)
    if old is not None:
        try:
            if str(old.cget("text")) == text:
                return old
            old.destroy()
        except Exception:
            pass
        try:
            setattr(parent, LABEL_ATTR, None)
        except Exception:
            pass

    try:
        label = ctk.CTkLabel(parent, text=text, font=("Segoe UI", 12, "bold"),
                             text_color=TEXT_MUTED, anchor="e")
    except Exception:
        return None

    children = [child for child in parent.winfo_children() if child is not None]
    packed = False
    if children:
        try:
            label.pack(side="top", fill="x", padx=10, pady=(0, 4), before=children[0])
            packed = True
        except Exception:
            packed = False
    if not packed:
        # لو الرسم فوق أول عنصر فشل، السطر ينزل فوق الكل بدل ما يختفي
        try:
            label.pack(side="top", fill="x", padx=10, pady=(0, 4))
        except Exception:
            try:
                label.destroy()
            except Exception:
                pass
            return None

    try:
        setattr(parent, LABEL_ATTR, label)
    except Exception:
        pass
    return label


def clear(parent):
    """يشيل سطر العدد (لما البحث يتفضّى أو يفشل)."""
    if parent is None:
        return
    old = getattr(parent, LABEL_ATTR, None)
    if old is not None:
        try:
            old.destroy()
        except Exception:
            pass
        try:
            setattr(parent, LABEL_ATTR, None)
        except Exception:
            pass
