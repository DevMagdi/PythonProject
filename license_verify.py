# -*- coding: utf-8 -*-
"""
license_verify — فحص ملف الترخيص محلياً، من غير أي اتصال بالشبكة.

الطريقة:
- المطوّر بيوقّع ملف الترخيص بمفتاح خاص (Ed25519) **مش موجود على أي جهاز
  عميل ولا في المستودع**.
- البرنامج جواه المفتاح العام بس (``license_public_key.py``، 32 بايت)، وبيفحص
  التوقيع بنفسه في حوالي 3 ملّي ثانية، من غير نت ولا سيرفر ولا داتابيز.
- لو الملف ناقص، أو التوقيع مش مطابق، أو التاريخ عدّى، البرنامج مابيفتحش.

قاعدتان مش بتتغير:

1. **مفيش حالة محلية ومفيش سماح.** الترخيص بيتقرا من الشير في كل تشغيل. لو
   الشير مش متاح أو الملف مش موجود، البرنامج بيقفل — مفيش نسخة محفوظة على
   الجهاز تشتغل بدالها، ومفيش حاجة محلية حد يعدّلها.
2. **مفيش شبكة ولا داتابيز ولا واجهة في الملف ده.** منطق خالص بيتختبر لوحده.

التوقيع نفسه Ed25519 زي ما هو في RFC 8032، ومكتوب هنا ببايثون القياسية عشان
مفيش أي مكتبة إضافية تتحط على أجهزة العملاء. الاختبارات بتقارن النتيجة
بمتجهات الاختبار الرسمية في RFC 8032 (§7.1) وتوقيعات من مكتبة مرجعية تانية.

الملف اللي بيتقرأ: ``fgs_license.json`` جنب البرنامج (أو ``FGS_LICENSE_PATH``).
"""
import base64
import datetime
import hashlib
import json
import os
import threading

FORMAT = "fgs-license-v1"
LICENSE_FILE_NAME = "fgs_license.json"
ENV_LICENSE_PATH = "FGS_LICENSE_PATH"

# أقصى وقت نستناه لقراءة الملف من الشير. الشير الميت بيعلّق ويندوز دقايق،
# والبرنامج مش هيفتح متأخر عشان ترخيص: بعد المدة دي بيتقفل برسالة واضحة.
SHARE_READ_TIMEOUT = 2.0

# أقصى فرق بنسمح بيه بين ساعة الجهاز وتاريخ آخر تعديل لملف الترخيص على الشير.
# 24 ساعة: كفاية تستوعب فرق ساعة حقيقي (ساعة الجهاز مش متزامنة، أو إعداد
# تايم زون غلط — أقصى فرق تايم زون ممكن 14 ساعة)، وضيّقة كفاية إن أي تراجع
# حقيقي في الساعة بيتقفل. رجوع الساعة لورا عشان يمدّد ترخيص منتهي محتاج
# شهور أو سنين، مش ساعات.
CLOCK_TOLERANCE = datetime.timedelta(hours=24)

# تاريخ تعديل أقدم من كده مستحيل لملف ترخيص حقيقي، فبيتجاهل كمرجع.
ANCHOR_FLOOR = datetime.datetime(2000, 1, 1, tzinfo=datetime.timezone.utc)

MESSAGES = {
    "ok": "الترخيص ساري.",
    "missing": "مفيش ملف ترخيص في المكان المتوقع.",
    "unreachable": "مفيش وصول لمكان ملف الترخيص على الشبكة.",
    "unreadable": "مش قادر أقرا ملف الترخيص.",
    "bad_format": "ملف الترخيص مش سليم.",
    "no_key": "النسخة دي مش متظبطة بمفتاح ترخيص.",
    "bad_signature": "ملف الترخيص مش سليم (التوقيع مش مطابق).",
    "expired": "الترخيص انتهت صلاحيته.",
    "clock_rollback": "تاريخ الجهاز أقدم من تاريخ آخر تعديل لملف الترخيص على الشير.",
}


