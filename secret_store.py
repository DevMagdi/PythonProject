# -*- coding: utf-8 -*-
"""
secret_store — تشفير باسورد قاعدة البيانات على القرص بـ Windows DPAPI.

المشكلة اللي الملف ده بيحلها: الباسورد كان نص صريح في ``config.json`` على شير،
و``INSTALL.md`` نفسه بيقول إن ``Domain Users`` عندهم قراءة على الشير. يعني أي
موظف في الدومين يقدر يقرا باسورد حساب قاعدة البيانات.

الحل: الباسورد بيتخزن مشفّر بـ DPAPI (``CryptProtectData`` من ``crypt32.dll``)
— من غير أي مكتبة خارجية، ``ctypes`` بس. المفتاح نفسه مابيسيبش ويندوز: بيتولّد
ويتخزن في البروفايل/الجهاز، وDPAPI بيفك التشفير بس على نفس الجهاز (والمستخدم
لو النطاق user). ملف ``config.json`` منسوخ على جهاز تاني بيبقى بلا قيمة.

قاعدتان مش بتتغير:

1. **مفيش رجوع صامت لنص صريح.** لو القيمة متشفّرة ومش قادرين نفكها، بنرجّع
   رسالة واضحة ومفيش باسورد. مبنحاولش نستخدم النص زي ما هو.
2. **النص الصريح لسه بيتقري** (عشان الترقية ماتكسرش حد) بس بيتعلّم عليه،
   والواجهة بتقول للأدمن إنه لازم يتشفّر.

النطاقان:

- ``machine`` — أي مستخدم على نفس الجهاز يقدر يفكها. ده اللي ينفع على سيتركس:
  كل السيرفرات بتقرا نفس الشير، فالتشفير لازم يحصل **على كل سيرفر** (شوف
  ``seal_password`` وINSTALL.md).
- ``user`` — المستخدم اللي شفّرها بس. للاستخدام الشخصي أو للتشخيص.
"""
import base64
import os

SCOPE_MACHINE = "machine"
SCOPE_USER = "user"
SCOPES = (SCOPE_MACHINE, SCOPE_USER)

PREFIX = "dpapi:"
SECRET_FILE_NAME = "db_secret.dat"
APP_DIR_NAME = "FGS_Smart_ETL"

# أقصى طول للباسورد — حماية من ملف مشفّر تالف بيقول طول ضخم
MAX_SECRET_LENGTH = 4096

# رايات DPAPI
_CRYPTPROTECT_UI_FORBIDDEN = 0x1
_CRYPTPROTECT_LOCAL_MACHINE = 0x4


class SecretError(RuntimeError):
    """فشل تشفير أو فك تشفير — الرسالة جاهزة للعرض للأدمن."""


class ResolvedSecret:
    """
    نتيجة حل قيمة الباسورد.

    - ``password``: الباسورد الجاهز للاستخدام، أو "" لو مفيش.
    - ``source``: منين جت القيمة — machine-file / config-dpapi / config-plaintext / none.
    - ``error``: رسالة واضحة لو فشل فك التشفير.
    - ``is_plaintext``: القيمة كانت نص صريح (لازم تتشفّر).
    """

    __slots__ = ("password", "source", "error", "is_plaintext")

    def __init__(self, password="", source="none", error=None, is_plaintext=False):
        self.password = password or ""
        self.source = source or "none"
        self.error = error
        self.is_plaintext = bool(is_plaintext)

    @property
    def ok(self):
        return self.error is None

    def __repr__(self):
        return (f"ResolvedSecret(source={self.source!r}, has_password={bool(self.password)}, "
                f"error={self.error!r}, is_plaintext={self.is_plaintext})")


# ==========================================================================
# DPAPI — ctypes على crypt32
# ==========================================================================
def _is_windows():
    return os.name == "nt"


def is_available():
    """هل DPAPI متاح على الجهاز ده؟ (ويندوز بس، ومكتبة crypt32 موجودة)."""
    if not _is_windows():
        return False
    try:
        return _crypt32() is not None
    except Exception:
        return False


_crypt32_cache = None
_data_blob_type = None


def _data_blob_class():
    """نوع DATA_BLOB — مرة واحدة، وبيستخدمه التشفير وفك التشفير."""
    global _data_blob_type
    if _data_blob_type is not None:
        return _data_blob_type
    import ctypes
    from ctypes import wintypes

    class DataBlob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    _data_blob_type = DataBlob
    return DataBlob


def _crypt32():
    """مكتبة crypt32 مضبوطة الأنواع، أو None لو مش متاحة."""
    global _crypt32_cache
    if _crypt32_cache is not None:
        return _crypt32_cache
    import ctypes
    from ctypes import wintypes

    DataBlob = _data_blob_class()
    library = ctypes.WinDLL("crypt32", use_last_error=True)
    library.CryptProtectData.argtypes = [
        ctypes.POINTER(DataBlob), wintypes.LPCWSTR, ctypes.POINTER(DataBlob),
        ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(DataBlob),
    ]
    library.CryptProtectData.restype = wintypes.BOOL
    library.CryptUnprotectData.argtypes = [
        ctypes.POINTER(DataBlob), ctypes.POINTER(wintypes.LPWSTR), ctypes.POINTER(DataBlob),
        ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(DataBlob),
    ]
    library.CryptUnprotectData.restype = wintypes.BOOL

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p

    library._DataBlob = DataBlob
    library._kernel32 = kernel32
    _crypt32_cache = library
    return library


