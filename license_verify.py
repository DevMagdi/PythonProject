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

1. **ترخيص سليم ممنوع يتقفل.** أي شك في أجهزة المساعدة (ملف الحالة، الساعة،
   صلاحيات الكتابة) بيتجاهل، ومش بيقفل الترخيص. القرار بيتاخد من التوقيع
   والتاريخ بس.
2. **مفيش شبكة ولا داتابيز ولا واجهة في الملف ده.** منطق خالص بيتختبر لوحده.

التوقيع نفسه Ed25519 زي ما هو في RFC 8032، ومكتوب هنا ببايثون القياسية عشان
مفيش أي مكتبة إضافية تتحط على أجهزة العملاء. الاختبارات بتقارن النتيجة
بمتجهات الاختبار الرسمية في RFC 8032 (§7.1) وتوقيعات من مكتبة مرجعية تانية.

الملف اللي بيتقرأ: ``fgs_license.json`` جنب البرنامج (أو ``FGS_LICENSE_PATH``).
ملف الحالة (أعلى تاريخ اتشاف): في مساحة المستخدم (أو ``FGS_LICENSE_STATE``).
"""
import base64
import datetime
import hashlib
import json
import os
import threading

FORMAT = "fgs-license-v1"
LICENSE_FILE_NAME = "fgs_license.json"
STATE_FILE_NAME = "license_state.json"
ENV_LICENSE_PATH = "FGS_LICENSE_PATH"
ENV_LICENSE_STATE = "FGS_LICENSE_STATE"
ENV_LICENSE_CACHE = "FGS_LICENSE_CACHE"
CACHE_FILE_NAME = "license_cache.json"

# أقصى وقت نستناه لقراءة الملف من الشير. الشير الميت بيعلّق ويندوز دقايق،
# والبرنامج مش هيفتح متأخر عشان ترخيص: بعد المدة دي بنروح للنسخة المحفوظة.
SHARE_READ_TIMEOUT = 2.0

# أقصى تراجع في تاريخ الجهاز بنسمح بيه من غير ما نقفل الترخيص.
# 3 أيام عشان غلطة تايم زون أو تصحيح ساعة مش تقفل عميل سليم.
CLOCK_TOLERANCE = datetime.timedelta(days=3)

# 72 ساعة شغل من غير وصول للشير، وبعدها البرنامج بيقفل لحد ما الشير يرجع.
# السبب: 72 ساعة بتغطي عطلة نهاية الأسبوع (جمعة وسبت) أو صيانة شير من غير ما
# توقف البنك، وفي نفس الوقت مابتسمحش لحد يقفل الشبكة ويشتغل شهور. نفس السماح
# اللي كان في النسخة القديمة (3 أيام) — يعني مفيش تغيير على العميل.
OFFLINE_GRACE = datetime.timedelta(hours=72)

MESSAGES = {
    "ok": "الترخيص ساري.",
    "missing": "مفيش ملف ترخيص في المكان المتوقع.",
    "unreachable": "مفيش وصول لمكان ملف الترخيص على الشبكة.",
    "unreadable": "مش قادر أقرا ملف الترخيص.",
    "ok_cached": "الترخيص ساري (اتقرأ من نسخة محفوظة على الجهاز — الشير مش متاح دلوقتي).",
    "grace_expired": "البرنامج مش قادر يوصل لملف الترخيص من أكتر من 72 ساعة.",
    "bad_format": "ملف الترخيص مش سليم.",
    "no_key": "النسخة دي مش متظبطة بمفتاح ترخيص.",
    "bad_signature": "ملف الترخيص مش سليم (التوقيع مش مطابق).",
    "wrong_machine": "الترخيص ده مش بتاع الجهاز ده.",
    "expired": "الترخيص انتهت صلاحيته.",
    "clock_rollback": "تاريخ الجهاز أقدم من آخر تشغيل للبرنامج.",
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
            "mid": "",
            "key_str": "",
        }

    def __repr__(self):
        return (
            f"LicenseStatus(ok={self.ok}, reason={self.reason!r}, "
            f"client={self.client!r}, expires={self.expires_text!r})"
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


def state_path():
    override = str(os.environ.get(ENV_LICENSE_STATE) or "").strip()
    if override:
        return os.path.abspath(override)
    try:
        import app_paths

        directory = app_paths.user_data_dir()
    except Exception:
        directory = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(directory, STATE_FILE_NAME)


def cache_path():
    """نسخة محفوظة من آخر ترخيص سليم — عشان انقطاع الشير مايقفلش البنك."""
    override = str(os.environ.get(ENV_LICENSE_CACHE) or "").strip()
    if override:
        return os.path.abspath(override)
    try:
        import app_paths

        directory = app_paths.user_data_dir()
    except Exception:
        directory = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(directory, CACHE_FILE_NAME)


def machine_id():
    """
    بصمة الجهاز اللي ممكن الترخيص يتربط بيها (اختياري).

    على ويندوز: MachineGuid من الريجستري (مش محتاج صلاحيات). على سيتركس دي
    بصمة السيرفر — نفسها لكل الجلسات عليه، وده مقصود.
    """
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Microsoft\Cryptography",
            0,
            winreg.KEY_READ | getattr(winreg, "KEY_WOW64_64KEY", 0),
        ) as key:
            value, _kind = winreg.QueryValueEx(key, "MachineGuid")
        value = str(value or "").strip()
        if value:
            return value
    except Exception:
        pass
    try:
        import platform

        node = str(platform.node() or "").strip()
        if node:
            return node
    except Exception:
        pass
    return ""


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
def _read_state(path):
    """
    (أعلى تاريخ اتشاف, وقت آخر فحص سليم).

    الملف بقى JSON، وبنقبل الشكل القديم (تاريخ لوحده) عشان الترقية ماتقفلش حد.
    """
    highest, verified = None, None
    try:
        with open(path, "r", encoding="utf-8") as handle:
            raw = handle.read().strip()
    except Exception:
        return None, None
    if not raw:
        return None, None
    if raw.startswith("{"):
        try:
            data = json.loads(raw)
        except ValueError:
            return None, None
        if not isinstance(data, dict):
            return None, None
        try:
            highest = datetime.date.fromisoformat(str(data.get("highest_seen") or ""))
        except Exception:
            highest = None
        try:
            verified = datetime.datetime.fromisoformat(str(data.get("last_verified") or ""))
            if verified.tzinfo is None:
                verified = verified.replace(tzinfo=datetime.timezone.utc)
        except Exception:
            verified = None
        return highest, verified
    try:
        return datetime.date.fromisoformat(raw), None
    except Exception:
        return None, None


def _write_state(path, moment):
    """يسجّل أعلى تاريخ ووقت آخر فحص سليم. أي فشل بيتجاهل — مابيقفلش ترخيص سليم."""
    try:
        highest, _verified = _read_state(path)
        today = moment.date()
        if highest is not None and today < highest:
            today = highest
        directory = os.path.dirname(os.path.abspath(path))
        if directory:
            os.makedirs(directory, exist_ok=True)
        data = {"highest_seen": today.isoformat(), "last_verified": moment.isoformat()}
        temporary = path + ".tmp"
        with open(temporary, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(data))
        os.replace(temporary, path)
    except Exception:
        return


# ==========================================================================
# قراءة الملف — من الشير، وبمدة انتظار قصيرة
# ==========================================================================
def _read_text(path):
    """
    (نوع, نص) — نوع واحد من: ok / missing / unreachable / error.

    بيفرّق بين «الملف مش موجود» و«المكان نفسه مش متاح» عشان الرسالة تبقى صادقة.
    """
    if not os.path.exists(path):
        parent = os.path.dirname(os.path.abspath(path))
        if parent and not os.path.isdir(parent):
            return "unreachable", f"مجلد الترخيص مش متاح: {parent}"
        return "missing", f"مفيش ملف في {path}"
    with open(path, "r", encoding="utf-8-sig") as handle:
        return "ok", handle.read()


def _read_text_with_timeout(path, timeout):
    """نفس ``_read_text`` بس بمدة انتظار — الشير الميت بيعلّق القراءة دقايق."""
    outcome = {}

    def worker():
        try:
            outcome["value"] = _read_text(path)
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
def _write_cache(document, verified_at, path=None):
    """يحفظ نسخة من آخر ترخيص سليم + وقت التحقق. أي فشل بيتجاهل — مش بيقفل حد."""
    try:
        path = path or cache_path()
        payload, signature = document
        data = {
            "format": FORMAT,
            "payload": payload,
            "signature": base64.b64encode(signature).decode("ascii"),
            "verified_at": verified_at.isoformat() if verified_at else "",
        }
        directory = os.path.dirname(os.path.abspath(path))
        if directory:
            os.makedirs(directory, exist_ok=True)
        temporary = path + ".tmp"
        with open(temporary, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
        os.replace(temporary, path)
    except Exception:
        return


def _read_cached(path=None):
    """((payload, signature), وقت آخر تحقق) من النسخة المحفوظة، أو (None, None)."""
    try:
        path = path or cache_path()
        with open(path, "r", encoding="utf-8-sig") as handle:
            raw = handle.read()
        document = _load_text(raw)
        verified = None
        try:
            data = json.loads(raw)
            verified = datetime.datetime.fromisoformat(str(data.get("verified_at") or ""))
            if verified.tzinfo is None:
                verified = verified.replace(tzinfo=datetime.timezone.utc)
        except Exception:
            verified = None
        return document, verified
    except Exception:
        return None, None


# ==========================================================================
# الفحص
# ==========================================================================
def _evaluate(document, path, moment, public_key, machine, state, track_time, source="share"):
    """فحص مستند اتقرأ فعلاً: صيغة → توقيع → ربط الجهاز → الساعة → الانتهاء."""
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

    bound_machine = str(payload.get("machine") or "").strip()
    if bound_machine:
        local_machine = machine if machine is not None else machine_id()
        if not local_machine or local_machine.casefold() != bound_machine.casefold():
            return LicenseStatus(
                False, "wrong_machine", client=client, expires=expires, license_id=license_id,
                detail=f"الترخيص مربوط بـ {bound_machine} والجهاز ده {local_machine or 'مش معروف'}",
                path=path, source=source,
            )

    # التاريخ الأول: لو الساعة رجعت لورا، فحص الانتهاء نفسه مالوش معنى
    highest, _verified = _read_state(state) if track_time else (None, None)
    if highest is not None and moment.date() < highest - CLOCK_TOLERANCE:
        return LicenseStatus(
            False, "clock_rollback", client=client, expires=expires, license_id=license_id,
            detail=f"آخر تاريخ اتشاف: {highest.isoformat()}", path=path, source=source,
        )

    if moment.date() > expires:
        return LicenseStatus(False, "expired", client=client, expires=expires, license_id=license_id,
                             detail=f"انتهى في {expires.isoformat()}", path=path, source=source)

    return LicenseStatus(True, "ok", client=client, expires=expires, path=path,
                         license_id=license_id, client_id=client_id, source=source)


def check_license(path=None, now=None, public_key=None, state_file=None, track_time=True,
                  machine=None, use_cache=True, cache_file=None, timeout=None):
    """
    الفحص الكامل اللي البرنامج بيعمله عند الفتح.

    الترتيب:
    1. اقرا الملف من مكانه (الشير جنب الكونفج، أو المسار اللي بيحدده ``path``).
    2. اتقرأ؟ → افحصه. سليم يفتح، ومش سليم يقفل — ومفيش رجوع لنسخة محفوظة،
       لأن ده عيب حقيقي في الترخيص مش مشكلة شبكة.
    3. ماتقراش (الشير وقع / الملف اتشال / القراءة اتأخرت)؟ → استخدم آخر نسخة
       سليمة محفوظة محلياً. دي حالة شبكة، مش حالة ترخيص.
    4. مفيش ولا نسخة محفوظة؟ → قفل، برسالة بتقول المشكلة الحقيقية.

    ``path`` و``public_key`` و``state_file`` و``machine`` و``cache_file``
    و``timeout`` بيتحطّوا في الاختبارات والأدوات بس.
    """
    path = path or license_path()
    moment = now or datetime.datetime.now(datetime.timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=datetime.timezone.utc)
    moment = moment.astimezone(datetime.timezone.utc)
    state = state_file or state_path()
    wait = SHARE_READ_TIMEOUT if timeout is None else timeout

    kind, text = _read_text_with_timeout(path, wait)
    if kind == "ok":
        try:
            document = _load_text(text)
        except ValueError as exc:
            return LicenseStatus(False, "bad_format", detail=str(exc), path=path)
        status = _evaluate(document, path, moment, public_key, machine, state, track_time)
        if status.ok:
            if track_time:
                _write_state(state, moment)
            if use_cache:
                _write_cache(document, moment, cache_file)
        return status

    # مش قادرين نقرا الملف: دي مشكلة وصول، مش ترخيص منتهي
    if kind == "missing":
        reason = "missing"
    elif kind == "unreachable":
        reason = "unreachable"
    else:
        reason = "unreadable"

    if use_cache:
        cached, cached_verified = _read_cached(cache_file)
        if cached is not None:
            status = _evaluate(cached, path, moment, public_key, machine, state, track_time,
                               source="cache")
            if status.ok:
                # مدة السماح: 72 ساعة من آخر مرة اتأكدنا من الملف على الشير.
                # بناخد الأقدم بين وقت الكاش ووقت ملف الحالة، عشان تعديل ملف
                # واحد مايمدّدش المدة.
                _highest, state_verified = _read_state(state) if track_time else (None, None)
                stamps = [value for value in (cached_verified, state_verified) if value is not None]
                last_seen = min(stamps) if stamps else None
                if last_seen is None or moment - last_seen > OFFLINE_GRACE:
                    return LicenseStatus(
                        False, "grace_expired", client=status.client, expires=status.expires,
                        license_id=status.license_id, path=path,
                        detail=(f"آخر مرة اتأكدنا من الملف: {last_seen.isoformat()}"
                                if last_seen else "مفيش وقت تحقق معروف"),
                    )
                status.reason = "ok_cached"
                status.detail = text
                return status

    return LicenseStatus(False, reason, detail=text, path=path)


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
