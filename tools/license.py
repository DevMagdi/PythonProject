# -*- coding: utf-8 -*-
"""
أداة الترخيص: توليد المفاتيح، إصدار ترخيص لعميل، وفحص ترخيص موجود.

كل حاجة هنا بتشتغل ببايثون القياسية بس — مفيش مكتبات تتحمّل ولا إنترنت.

أمثلة:

    python tools\\license.py keygen --private-key "%USERPROFILE%\\.fgs\\license-private.json" --write-public
    python tools\\license.py issue --private-key "%USERPROFILE%\\.fgs\\license-private.json" ^
        --client "بنك فيصل الإسلامي — فرع القاهرة" --client-id FIB-CAIRO --expires 2027-12-31 ^
        --out fgs_license.json
    python tools\\license.py verify fgs_license.json
    python tools\\license.py machine-id
    python tools\\license.py self-test
"""
import argparse
import base64
import datetime
import hashlib
import json
import os
import pathlib
import secrets
import sys
import tempfile

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import license_verify  # noqa: E402  (لازم بعد ضبط المسار)

PUBLIC_KEY_FILE = REPO_ROOT / "license_public_key.py"
PRIVATE_KEY_FORMAT = "fgs-license-private-key-v1"
DEFAULT_OUT = "fgs_license.json"


class LicenseToolError(Exception):
    """فشل برسالة تصل للمستخدم زي ما هي."""


def utc_today():
    """
    تاريخ النهاردة بتوقيت UTC — نفس الساعة اللي الفحص بيقارن بيها.

    لو استخدمنا تاريخ الجهاز المحلي، ترخيص بينتهي النهاردة محلياً ممكن يبان
    منتهي في الأداة وسليم في البرنامج (فرق ساعتين في مصر).
    """
    return datetime.datetime.now(datetime.timezone.utc).date()


# --------------------------------------------------------------------------
# المفاتيح
# --------------------------------------------------------------------------
def key_id_for(public_key):
    return hashlib.sha256(public_key).hexdigest()[:16].upper()


def _inside_repo(path):
    try:
        pathlib.Path(path).resolve().relative_to(REPO_ROOT)
        return True
    except ValueError:
        return False


def generate_keypair(private_path):
    """يكتب ملف المفتاح الخاص ويرجّع (seed, public_key)."""
    private_path = pathlib.Path(private_path).expanduser()
    if _inside_repo(private_path):
        raise LicenseToolError(
            "المفتاح الخاص جوه المستودع — اكتبه بره (مثال: %USERPROFILE%\\.fgs\\license-private.json)."
        )
    if private_path.exists():
        raise LicenseToolError(f"الملف موجود بالفعل: {private_path} — مش هنكتب فوق مفتاح شغّال.")
    seed = secrets.token_bytes(32)
    public_key = license_verify.public_key_from_seed(seed)
    document = {
        "format": PRIVATE_KEY_FORMAT,
        "algorithm": "ed25519",
        "created": utc_today().isoformat(),
        "seed_hex": seed.hex(),
        "public_key_hex": public_key.hex(),
        "key_id": key_id_for(public_key),
    }
    private_path.parent.mkdir(parents=True, exist_ok=True)
    private_path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    try:
        os.chmod(private_path, 0o600)
    except OSError:
        pass
    return seed, public_key


def load_private_seed(private_path):
    path = pathlib.Path(private_path).expanduser()
    if not path.is_file():
        raise LicenseToolError(f"مفيش ملف مفتاح خاص في {path}")
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise LicenseToolError(f"ملف المفتاح الخاص مش JSON سليم: {exc}")
    if not isinstance(document, dict) or document.get("format") != PRIVATE_KEY_FORMAT:
        raise LicenseToolError("الملف ده مش ملف مفتاح خاص بالأداة دي.")
    try:
        seed = bytes.fromhex(str(document.get("seed_hex") or ""))
    except ValueError:
        raise LicenseToolError("seed_hex في الملف مش hex سليم.")
    if len(seed) != 32:
        raise LicenseToolError("seed_hex لازم يكون 32 بايت (64 حرف hex).")
    return seed


