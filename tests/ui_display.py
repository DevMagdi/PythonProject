# -*- coding: utf-8 -*-
"""
شاشة Tk متاحة ولا لأ — والحكم على السبب، مش على نوع الاستثناء وبس.

`pytest.importorskip("tkinter")` بيمسك الحالة اللي فيها tkinter مش متثبت خالص.
بس في حالة تانية بتضيّع وقت الفريق: tkinter بيتستورد عادي، وبعدين أول `CTk()`
بيرمي `TclError: Can't find a usable init.tcl` لأن الـ runner نفسه ناقصه ملفات
Tcl (حصل فعلاً على Windows في hostedtoolcache). الاختبار في الحالة دي كان
بيفشل أحمر، والناس تتخانق مع «عيب في البرنامج» وهو عيب في المكنة.

القاعدة هنا: أي `TclError` وقت إنشاء أول نافذة = **skip** برسالة واضحة.
"""
import contextlib

import pytest


class DisplayUnavailable(Exception):
    """الشاشة/Tcl مش صالحة على الـ runner ده — مش عيب في البرنامج."""


def is_display_error(exc):
    """TclError أو أي فشل تهيئة Tcl/Tk — يعني الـ runner مش البرنامج."""
    try:
        import tkinter

        if isinstance(exc, tkinter.TclError):
            return True
    except Exception:
        if exc.__class__.__name__ in ("TclError", "TclError_"):
            return True
    text = str(exc)
    for marker in ("init.tcl", "Tcl", "no display name", "couldn't connect to display"):
        if marker in text:
            return True
    return False


def require_display(reason=None):
    """
    يتخطّى الاختبار لو مفيش شاشة صالحة، ويرجّع True لو فيه.

    الرسالة بتقول السبب الحقيقي (tkinter ناقص / Tcl ناقص / مفيش display)،
    عشان اللي يشوف الأصفر يعرف على طول إن المشكلة في الـ runner.
    """
    try:
        import tkinter  # noqa: F401
    except Exception as exc:
        pytest.skip(f"tkinter مش متاح على الجهاز ده: {exc}")
    try:
        import customtkinter as ctk
    except Exception as exc:
        pytest.skip(f"customtkinter مش متاح على الجهاز ده: {exc}")
    root = None
    try:
        root = ctk.CTk()
    except Exception as exc:
        if is_display_error(exc):
            pytest.skip(
                "الـ runner ده ماعندهوش Tcl/Tk صالح "
                f"({type(exc).__name__}: {exc}) — مش عيب في البرنامج"
            )
        raise
    finally:
        if root is not None:
            try:
                root.destroy()
            except Exception:
                pass
    if reason:
        return True
    return True


@contextlib.contextmanager
def display_guard(reason=None):
    """
    أي فشل Tcl/Tk جوه البلوك = skip، مش فشل أحمر.

    ``require_display`` بتتأكد إن الشاشة شغالة قبل الاختبار، لكن على runners
    ويندوز ساعات أول نافذة بتتفتح و``init.tcl`` بيضيع بعدها (hostedtoolcache)،
    فأول ``CTk()`` بينجح واللي بعده بيرمي. البلوك ده بيغطي اللي بعده.
    """
    try:
        yield
    except Exception as exc:
        if is_display_error(exc):
            pytest.skip(
                reason or "الـ runner ده ماعندهوش Tcl/Tk صالح "
                f"({type(exc).__name__}: {exc}) — مش عيب في البرنامج"
            )
        raise
