# -*- coding: utf-8 -*-
"""
هوية المستخدم الحقيقية في السجل المركزي.

`getpass.getuser()` بيقرا `USERNAME`/`USER`/`LOGNAME` من البيئة، وأي حد يقدر
يغيّرهم، فالسجل كان بيقول اسم حد تاني. على ويندوز بنسأل النظام نفسه
(`GetUserNameExW`)، وبناخد كمان اسم جلسة سيتركس والجهاز اللي داخل منها عشان
الأدمن يعرف مين كان على أي جلسة.

لو النظام ماعطاش اسم (زي لينكس وقت التطوير)، بنرجع للبيئة بس بنقول إن المصدر
بيئة مش نظام — عشان اللي يقرا السجل يعرف قيمة الشهادة.
"""
import getpass
import os

SOURCE_WINDOWS = "windows"
SOURCE_ENV = "env"
SOURCE_UNKNOWN = "unknown"

# NameSamCompatible = 2 → DOMAIN\user
_NAME_SAM_COMPATIBLE = 2


def _windows_identity():
    """DOMAIN\\user من ويندوز نفسه، أو نص فاضي لو مش ويندوز أو فشل النداء."""
    try:
        import ctypes
        from ctypes import wintypes

        size = wintypes.ULONG(256)
        buffer = ctypes.create_unicode_buffer(256)
        if ctypes.windll.secur32.GetUserNameExW(_NAME_SAM_COMPATIBLE, buffer, ctypes.byref(size)):
            return str(buffer.value or "").strip()
    except Exception:
        return ""
    return ""


def _env_identity():
    for name in ("USERNAME", "USER", "LOGNAME"):
        value = str(os.environ.get(name) or "").strip()
        if value:
            return value
    try:
        return str(getpass.getuser() or "").strip()
    except Exception:
        return ""


def current_identity():
    """
    هوية للتدقيق: dict فيه المستخدم ومصدره واسم جلسة سيتركس وجهاز العميل لو متاحين.

    المفاتيح: user, source, session, client.
    """
    user = _windows_identity()
    source = SOURCE_WINDOWS if user else ""
    if not user:
        user = _env_identity()
        source = SOURCE_ENV if user else SOURCE_UNKNOWN

    return {
        "user": user or "Unknown_User",
        "source": source,
        "session": str(os.environ.get("SESSIONNAME") or "").strip(),
        "client": str(os.environ.get("CLIENTNAME") or "").strip(),
    }


def current_user_name():
    """اسم المستخدم بس — للاستخدام في اسم ملف اللوج أو أي مكان محتاج نص."""
    return current_identity()["user"]