def write_public_key(public_key):
    """يحدّث license_public_key.py (الكومنتات بتفضل زي ما هي)."""
    import re

    try:
        source = PUBLIC_KEY_FILE.read_text(encoding="utf-8")
    except OSError as exc:
        raise LicenseToolError(f"مش لاقي {PUBLIC_KEY_FILE}: {exc}")
    updated = re.sub(
        r"^PUBLIC_KEY_HEX\s*=.*$", f'PUBLIC_KEY_HEX = "{public_key.hex()}"', source, flags=re.MULTILINE
    )
    updated = re.sub(
        r"^KEY_ID\s*=.*$", f'KEY_ID = "{key_id_for(public_key)}"', updated, flags=re.MULTILINE
    )
    if updated == source:
        raise LicenseToolError("مفيش PUBLIC_KEY_HEX / KEY_ID في الملف.")
    PUBLIC_KEY_FILE.write_text(updated, encoding="utf-8")
    return key_id_for(public_key)


# --------------------------------------------------------------------------
# الإصدار
# --------------------------------------------------------------------------
def build_payload(client, client_id, expires, issued=None, license_id=None, machine=None):
    issued = issued or utc_today()
    payload = {
        "license_id": license_id or f"FGS-{issued.strftime('%Y%m%d')}-{secrets.token_hex(2).upper()}",
        "client": str(client).strip(),
        "client_id": str(client_id).strip(),
        "issued": issued.isoformat(),
        "expires": expires.isoformat(),
    }
    if machine:
        payload["machine"] = str(machine).strip()
    return payload


def write_license(payload, seed, out_path):
    signature = license_verify.sign_message(seed, license_verify.canonical_payload(payload))
    document = {
        "format": license_verify.FORMAT,
        "payload": payload,
        "signature": base64.b64encode(signature).decode("ascii"),
    }
    out_path = pathlib.Path(out_path).expanduser()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return out_path


def issue(args):
    try:
        expires = datetime.date.fromisoformat(str(args.expires))
    except ValueError:
        raise LicenseToolError(f"تاريخ الانتهاء لازم يكون YYYY-MM-DD (مثال 2027-12-31)، مش {args.expires!r}")
    issued = None
    if args.issued:
        try:
            issued = datetime.date.fromisoformat(str(args.issued))
        except ValueError:
            raise LicenseToolError(f"تاريخ الإصدار لازم يكون YYYY-MM-DD، مش {args.issued!r}")
    today = utc_today()
    if expires <= today:
        raise LicenseToolError(f"تاريخ الانتهاء {expires} عدّى أو النهاردة — الترخيص هيتقفل فوراً.")
    if not str(args.client).strip():
        raise LicenseToolError("اسم العميل مطلوب (--client).")
    if not str(args.client_id).strip():
        raise LicenseToolError("رقم/كود العميل مطلوب (--client-id) — ده اللي بيفرّق عميل عن عميل.")
    seed = load_private_seed(args.private_key)
    payload = build_payload(args.client, args.client_id, expires, issued=issued,
                            license_id=args.license_id, machine=args.machine)
    path = write_license(payload, seed, args.out)
    return payload, path


def verify_file(path, expect_client_id=None, private_key=None, public_key=None):
    """
    يفحص ملف ترخيص بنفس كود البرنامج.

    المفتاح العام بييجي من ``--private-key`` (لو معاك)، وإلا من المفتاح اللي
    بيتشحن في البرنامج.
    """
    if public_key is None:
        if private_key:
            public_key = license_verify.public_key_from_seed(load_private_seed(private_key))
        else:
            public_key = license_verify.load_public_key()
        if not public_key:
            raise LicenseToolError(
                "مفيش مفتاح عام للفحص: اكتب المفتاح في license_public_key.py "
                "(keygen --write-public) أو مرّر --private-key."
            )
    status = license_verify.check_license(
        path=path, public_key=public_key, track_time=False, use_cache=False
    )
    if status.ok and expect_client_id:
        expected = str(expect_client_id).strip().casefold()
        actual = str(status.client_id or "").strip().casefold()
        if actual != expected:
            raise LicenseToolError(
                f"الترخيص ده لعميل تاني: الملف فيه client_id={status.client_id!r} والمطلوب {expect_client_id!r}."
            )
    return status


