# -*- coding: utf-8 -*-
"""
فورم تسجيل حركة أوراق مالية (إضافة / خصم) — ويدجت مستقل عن الصفحة.

مفصول عن ``gui/pages/securities_movement.py`` عن قصد: سجل الشاشات في
``gui/pages/__init__.py`` بيعتبر أي كلاس في ملف صفحة شاشة لازم تكون مسجّلة،
والفورم مش شاشة في السايد بار.

الفورم فيه اللي محمد طلبه بالحرف:
- عدد الأسهم (المستخدم بيكتبه).
- تاريخ ووقت الحركة، بيتعرضوا محدّثين لحد لحظة الحفظ.
- كود الموظف اللي سجل الحركة، بيتقرا من سيتركس (``identity.current_identity``)
  وبيبان على طول لما الموظف يفتح الفورم.

الشكل: عنوان واضح، ومربع واحد كبير لعدد الأسهم (هو اللي الموظف جاي يكتبه)،
وبعده سطرين معلومات هادين، وزرار أساسي واحد وزرار إلغاء. مفيش زينة زيادة.
"""
import datetime

import customtkinter as ctk

import identity
import screen_queries

from gui.constants import (
    CARD_BG, FIB_GOLD, FIB_GOLD_TEXT, FIB_GREEN, FIB_GREEN_DARK, TEXT_DARK, TEXT_MUTED,
)

RADIUS_CARD = 14
RADIUS_FIELD = 10
BORDER_SOFT = "#E2E8F0"
BORDER_FIELD = "#CBD5E1"
META_BG = "#F8FAFC"


def _font(size, weight="normal"):
    return ("Segoe UI", size, weight)


class MovementRejected(Exception):
    """حركة اترفضت قبل أي كتابة: تكرار، أو رصيد مش مسموح."""


class MovementForm(ctk.CTkToplevel):
    """فورم الإضافة أو الخصم: عدد الأسهم + التاريخ والوقت + كود الموظف."""

    def __init__(self, master, kind, employee, on_save):
        super().__init__(master)
        self._kind = kind
        self._on_save = on_save
        self._employee = employee
        self._tick_job = None

        self._accent = FIB_GREEN if kind == screen_queries.SECURITIES_ADD else FIB_GOLD
        self._accent_text = "#FFFFFF" if kind == screen_queries.SECURITIES_ADD else FIB_GOLD_TEXT

        title = "إضافة أسهم" if kind == screen_queries.SECURITIES_ADD else "خصم أسهم"
        self.title(title)
        self.geometry("520x400")
        self.resizable(False, False)
        self.configure(fg_color=CARD_BG)
        try:
            self.transient(master)
            self.grab_set()
        except Exception:  # مش نافذة حقيقية (اختبار) — مفيش مشكلة
            pass

        self._build(title)

        self._tick()

    # =========================================================
    # 🎨 البناء
    # =========================================================
    def _build(self, title):
        # شريط لون رفيع فوق: أخضر للإضافة وذهبي للخصم — إشارة واحدة للنوع
        ctk.CTkFrame(self, fg_color=self._accent, height=4, corner_radius=0).pack(fill="x")

        head = ctk.CTkFrame(self, fg_color="transparent")
        head.pack(fill="x", padx=26, pady=(18, 4))

        ctk.CTkLabel(head, text=title, font=_font(20, "bold"),
                     text_color=TEXT_DARK).pack(side="right")

        badge = "إضافة" if self._kind == screen_queries.SECURITIES_ADD else "خصم"
        ctk.CTkLabel(head, text=badge, font=_font(11, "bold"),
                     fg_color=self._accent, text_color=self._accent_text,
                     corner_radius=999).pack(side="right", padx=(10, 0), ipadx=10, ipady=3)

        ctk.CTkLabel(self, text="عدد الأسهم", font=_font(11, "bold"),
                     text_color=TEXT_MUTED).pack(anchor="e", padx=26, pady=(10, 4))

        self.shares_entry = ctk.CTkEntry(
            self, font=_font(20, "bold"), justify="center", width=468, height=56,
            corner_radius=RADIUS_FIELD, border_color=BORDER_FIELD,
            placeholder_text="اكتب عدد الأسهم...",
        )
        self.shares_entry.pack(padx=26)

        meta = ctk.CTkFrame(self, fg_color=META_BG, corner_radius=RADIUS_CARD,
                            border_width=1, border_color=BORDER_SOFT)
        meta.pack(fill="x", padx=26, pady=(18, 0))

        moment_row = ctk.CTkFrame(meta, fg_color="transparent")
        moment_row.pack(fill="x", padx=16, pady=(12, 4))
        self.moment_label = ctk.CTkLabel(moment_row, text=self._moment_text(),
                                         font=_font(14, "bold"), text_color=TEXT_DARK)
        self.moment_label.pack(side="left")
        ctk.CTkLabel(moment_row, text="تاريخ ووقت الحركة", font=_font(11, "bold"),
                     text_color=TEXT_MUTED).pack(side="right")

        ctk.CTkFrame(meta, fg_color=BORDER_SOFT, height=1, corner_radius=0).pack(
            fill="x", padx=16)

        employee_row = ctk.CTkFrame(meta, fg_color="transparent")
        employee_row.pack(fill="x", padx=16, pady=(8, 12))
        self.employee_label = ctk.CTkLabel(employee_row, text=self._employee or "—",
                                           font=_font(14, "bold"), text_color=TEXT_DARK)
        self.employee_label.pack(side="left")
        ctk.CTkLabel(employee_row, text="كود الموظف اللي سجل الحركة", font=_font(11, "bold"),
                     text_color=TEXT_MUTED).pack(side="right")

        actions = ctk.CTkFrame(self, fg_color="transparent")
        actions.pack(fill="x", padx=26, pady=(20, 18))

        ctk.CTkButton(actions, text="حفظ", font=_font(15, "bold"),
                      fg_color=FIB_GREEN, hover_color=FIB_GREEN_DARK, text_color="#FFFFFF",
                      width=150, height=46, corner_radius=RADIUS_FIELD,
                      command=self._save).pack(side="right")

        ctk.CTkButton(actions, text="إلغاء", font=_font(14, "bold"),
                      fg_color=CARD_BG, hover_color="#F1F5F9", text_color=TEXT_MUTED,
                      border_width=1, border_color=BORDER_FIELD,
                      width=120, height=46, corner_radius=RADIUS_FIELD,
                      command=self.destroy).pack(side="right", padx=(0, 10))

    # =========================================================
    # ⏱️ الوقت والموظف
    # =========================================================
    @staticmethod
    def _moment_text():
        return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    def _tick(self):
        """التاريخ والوقت بيفضلوا محدّثين لحد لحظة الحفظ."""
        try:
            self.moment_label.configure(text=self._moment_text())
            self._tick_job = self.after(1000, self._tick)
        except Exception:  # الفورم اتقفل
            pass

    def _save(self):
        if self._on_save(self._kind, self.shares_entry.get()):
            self.destroy()

    def destroy(self):
        if self._tick_job is not None:
            try:
                self.after_cancel(self._tick_job)
            except Exception:
                pass
            self._tick_job = None
        super().destroy()


def current_employee():
    """كود الموظف اللي فاتح البرنامج على سيتركس (نفس اللي بيتسجل في اللوج)."""
    return identity.current_identity()["user"]