# ==========================================================================
# Ed25519 — RFC 8032، بايثون قياسية بس
# ==========================================================================
_P = 2 ** 255 - 19
_L = 2 ** 252 + 27742317777372353535851937790883648493
_D = -121665 * pow(121666, _P - 2, _P) % _P
_SQRT_M1 = pow(2, (_P - 1) // 4, _P)


def _recover_x(y, sign):
    """يرجّع إحداثي x من y، أو None لو النقطة مش على المنحنى."""
    if y >= _P:
        return None
    x2 = (y * y - 1) * pow(_D * y * y + 1, _P - 2, _P) % _P
    if x2 == 0:
        return None if sign else 0
    x = pow(x2, (_P + 3) // 8, _P)
    if (x * x - x2) % _P != 0:
        x = x * _SQRT_M1 % _P
    if (x * x - x2) % _P != 0:
        return None
    if (x & 1) != sign:
        x = _P - x
    return x


_BASE_Y = 4 * pow(5, _P - 2, _P) % _P
_BASE_X = _recover_x(_BASE_Y, 0)
_BASE = (_BASE_X, _BASE_Y, 1, _BASE_X * _BASE_Y % _P)


def _point_add(first, second):
    """جمع نقطتين في الإحداثيات الممتدة (RFC 8032 §5.1.4)."""
    a = (first[1] - first[0]) * (second[1] - second[0]) % _P
    b = (first[1] + first[0]) * (second[1] + second[0]) % _P
    c = 2 * first[3] * second[3] * _D % _P
    d = 2 * first[2] * second[2] % _P
    e, f, g, h = b - a, d - c, d + c, b + a
    return (e * f % _P, g * h % _P, f * g % _P, e * h % _P)


def _point_mul(scalar, point):
    result = (0, 1, 1, 0)
    addend = point
    while scalar > 0:
        if scalar & 1:
            result = _point_add(result, addend)
        addend = _point_add(addend, addend)
        scalar >>= 1
    return result


def _encode_point(point):
    z_inverse = pow(point[2], _P - 2, _P)
    x = point[0] * z_inverse % _P
    y = point[1] * z_inverse % _P
    return (y | ((x & 1) << 255)).to_bytes(32, "little")


def _decode_point(data):
    if len(data) != 32:
        return None
    value = int.from_bytes(data, "little")
    sign = value >> 255
    y = value & ((1 << 255) - 1)
    x = _recover_x(y, sign)
    if x is None:
        return None
    return (x, y, 1, x * y % _P)


def _clamped_scalar(seed):
    digest = hashlib.sha512(seed).digest()
    scalar = int.from_bytes(digest[:32], "little")
    scalar &= (1 << 254) - 8
    scalar |= 1 << 254
    return scalar, digest[32:]


def public_key_from_seed(seed):
    """المفتاح العام (32 بايت) من البذرة السرية (32 بايت)."""
    scalar, _prefix = _clamped_scalar(seed)
    return _encode_point(_point_mul(scalar, _BASE))


def sign_message(seed, message):
    """توقيع Ed25519 (64 بايت) — بيستخدمه أداة الإصدار بس، مش البرنامج."""
    scalar, prefix = _clamped_scalar(seed)
    public_key = _encode_point(_point_mul(scalar, _BASE))
    nonce = int.from_bytes(hashlib.sha512(prefix + message).digest(), "little") % _L
    r_point = _encode_point(_point_mul(nonce, _BASE))
    challenge = int.from_bytes(hashlib.sha512(r_point + public_key + message).digest(), "little") % _L
    s = (nonce + challenge * scalar) % _L
    return r_point + s.to_bytes(32, "little")


def verify_signature(message, signature, public_key):
    """
    فحص توقيع Ed25519.

    بيرجّع True/False وبس — أي استثناء معناه «مش مطابق»، ومابيطلعش بره الدالة.
    """
    try:
        if len(public_key) != 32 or len(signature) != 64:
            return False
        public_point = _decode_point(public_key)
        r_point = _decode_point(signature[:32])
        if public_point is None or r_point is None:
            return False
        s = int.from_bytes(signature[32:], "little")
        if s >= _L:
            return False
        challenge = int.from_bytes(
            hashlib.sha512(signature[:32] + public_key + message).digest(), "little"
        ) % _L
        left = _encode_point(_point_mul(s, _BASE))
        right = _encode_point(_point_add(r_point, _point_mul(challenge, public_point)))
        return left == right
    except Exception:
        return False


# ==========================================================================
# نتيجة الفحص
# ==========================================================================
class LicenseStatus:
    """نتيجة الفحص — كل اللي الشاشة والسجل محتاجينه في مكان واحد."""

    def __init__(self, ok, reason="ok", client="", expires=None, detail="", path="",
                 license_id="", client_id="", source="share"):
        self.ok = bool(ok)
        self.reason = reason
        self.client = client or ""
        self.expires = expires
        self.detail = detail or ""
        self.path = path or ""
        self.license_id = license_id or ""
        self.client_id = client_id or ""
        self.source = source or "share"

    @property
    def message(self):
        return MESSAGES.get(self.reason, MESSAGES["bad_format"])

    @property
    def expires_text(self):
        return self.expires.strftime("%Y-%m-%d") if self.expires else ""

    def as_license_data(self):
        """الشكل اللي النافذة الرئيسية بتقراه."""
        return {
            "active": self.ok,
            "expiry": self.expires_text or "EXPIRED / INVALID",
            "client": self.client,
            "client_id": self.client_id,
            "license_id": self.license_id,
            "key_str": "",
        }

    def __repr__(self):
        # ``detail`` جزء من الـ repr عن قصد: من غيره الفشل بيقول «unreachable»
        # ومحدش عارف السبب (مجلد مش موجود؟ قراءة اتأخرت؟ إيه بالظبط).
        return (
            f"LicenseStatus(ok={self.ok}, reason={self.reason!r}, "
            f"client={self.client!r}, expires={self.expires_text!r}, "
            f"path={self.path!r}, detail={self.detail!r})"
        )


# ==========================================================================
# المسارات
# ==========================================================================
def install_dir():
    """مجلد البرنامج — بديل أخير لو مفيش شير متظبط."""
    try:
        import app_paths

        return app_paths.install_dir()
    except Exception:
        return os.path.dirname(os.path.abspath(__file__))


def share_config_path():
    """
    مسار ``config.json`` المشترك بنفس طريقة ``FGS_CONFIG_PATH``.

    بنستخدم نفس دالة config_store عشان الترخيص يبقى جنب الكونفج بالظبط،
    ومفيش مسار تاني بيتحدد لوحده.
    """
    try:
        import config_store

        share_path, _problem = config_store.read_config_location()
    except Exception:
        return None
    return str(share_path or "").strip() or None


def license_path():
    """ملف الترخيص: جنب الكونفج المشترك على الشير (أو جنب البرنامج لو مفيش شير)."""
    override = str(os.environ.get(ENV_LICENSE_PATH) or "").strip()
    if override:
        return os.path.abspath(override)
    share = share_config_path()
    if share:
        return os.path.join(os.path.dirname(os.path.abspath(share)), LICENSE_FILE_NAME)
    return os.path.join(install_dir(), LICENSE_FILE_NAME)


# ==========================================================================
# المفتاح العام والتوقيع
# ==========================================================================
def canonical_payload(payload):
    """
    البايتات اللي بتتوقّع بالظبط.

    نفس الدالة عند المطوّر (وقت الإصدار) وعند البرنامج (وقت الفحص)، عشان
    ترتيب الحقول أو المسافات في ملف JSON ميفرقوش، ومفيش حد يقدر يعيد ترتيب
    حاجة وتتغير معناها.
    """
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def load_public_key():
    """المفتاح العام (32 بايت) من اللي بيتشحن جوه البرنامج، أو None لو مش متظبط."""
    try:
        import license_public_key as key
    except Exception:
        return None
    raw = str(getattr(key, "PUBLIC_KEY_HEX", "") or "")
    for junk in (":", " ", "\n", "\r", "\t"):
        raw = raw.replace(junk, "")
    if len(raw) != 64:
        return None
    try:
        return bytes.fromhex(raw)
    except ValueError:
        return None


def _decode_signature(text):
    cleaned = "".join(str(text).split()).replace("-", "+").replace("_", "/")
    padding = (-len(cleaned)) % 4
    return base64.b64decode(cleaned + "=" * padding, validate=True)


def _load(path):
    """(payload, signature_bytes) — بيرمي ValueError لو الملف مش سليم."""
    with open(path, "r", encoding="utf-8-sig") as handle:
        raw = handle.read()
    if not raw.strip():
        raise ValueError("الملف فاضي")
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise ValueError(f"JSON غير صالح: {exc}")
    if not isinstance(data, dict):
        raise ValueError("المحتوى مش كائن JSON")
    if str(data.get("format") or "") != FORMAT:
        raise ValueError(f"صيغة غير معروفة: {data.get('format')!r}")
    payload = data.get("payload")
    if not isinstance(payload, dict):
        raise ValueError("مفيش payload")
    signature_text = data.get("signature")
    if not isinstance(signature_text, str) or not signature_text.strip():
        raise ValueError("مفيش توقيع")
    return payload, _decode_signature(signature_text)


def _parse_date(text, field):
    try:
        return datetime.date.fromisoformat(str(text).strip())
    except Exception:
        raise ValueError(f"{field} مش تاريخ YYYY-MM-DD: {text!r}")


# ==========================================================================
# ملف الحالة (حماية من رجوع تاريخ الجهاز)
# ==========================================================================
# ==========================================================================
# قراءة الملف — من الشير، وبمدة انتظار قصيرة
# ==========================================================================
# أنواع الدرايف في ويندوز (GetDriveTypeW).
_DRIVE_REMOVABLE = 2
_DRIVE_FIXED = 3


def _is_network_location(path):
    """
    True لو المسار على شبكة (UNC أو درايف موصول بشير).

    ده اللي بيحدد إذا كان المسار محتاج مدة انتظار ولا لأ. أي شك بيرجّع True:
    الأمان هنا إننا نستنى بمدة بدل ما نعلّق البرنامج، مش العكس.

    على غير ويندوز كل المسارات بتتحسب محلية — البرنامج ده بيتشحن لويندوز بس،
    وساعتها اللي بيحدد المدة هو ``timeout`` اللي بيتحدد صريح.
    """
    try:
        text = str(path)
        if text.startswith("\\\\") or text.startswith("//"):
            return True
        if os.name != "nt":
            return False
        drive = os.path.splitdrive(os.path.abspath(text))[0]
        if not drive:
            return True
        import ctypes

        kind = ctypes.windll.kernel32.GetDriveTypeW(drive + os.sep)
        return kind not in (_DRIVE_REMOVABLE, _DRIVE_FIXED)
    except Exception:
        return True


def _read_text(path, supplied=False):
    """
    (نوع, نص) — نوع واحد من: ok / missing / unreachable / error.

    بيفرّق بين «الملف مش موجود» و«المكان نفسه مش متاح» عشان الرسالة تبقى صادقة.

    ``supplied`` معناه إن المسار جه من اللي بينادي، مش من الشير. في الحالة دي
    «مفيش مجلد» معناها إن الملف اللي اتطلب مش موجود — مش إن الشير واقع. كلمة
    unreachable بتتقال على مكان الشير بس.
    """
    if not os.path.exists(path):
        parent = os.path.dirname(os.path.abspath(path))
        if not supplied and parent and not os.path.isdir(parent):
            return "unreachable", f"مجلد الترخيص مش متاح: {parent}"
        if parent and not os.path.isdir(parent):
            return "missing", f"مفيش ملف في {path} (ومفيش مجلد {parent})"
        return "missing", f"مفيش ملف في {path}"
    with open(path, "r", encoding="utf-8-sig") as handle:
        return "ok", handle.read()


def _read_text_with_timeout(path, timeout, supplied=False):
    """نفس ``_read_text`` بس بمدة انتظار — الشير الميت بيعلّق القراءة دقايق."""
    outcome = {}

    def worker():
        try:
            outcome["value"] = _read_text(path, supplied=supplied)
        except Exception as exc:
            outcome["value"] = ("error", f"{type(exc).__name__}: {exc}")

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    thread.join(timeout)
    if "value" not in outcome:
        return "unreachable", f"قراءة الترخيص اتأخرت أكتر من {timeout} ثانية: {path}"
    return outcome["value"]


def _load_text(text):
    """(payload, signature_bytes) من نص الملف — بيرمي ValueError لو مش سليم."""
    if not str(text).strip():
        raise ValueError("الملف فاضي")
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise ValueError(f"JSON غير صالح: {exc}")
    if not isinstance(data, dict):
        raise ValueError("المحتوى مش كائن JSON")
    if str(data.get("format") or "") != FORMAT:
        raise ValueError(f"صيغة غير معروفة: {data.get('format')!r}")
    payload = data.get("payload")
    if not isinstance(payload, dict):
        raise ValueError("مفيش payload")
    signature_text = data.get("signature")
    if not isinstance(signature_text, str) or not signature_text.strip():
        raise ValueError("مفيش توقيع")
    return payload, _decode_signature(signature_text)


def _load(path):
    """(payload, signature_bytes) من ملف — للاختبارات والأدوات."""
    with open(path, "r", encoding="utf-8-sig") as handle:
        return _load_text(handle.read())


# ==========================================================================
# النسخة المحفوظة محلياً
# ==========================================================================
def _file_anchor(path):
    """
    وقت آخر تعديل لملف الترخيص على الشير، بتوقيت UTC.

    ده المرجع الوحيد اللي العميل مش قادر يزوّره: الملف بيتحط على السيرفر،
    والمستخدم العادي على جهازه مش قادر يغيّر تاريخ تعديل ملف على الشير.
    لو الملف اتنسخ على الشير من مكان تاني، تاريخ التعديل بيتغيّر — وده مقصود:
    النسخ بيثبت إن الترخيص لسه بيتقرا من الشير مش من نسخة قديمة محفوظة.
    """
    try:
        stamp = os.path.getmtime(path)
    except OSError:
        # مش قادرين نقرا التاريخ (صلاحيات، شير بيسقط في نص القراءة، نظام ملفات
        # مش بيدعمه): بنتجاهل المرجع ونكمل بفحص الانتهاء بس. غياب المرجع مش
        # سبب لقفل عميل سليم.
        return None
    try:
        moment = datetime.datetime.fromtimestamp(stamp, datetime.timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None
    if moment < ANCHOR_FLOOR:
        # تاريخ مستحيل (1970، أو قيمة صفر) — ده ملف اتنسخ بأداة بايظة،
        # مش دليل على عبث. بنتجاهله.
        return None
    return moment


# ==========================================================================
# الفحص
# ==========================================================================
def _evaluate(document, path, moment, public_key, anchor, source="share"):
    """
    فحص مستند اتقرأ فعلاً: صيغة → توقيع → ربط الجهاز → الساعة → الانتهاء.

    ``anchor`` هو تاريخ آخر تعديل للملف على الشير — مرجع مش من عند العميل.
    """
    payload, signature = document
    client = str(payload.get("client") or "").strip()
    client_id = str(payload.get("client_id") or "").strip()
    license_id = str(payload.get("license_id") or "").strip()

    try:
        expires = _parse_date(payload.get("expires"), "تاريخ الانتهاء")
        issued = _parse_date(payload.get("issued"), "تاريخ الإصدار") if payload.get("issued") else None
    except ValueError as exc:
        return LicenseStatus(False, "bad_format", client=client, license_id=license_id,
                             detail=str(exc), path=path, source=source)
    if not client or not license_id:
        return LicenseStatus(False, "bad_format", client=client, license_id=license_id,
                             detail="اسم العميل أو رقم الترخيص ناقص", path=path, source=source)
    if issued is not None and issued > expires:
        return LicenseStatus(False, "bad_format", client=client, license_id=license_id,
                             detail="تاريخ الإصدار بعد تاريخ الانتهاء", path=path, source=source)

    key = public_key if public_key is not None else load_public_key()
    if not key:
        return LicenseStatus(False, "no_key", client=client, expires=expires, license_id=license_id,
                             detail="المفتاح العام مش متظبط في النسخة دي", path=path, source=source)
    if not verify_signature(canonical_payload(payload), signature, key):
        return LicenseStatus(False, "bad_signature", client=client, expires=expires,
                             license_id=license_id, detail="التوقيع مش مطابق للمحتوى",
                             path=path, source=source)

    # الساعة الأول: لو ساعة الجهاز ورا تاريخ الملف على الشير، فحص الانتهاء
    # نفسه مالوش معنى — العميل بيقدر يرجّع ساعته ويخلّي ترخيص منتهي يبان سليم.
    if anchor is not None:
        if moment < anchor - CLOCK_TOLERANCE:
            return LicenseStatus(
                False, "clock_rollback", client=client, expires=expires,
                license_id=license_id, path=path, source=source,
                detail=f"آخر تعديل لملف الترخيص: {anchor.date().isoformat()}",
            )
        # ونفس المرجع للانتهاء: ملف اتنسخ على الشير بعد تاريخ انتهائه مرفوض،
        # حتى لو ساعة الجهاز متظبطة. كده المقارنة مش معتمدة على ساعة العميل لوحدها.
        if anchor.date() > expires:
            return LicenseStatus(
                False, "expired", client=client, expires=expires, license_id=license_id,
                path=path, source=source,
                detail=(f"الملف اتعدّل على الشير في {anchor.date().isoformat()} "
                        f"بعد تاريخ الانتهاء"),
            )

    if moment.date() > expires:
        return LicenseStatus(False, "expired", client=client, expires=expires, license_id=license_id,
                             detail=f"انتهى في {expires.isoformat()}", path=path, source=source)

    return LicenseStatus(True, "ok", client=client, expires=expires, path=path,
                         license_id=license_id, client_id=client_id, source=source)


def check_license(path=None, now=None, public_key=None, timeout=None):
    """
    الفحص الكامل اللي البرنامج بيعمله عند الفتح.

    مفيش حالة محلية ومفيش سماح: الترخيص بيتقرا من الشير كل مرة، ولو الشير
    مش متاح أو الملف ناقص أو مش سليم، البرنامج بيقفل فوراً. مفيش نسخة محفوظة
    على الجهاز — يعني مفيش حاجة محلية حد يقدر يعدّلها.

    ``path`` و``public_key`` و``timeout`` بيتحطّوا في الاختبارات
    والأدوات بس.

    عقد ``path``:

    - لما يتحدد، بيتقرا زي ما هو بالظبط على ويندوز وعلى لينكس: مفيش أي دور
      للشير ولا لمدة انتظار الشير فيه، ولو مش موجود فالنتيجة «مفيش ملف».
    - لما ميتحددش، الشير هو اللي بيحدد المكان، وسلوكه زي ما كان بالظبط
      (بمدة انتظار، و«مفيش وصول» لو المجلد نفسه مش متاح).
    - ``unreachable`` بتتقال على مكان الشير بس، مش على ملف اتطلب بالاسم.
    """
    supplied = path is not None and str(path).strip() != ""
    path = str(path) if supplied else license_path()
    moment = now or datetime.datetime.now(datetime.timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=datetime.timezone.utc)
    moment = moment.astimezone(datetime.timezone.utc)
    wait = SHARE_READ_TIMEOUT if timeout is None else timeout

    # مدة الانتظار للشير بس. مسار صريح على قرص محلي بيتقرا على الترابط الحالي:
    # ملف موجود على الجهاز مش ممكن «يوصل متأخر»، ومدة انتظار الشير لو اتحطت
    # عليه بتخلي أول قراءة على جهاز بطيء (أو مضاد فيروسات لسه بيفحص الملف)
    # تبان شير واقع، والبرنامج يقفل على عميل ترخيصه سليم.
    bounded = timeout is not None or not supplied or _is_network_location(path)
    if bounded:
        kind, text = _read_text_with_timeout(path, wait, supplied=supplied)
    else:
        try:
            kind, text = _read_text(path, supplied=supplied)
        except Exception as exc:
            kind, text = "error", f"{type(exc).__name__}: {exc}"
    if kind != "ok":
        if kind == "missing":
            reason = "missing"
        elif kind == "unreachable":
            reason = "unreachable"
        else:
            reason = "unreadable"
        return LicenseStatus(False, reason, detail=text, path=path)

    try:
        document = _load_text(text)
    except ValueError as exc:
        return LicenseStatus(False, "bad_format", detail=str(exc), path=path)

    return _evaluate(document, path, moment, public_key, _file_anchor(path))


def describe(status):
    """سطور جاهزة للعرض أو للسجل."""
    lines = [status.message]
    if status.license_id:
        lines.append(f"رقم الترخيص: {status.license_id}")
    if status.client:
        lines.append(f"العميل: {status.client}")
    if status.expires_text:
        lines.append(f"تاريخ الانتهاء: {status.expires_text}")
    if status.path:
        lines.append(f"ملف الترخيص: {status.path}")
    if status.detail:
        lines.append(status.detail)
    return lines