# --------------------------------------------------------------------------
# الاختبار الذاتي
# --------------------------------------------------------------------------
def self_test():
    """دورة كاملة بمفتاح مؤقت — من غير ما يلمس مفاتيحك."""
    directory = tempfile.mkdtemp(prefix="fgs-license-selftest-")
    try:
        private_path = os.path.join(directory, "private.json")
        seed, public_key = generate_keypair(private_path)
        state = os.path.join(directory, "state.txt")
        today = utc_today()

        good_payload = build_payload("اختبار", "SELFTEST", today + datetime.timedelta(days=30))
        good = write_license(good_payload, seed, os.path.join(directory, "good.json"))
        status = license_verify.check_license(path=str(good), public_key=public_key, state_file=state, use_cache=False)
        if not status.ok:
            raise LicenseToolError(f"ترخيص سليم اتقفل في الاختبار: {status.reason} {status.detail}")

        expired_payload = build_payload("اختبار", "SELFTEST", today - datetime.timedelta(days=1),
                                        issued=today - datetime.timedelta(days=30))
        expired = write_license(expired_payload, seed, os.path.join(directory, "expired.json"))
        status = license_verify.check_license(path=str(expired), public_key=public_key, state_file=state, use_cache=False)
        if status.ok or status.reason != "expired":
            raise LicenseToolError(f"ترخيص منتهي عدّى: {status.reason}")

        document = json.loads(pathlib.Path(good).read_text(encoding="utf-8"))
        document["payload"]["expires"] = "2099-12-31"
        tampered = os.path.join(directory, "tampered.json")
        pathlib.Path(tampered).write_text(json.dumps(document), encoding="utf-8")
        status = license_verify.check_license(path=tampered, public_key=public_key, state_file=state, use_cache=False)
        if status.ok or status.reason != "bad_signature":
            raise LicenseToolError(f"ترخيص متلاعب فيه عدّى: {status.reason}")

        other_seed, other_public = generate_keypair(os.path.join(directory, "other.json"))
        wrong_key = write_license(good_payload, other_seed, os.path.join(directory, "wrong-key.json"))
        status = license_verify.check_license(path=str(wrong_key), public_key=public_key, state_file=state, use_cache=False)
        if status.ok or status.reason != "bad_signature":
            raise LicenseToolError(f"ترخيص بمفتاح تاني عدّى: {status.reason}")

        bound_payload = build_payload("اختبار", "SELFTEST", today + datetime.timedelta(days=30),
                                      machine="MACHINE-A")
        bound = write_license(bound_payload, seed, os.path.join(directory, "bound.json"))
        status = license_verify.check_license(path=str(bound), public_key=public_key,
                                              state_file=state, machine="MACHINE-B",
                                              use_cache=False)
        if status.ok or status.reason != "wrong_machine":
            raise LicenseToolError(f"ترخيص مربوط بجهاز تاني عدّى: {status.reason}")

        print("✅ الاختبار الذاتي نجح:")
        print("   • ترخيص سليم → بيفتح")
        print("   • ترخيص منتهي → بيتقفل (expired)")
        print("   • ملف متلاعب فيه → بيتقفل (bad_signature)")
        print("   • ترخيص موقّع بمفتاح تاني → بيتقفل (bad_signature)")
        print("   • ترخيص مربوط بجهاز تاني → بيتقفل (wrong_machine)")
        print(f"   المفتاح العام في الاختبار: {key_id_for(public_key)}")
        return 0
    finally:
        for name in os.listdir(directory):
            try:
                os.unlink(os.path.join(directory, name))
            except OSError:
                pass
        try:
            os.rmdir(directory)
        except OSError:
            pass