def _to_blob(data):
    """(blob, buffer) — الـ buffer لازم يفضل موجود لحد ما النداء يخلص."""
    import ctypes

    buffer = ctypes.create_string_buffer(data, len(data))
    blob = _data_blob_class()(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))
    return blob, buffer


def _from_blob(blob):
    """بايتس من blob مخرج، وبعدها بيتحرر."""
    import ctypes

    try:
        return ctypes.string_at(blob.pbData, blob.cbData)
    finally:
        try:
            _crypt32()._kernel32.LocalFree(blob.pbData)
        except Exception:
            pass


def protect(plaintext, scope=SCOPE_MACHINE):
    """
    يشفّر نص ويرجّع ``dpapi:<scope>:<base64>``.

    بيرمي SecretError برسالة واضحة لو DPAPI مش متاح أو التشفير فشل.
    """
    text = "" if plaintext is None else str(plaintext)
    if not text:
        raise SecretError("مفيش نص يتشفّر: الباسورد فاضي.")
    if len(text) > MAX_SECRET_LENGTH:
        raise SecretError(f"الباسورد أطول من {MAX_SECRET_LENGTH} حرف.")
    if scope not in SCOPES:
        raise SecretError(f"نطاق تشفير غير معروف: {scope!r} (المسموح: {', '.join(SCOPES)}).")
    if not is_available():
        raise SecretError(
            "Windows DPAPI مش متاح على الجهاز ده، فمش ممكن نشفّر الباسورد. "
            "التشفير بيشتغل على ويندوز بس — شغّل الأمر على سيرفر التطبيق."
        )

    import ctypes

    library = _crypt32()
    flags = _CRYPTPROTECT_UI_FORBIDDEN
    if scope == SCOPE_MACHINE:
        flags |= _CRYPTPROTECT_LOCAL_MACHINE

    data_in, _keep = _to_blob(text.encode("utf-8"))
    data_out = _data_blob_class()()
    ok = library.CryptProtectData(
        ctypes.byref(data_in), "FGS Smart ETL", None, None, None, flags,
        ctypes.byref(data_out),
    )
    if not ok:
        raise SecretError(
            "DPAPI رفض تشفير الباسورد (كود الخطأ %d). جرب من جلسة المستخدم اللي "
            "هيشغّل البرنامج." % ctypes.get_last_error()
        )
    encrypted = _from_blob(data_out)
    token = base64.b64encode(encrypted).decode("ascii")
    return f"{PREFIX}{scope}:{token}"


def unprotect(token):
    """
    يفك تشفير ``dpapi:<scope>:<base64>`` ويرجّع النص.

    بيرمي SecretError برسالة واضحة لو القيمة مش متشفّرة أو مش ممكن تتقرا هنا.
    """
    scope, raw = parse_token(token)
    if not is_available():
        raise SecretError(
            "الباسورد مخزّن مشفّر بـ Windows DPAPI، والجهاز ده مش قادر يفك التشفير "
            "(DPAPI مش متاح). لازم يتشفّر على سيرفر التطبيق نفسه — شوف INSTALL.md."
        )

    import ctypes

    library = _crypt32()
    flags = _CRYPTPROTECT_UI_FORBIDDEN
    if scope == SCOPE_MACHINE:
        flags |= _CRYPTPROTECT_LOCAL_MACHINE

    data_in, _keep = _to_blob(raw)
    data_out = _data_blob_class()()
    ok = library.CryptUnprotectData(
        ctypes.byref(data_in), None, None, None, None, flags, ctypes.byref(data_out),
    )
    if not ok:
        raise SecretError(
            "مش قادر أفك تشفير الباسورد على الجهاز ده (كود الخطأ %d). القيمة دي "
            "اتشفّرت على جهاز أو مستخدم تاني — لازم تتشفّر من جديد على السيرفر ده."
            % ctypes.get_last_error()
        )
    plaintext = _from_blob(data_out).decode("utf-8", "replace")
    if len(plaintext) > MAX_SECRET_LENGTH:
        raise SecretError("الباسورد المفكوك أطول من المسموح — الملف تالف.")
    return plaintext


def parse_token(token):
    """(النطاق، البايتس) من التوكن، أو SecretError لو الشكل غلط."""
    text = "" if token is None else str(token).strip()
    if not text.startswith(PREFIX):
        raise SecretError("القيمة دي مش باسورد مشفّر بـ DPAPI.")
    rest = text[len(PREFIX):]
    scope, _, payload = rest.partition(":")
    if scope not in SCOPES or not payload:
        raise SecretError(f"شكل الباسورد المشفّر غير صالح: {text[:24]}...")
    try:
        raw = base64.b64decode(payload, validate=True)
    except Exception:
        raise SecretError("الباسورد المشفّر مش base64 سليم — الملف اتعدّل أو اتقطع.")
    if not raw:
        raise SecretError("الباسورد المشفّر فاضي.")
    return scope, raw


