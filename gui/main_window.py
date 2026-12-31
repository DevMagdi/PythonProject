# -*- coding: utf-8 -*-
"""
MainWindow — النافذة الرئيسية للتطبيق (كانت FGSApp في gui.py الأصلي).

المسؤوليات:
- بناء السايد بار من MENU_STRUCTURE (المصدر الوحيد لقائمة الشاشات).
- التنقل الديناميكي بين الشاشات عبر show_page() مع Lazy Loading
  (كل شاشة تُنشأ عند أول فتح لها فقط من PAGE_REGISTRY).
- إدارة الترخيص / Security Monitor / Exposure للعمليات الخلفية.
- الوصول المشترك لقاعدة البيانات (_get_db_connection) وتحميل الفروع (nuwairy_load_branches).
"""
import contextlib
import csv
import importlib
import json
import logging
import os
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

import customtkinter as ctk
import pandas as pd
from sqlalchemy import text
from PIL import Image

from gui import branch_loader
from gui.constants import *          # FIB_GREEN, FIB_GOLD, COLOR_*, HAS_PANDAS, resource_path, ...
from gui.pages import PAGE_REGISTRY  # السجل المركزي للشاشات (Lazy Factory)
from utils import EnterpriseLogger, safe_table
from etl_logic import duplicate_cell_text
from database import DatabaseEngine, DatabaseUnavailable, FailureCache, engine_or_raise
from version import version_label

import app_paths
import config_store
import license_footer
from audit_log import (
    LEVEL_ERROR, LEVEL_STEP, LEVEL_WARN, configure as configure_audit,
    current_context, get_step_logger, mask_value,
)

# ========================================================
# 🗂️ MENU_STRUCTURE — المصدر الوحيد لقائمة السايد بار
# إضافة شاشة جديدة = سطر هنا + سطر واحد في gui/pages/__init__.py (PAGE_REGISTRY)
# ========================================================
MENU_STRUCTURE = [
    ("📂 الحسابات العامة", [
        ("استعلام الحسابات", "nuwairy"),
        ("أستاذ الحسابات العام", "gl_inquiry"),
    ]),
    ("👥 خدمة العملاء", [
        ("بحث عن عميل", "customer"),
        ("بحث برصيد العميل", "customer_balance"),
        ("الشهادات الملغاة برقم العميل", "cancelled_certs"),
        ("الاستفسار عن التوكيلات", "mandates"),
        ("الاستفسار عن تعليمات عميل", "instructions"),
        ("الشيكات الموقوفة", "stopped_cheques"),
        ("الشيكات المرفوضة", "rejected_cheques"),
        ("الشيكات والكمبيالات", "cheques_and_promissory"),
    ]),
    ("📄 التوظيف", [
        ("بحث التوظيف المحلي", "local_recruitment"),
        ("الاستفسار عن الشيكات المرتدة", "returned_cheques"),
        ("الاستفسار عن العملاء المتعثرين", "defaulted_clients"),
        ("الاستفسار عن خطابات الضمان", "guarantees"),
        ("الاستفسار عن عملاء الجدارة الائتمانية", "creditworthiness"),
        ("الاستفسار عن إجمالي التزامات عميل", "total_liabilities_inquiry"),
        ("الاستفسار عن الضمانات لعميل", "customer_collaterals_inquiry"),
        ("الاستفسار عن الكفلاء", "sponsors_inquiry"),
        ("الاستفسار عن سابقة تعاملات عميل", "client_history"),
    ]),
    ("📄 الارباح والمساهمين", [
        ("الاستفسار الأبجدي عن عملاء مساهمين", "contributing_clients"),
        ("أرباح كوبونات الأسهم", "coupons_profit"),
    ]),
    ("العلاج الطبي", [
        ("الاستفسار الأبجدي عن الموظفين واسرهم", "alphabetical_employees_families"),
        ("الاستفسار عن أرصدة العلاج الطبي للموظفين", "medical_balances_inquiry"),
        ("الاستفسار عن حركة فواتير العلاج الطبي", "medical_bills_movement"),
    ]),
    ("الاجازات والاستحقاقات", [
        ("الاستفسار عن إجازات الموظف السابقة", "previous_leaves_inquiry"),
        ("الاستفسار عن اجمالي إجازات الموظف السابقة", "leaves_movement"),
        ("الاستحقاقات", "entitlements_basic_data"),
    ]),
    ("الأوراق المالية", [
        ("تسجيل شركات الأوراق المالية", "brokerage_companies"),
        ("حركة أوراق مالية", "securities_movement"),
    ]),
    ("📜 المضاربات", [
        ("صكوك المضاربة الشرعية", "mudarabasukuk"),
    ]),
]


BRANCHES_QUERY = """
    SELECT BranchCode, BranchName, TableName
    FROM [dbo].[TBL_Branches]
    WHERE BranchName IS NOT NULL
"""


# عرض اللوجو في السايدبار (بالبكسل المنطقي). الارتفاع بيتحسب من نسبة أبعاد
# الصورة نفسها، فاللوجو مايتضغطش ولا يتمدد (محمد، 31 ديسمبر).
SIDEBAR_LOGO_WIDTH = 150


def logo_display_size(source_size, width=SIDEBAR_LOGO_WIDTH):
    """
    (عرض, ارتفاع) اللوجو بنسبة أبعاده الأصلية.

    كان بيتحط في مقاس ثابت (132×38) لنسبة أبعاد 3.5، واللوجو الحقيقي 400×349
    (نسبة 1.15) — فالنتيجة كانت لوجو مضغوط طوليًا ومش مفهوم.
    """
    source_w, source_h = int(source_size[0]), int(source_size[1])
    if source_w <= 0 or source_h <= 0:
        raise ValueError("مقاس صورة اللوجو غير صالح")
    width = int(width)
    height = max(1, int(round(width * source_h / float(source_w))))
    return width, height


def sidebar_logo_image(path=None, width=SIDEBAR_LOGO_WIDTH):
    """
    صورة اللوجو جاهزة للعرض، بنسبة أبعادها الأصلية.

    بتقرا logo.png — أعلى دقة في الريبو (400×349، بخلفية شفافة) — والـjpg
    نفس المقاس بجودة أقل. الخلفية الشفافة بتتركب على أبيض السايدبار، فألوان
    اللوجو الأخضر والذهبي بتبان زي ما هي.
    """
    img_path = path or resource_path("logo.png")
    image = Image.open(img_path)
    if image.mode != "RGBA":
        image = image.convert("RGBA")
    size = logo_display_size(image.size, width)
    return ctk.CTkImage(light_image=image, dark_image=image, size=size), size


