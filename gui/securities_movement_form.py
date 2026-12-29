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
"""
import datetime

import customtkinter as ctk

import identity
import screen_queries

from gui.constants import FIB_GREEN, TEXT_DARK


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

        title = "إضافة أسهم" if kind == screen_queries.SECURITIES_ADD else "خصم أسهم"
        self.title(title)
        self.geometry("460x360")
        self.resizable(False, False)
        try:
            self.transient(master)
            self.grab_set()
        except Exception:  # مش نافذة حقيقية (اختبار) — مفيش مشكلة
            pass

        header = ctk.CTkLabel(self, text=title, font=("Segoe UI", 20, "bold"),
                              text_color=FIB_GREEN)
        header.pack(pady=(18, 6))

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="x", padx=24, pady=6)

        self.shares_entry = ctk.CTkEntry(body, font=("Segoe UI", 15, "bold"),
                                         justify="center", width=200, height=40,
                                         placeholder_text="عدد الأسهم...",
                                         border_color="#CBD5E1")
        self.shares_entry.pack(pady=(0, 10))
        ctk.CTkLabel(body, text="عدد الأسهم:", font=("Segoe UI", 14, "bold"),
                     text_color=TEXT_DARK).pack()

        self.moment_label = ctk.CTkLabel(body, text=self._moment_text(),
                                         font=("Segoe UI", 14, "bold"), text_color=TEXT_DARK)
        self.moment_label.pack(pady=(12, 0))
        ctk.CTkLabel(body, text="تاريخ ووقت الحركة:", font=("Segoe UI", 12, "bold"),
                     text_color="#64748B").pack()

        self.employee_label = ctk.CTkLabel(body, text=employee or "—",
                                           font=("Segoe UI", 14, "bold"), text_color=TEXT_DARK)
        self.employee_label.pack(pady=(12, 0))
        ctk.CTkLabel(body, text="كود الموظف اللي سجل الحركة:", font=("Segoe UI", 12, "bold"),
                     text_color="#64748B").pack()

        actions = ctk.CTkFrame(self, fg_color="transparent")
        actions.pack(pady=14)
        ctk.CTkButton(actions, text="حفظ", font=("Segoe UI", 15, "bold"),
                      fg_color=FIB_GREEN, hover_color="#004426", text_color="#FFFFFF",
                      width=130, height=40, command=self._save).pack(side="left", padx=8)
        ctk.CTkButton(actions, text="إلغاء", font=("Segoe UI", 15, "bold"),
                      fg_color="#94A3B8", hover_color="#64748B", text_color="#FFFFFF",
                      width=130, height=40, command=self.destroy).pack(side="left", padx=8)

        self._tick()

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