# --------------------------------------------------------------------------
# سطر الأوامر
# --------------------------------------------------------------------------
def build_parser():
    parser = argparse.ArgumentParser(
        prog="license.py", description="أداة ترخيص البرنامج: مفاتيح، إصدار، وفحص."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    keygen = sub.add_parser("keygen", help="توليد زوج مفاتيح جديد (مرة واحدة في عمر المشروع)")
    keygen.add_argument("--private-key", required=True,
                        help="مسار ملف المفتاح الخاص (ممنوع يكون جوه المستودع)")
    keygen.add_argument("--write-public", action="store_true",
                        help="اكتب المفتاح العام في license_public_key.py")

    issue_parser = sub.add_parser("issue", help="إصدار ملف ترخيص موقّع لعميل")
    issue_parser.add_argument("--private-key", required=True, help="مسار المفتاح الخاص")
    issue_parser.add_argument("--client", required=True, help="اسم العميل كما يظهر في الشاشة")
    issue_parser.add_argument("--client-id", required=True, help="كود العميل (مثال FIB-CAIRO)")
    issue_parser.add_argument("--expires", required=True, help="تاريخ الانتهاء YYYY-MM-DD")
    issue_parser.add_argument("--issued", help="تاريخ الإصدار YYYY-MM-DD (افتراضي: النهاردة)")
    issue_parser.add_argument("--license-id", help="رقم الترخيص (افتراضي: بيتولّد)")
    issue_parser.add_argument("--machine", help="بصمة الجهاز لو عايز تربط الترخيص بجهاز واحد")
    issue_parser.add_argument("--out", default=DEFAULT_OUT, help="ملف الترخيص الناتج")

    verify = sub.add_parser("verify", help="فحص ملف ترخيص موجود")
    verify.add_argument("file", help="مسار ملف الترخيص")
    verify.add_argument("--expect-client-id", help="اتأكد إن الترخيص للعميل ده بالتحديد")
    verify.add_argument("--private-key", help="المفتاح الخاص (لو عايز تفحص من غير المفتاح المشحون)")

    sub.add_parser("machine-id", help="اطبع بصمة الجهاز الحالي (للربط بترخيص)")
    sub.add_parser("self-test", help="اختبار الدورة كاملة بمفتاح مؤقت")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        if args.command == "keygen":
            _seed, public_key = generate_keypair(args.private_key)
            print(f"✅ المفتاح الخاص اتكتب: {pathlib.Path(args.private_key).expanduser()}")
            print(f"   المفتاح العام: {public_key.hex()}")
            print(f"   KEY_ID: {key_id_for(public_key)}")
            if args.write_public:
                key_id = write_public_key(public_key)
                print(f"   اتكتب في {PUBLIC_KEY_FILE.name} — KEY_ID {key_id} — البرنامج هيشحن المفتاح ده.")
            else:
                print("   عشان تشحنه في البرنامج: زوّد --write-public.")
            print("⚠️ خد بالك: من غير المفتاح الخاص ده مش هتقدر تصدر ترخيص تاني.")
            print("   احفظه بره المستودع (وخد نسخة احتياطية على فلاشة أو خزنة كلمات سر).")
            return 0
        if args.command == "issue":
            payload, path = issue(args)
            print(f"✅ الترخيص اتكتب: {path}")
            print(f"   رقم الترخيص: {payload['license_id']}")
            print(f"   العميل: {payload['client']} ({payload['client_id']})")
            print(f"   من {payload['issued']} إلى {payload['expires']}")
            if payload.get("machine"):
                print(f"   مربوط بالجهاز: {payload['machine']}")
            print(f"   حط الملف جنب البرنامج باسم {license_verify.LICENSE_FILE_NAME}")
            return 0
        if args.command == "verify":
            status = verify_file(args.file, expect_client_id=args.expect_client_id,
                                 private_key=args.private_key)
            for line in license_verify.describe(status):
                print(line)
            return 0 if status.ok else 1
        if args.command == "machine-id":
            value = license_verify.machine_id()
            print(value or "(مش معروف على الجهاز ده)")
            return 0 if value else 1
        if args.command == "self-test":
            return self_test()
        raise LicenseToolError(f"أمر غير معروف: {args.command}")
    except LicenseToolError as exc:
        print(f"❌ {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