class MainWindow(ctk.CTk):
    """النافذة الرئيسية للتطبيق — السايد بار + منطقة المحتوى + التنقل."""

    def __init__(self, license_data=None):
        super().__init__()

        self.license_info = license_data

        # بيانات افتراضية لو مفيش ترخيص
        if license_data is None:
            self.lic_data = {
                "active": False,
                "expiry": "N/A"
            }
        else:
            self.lic_data = license_data

        # 📝 1. تهيئة دفتر التسجيل أولاً
        self.sys_logger = EnterpriseLogger()
        self.sys_logger.log("✅ تم فتح البرنامج وبدء جلسة جديدة.")

        # 🗄️ 2. السجل المركزي (كل خطوة في كل شاشة) + مصدر الإعدادات
        self.shared_config = config_store.SharedConfig.load()
        self.user_settings = config_store.UserSettings.load()
        self.effective = config_store.effective_settings(self.shared_config, self.user_settings)
        try:
            self.audit = configure_audit(audit_settings=self.effective.get("audit"))
        except Exception:
            self.audit = get_step_logger()
        self.audit.step(
            screen="startup",
            step="open",
            description="بدء جلسة جديدة | " + self.shared_config.source.describe(),
            status="OK" if self.shared_config.source.ok else "ERROR",
            level=LEVEL_STEP if self.shared_config.source.ok else LEVEL_WARN,
            detail="; ".join(self.shared_config.source.warnings) or None,
        )
        if self.user_settings.load_error:
            self.sys_logger.log(f"⚠️ إعدادات المستخدم: {self.user_settings.load_error}", "WARNING")

        # Window Setup
        self.title("Faisal Islamic Bank | Data Integration Hub")
        # مقاس النافذة من الشاشة الحقيقية، مش رقم ثابت: على ويندوز بتكبير ١٢٥٪
        # أو ١٥٠٪ الشاشة الفعلية أصغر من 1440×880، والنافذة اللي أكبر من الشاشة
        # بيتقطع الجزء اللي تحت منها. والحد الأدنى القديم (1024×640) كان بيفرض
        # القطع ده حتى مع zoomed، لأن 640 أطول من مساحة العمل على شاشة قصيرة.
        # فبنحسب من winfo_screenwidth/height ناقص هامش، والحد الأدنى بيتقصّ معاها.
        try:
            screen_w = int(self.winfo_screenwidth() or 1024)
            screen_h = int(self.winfo_screenheight() or 768)
        except Exception:
            screen_w, screen_h = 1024, 768
        win_w = max(900, min(1440, screen_w - 24))
        win_h = max(520, min(880, screen_h - 80))
        self.geometry(f"{win_w}x{win_h}+0+0")
        self.minsize(min(1024, win_w), min(640, win_h))
        # تكبير Tk من الـDPI الفعلي: 96 → 1.0، 120 → 1.25، 144 → 1.5
        try:
            dpi = float(self.winfo_fpixels("1i"))
            if dpi > 0:
                self.tk.call("tk", "scaling", dpi / 72.0)
        except Exception:
            pass
        try:
            self.state("zoomed")
        except Exception:
            pass
        self.configure(fg_color=COLOR_BG)

        # ربط دالة الإغلاق الآمن
        self.protocol("WM_DELETE_WINDOW", self.on_closing)

        try:
            self.iconbitmap(resource_path("logo.ico"))
        except Exception:
            pass

        # 💡 تهيئة المتغيرات الأساسية
        self.folder_path_var = tk.StringVar()
        self.server_val = ""
        self.db_val = ""
        self.user_val = ""  # لضمان عدم وجود خطأ لو الدالة استدعتهم
        self.pass_val = ""

        # 🔥 التعديل السحري: تحميل الإعدادات فوراً قبل بناء الواجهة
        try:
            self.load_config_from_json()
        except Exception as e:
            self.sys_logger.log(f"⚠️ تنبيه: لم يتم تحميل ملف الإعدادات عند البداية: {e}", "WARNING")

        # Grid Layout (RTL): العمود 0 (اليسار) يتمدد للشاشات — العمود 1 (اليمين) للسايد بار
        self.grid_columnconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=0)
        self.grid_rowconfigure(0, weight=1)

        # 2. نظام الصفحات — Lazy Loading: لا تُنشأ أي شاشة هنا!
        self.pages = {}          # page_key -> page instance (يُملأ تدريجياً)
        self.nav_buttons = {}    # page_key -> زر السايد بار الخاص بها
        self._setup_content_area()

        # 3. Setup Sidebar
        self.setup_sidebar()

        # 4. تشغيل المراقب الأمني لو الرخصة فعالة
        if self.lic_data.get("active"):
            self.start_security_monitor()

            # Open Account Inquiry instead
            self.show_page("nuwairy")

    def _setup_content_area(self):
        """الحاوية الرئيسية اللي بتتعرض فيها الشاشات (تُنشأ مرة واحدة فقط)."""
        self.content_area = ctk.CTkFrame(self, fg_color="transparent")
        self.content_area.grid(row=0, column=0, sticky="nsew", padx=30, pady=30)

    # ========================================================
    # 🧭 التنقل الديناميكي (Lazy Loading) — لا توجد أي قوائم يدوية هنا
    # ========================================================
    def show_page(self, name):
        """إظهار شاشة بالاسم — إنشاء عند أول فتح فقط.

        - يُخفي كل الشاشات المُنشأة.
        - ينشئ الشاشة المطلوبة من PAGE_REGISTRY عند أول استدعاء.
        - يُبرز زرها ويستدعي on_show() (تحميل الفروع مثلاً).
        """
        if name not in PAGE_REGISTRY:
            logging.error("شاشة غير معروفة في PAGE_REGISTRY: %s", name)
            if hasattr(self, 'sys_logger'):
                self.sys_logger.log(f"❌ شاشة غير معروفة: {name}", "ERROR")
            return

        if hasattr(self, 'sys_logger'):
            self.sys_logger.log(f"🔄 المستخدم انتقل إلى شاشة: {name}")

        # 🧭 كل خطوة على كل شاشة: التنقل نفسه بيتسجل، والسياق بيتبعت مع أي SQL بعد كده
        if hasattr(self, 'audit'):
            self.audit.set_screen(name)
            self.audit.step(screen=name, step="navigate", description=f"فتح شاشة [{name}]")

        # 1. إخفاء كل الصفحات الحالية
        for page in self.pages.values():
            page.pack_forget()

        # ⏱️ قياس زمن البناء — مقفول افتراضياً (FIB_UI_TIMING=1 أو app_settings.ui_timing)
        from gui import timing

        timing_on = timing.enabled(getattr(self, "effective", None))
        started = timing.start() if timing_on else None

        # 2. إنشاء الصفحة عند أول فتح فقط (Lazy Loading)
        if name not in self.pages:
            page = self._create_page(name)
            if page is None:
                return  # الخطأ اتسجّل في الـ log وفي نافذة تنبيه
            self.pages[name] = page

        # 3. إظهار الشاشة + إبراز زرها
        page = self.pages[name]
        page.pack(fill="both", expand=True)
        self._highlight_button(name)

        if timing_on:
            timing.log_page(
                name, timing.elapsed_ms(started),
                rows=timing.row_count_of(page), widgets=timing.count_widgets(page),
                logger=getattr(self, "audit", None),
            )

        # 4. hook تلقائي لكل شاشة (إعادة تحميل الفروع مثلاً)
        try:
            page.on_show()
        except Exception as exc:
            if hasattr(self, 'sys_logger'):
                self.sys_logger.log(f"⚠️ on_show لشاشة {name} فشلت: {exc}", "WARNING")

    def _create_page(self, page_key):
        """Factory: ينشئ الشاشة من PAGE_REGISTRY بالاستيراد الكسول."""
        spec = PAGE_REGISTRY.get(page_key)
        if spec is None:
            logging.error("شاشة غير معروفة في PAGE_REGISTRY: %s", page_key)
            if hasattr(self, 'sys_logger'):
                self.sys_logger.log(f"❌ شاشة غير معروفة: {page_key}", "ERROR")
            return None

        module_path, class_name = spec.split(":")
        try:
            module = importlib.import_module(module_path)
            page_class = getattr(module, class_name)
            page = page_class(self.content_area, app=self)
            self._instrument_page(page_key, page)
            return page
        except Exception as exc:
            logging.exception("فشل إنشاء الشاشة %s", page_key)
            if hasattr(self, 'audit'):
                self.audit.step(screen=page_key, step="open", description=f"تعذر فتح الشاشة [{page_key}]",
                                status="ERROR", level=LEVEL_ERROR, detail=str(exc))
            messagebox.showerror("خطأ", f"تعذر فتح الشاشة [{page_key}]:\n{exc}")
            return None

    # ========================================================
    # 🗄️ تسجيل خطوات كل شاشة — من غير تعديل ملفات الشاشات
    # ========================================================
    def _instrument_page(self, page_key, page):
        """
        يلف دوال الشاشة المشتركة (on_search / on_show / run_async) عشان كل خطوة
        تتسجل بوصفها، وأي SQL بيتنفذ في الخلفية ياخد سياق الشاشة والخطوة الصح.
        """
        audit = getattr(self, "audit", None)
        if audit is None or page is None:
            return page

        original_search = getattr(page, "on_search", None)
        if callable(original_search) and not getattr(page, "_fgs_search_instrumented", False):
            def logged_search(*args, _original=original_search, _key=page_key, **kwargs):
                description = f"بحث في شاشة [{_key}] " + self._describe_search_inputs(page)
                started = time.perf_counter()
                # رقم ربط واحد بيجمع: الكليك -> الخطوة -> كل جملة SQL -> النتيجة
                with audit.action_scope(_key, "search", description):
                    with audit.step_scope(_key, "search", description):
                        try:
                            result = _original(*args, **kwargs)
                        except Exception as exc:
                            audit.step(screen=_key, step="search", description=description,
                                       status="ERROR", level=LEVEL_ERROR, detail=str(exc),
                                       duration_ms=int((time.perf_counter() - started) * 1000))
                            raise
                        audit.step(screen=_key, step="search", description=description,
                                   status="OK", duration_ms=int((time.perf_counter() - started) * 1000))
                        return result

            page.on_search = logged_search
            page._fgs_search_instrumented = True

        original_show = getattr(page, "on_show", None)
        if callable(original_show):
            def logged_show(*args, _original=original_show, _key=page_key, **kwargs):
                with audit.step_scope(_key, "show", f"عرض شاشة [{_key}]"):
                    return _original(*args, **kwargs)

            page.on_show = logged_show

        original_run_async = getattr(page, "run_async", None)
        if callable(original_run_async):
            def logged_run_async(work, on_success, _original=original_run_async):
                context = current_context()
                screen = audit.current_screen()
                step = (context.step if context is not None else None) or "search"
                correlation = audit.current_correlation()

                def contextual_work():
                    # الخيط الجديد بياخد نفس الشاشة والخطوة ورقم الربط
                    with audit.step_scope(screen, step, None, correlation_id=correlation):
                        return work()

                return _original(contextual_work, on_success)

            page.run_async = logged_run_async

        # 🚦 حارس الأداء: أي استعلام داتابيز على خيط الواجهة بيتسجل كتحذير
        # (ده اللي بيسبب اللاج — بنمنعه وبنكتشفه لو رجع تاني)
        for method_name in ("_get_db_connection", "get_engine"):
            original = getattr(page, method_name, None)
            if not callable(original) or getattr(page, f"_fgs_guard_{method_name}", False):
                continue
            setattr(page, f"_fgs_guard_{method_name}", True)

            def guarded(*args, _original=original, _name=method_name, **kwargs):
                if threading.current_thread() is threading.main_thread():
                    audit.step(screen=audit.current_screen(), step="db_on_ui_thread",
                               description=f"نداء {_name} على خيط الواجهة — لازم يتنفذ في run_async",
                               status="WARN", level=LEVEL_WARN)
                return _original(*args, **kwargs)

            page.__dict__[method_name] = guarded
        return page

    @staticmethod
    def _describe_search_inputs(page):
        """وصف مدخلات البحث بأسماء الحقول وقيم مقنّعة (مفيش أرقام حسابات في اللوج)."""
        parts = []
        try:
            for name, widget in list(vars(page).items()):
                if not isinstance(widget, ctk.CTkEntry):
                    continue
                try:
                    value = widget.get().strip()
                except Exception:
                    continue
                if value:
                    parts.append(f"{name}={mask_value(value)}")
        except Exception:
            return ""
        return ("| " + " ".join(parts)) if parts else ""

    def _page_attr(self, page_key, attr, default=None):
        """Attribute من داخل صفحة — يرجع default لو الصفحة لم تُنشأ بعد (Lazy Loading)."""
        pages = getattr(self, "pages", None)  # قد يستدعى قبل إنشاء self.pages أثناء الإقلاع
        page = pages.get(page_key) if pages else None
        return getattr(page, attr, default) if page is not None else default

    def _ui(self, page_key, name, default=None):
        """Resolve a UI element that may live on MainWindow or on a lazily-created page.

        يحاول أولًا على النافذة الرئيسية ثم على الصفحة المطلوبة، مع دعم الشاشات
        القديمة التي تفوض خصائصها إلى النافذة الرئيسية.
        """
        if hasattr(self, name):
            value = getattr(self, name)
            if value is not None:
                return value
        return self._page_attr(page_key, name, default)

    def _highlight_button(self, active_key):
        """تلوين زر الشاشة النشطة في السايد بار وإرجاع الباقي للوضع الطبيعي."""
        for key, button in self.nav_buttons.items():
            if key == active_key:
                button.configure(fg_color=FIB_GREEN, text_color="white")
            else:
                button.configure(fg_color="transparent", text_color=COLOR_TEXT_MAIN)

    # ========================================================
    # 🧭 السايد بار — يُبنى بالكامل من MENU_STRUCTURE
    # ========================================================
    def setup_sidebar(self):
        # 1️⃣ عرض السايد بار — أضيق من الأول (244 بدل 280) عشان المحتوى ياخد مساحته.
        # العرض ده محسوب على أطول عنوان في القائمة («الاجازات والاستحقاقات») بخط 11
        # عريض = 222px، والمتاح 232px، فمفيش نص بيتقص عند حرف الـ RTL.
        self.sidebar = ctk.CTkFrame(self, width=244, corner_radius=0, fg_color=COLOR_WHITE)
        self.sidebar.grid(row=0, column=1, sticky="nsew")
        self.sidebar.grid_propagate(False)

        self.sidebar.grid_rowconfigure(2, weight=1)

        # 1. Logo Area — اللوجو بنسبته الأصلية على خلفية بيضا نضيفة.
        # قبل كده كان مقاسه ثابت (132×38) على صورة 400×349، فكان مضغوط ومش مفهوم.
        logo_frame = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        logo_frame.grid(row=0, column=0, pady=(14, 10), padx=8, sticky="ew")

        try:
            self.logo_image, self.logo_size = sidebar_logo_image()
            logo_plate = ctk.CTkFrame(logo_frame, fg_color=COLOR_WHITE, corner_radius=12,
                                      border_width=1, border_color="#EEF2F6")
            logo_plate.pack()
            ctk.CTkLabel(logo_plate, text="", image=self.logo_image).pack(padx=10, pady=8)
        except Exception:
            self.logo_size = None
            ctk.CTkLabel(logo_frame, text="FIB SYSTEM", font=("Arial", 20, "bold"), text_color=FIB_GREEN).pack()

        ctk.CTkFrame(self.sidebar, height=2, fg_color=FIB_GOLD).grid(row=1, column=0, sticky="ew", padx=12,
                                                                     pady=(0, 8))

        # ==========================================
        # 2. Menu Buttons — المصدر الوحيد: MENU_STRUCTURE
        # ==========================================
        self.menu_container = ctk.CTkScrollableFrame(self.sidebar, fg_color="transparent")
        self.menu_container.grid(row=2, column=0, sticky="nsew", padx=0, pady=0)

        self.sub_menus = {}

        for category, items in MENU_STRUCTURE:
            self.create_collapsible_menu(category, items)

        # ==========================================
        # 🆔 الإعدادات والترخيص — سطرين نص بس في آخر السايد بار:
        #   1) حالة الإعدادات   2) الترخيص (تاريخ الانتهاء + الأيام الباقية)
        # من غير كارت ولا إطار ولا خلفية ولا صندوق — النص على خلفية السايد بار
        # مباشرة، عشان ماياكلش مساحة من الشاشة.
        self.lbl_config_source = ctk.CTkLabel(
            self.sidebar, text="الإعدادات: ...", font=("Segoe UI", 10), text_color=TEXT_SIDEBAR_SOFT,
            justify="center", wraplength=214, height=18,
        )
        self.lbl_config_source.grid(row=10, column=0, padx=14, pady=(0, 2), sticky="ew")
        self._refresh_config_status()

        # 📅 سطر الترخيص: تاريخ الانتهاء والأيام الباقية جنب بعض في سطر واحد.
        # الاتنين بيتقروا من ``self.lic_data`` اللي في الذاكرة — مفيش قراءة ملف
        # ولا استعلام داتابيز، فالتحديث مالوش أي تكلفة على الشاشة.
        # height صغير مقصود: CTkFrame الافتراضي 200px، ولو السطرين فاضيين
        # (ترخيص غير مفعّل) الإطار كان هياخد 200px فاضية ويزق الفوتر لتحت.
        self.lic_line = ctk.CTkFrame(self.sidebar, fg_color="transparent", height=18)
        self.lic_line.grid(row=11, column=0, padx=14, pady=(0, 6), sticky="ew")

        self.lbl_lic_expiry = ctk.CTkLabel(
            self.lic_line, text="", font=("Segoe UI", 10), text_color=TEXT_SIDEBAR_SOFT,
            justify="right", height=18,
        )
        self.lbl_lic_expiry.pack(side="right", padx=(0, 6))
        self.lbl_lic_days = ctk.CTkLabel(
            self.lic_line, text="", font=("Segoe UI", 10), text_color=TEXT_SIDEBAR_BODY,
            justify="right", height=18,
        )
        self.lbl_lic_days.pack(side="right")

        for widget in (self.lic_line, self.lbl_lic_expiry, self.lbl_lic_days):
            widget.bind("<Double-1>", lambda e: self.show_admin_activation_popup())

        self._refresh_license_footer()

        # Footer
        ctk.CTkLabel(self.sidebar, text=f"{version_label()} Enterprise © FGS", font=("Segoe UI", 10),
                     text_color=COLOR_TEXT_FOOTER).grid(
            row=12, column=0, pady=(0, 8)
        )

    def create_collapsible_menu(self, category_text, items):
        # حاوية رئيسية لكل قسم
        category_container = ctk.CTkFrame(self.menu_container, fg_color="transparent")
        # مسافة واحدة متساوية بين كل قسم والتاني — التنفّس من بره مش من جوه
        category_container.pack(fill="x", pady=4, padx=6)

        sub_frame = ctk.CTkFrame(category_container, fg_color="transparent")
        self.sub_menus[category_text] = sub_frame

        # الزرار الرئيسي
        main_btn = ctk.CTkButton(
            category_container,
            text=f"{category_text} ◀",
            font=("Segoe UI", 11, "bold"),
            anchor="e",
            fg_color="#E2E8F0", text_color="#1F2937", hover_color="#CBD5E1",
            height=32, corner_radius=8,
            command=lambda c=category_text: self.toggle_menu(c)
        )
        main_btn.pack(fill="x", padx=0, pady=(0, 2))
        self.sub_menus[f"{category_text}_btn"] = main_btn

        # إنشاء الزراير الفرعية للشاشات + تسجيلها في nav_buttons للإبراز/الإخفاء
        for text, page_name in items:
            sub_btn = ctk.CTkButton(
                sub_frame,
                text=text,
                font=("Segoe UI", 11, "bold"),
                anchor="e",  # المحاذاة لليمين تماماً
                fg_color="transparent", text_color="#334155", hover_color="#F0F9F4",
                height=28, corner_radius=8,
                command=lambda p=page_name: self.show_page(p)
            )
            # نفس المسافة بين كل عنصر والتاني (2) — مفيش عنصر لازق في التاني
            sub_btn.pack(fill="x", padx=(0, 6), pady=2)

            # السجل المركزي للأزرار — لا حاجة لsetattr(self, f"btn_{page_name}")
            self.nav_buttons[page_name] = sub_btn


    def on_closing(self):
        """دالة الإغلاق الآمن لقتل أي عمليات في الخلفية"""
        self.sys_logger.log("🛑 جاري إغلاق النظام...")
        try:
            if hasattr(self, "audit"):
                self.audit.step(screen="startup", step="close", description="إغلاق البرنامج")
                self.audit.flush(timeout=2.0)  # نكتب آخر السجلات قبل الخروج
        except Exception:
            pass
        self.destroy()
        sys.exit(0)  # يغلق كافة الـ Threads المتبقية

    def system_startup(self):
        """Loads config and updates UI immediately"""
        self.load_config_from_json()
        self.refresh_dashboard_data()

    def refresh_dashboard_data(self):
        """Refreshes all data in the background"""
        if not self.lic_data.get("active"):
            return
        threading.Thread(target=self.load_history_data, daemon=True).start()

    def toggle_menu(self, category):
        sub_frame = self.sub_menus[category]
        btn = self.sub_menus[f"{category}_btn"]
        current_text = btn.cget("text")
    
        if sub_frame.winfo_ismapped():
            sub_frame.pack_forget()
            btn.configure(text=current_text.replace("▼", "◀"))
        else:
            sub_frame.pack(fill="x")
            btn.configure(text=current_text.replace("◀", "▼"))

    def show_admin_activation_popup(self):
        """نافذة سرية للأدمن: مكان ملف الترخيص وحالته، وإعادة الفحص بعد تحديثه."""
        import license_verify

        popup = ctk.CTkToplevel(self)
        popup.title("إدارة الترخيص — للأدمن")
        popup.geometry("600x320")
        popup.attributes("-topmost", True)
        popup.resizable(False, False)

        ctk.CTkLabel(popup, text="ملف الترخيص", font=("Segoe UI", 14, "bold")).pack(pady=(22, 6))
        ctk.CTkLabel(
            popup, text=license_verify.license_path(), font=("Consolas", 10),
            text_color="gray", wraplength=540, justify="center",
        ).pack()

        status_label = ctk.CTkLabel(
            popup, text=self._license_status_text(), font=("Segoe UI", 12),
            wraplength=540, justify="center",
        )
        status_label.pack(pady=16)

        def do_reload():
            status = license_verify.check_license()
            self.license_info = status.as_license_data()
            self.lic_data = self.license_info
            status_label.configure(text=self._license_status_text())
            self._refresh_license_footer()
            if status.ok:
                self.deactivate_lockdown_mode()
                popup.destroy()
            else:
                messagebox.showwarning("الترخيص", status.message)

        ctk.CTkButton(
            popup, text="إعادة فحص الملف", fg_color="#C5A059", hover_color="#B58B00",
            command=do_reload,
        ).pack(pady=18)

    def _refresh_license_footer(self):
        """
        بيرسم سطرين الترخيص في الفوتر.

        كل البيانات جاية من ``self.lic_data`` اللي في الذاكرة — مفيش قراءة
        ملف ولا استعلام داتابيز، فالتحديث مالوش أي تكلفة على الشاشة.
        """
        expiry_text, days_text, state = license_footer.footer_lines(self.lic_data)
        self.lbl_lic_expiry.configure(text=expiry_text)
        self.lbl_lic_days.configure(
            text=days_text,
            text_color=COLOR_WARNING if state == license_footer.WARNING else TEXT_SIDEBAR_BODY)
        # الكارت على قد محتواه في الحالتين: لو مفيش تاريخ ولا أيام (ترخيص غير مفعّل)
        # السطرين بيتشالوا بدل ما ياخدوا مساحة فاضية.
        # لو مفيش تاريخ ولا أيام، السطر كله بيتشال — مفيش صف فاضي في السايد بار
        try:
            if expiry_text or days_text:
                self.lic_line.grid()
            else:
                self.lic_line.grid_remove()
        except Exception:
            pass
        for label, text, padding in (
            (self.lbl_lic_expiry, expiry_text, (0, 6)),
            (self.lbl_lic_days, days_text, 0),
        ):
            try:
                if text and not label.winfo_ismapped():
                    label.pack(side="right", padx=padding)
                elif not text:
                    label.pack_forget()
            except Exception:
                continue

    def _license_status_text(self):
        """نص حالة الترخيص اللي بيتعرض في نافذة الأدمن."""
        data = getattr(self, 'lic_data', None) or {}
        if not data.get("active"):
            return "الترخيص غير مفعّل"
        text = f"الترخيص ساري حتى {data.get('expiry', '')}"
        client = data.get("client") or ""
        if client:
            text += "\nالعميل: " + client
        return text

    def style_treeview(self):
        style = ttk.Style()
        style.theme_use("clam")
    
        # ✅ تعيين الألوان الداكنة للجدول (Dark Mode for Data)
        style.configure("Treeview",
                        background=COLOR_DARK_BG,
                        foreground=COLOR_TEXT_LITE,
                        fieldbackground=COLOR_DARK_BG,
                        rowheight=30,
                        font=("Segoe UI", 10))
    
        # الهيدر يفضل يكون فاتح شوية عشان التباين
        style.configure("Treeview.Heading",
                        background="#444",
                        foreground="white",
                        font=("Segoe UI", 10, "bold"),
                        relief="flat")
    
        # الاختيار كان أبيض على ذهبي (2.46:1) — أصعب حاجة تتقري في الجدول
        style.map("Treeview", background=[('selected', FIB_GREEN)], foreground=[('selected', 'white')])

    def style_nuwairy_treeview(self):
        style = ttk.Style()
        style.theme_use("clam")
    
        # جدول أبيض حديث
        style.configure(
            "Nuwairy.Treeview",
            background="#FFFFFF",
            foreground="#111827",
            fieldbackground="#FFFFFF",
            rowheight=34,
            font=("Segoe UI", 10),
            borderwidth=0
        )
    
        # هيدر أنيق
        style.configure(
            "Nuwairy.Treeview.Heading",
            background="#F3F4F6",
            foreground="#111827",
            font=("Segoe UI", 10, "bold"),
            relief="flat"
        )
    
        style.map(
            "Nuwairy.Treeview",
            background=[("selected", "#DDEFE8")],
            foreground=[("selected", "#111827")]
        )

    def _create_premium_select(self, parent, values, default, title, width_popup=420, height_popup=360):
        class _PremiumSelectProxy:
            def __init__(self, outer, box, var):
                self._outer = outer
                self._box = box
                self._var = var
                self._values = [str(x) for x in (values or [])]
                self._title = title
                self._w = width_popup
                self._h = height_popup
    
            def get(self):
                return self._var.get()
    
            def set(self, v):
                self._var.set(str(v))
    
            def configure(self, values=None, **kwargs):
                if values is not None:
                    self._values = [str(x) for x in values]
    
            @property
            def _values_list(self):
                return self._values
    
            @property
            def _anchor(self):
                return self._box
    
        box = ctk.CTkFrame(parent, corner_radius=10, fg_color=FIB_GREEN)
        box.grid_columnconfigure(0, weight=1)
    
        var = ctk.StringVar(value=str(default))
    
        lbl = ctk.CTkLabel(box, textvariable=var, text_color="white", anchor="e")
        lbl.grid(row=0, column=0, sticky="ew", padx=(12, 6), pady=8)
    
        def open_dd():
            proxy = box._proxy  # type: ignore
            self._premium_dropdown(
                anchor_widget=proxy._anchor,
                values=proxy._values_list,
                on_select=lambda v: proxy.set(v),
                title=proxy._title,
                width=proxy._w,
                height=proxy._h
            )
    
        btn = ctk.CTkButton(
            box, text="▾", width=44,
            fg_color="#0E6B44",
            hover_color="#0B5C3A",
            command=open_dd
        )
        btn.grid(row=0, column=1, padx=(0, 8), pady=6)
    
        box.bind("<Button-1>", lambda e: open_dd())
        lbl.bind("<Button-1>", lambda e: open_dd())
    
        proxy = _PremiumSelectProxy(self, box, var)
        box._proxy = proxy  # type: ignore
        return box, proxy

    def _premium_dropdown(self, anchor_widget, values, on_select,
                          title="اختر", width=420, height=420):
    
        # Theme (same app palette)
        GREEN = globals().get("FIB_GREEN", "#0B5C3A")
        GOLD = globals().get("FIB_GOLD", "#B08D2D")
        WHITE = "#FFFFFF"
        TEXT = "#111827"
        MUTED = "#6B7280"
        BG = "#F7F7F7"
        LINE = "#E6E8EB"
        HOV = "#F3F4F6"
    
        values = [str(v) for v in (values or [])]
    
        # Close any existing dropdown
        if getattr(self, "_active_premium_dd", None):
            try:
                self._active_premium_dd.destroy()
            except Exception:
                pass
            self._active_premium_dd = None
    
        top = ctk.CTkToplevel(self)
        self._active_premium_dd = top
    
        # Toplevel "dropdown" behavior
        top.overrideredirect(True)  # ✅ removes windows title-bar
        top.attributes("-topmost", True)  # ✅ stays above
        try:
            top.configure(fg_color="transparent")
        except Exception:
            pass
    
        # Position right under anchor
        try:
            ax = anchor_widget.winfo_rootx()
            ay = anchor_widget.winfo_rooty()
            ah = anchor_widget.winfo_height()
            top.geometry(f"{width}x{height}+{ax}+{ay + ah + 6}")
        except Exception:
            top.geometry(f"{width}x{height}")
    
        # Close helpers
        def close():
            try:
                top.destroy()
            except Exception:
                pass
            self._active_premium_dd = None
    
        def choose(v):
            try:
                on_select(v)
            finally:
                close()
    
        # Close on focus out / click outside
        top.bind("<Escape>", lambda e: close())
        top.bind("<FocusOut>", lambda e: close())
    
        # Outer card
        outer = ctk.CTkFrame(top, corner_radius=14, fg_color=WHITE, border_width=1, border_color=LINE)
        outer.pack(fill="both", expand=True)
    
        # Header bar (premium)
        head = ctk.CTkFrame(outer, corner_radius=14, fg_color=GREEN)
        head.pack(fill="x")
    
        head.grid_columnconfigure(0, weight=1)
    
        lbl = ctk.CTkLabel(head, text=title, font=("Segoe UI", 12, "bold"), text_color="white", anchor="w")
        lbl.grid(row=0, column=0, sticky="w", padx=12, pady=10)
    
        btn_x = ctk.CTkButton(
            head, text="✕", width=36, height=28,
            fg_color="transparent", hover_color="#0E6B44",
            text_color="white", font=("Segoe UI", 12, "bold"),
            command=close
        )
        btn_x.grid(row=0, column=1, sticky="e", padx=10, pady=8)
    
        # Search row
        search_row = ctk.CTkFrame(outer, fg_color=BG, corner_radius=12)
        search_row.pack(fill="x", padx=12, pady=12)
    
        qvar = ctk.StringVar(value="")
    
        ent = ctk.CTkEntry(
            search_row, textvariable=qvar, height=38,
            corner_radius=10,
            border_width=1, border_color=LINE,
            fg_color=WHITE,
            placeholder_text="اكتب كلمة للبحث…"
        )
        ent.pack(side="left", fill="x", expand=True, padx=(10, 8), pady=10)
        ent.focus_set()
    
        def clear_q():
            qvar.set("")
            ent.focus_set()
    
        btn_clear = ctk.CTkButton(
            search_row, text="مسح", width=80, height=38,
            fg_color=GOLD, hover_color="#B78F38",
            text_color="white",
            font=("Segoe UI", 11, "bold"),
            corner_radius=10,
            command=clear_q
        )
        btn_clear.pack(side="left", padx=(0, 10), pady=10)
    
        # Table header
        th = ctk.CTkFrame(outer, fg_color=WHITE)
        th.pack(fill="x", padx=12)
    
        ctk.CTkLabel(th, text="اسم الفرع", font=("Segoe UI", 11, "bold"), text_color=TEXT, anchor="e").pack(
            side="right", padx=10, pady=(2, 6)
        )
    
        # List area
        sc = ctk.CTkScrollableFrame(
            outer, corner_radius=12,
            fg_color=WHITE,
            border_width=1, border_color=LINE
        )
        sc.pack(fill="both", expand=True, padx=12, pady=(0, 12))
    
        btns = []
        selected_var = ctk.StringVar(value="")
    
        def rebuild(items):
            for w in btns:
                try:
                    w.destroy()
                except Exception:
                    pass
            btns.clear()
    
            if not items:
                empty = ctk.CTkLabel(sc, text="لا توجد نتائج", font=("Segoe UI", 11), text_color=MUTED)
                empty.pack(fill="x", pady=10)
                btns.append(empty)
                return
    
            for v in items:
                row = ctk.CTkFrame(sc, fg_color=WHITE, corner_radius=10)
                row.pack(fill="x", pady=4)
    
                def on_enter(_e, rr=row):
                    rr.configure(fg_color=HOV)
    
                def on_leave(_e, rr=row, vv=v):
                    rr.configure(fg_color=("#EAF2EE" if selected_var.get() == vv else WHITE))
    
                def do_select(vv=v):
                    selected_var.set(vv)
                    # refresh highlight quickly
                    for ww in btns:
                        if isinstance(ww, ctk.CTkFrame):
                            ww.configure(fg_color=WHITE)
                    row.configure(fg_color="#EAF2EE")
                    choose(vv)
    
                row.bind("<Enter>", on_enter)
                row.bind("<Leave>", on_leave)
                row.bind("<Button-1>", lambda e, vv=v: do_select(vv))
    
                # Right aligned text
                lab = ctk.CTkLabel(row, text=v, font=("Segoe UI", 12), text_color=TEXT, anchor="e")
                lab.pack(fill="x", padx=12, pady=10)
                lab.bind("<Button-1>", lambda e, vv=v: do_select(vv))
                lab.bind("<Enter>", on_enter)
                lab.bind("<Leave>", on_leave)
    
                btns.append(row)
    
        def apply_filter(*_):
            q = (qvar.get() or "").strip().lower()
            if not q:
                rebuild(values)
                return
            rebuild([v for v in values if q in v.lower()])
    
        qvar.trace_add("write", apply_filter)
        rebuild(values)

    def _db_parts(self):
        """بيانات الاتصال: من شاشة الإعدادات لو مفتوحة، وإلا من الذاكرة."""
        def value(entry_name, attr):
            widget = self._ui("config_page", entry_name)
            if widget is not None:
                try:
                    return widget.get().strip()
                except Exception:
                    pass
            return str(getattr(self, attr, "") or "").strip()

        return {
            "server": value("ent_server", "server_val"),
            "database": value("ent_db", "db_val"),
            "user": value("ent_user", "user_val"),
            "password": value("ent_pass", "pass_val"),
        }

    def _get_db_connection(self):
        """
        محرك قاعدة البيانات، معاد استخدامه (pool) لحد ما بيانات الاتصال تتغير.

        لو الاتصال فشل بيرجع None والسبب في self._db_last_error،
        فالشاشات تقدر تقول للمستخدم إيه اللي حصل.
        """
        parts = self._db_parts()
        if not parts["server"]:
            self._db_last_error = "اسم السيرفر فاضي — راجع شاشة الإعدادات."
            return None

        key = (parts["server"], parts["database"], parts["user"], parts["password"])
        cached = getattr(self, "_engine_cache", None)
        if cached and cached[0] == key and cached[1] is not None:
            return cached[1]

        # فشل حديث لنفس الإعدادات: مانعملش محرك جديد ونستنى مهلة الاتصال تاني
        failure_cache = getattr(self, "_db_failure_cache", None)
        if failure_cache is None:
            failure_cache = FailureCache()
            self._db_failure_cache = failure_cache
        recent_failure = failure_cache.failure(key)
        if recent_failure is not None:
            self._db_last_error = recent_failure
            return None

        # لو بيانات الاتصال اتغيرت، بنقفل المحرك القديم قبل ما نعمل واحد جديد
        if cached and cached[1] is not None:
            try:
                cached[1].dispose()
            except Exception:
                pass

        db_instance = DatabaseEngine(
            server=parts["server"],
            database=parts["database"],
            user=parts["user"],
            password=parts["password"],
            logger=getattr(self, 'sys_logger', None)  # عشان اللوج يظهر في الشاشة والملف
        )
        self._db_last_error = db_instance.last_error
        self._engine_cache = (key, db_instance.engine)
        if db_instance.engine is None:
            failure_cache.remember(key, self._db_last_error)
        else:
            failure_cache.clear()

        # 🗄️ ربط السجل المركزي بالمحرك: كل جملة SQL على الشاشات بتتسجل تلقائياً
        if db_instance.engine is not None:
            try:
                self.audit = configure_audit(
                    engine=db_instance.engine,
                    audit_settings=(self.effective or {}).get("audit") if hasattr(self, "effective") else None,
                )
                self.audit.step(screen=self.audit.current_screen(), step="db_connect",
                                description=f"اتصال قاعدة البيانات [{parts['database'] or '?'}] ناجح",
                                status="OK")
            except Exception as exc:
                logging.warning("تعذر تجهيز السجل المركزي: %s", exc)
        else:
            if hasattr(self, "audit"):
                self.audit.step(screen=self.audit.current_screen(), step="db_connect",
                                description="فشل الاتصال بقاعدة البيانات",
                                status="ERROR", level=LEVEL_ERROR,
                                detail=self._db_last_error)
        return db_instance.engine

    def _date_to_yyyymmdd(self, s: str) -> str:
        """
        يحول:
        - 2020-07-15 -> 20200715
        - 20200715 -> 20200715
        ويرجع "" لو فاضي
        ويرمي ValueError لو صيغة غلط
        """
        s = (s or "").strip()
        if not s:
            return ""
    
        s = s.replace("-", "").replace("/", "").replace(".", "")
        if len(s) != 8 or not s.isdigit():
            raise ValueError("صيغة التاريخ غير صحيحة. استخدم YYYY-MM-DD أو YYYYMMDD")
        return s

    def _show_db_error_once(self, title, message):
        """
        مودال واحد لنفس رسالة الفشل خلال فترة قصيرة.

        شاشة الحسابات بتنادي تحميل الفروع مرتين عند الفتح (بناء الشاشة +
        on_show)، وكل نداء بيوصل لنفس الفشل، فالنتيجة كانت مودالين متطابقين
        فوق بعض في أقل من ثانية.
        """
        now = time.monotonic()
        last = getattr(self, "_last_db_dialog", None)
        if branch_loader.dialog_is_duplicate(last, message, now):
            return False
        self._last_db_dialog = (message, now)
        messagebox.showerror(title, message)
        return True

    def nuwairy_load_branches(self):
        """
        تحميل الفروع + ربط كل فرع باسم جدول الحركات بتاعه من dbo.TBL_Branches.

        القراءة من الداتابيز بتحصل في خيط منفصل، وتطبيق النتيجة على القوائم
        بيحصل على خيط الواجهة بـ`after(0, ...)` — نفس اللي
        `BaseInquiryPage.run_async` بيعمله. قبل كده كان `read_sql` متزامن أثناء
        بناء الشاشة، فسيرفر ميّت كان بيجمّد البرنامج كله لمهلة الاتصال (5 ثواني)
        في كل شاشة تتفتح.
        """
        if getattr(self, "_branches_loading", False):
            return
        self._branches_loading = True

        def worker():
            df, error = None, None
            try:
                engine = engine_or_raise(self._get_db_connection(), DB_UNAVAILABLE_MESSAGE)
                df = pd.read_sql(BRANCHES_QUERY, engine)
            except Exception as exc:      # noqa: BLE001 - السبب بيتمرّر للواجهة زي ما هو
                error = exc
            finally:
                self._branches_loading = False
                try:
                    self.after(0, lambda: self._apply_branches(df, error))
                except Exception:
                    pass

        threading.Thread(target=worker, daemon=True).start()

    def _apply_branches(self, df, error):
        """تطبيق نتيجة تحميل الفروع على الواجهة — بيتنادى على خيط الواجهة بس."""
        # مع Lazy Loading أصبحت قوائم الفروع ملكاً لشاشاتها عند إنشائها —
        # الوصول إليها يتم بأمان عبر _page_attr (يرجع None لو الشاشة لم تُنشأ بعد).
        cmb_nuwairy = self._page_attr("nuwairy", "cmb_branch")
        combo_gl = self._page_attr("gl_inquiry", "combo_gl_branch")

        def _nuwairy_set(values, current):
            if cmb_nuwairy is not None:
                cmb_nuwairy.configure(values=values)
                cmb_nuwairy.set(current)

        def _gl_set(values, current):
            if combo_gl is not None:
                combo_gl.configure(values=values)
                combo_gl.set(current)

        def _give_up(combo_text, log_message):
            _nuwairy_set([combo_text], combo_text)
            _gl_set([combo_text], combo_text)
            self.branch_mapping = {}
            self.branch_table_mapping = {}
            if hasattr(self, 'sys_logger'):
                self.sys_logger.log(log_message, "ERROR")

        if isinstance(error, DatabaseUnavailable):
            # قاعدة البيانات مش متاحة: رسالة عربية واحدة واضحة، مش NoneType.cursor
            _give_up("- مش قادر أوصل للداتا -", f"❌ {error}")
            self._show_db_error_once("قاعدة البيانات", str(error))
            return

        if error is not None:
            err = str(error)
            _give_up("- خطأ في الاتصال بالداتا -", f"❌ خطأ أثناء تحميل الفروع من قاعدة البيانات: {error}")
            if "08001" in err or "Login timeout expired" in err or "could not open a connection" in err.lower():
                self._show_db_error_once(
                    "خطأ اتصال",
                    "الاتصال بسيرفر قاعدة البيانات فشل.\n\n"
                    "اللي بيتأكد منه الأدمن:\n"
                    "- اسم السيرفر والـ Instance في الإعدادات المشتركة\n"
                    "- إن SQL Server شغال ومتاح من جهازك\n\n"
                    f"تفاصيل: {err}"
                )
            else:
                self._show_db_error_once("خطأ", f"حدث خطأ أثناء تحميل الفروع:\n{err}")
            return

        if df is None or df.empty:
            _nuwairy_set(["- لا توجد فروع -"], "- لا توجد فروع -")
            _gl_set(["- لا توجد فروع -"], "- لا توجد فروع -")
            self.branch_mapping = {}
            self.branch_table_mapping = {}
            return

        # 🔥 استخدام fillna("") لتحويل أي NULL إلى نص فارغ قبل الـ astype
        df["BranchCode"] = df["BranchCode"].fillna("").astype(str).str.strip()
        df["BranchName"] = df["BranchName"].fillna("").astype(str).str.strip()
        df["TableName"] = df["TableName"].fillna("").astype(str).str.strip()

        self.branch_mapping = dict(zip(df["BranchName"], df["BranchCode"]))

        self.branch_table_mapping = {}
        for _, row in df.iterrows():
            code = row["BranchCode"]
            tname = row["TableName"]

            if not tname or str(tname).lower() in ["null", "nan", ""]:
                continue

            # اسم الجدول جاي من الداتابيز: safe_table بترفض أي اسم فيه محاولة حقن
            try:
                self.branch_table_mapping[code] = safe_table(tname)
            except ValueError as table_err:
                if hasattr(self, 'sys_logger'):
                    self.sys_logger.log(
                        f"⚠️ اسم جدول غير صالح للفرع {code}: {table_err}", "WARNING")
                continue

        branches_list = list(self.branch_mapping.keys())
        if branches_list:
            _nuwairy_set(branches_list, branches_list[0])
            _gl_set(branches_list, branches_list[0])
        else:
            _nuwairy_set(["- لا توجد فروع -"], "- لا توجد فروع -")
            _gl_set(["- لا توجد فروع -"], "- لا توجد فروع -")
            self.branch_mapping = {}
            self.branch_table_mapping = {}

    def start_security_monitor(self):
        """
        مراقب الترخيص: إعادة فحص كل 5 دقايق — مفيش شبكة ولا سيرفر.

        بيسجّل في اللوج بس لو الترخيص بقى غير سليم (الملف اتشال أو التاريخ عدّى).
        **مابيقفلش البرنامج وهو شغال**: ترخيص سليم ممنوع يتقفل بسبب فحص في الخلفية.
        """
        self.is_locked_mode = False

        def _monitor_loop():
            try:
                import license_verify
            except Exception as exc:
                # مراقب أمني واقف: لازم يبان في اللوج، مش رجوع صامت
                if hasattr(self, 'sys_logger'):
                    self.sys_logger.log(
                        f"⚠️ المراقب الأمني متوقف: تعذر تحميل فحص الترخيص ({exc})", "ERROR")
                return

            last_reason = None
            while True:
                time.sleep(300)
                try:
                    status = license_verify.check_license()
                    if not status.ok and status.reason != last_reason:
                        last_reason = status.reason
                        if hasattr(self, 'sys_logger'):
                            self.sys_logger.log(
                                f"⚠️ الترخيص بقى غير سليم: {status.message} ({status.detail})", "WARNING")
                    elif status.ok:
                        last_reason = None
                except Exception:
                    # مراقب أمني — أي خطأ عابر لا يوقف الحلقة
                    continue

        threading.Thread(target=_monitor_loop, daemon=True).start()

    def activate_lockdown_mode(self):
        """تحويل البرنامج لوضع القفل الشامل"""
        # 1. إظهار رسالة تحذير (اختياري)
        # messagebox.showwarning("ALERT", "⚠️ License Revoked or File Missing.")
    
        # 2. تغيير حالة الكارت في السايد بار للأحمر 🔴
        if hasattr(self, 'lbl_dot'):
            self.lbl_dot.configure(text_color=COLOR_RED_ALERT)
    
        if hasattr(self, 'lbl_status_text'):
            self.lbl_status_text.configure(text="الترخيص موقوف", text_color=COLOR_RED_ALERT)
    
        # 3. قفل زر التشغيل الرئيسي (على شاشة الداشبورد لو انفتحت)
        btn_run = self._ui("dashboard", "btn_run")
        if btn_run is not None:
            btn_run.configure(state="disabled", text="مقفول", fg_color="gray")
    
        # 4. قفل باقي الزراير (الإعدادات والتقارير)
        btn_save = self._ui("config_page", "btn_save")
        btn_test = self._ui("config_page", "btn_test")
        btn_export = self._ui("reports", "btn_export")
        if btn_save is not None: btn_save.configure(state="disabled")
        if btn_test is not None: btn_test.configure(state="disabled")
        if btn_export is not None: btn_export.configure(state="disabled", fg_color="gray")

    def deactivate_lockdown_mode(self):
        """إعادة تفعيل البرنامج بالكامل"""
        # 1. رسالة ترحيب (اختياري)
        # messagebox.showinfo("RESTORED", "✅ License Restored Successfully.")
    
        # 2. إرجاع حالة الكارت للأخضر 🟢
        if hasattr(self, 'lbl_dot'):
            self.lbl_dot.configure(text_color=FIB_GREEN)
    
        if hasattr(self, 'lbl_status_text'):
            self.lbl_status_text.configure(text="الترخيص ساري", text_color=FIB_GREEN)
    
        # 3. تشغيل زر التشغيل الرئيسي (على شاشة الداشبورد لو انفتحت)
        btn_run = self._ui("dashboard", "btn_run")
        if btn_run is not None:
            btn_run.configure(state="normal", text="بدء الاستيراد", fg_color=FIB_GREEN)
    
        # 4. تشغيل باقي الزراير
        btn_save = self._ui("config_page", "btn_save")
        btn_test = self._ui("config_page", "btn_test")
        btn_export = self._ui("reports", "btn_export")
        if btn_save is not None: btn_save.configure(state="normal")
        if btn_test is not None: btn_test.configure(state="normal")
        if btn_export is not None: btn_export.configure(state="normal", fg_color=FIB_GOLD)


    def _f(self, size=12, weight="normal"):
        # safe font tuple for CTk / Tk
        if weight not in ("normal", "bold", "italic"):
            weight = "normal"
        return ("Segoe UI", int(size), weight)

    def create_stat_card(self, parent, title, val):
        f = ctk.CTkFrame(parent, fg_color=COLOR_WHITE, height=100)
        ctk.CTkLabel(f, text=title, font=("Segoe UI", 12), text_color="gray").pack(pady=(15, 5))
        lbl = ctk.CTkLabel(f, text=val, font=("Segoe UI", 28, "bold"), text_color=FIB_GREEN)
        lbl.pack(pady=(0, 15))
        if "Total" in title:
            self.lbl_total_val = lbl
        else:
            self.lbl_today_val = lbl
        return f

    def browse_folder(self):
        radio = self._ui("config_page", "radio_var")
        mode = radio.get() if radio is not None else "Folder"
        if mode == "Access":
            p = filedialog.askopenfilename(title="Select Access Database",
                                           filetypes=[("Access DB", "*.accdb *.mdb"), ("All Files", "*.*")])
        else:
            p = filedialog.askdirectory(title="Select Source Folder")
        if p: self.folder_path_var.set(p)

    def load_config_from_json(self):
        """
        تحميل الإعدادات: الكونفج المشترك (قراءة فقط) + إعدادات المستخدم.

        مفيش كتابة في مجلد البرنامج هنا — القراءة بس.
        """
        try:
            self.shared_config = config_store.SharedConfig.load()
            self.user_settings = config_store.UserSettings.load()
            self.effective = config_store.effective_settings(self.shared_config, self.user_settings)
        except Exception as e:
            if hasattr(self, 'sys_logger'):
                self.sys_logger.log(f"⚠️ تعذر تحميل الإعدادات: {e}", "WARNING")
            return

        # الباسورد مشفّر بـ DPAPI (شوف secret_store). لو مش مقروء على الجهاز ده
        # لازم الأدمن يعرف بالسبب، مش يشوف «فشل تسجيل الدخول» بس.
        shared = getattr(self, "shared_config", None)
        if shared is not None:
            if shared.password_error:
                if hasattr(self, "sys_logger"):
                    self.sys_logger.log(
                        f"⛔ باسورد قاعدة البيانات مش مقروء على الجهاز ده: {shared.password_error}",
                        "ERROR",
                    )
            elif shared.password_is_plaintext:
                if hasattr(self, "sys_logger"):
                    self.sys_logger.log(
                        "⚠️ باسورد قاعدة البيانات متخزن نص صريح في الكونفج المشترك — "
                        "لازم يتشفّر بـ DPAPI (INSTALL.md، خطوة «تشفير باسورد قاعدة البيانات»).",
                        "WARNING",
                    )

        database = self.effective.get("database", {})
        self.server_val = database.get("server", "")
        self.db_val = database.get("db_name", "")
        self.user_val = database.get("user", "")
        self.pass_val = database.get("password", "")
        try:
            self.folder_path_var.set(self.effective.get("root_folder", ""))
        except Exception:
            pass

        # 1️⃣ تحديث الواجهة بالكامل (بشرط وجود العنصر على شاشة الإعدادات)
        for ent, val in (("ent_server", self.server_val),
                         ("ent_db", self.db_val),
                         ("ent_user", self.user_val),
                         ("ent_pass", self.pass_val)):
            widget = self._ui("config_page", ent)
            if widget is not None:
                try:
                    widget.delete(0, "end")
                    widget.insert(0, val)
                except Exception:
                    pass

        self._refresh_config_status()

    def save_config(self, silent=False):
        """
        حفظ الإعدادات — بقاعدتين:

        - بيانات الاتصال في الكونفج المشترك: الأدمن بس هو اللي بيحفظها.
        - مسار مجلد المصدر (ومفتاح الترخيص لو مفيش مفتاح مشترك): إعدادات المستخدم.

        البرنامج ميكتبش في مجلد التثبيت أبداً، ومبيكسرش لو المستخدم مالوش صلاحية
        على الـ share — بيقول له بصراحة إيه اللي اتحفظ وإيه اللي محتاج أدمن.
        """
        shared = getattr(self, "shared_config", None) or config_store.SharedConfig.load()
        user = getattr(self, "user_settings", None) or config_store.UserSettings.load()
        audit = getattr(self, "audit", None)

        ent_server = self._ui("config_page", "ent_server")
        ent_db = self._ui("config_page", "ent_db")
        ent_user = self._ui("config_page", "ent_user")
        ent_pass = self._ui("config_page", "ent_pass")
        srv = ent_server.get().strip() if ent_server is not None else getattr(self, 'server_val', '')
        db_n = ent_db.get().strip() if ent_db is not None else getattr(self, 'db_val', '')
        usr = ent_user.get().strip() if ent_user is not None else getattr(self, 'user_val', '')
        pwd = ent_pass.get().strip() if ent_pass is not None else getattr(self, 'pass_val', '')
        try:
            root = self.folder_path_var.get().strip()
        except Exception:
            root = ""

        action = (audit.action_scope("config_page", "save_settings", "حفظ الإعدادات")
                  if audit is not None else contextlib.nullcontext())
        messages = []
        with action:
            # 1️⃣ إعدادات المستخدم — بتتحفظ دايماً (مساحة المستخدم قابلة للكتابة)
            user_values = {"root_folder": root}
            if not shared.license_key and self.lic_data.get("key_str"):
                user_values["license_key"] = self.lic_data["key_str"]
            ok_user, err_user = user.update(user_values)
            self.user_settings = user
            if not ok_user:
                messages.append(f"⚠️ {err_user}")
            if audit is not None:
                audit.step(screen="config_page", step="save_user_settings",
                           description=f"حفظ إعدادات المستخدم في {user.path}",
                           status="OK" if ok_user else "ERROR",
                           level=LEVEL_STEP if ok_user else LEVEL_ERROR,
                           detail=err_user)

            # 2️⃣ بيانات الاتصال — الكونفج المشترك
            current = shared.database
            new_database = {"server": srv, "db_name": db_n, "user": usr, "password": pwd}
            changed = {key: value for key, value in new_database.items() if value != current.get(key)}

            if not changed:
                messages.append("مفيش تغيير في بيانات الاتصال.")
            elif shared.writable():
                data = dict(shared.data or {})
                merged = dict(current)
                merged.update(new_database)
                data["database"] = merged
                ok, message, backup = config_store.save_shared_config(shared, data)
                if ok:
                    self.shared_config = config_store.SharedConfig.load()
                    messages.append("تم حفظ بيانات الاتصال في الكونفج المشترك.")
                    if backup:
                        messages.append(f"نسخة احتياطية: {backup}")
                else:
                    messages.append(f"❌ {message}")
                if audit is not None:
                    audit.step(screen="config_page", step="save_shared_config",
                               description=f"حفظ بيانات الاتصال في {shared.source.path}",
                               status="OK" if ok else "ERROR",
                               level=LEVEL_STEP if ok else LEVEL_ERROR,
                               detail=message)
            else:
                # مفيش صلاحية على الـ share: التعديل شغال في الجلسة دي بس، مش محفوظ
                messages.append(
                    "بيانات الاتصال محتاجة حساب أدمن على الكونفج المشترك "
                    f"[{shared.source.path or 'مش متحدد'}]. "
                    "التعديل ده شغال في الجلسة دي بس ومش محفوظ."
                )
                if audit is not None:
                    audit.step(screen="config_page", step="save_shared_config",
                               description="محاولة حفظ بيانات الاتصال بدون صلاحية أدمن",
                               status="DENIED", level=LEVEL_WARN,
                               detail=shared.source.path)

            self.server_val, self.db_val = srv, db_n
            self.user_val, self.pass_val = usr, pwd
            self._engine_cache = None
            self._refresh_config_status()

        if not silent:
            text = "\n".join(messages) or "تم."
            if any(m.startswith("❌") for m in messages):
                messagebox.showerror("Error", text)
            else:
                messagebox.showinfo("Success", text)

    def _refresh_config_status(self):
        """يعرض مصدر الإعدادات (مشترك / بديل) في السايد بار — بصراحة وبدون رموز."""
        label = getattr(self, "lbl_config_source", None)
        if label is None:
            return
        shared = getattr(self, "shared_config", None)
        if shared is None:
            return
        source = shared.source
        if source.kind == "shared":
            text = "الإعدادات: مشتركة (قراءة فقط)"
            color = FIB_GREEN
        elif source.kind == "fallback":
            text = "الإعدادات: نسخة محلية بديلة"
            color = COLOR_WARNING
        else:
            text = "الإعدادات: مش موجودة"
            color = COLOR_RED_ALERT

        # حالة تشفير الباسورد بتبان في نفس السطر — الأدمن يشوفها من غير ما يدور
        if getattr(shared, "password_error", None):
            text = "الإعدادات: باسورد قاعدة البيانات مش مقروء"
            color = COLOR_RED_ALERT
        elif getattr(shared, "password_is_plaintext", False):
            text = "الإعدادات: باسورد نص صريح (يتشفّر)"
            color = COLOR_WARNING

        try:
            label.configure(text=text, text_color=color)
        except Exception:
            pass


    def test_conn(self):
        """اختبار الاتصال: بيقول فشل بصراحة لو المحرك مش اتعمل."""
        parts = self._db_parts()
        srv, db_n, usr, pwd = parts["server"], parts["database"], parts["user"], parts["password"]

        if hasattr(self, 'sys_logger'):
            self.sys_logger.log(f"🔌 يتم الآن اختبار الاتصال بالسيرفر: [{srv}] قاعدة البيانات: [{db_n}]")

        if not srv or not db_n:
            messagebox.showwarning("بيانات ناقصة", "اكتب اسم السيرفر واسم قاعدة البيانات الأول.")
            return

        btn_test = self._ui("config_page", "btn_test")
        if btn_test is not None:
            btn_test.configure(state="disabled", text="Connecting...")

        def _run_test():
            try:
                db_instance = DatabaseEngine(srv, db_n, usr, pwd, logger=None)
                ok, message = db_instance.test_connection()
                if hasattr(self, 'sys_logger'):
                    self.sys_logger.log(
                        f"{'OK' if ok else 'FAILED'} اختبار الاتصال: {message}",
                        "INFO" if ok else "ERROR",
                    )
                if ok:
                    self.after(0, lambda m=message: messagebox.showinfo("Success", m))
                else:
                    self.after(0, lambda m=message: messagebox.showerror(
                        "Connection Failed", "Could not connect:\n" + m))
            except Exception as e:
                err_msg = str(e)
                self.after(0, lambda m=err_msg: messagebox.showerror(
                    "Connection Failed", "Could not connect:\n" + m))
            finally:
                if btn_test is not None:
                    self.after(0, lambda: btn_test.configure(state="normal", text="🔌 Test Connection"))

        threading.Thread(target=_run_test, daemon=True).start()

    def start_process(self):
        if not self.folder_path_var.get():
            # شاشة الإعدادات مش موجودة في النسخة دي (بتتشال عن قصد)، فمينفعش
            # نقول للمستخدم يروحلها. مسار الملفات بيتظبط من الإعدادات المشتركة
            # اللي بيحطها الأدمن، وده اللي الرسالة بتقوله.
            messagebox.showwarning(
                "مسار الملفات مش متظبط",
                "مسار ملفات الاستيراد مش متظبط في إعدادات البرنامج.\n"
                "الإعدادات دي بيظبطها الأدمن على ملف الإعدادات المشترك — كلّم الأدمن.",
            )
            if hasattr(self, "sys_logger"):
                self.sys_logger.log("⚠️ محاولة تشغيل استيراد من غير مسار ملفات متظبط.", "WARNING")
            return
    
        btn_run = self._ui("dashboard", "btn_run")
        progress = self._ui("dashboard", "progress")
        log_box = self._ui("dashboard", "log_box")
        if btn_run is not None:
            btn_run.configure(state="disabled", text="PROCESSING... ⏳", fg_color="gray")
        if progress is not None:
            progress.pack(fill="x", side="bottom")
            progress.start()
        if log_box is not None:
            log_box.delete("1.0", "end")
        threading.Thread(target=self.run_engine, daemon=True).start()

    def run_engine(self):
        """تشغيل الـ ETL أو ترحيل Access، والحالة النهائية بتعكس النتيجة الحقيقية."""
        audit = getattr(self, "audit", None)
        action = (audit.action_scope("dashboard", "run_etl", "تشغيل عملية الـ ETL")
                  if audit is not None else contextlib.nullcontext())
        with action:
            return self._run_engine_inner()

    def _run_engine_inner(self):
        try:
            from access_migrator import AccessToSQL
            from etl import ETLOrchestrator

            path = self.folder_path_var.get()
            parts = self._db_parts()
            srv, db_n, usr, pwd = parts["server"], parts["database"], parts["user"], parts["password"]

            # التحقق الآمن من Checkboxes
            chk_append = self._ui("config_page", "chk_append_var")
            is_append = chk_append.get() if chk_append is not None else False
            write_mode = 'append' if is_append else 'replace'

            target_tbl = None
            chk_merge = self._ui("config_page", "chk_merge_var")
            ent_merge = self._ui("config_page", "ent_merge_name")
            if chk_merge is not None and chk_merge.get():
                target_tbl = ent_merge.get().strip() if ent_merge is not None else ""
                if not target_tbl:
                    self.log_gui("❌ Error: Merge selected but no table name!", "ERROR")
                    return

            # تحديد نوع العملية
            radio = self._ui("config_page", "radio_var")
            radio_choice = radio.get() if radio is not None else "Excel/CSV"

            if radio_choice == "Access":
                self.log_gui("🚀 Detected Access Database.")
                migrator = AccessToSQL(path, srv, db_n, self.log_gui,
                                       user=usr, password=pwd)
                result = migrator.migrate(mode=write_mode, target_table=target_tbl)
                if result.ok:
                    self.log_gui(
                        f"✅ PROCESS COMPLETED. جداول: {len(result.tables)}، صفوف: {result.total_rows}",
                        "SUCCESS",
                    )
                else:
                    for line in result.summary_lines():
                        self.log_gui(line, "ERROR")
                    self.log_gui(
                        f"⚠️ PROCESS FINISHED WITH ERRORS. جداول فشلت: {len(result.failed)}",
                        "ERROR",
                    )
            else:
                orch = ETLOrchestrator(
                    srv, db_n, usr, pwd, path, self.log_gui,
                    # أرشفة الملفات بعد المعالجة — خيار في الكونفج المشترك، مقفول افتراضياً
                    archive_processed=getattr(self.shared_config, "archive_processed_files", False),
                )
                report = orch.run()
                if report.ok:
                    done = (f"✅ PROCESS COMPLETED. ملفات: {len(report.files)}، "
                            f"صفوف جديدة: {report.total_new}")
                    if report.total_duplicates:
                        done += f"، مكرر اتشال: {report.total_duplicates}"
                    self.log_gui(done, "SUCCESS")
                else:
                    self.log_gui(
                        f"⚠️ PROCESS FINISHED WITH ERRORS. ملفات فشلت: {len(report.failed_files)}، "
                        f"صفوف مرفوضة: {report.total_rejects}",
                        "ERROR",
                    )

            self.refresh_dashboard_data()

        except Exception as e:
            self.log_gui(f"❌ CRITICAL ERROR: {e}", "ERROR")
        finally:
            self.after(0, getattr(self, 'reset_ui', lambda: None))

    def reset_ui(self):
        btn_run = self._ui("dashboard", "btn_run")
        progress = self._ui("dashboard", "progress")
        if btn_run is not None:
            btn_run.configure(state="normal", text="بدء الاستيراد", fg_color=FIB_GREEN)
        if progress is not None:
            progress.stop()
            progress.pack_forget()

    def log_gui(self, msg, type="INFO"):
        log_box = self._ui("dashboard", "log_box")
        if log_box is None:
            # الداشبورد غير مفتوحة — سجّل في اللوق بدل ما تضيع الرسالة
            if hasattr(self, 'sys_logger'):
                self.sys_logger.log(msg)
            return
        self.after(0, lambda: [log_box.insert("end", f"{msg}\n"), log_box.see("end")])

    def load_history_data(self):
        """آخر 50 سطر من سجل الملفات — ببيانات الاتصال الحقيقية."""
        def _bg_load():
            try:
                engine = self._get_db_connection()
                if engine is None:
                    return
                with engine.connect() as c:
                    rows = c.execute(text(
                        "SELECT TOP 50 ID, FILE_NAME, ROW_COUNT, STATUS, PROCESSED_AT, MESSAGE "
                        "FROM SYS_FILES_LOG ORDER BY ID DESC")).fetchall()
                self.after(0, lambda r=rows: self._fill_tree(r))
            except Exception as exc:
                if hasattr(self, 'sys_logger'):
                    self.sys_logger.log(f"⚠️ تعذر تحميل سجل الملفات: {exc}", "WARNING")

        threading.Thread(target=_bg_load, daemon=True).start()

    def _fill_tree(self, rows):
        tree = self._ui("dashboard", "tree")
        if tree is None:
            return  # الداشبورد غير مفتوحة — لا يوجد جدول للعرض
        tree.delete(*tree.get_children())
        for r in rows:
            # r = (ID, FILE_NAME, ROW_COUNT, STATUS, PROCESSED_AT, MESSAGE)
            processed_at = str(r[4])[:19] if len(r) > 4 and r[4] is not None else ""
            # عدد الصفوف اللي اتشالت لأنها متطابقة — من عمود MESSAGE الموجود
            duplicates = duplicate_cell_text(r[5] if len(r) > 5 else "")
            tree.insert("", "end", values=(r[0], r[1], r[2], duplicates, r[3], processed_at))

    def export_report_excel(self):
        path = filedialog.asksaveasfilename(
            defaultextension=".xlsx",
            initialdir=app_paths.user_export_dir(),
            filetypes=[("Excel File", "*.xlsx"), ("CSV File", "*.csv")],
        )
        if not path:
            return

        audit = getattr(self, "audit", None)
        if audit is not None:
            audit.step(screen="reports", step="export", description=f"تصدير تقرير إلى {path}")

        def _do_export():
            correlation = audit.current_correlation() if audit is not None else None
            try:
                engine = self._get_db_connection()
                if engine is None:
                    # من خيط التصدير: المودال بيتنادى على خيط الواجهة
                    error_text = "مفيش اتصال بقاعدة البيانات:\n" + str(getattr(self, '_db_last_error', ''))
                    self.after(0, lambda: messagebox.showerror("Export Error", error_text))
                    return

                query = "SELECT * FROM SYS_FILES_LOG ORDER BY ID DESC"

                if HAS_PANDAS:
                    with engine.connect() as conn:
                        df = pd.read_sql(query, conn)

                    if path.endswith(".csv"):
                        df.to_csv(path, index=False)
                    else:
                        df.to_excel(path, index=False)
                else:
                    with engine.connect() as conn:
                        result = conn.execute(text(query))
                        with open(path, "w", newline="", encoding="utf-8") as f:
                            writer = csv.writer(f)
                            writer.writerow(result.keys())
                            writer.writerows(result.fetchall())

                self.after(0, lambda: messagebox.showinfo(
                    "Export Success", "Report exported successfully to:\n" + path))
                if audit is not None:
                    audit.step(screen="reports", step="export", description=f"تم تصدير التقرير إلى {path}",
                               status="OK", correlation_id=correlation)
            except Exception as e:
                failure_text = f"Failed to export: {e}"
                self.after(0, lambda: messagebox.showerror("Export Error", failure_text))
                if audit is not None:
                    audit.step(screen="reports", step="export", description="فشل تصدير التقرير",
                               status="ERROR", level=LEVEL_ERROR, detail=str(e),
                               correlation_id=correlation)

        threading.Thread(target=_do_export, daemon=True).start()