def is_protected(value):
    """هل القيمة دي باسورد مشفّر بـ DPAPI؟"""
    return str(value or "").strip().startswith(PREFIX)


# ==========================================================================
# ملف السر المحلي للجهاز
# ==========================================================================
def machine_secret_path():
    """
    مسار ملف السر على الجهاز: ``%PROGRAMDATA%\\FGS_Smart_ETL\\db_secret.dat``.

    ملف واحد لكل جهاز، مش على الشير: التشفير مربوط بالجهاز، فملف واحد على شير
    مش هيتقرا على أي سيرفر تاني. لو ``%PROGRAMDATA%`` مش متاح بنرجع لمجلد
    المستخدم ونقول ده في الرسالة.
    """
    program_data = os.environ.get("PROGRAMDATA") or os.environ.get("ALLUSERSPROFILE")
    if program_data:
        return os.path.join(program_data, APP_DIR_NAME, SECRET_FILE_NAME)
    try:
        import app_paths

        return os.path.join(app_paths.user_data_dir(), SECRET_FILE_NAME)
    except Exception:
        return os.path.join(os.path.expanduser("~"), "." + APP_DIR_NAME, SECRET_FILE_NAME)


def _read_text_file(path):
    with open(path, "r", encoding="utf-8") as handle:
        return handle.read().strip()


def read_machine_secret(path=None):
    """
    (الباسورد، رسالة الخطأ) من ملف السر المحلي.

    - مفيش ملف: ("", None) — مش خطأ، معناها مفيش سر محلي.
    - ملف موجود ومش مقروء أو مش متشفّر: ("", رسالة).
    """
    target = path or machine_secret_path()
    try:
        if not os.path.exists(target):
            return "", None
        token = _read_text_file(target)
    except OSError as exc:
        return "", f"مش قادر أقرا ملف السر المحلي [{target}]: {exc}"
    if not token:
        return "", None
    if not is_protected(token):
        return "", (
            f"ملف السر المحلي [{target}] مش باسورد مشفّر بـ DPAPI. "
            "امسحه وشفّر الباسورد من جديد."
        )
    try:
        return unprotect(token), None
    except SecretError as exc:
        return "", f"{exc} (الملف: {target})"


def write_machine_secret(password, path=None, scope=SCOPE_MACHINE):
    """
    يشفّر الباسورد ويكتبه في ملف السر المحلي.

    بيرمي SecretError لو التشفير أو الكتابة فشلت — مفيش كتابة نص صريح.
    """
    if not str(password or "").strip():
        raise SecretError("مفيش باسورد يتشفّر.")
    target = path or machine_secret_path()
    token = protect(password, scope=scope)
    directory = os.path.dirname(os.path.abspath(target))
    if directory:
        try:
            os.makedirs(directory, exist_ok=True)
        except OSError as exc:
            raise SecretError(f"مش قادر أعمل مجلد ملف السر [{directory}]: {exc}")
    temporary = target + ".tmp"
    try:
        with open(temporary, "w", encoding="utf-8") as handle:
            handle.write(token + "\n")
        os.replace(temporary, target)
    except OSError as exc:
        try:
            os.remove(temporary)
        except OSError:
            pass
        raise SecretError(f"مش قادر أكتب ملف السر [{target}]: {exc}")
    return target


# ==========================================================================
# حل القيمة النهائية
# ==========================================================================
def resolve(value, machine_file=None):
    """
    الباسورد النهائي من (ملف السر المحلي، قيمة الكونفج).

    الترتيب:

    1. ملف السر المحلي على الجهاز — أعلى أولوية، وفيه الباسورد المشفّر
       للجهاز ده. لو موجود ومش قادرين نفكه: خطأ، مفيش رجوع للكونفج.
    2. قيمة الكونفج لو ``dpapi:...`` — بتتفك. لو فشلت: خطأ.
    3. قيمة الكونفج لو نص صريح — بتترجع مع ``is_plaintext=True``.
    4. فاضي — مفيش باسورد.

    بيرجّع ResolvedSecret ومابيرميش استثناء أبداً: المتصل بيقرا ``error``.
    """
    local_password, local_error = read_machine_secret(machine_file)
    if local_error:
        return ResolvedSecret("", "machine-file", local_error)
    if local_password:
        return ResolvedSecret(local_password, "machine-file")

    text = "" if value is None else str(value).strip()
    if not text:
        return ResolvedSecret("", "none")
    if is_protected(text):
        try:
            return ResolvedSecret(unprotect(text), "config-dpapi")
        except SecretError as exc:
            return ResolvedSecret("", "config-dpapi", str(exc))
    return ResolvedSecret(text, "config-plaintext", None, is_plaintext=True)


def seal_password(password, path=None):
    """اختصار: يشفّر ويكتب، وبيرجّع المسار. للاستخدام من install_migration."""
    return write_machine_secret(password, path=path)
