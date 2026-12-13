# -*- coding: utf-8 -*-
"""
install_migration — الترقية من النسخة القديمة من غير ما نكسرها.

العميل عنده نسخة قديمة متثبتة على سيرفرات سيتركس، فهيترقّي فوقها. الأداة دي:

1. بتلاقي التثبيت القديم وملف ``config.json`` بتاعه.
2. بتنقل بيانات الاتصال والإعدادات للكونفج المشترك الجديد بدل ما الأدمن يكتبها تاني.
3. مابتلمسش التثبيت القديم خالص: قراءة بس، مفيش نقل ولا حذف.
4. بتكتب ملف إشارة مكان الكونفج المشترك جنب البرنامج الجديد.
5. بتسجل تقرير (شاشة + ملف) بكل اللي لقته وكل اللي نقلته.
6. بتسيب مسار رجوع: نسخة احتياطية للكونفج المشترك + إزالة ملف الإشارة.

الملفات القديمة اللي النسخة الجديدة مش بتقراها بتتسجل في التقرير ومابتتمسحش.
"""
import argparse
import datetime
import json
import os
import shutil
import sys

import app_paths
import config_store
import secret_store

LEGACY_CONFIG_NAME = "config.json"
LEGACY_FOLDER_HINTS = ("fgs", "smart etl", "smartetl", "fib", "integrator", "pythonproject")
LEGACY_EXE_HINTS = ("fgs", "etl", "integrator", "fib")
ENV_LEGACY_DIR = "FGS_LEGACY_DIR"

# الملفات اللي النسخة القديمة كانت بتكتبها والنسخة الجديدة مش بتقراها.
LEGACY_FILES_NOT_READ = [
    ("FIB_ETL_logs_<user>.log", "كان جنب الـ exe — النسخة الجديدة بتكتب في مساحة المستخدم وفي جدول السجل."),
    ("FibLogSystem.log", "لوج الـ ETL القديم — بقى في مساحة المستخدم وفي جدول السجل."),
    ("sys_grace.dat", "كاش الرخصة القديم جنب البرنامج — النسخة الجديدة بتحفظه في مساحة المستخدم."),
    ("config.json (جنب الـ exe)", "النسخة الجديدة بتقرا الكونفج المشترك أو نسخة بديلة، مش ملف قديم تاني."),
]


class LegacyInstall:
    """تثبيت قديم اتلقى على الجهاز."""

    def __init__(self, path, config_path=None, data=None, warnings=None):
        self.path = path
        self.config_path = config_path
        self.data = data or {}
        self.warnings = list(warnings or [])

    @property
    def has_config(self):
        return bool(self.config_path) and bool(self.data)

    @property
    def database(self):
        section = self.data.get("database") if isinstance(self.data.get("database"), dict) else {}
        return {
            "server": str(section.get("server", "") or ""),
            "db_name": str(section.get("db_name", "") or ""),
            "user": str(section.get("user", "") or ""),
            "password": str(section.get("password", "") or ""),
        }

    @property
    def root_folder(self):
        section = self.data.get("app_settings") if isinstance(self.data.get("app_settings"), dict) else {}
        return str(section.get("root_folder", "") or "")

    @property
    def license_key(self):
        section = self.data.get("license_info") if isinstance(self.data.get("license_info"), dict) else {}
        return str(section.get("key", "") or "")

    def describe(self):
        if self.has_config:
            database = self.database
            return (
                f"تثبيت قديم: {self.path} — كونفج: {self.config_path} — "
                f"سيرفر: {database['server'] or '(فاضي)'} / داتابيز: {database['db_name'] or '(فاضي)'}"
            )
        return f"تثبيت قديم: {self.path} — مفيش config.json مقروء"


def _looks_like_app_folder(path):
    name = os.path.basename(os.path.normpath(path)).lower()
    if any(hint in name for hint in LEGACY_FOLDER_HINTS):
        return True
    try:
        for entry in os.listdir(path):
            lowered = entry.lower()
            if lowered.endswith(".exe") and any(hint in lowered for hint in LEGACY_EXE_HINTS):
                return True
    except Exception:
        return False
    return False


def inspect_folder(path):
    """يفحص مجلد واحد ويرجع LegacyInstall لو شكله تثبيت للبرنامج."""
    if not path or not os.path.isdir(path):
        return None
    config_path = os.path.join(path, LEGACY_CONFIG_NAME)
    data, error = (None, None)
    if os.path.exists(config_path):
        data, error = config_store._read_json_file(config_path)
    if data is None and not _looks_like_app_folder(path):
        return None
    install = LegacyInstall(path, config_path if data is not None else None, data or {})
    if error:
        install.warnings.append(error)
    return install


def find_legacy_installs(extra_dirs=None, install_directory=None, include_parent=True):
    """
    يلاقي التثبيتات القديمة.

    الأماكن: مجلدات صريحة، ومجلد التثبيت الجديد نفسه، ومجلداته الشقيقة،
    ومجلدات Program Files اللي اسمها بيشبه البرنامج. قراءة فقط.
    """
    candidates = []
    env_dir = os.environ.get(ENV_LEGACY_DIR)
    if env_dir:
        candidates.append(env_dir)
    candidates.extend(extra_dirs or [])

    new_install = install_directory or app_paths.install_dir()
    candidates.append(new_install)
    if include_parent:
        parent = os.path.dirname(os.path.normpath(new_install))
        if parent and os.path.isdir(parent):
            try:
                for name in os.listdir(parent):
                    child = os.path.join(parent, name)
                    if os.path.isdir(child) and child != new_install and _looks_like_app_folder(child):
                        candidates.append(child)
            except Exception:
                pass

    for root in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")):
        if not root or not os.path.isdir(root):
            continue
        try:
            for name in os.listdir(root):
                child = os.path.join(root, name)
                if os.path.isdir(child) and _looks_like_app_folder(child):
                    candidates.append(child)
        except Exception:
            pass

    seen = set()
    found = []
    for candidate in candidates:
        path = os.path.abspath(str(candidate))
        if path in seen:
            continue
        seen.add(path)
        if path == os.path.abspath(new_install):
            # نفس مجلد البرنامج الجديد: نقراه لو فيه config.json قديم بس.
            config_path = os.path.join(path, LEGACY_CONFIG_NAME)
            if not os.path.exists(config_path):
                continue
        install = inspect_folder(path)
        if install is not None:
            found.append(install)
    return found


def build_migration_plan(legacy, shared_data=None, user_data=None, overwrite=False):
    """
    خطة الترقية قبل أي كتابة.

    بيرجع dict فيه: اللي هيتكتب في الكونفج المشترك، واللي موجود أصلاً وهنسبه،
    واللي هيتكتب في إعدادات المستخدم، والملفات اللي بتتساب مكانها.
    """
    shared_data = shared_data if isinstance(shared_data, dict) else {}
    user_data = user_data if isinstance(user_data, dict) else {}
    plan = {
        "legacy": legacy.describe(),
        "legacy_path": legacy.path,
        "shared_writes": {},
        "shared_kept": [],
        "user_writes": {},
        "left_alone": [],
        "not_read_by_new": [f"{name}: {note}" for name, note in LEGACY_FILES_NOT_READ],
        "warnings": list(legacy.warnings),
    }

    def place(container, key, value, label):
        if not value:
            return
        existing = container.get(key) if isinstance(container, dict) else None
        if isinstance(existing, dict):
            current = existing.get(label)
        else:
            current = None
        if current and not overwrite:
            plan["shared_kept"].append(f"{key}.{label} = (موجود بالفعل، تم الاحتفاظ به)")
            return
        container.setdefault(key, {})[label] = value
        plan["shared_writes"][f"{key}.{label}"] = value

    database = legacy.database
    place(shared_data, "database", database.get("server"), "server")
    place(shared_data, "database", database.get("db_name"), "db_name")
    place(shared_data, "database", database.get("user"), "user")
    place(shared_data, "database", database.get("password"), "password")

    if legacy.root_folder:
        if user_data.get("root_folder"):
            plan["shared_kept"].append("app_settings.root_folder = (المستخدم عنده مسار محفوظ)")
        else:
            plan["user_writes"]["root_folder"] = legacy.root_folder

    if legacy.license_key:
        place(shared_data, "license_info", legacy.license_key, "key")

    # الإعدادات الجديدة (سجل الخطوات) بتتحط لو مش موجودة — من غير ما تغيّر حاجة قديمة.
    audit = shared_data.get("audit_log")
    if not isinstance(audit, dict) or not audit:
        shared_data["audit_log"] = dict(config_store.DEFAULT_AUDIT)
        plan["shared_writes"]["audit_log"] = "(الإعدادات الافتراضية للسجل المركزي)"

    plan["left_alone"] = [
        legacy.path,
        legacy.config_path or os.path.join(legacy.path, LEGACY_CONFIG_NAME),
        "كل لوجات وملفات المستخدمين القديمة في %LOCALAPPDATA%\\FGS_Smart_ETL",
    ]
    plan["shared_data"] = shared_data
    plan["user_data"] = user_data
    return plan


def _write_pointer(shared_path, install_directory=None, dry_run=False):
    """ملف الإشارة اللي بيحدد مكان الكونفج المشترك على السيرفر."""
    directory = install_directory or app_paths.install_dir()
    pointer = os.path.join(directory, config_store.LOCATION_FILENAME)
    payload = {
        "shared_config_path": shared_path,
        "written_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "note": "بيتحدد وقت التثبيت — عدّله بس لو مسار الـ share اتغير.",
    }
    if dry_run:
        return pointer, True, "dry-run: مش هيتم الكتابة"
    try:
        with open(pointer, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=4, ensure_ascii=False)
        return pointer, True, None
    except Exception as exc:
        return pointer, False, f"تعذر كتابة ملف الإشارة [{pointer}]: {exc}"


def apply_migration(plan, shared_path, install_directory=None, dry_run=False, write_user_settings=True):
    """
    تنفيذ خطة الترقية.

    مفيش كتابة على التثبيت القديم. الكونفج المشترك بياخد نسخة احتياطية قبل الكتابة.
    بيرجع تقرير dict فيه كل خطوة ونتيجتها.
    """
    report = {
        "when": datetime.datetime.now().isoformat(timespec="seconds"),
        "dry_run": bool(dry_run),
        "shared_path": shared_path,
        "legacy": plan.get("legacy"),
        "steps": [],
        "ok": True,
        "warnings": list(plan.get("warnings") or []),
    }

    def add(step, ok, message):
        report["steps"].append({"step": step, "ok": bool(ok), "message": message})
        if not ok:
            report["ok"] = False

    if not shared_path:
        add("shared_path", False, "مفيش مسار كونفج مشترك — استخدم --shared أو FGS_CONFIG_PATH.")
        return report

    shared_data = plan.get("shared_data") or {}
    if dry_run:
        add("shared_config", True, f"dry-run: هيتكتب [{shared_path}] بمفاتيح: "
                                   + ", ".join(sorted(plan.get("shared_writes") or {})) or "(مفيش)")
    else:
        ok, message, backup = config_store.save_shared_config(
            config_store.SharedConfig({}, config_store.ConfigSource("shared", shared_path, shared_path)),
            shared_data,
            backup=True,
        )
        report["backup_path"] = backup
        add("shared_config", ok, message)
        if not ok:
            return report

    pointer, pointer_ok, pointer_error = _write_pointer(shared_path, install_directory, dry_run=dry_run)
    add("config_location", pointer_ok, pointer_error or f"ملف الإشارة: {pointer}")

    if write_user_settings and plan.get("user_writes"):
        settings = config_store.UserSettings.load()
        if dry_run:
            add("user_settings", True, "dry-run: هيتحفظ في " + settings.path)
        else:
            ok, error = settings.update(plan["user_writes"])
            add("user_settings", ok, error or f"إعدادات المستخدم: {settings.path}")

    add("legacy_untouched", True, "التثبيت القديم ما اتلمسش (قراءة فقط): " + str(plan.get("legacy_path")))
    return report


def write_report(report, install_directory=None):
    """تقرير الترقية: ملف في مساحة المستخدم + ملف جنب البرنامج لو ممكن."""
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    paths = []
    body = json.dumps(report, indent=4, ensure_ascii=False, default=str)

    user_report = os.path.join(app_paths.user_data_dir(), f"migration-report-{stamp}.json")
    try:
        app_paths.ensure_dir(os.path.dirname(user_report))
        with open(user_report, "w", encoding="utf-8") as handle:
            handle.write(body)
        paths.append(user_report)
    except Exception:
        pass

    directory = install_directory or app_paths.install_dir()
    if app_paths.is_writable(directory):
        install_report = os.path.join(directory, f"migration-report-{stamp}.json")
        try:
            with open(install_report, "w", encoding="utf-8") as handle:
                handle.write(body)
            paths.append(install_report)
        except Exception:
            pass
    return paths


def rollback(shared_path, backup_path=None, install_directory=None):
    """رجوع: نرجّع الكونفج المشترك من النسخة الاحتياطية ونشيل ملف الإشارة."""
    result = {"ok": True, "steps": []}

    if backup_path and os.path.exists(backup_path) and shared_path:
        try:
            shutil.copyfile(backup_path, shared_path)
            result["steps"].append(f"تم إرجاع الكونفج المشترك من {backup_path}")
        except Exception as exc:
            result["ok"] = False
            result["steps"].append(f"تعذر إرجاع الكونفج المشترك: {exc}")
    else:
        result["steps"].append("مفيش نسخة احتياطية محددة — الكونفج المشترك ما اتغيرش.")

    pointer = os.path.join(install_directory or app_paths.install_dir(), config_store.LOCATION_FILENAME)
    try:
        if os.path.exists(pointer):
            os.remove(pointer)
            result["steps"].append(f"تم حذف ملف الإشارة {pointer}")
    except Exception as exc:
        result["ok"] = False
        result["steps"].append(f"تعذر حذف ملف الإشارة: {exc}")

    result["steps"].append(
        "التثبيت القديم ما اتلمسش، فالسكة السريعة للرجوع هي تشغيل النسخة القديمة من مكانها."
    )
    return result


def print_summary(plan, report, report_paths):
    """ملخص للمهندس اللي بيشغّل التثبيت."""
    lines = ["", "=" * 62, "FGS Smart ETL — تقرير الترقية", "=" * 62]
    lines.append(plan.get("legacy") or "مفيش تثبيت قديم اتلقى")
    for item in plan.get("warnings") or []:
        lines.append(f"  ⚠️ {item}")
    lines.append("")
    lines.append("هيتكتب في الكونفج المشترك:")
    if plan.get("shared_writes"):
        for key in sorted(plan["shared_writes"]):
            lines.append(f"  • {key}")
    else:
        lines.append("  (مفيش)")
    if plan.get("shared_kept"):
        lines.append("موجود بالفعل واتساب زي ما هو:")
        for item in plan["shared_kept"]:
            lines.append(f"  • {item}")
    if plan.get("user_writes"):
        lines.append("إعدادات المستخدم:")
        for key in sorted(plan["user_writes"]):
            lines.append(f"  • {key}")
    lines.append("")
    lines.append("ملفات قديمة النسخة الجديدة مش بتقراها (اتسابت مكانها):")
    for item in plan.get("not_read_by_new") or []:
        lines.append(f"  • {item}")
    lines.append("")
    for step in report.get("steps") or []:
        mark = "✅" if step.get("ok") else "❌"
        lines.append(f"{mark} {step.get('step')}: {step.get('message')}")
    lines.append("")
    lines.append(f"الحالة النهائية: {'نجحت' if report.get('ok') else 'فشلت'}")
    for path in report_paths or []:
        lines.append(f"التقرير: {path}")
    lines.append("=" * 62)
    print("\n".join(lines))


def seal_password(shared_path, password=None, dry_run=False, secret_path=None):
    """
    يشفّر باسورد قاعدة البيانات على **الجهاز ده** ويكتبه في ملف السر المحلي.

    ليه على الجهاز مش على الشير: DPAPI بيربط المفتاح بالجهاز، فملف مشفّر على
    شير مش هيتقرا على أي سيرفر تاني. الخطوة دي بتتنفذ مرة على كل سيرفر
    تطبيق (سيتركس: كل سيرفر)، وبعدها الباسورد ممكن يتشال من الكونفج المشترك.

    بيرجّع dict فيه ok/steps/error.
    """
    steps = []
    value = password
    if not value and shared_path and os.path.exists(shared_path):
        data, error = config_store._read_json_file(shared_path)
        if error:
            return {"ok": False, "steps": [f"⚠️ {error}"], "error": error}
        section = data.get("database") if isinstance(data, dict) else None
        if isinstance(section, dict):
            value = section.get("password")
        steps.append(f"الباسورد اتقرا من: {shared_path}")

    if not value:
        return {
            "ok": False,
            "steps": steps + ["مفيش باسورد يتشفّر. استخدم --db-password أو حط الباسورد في الكونفج المشترك."],
            "error": "no password",
        }

    if secret_store.is_protected(value):
        steps.append("القيمة متشفّرة بالفعل — مفيش حاجة تتعمل.")
        return {"ok": True, "steps": steps, "error": None}

    target = secret_path or secret_store.machine_secret_path()
    steps.append(f"ملف السر المحلي: {target}")

    # --dry-run فحص حقيقي: لو التشفير مش هينجح على الجهاز ده، لازم يبان دلوقتي
    if not secret_store.is_available():
        steps.append(
            "❌ Windows DPAPI مش متاح على الجهاز ده — التشفير مش هينجح هنا. "
            "شغّل الأمر على سيرفر التطبيق (ويندوز)."
        )
        return {"ok": False, "steps": steps, "error": "dpapi unavailable"}

    if dry_run:
        steps.append("--dry-run: مفيش تشفير ولا كتابة اتعملت.")
        return {"ok": True, "steps": steps, "error": None}

    try:
        secret_store.write_machine_secret(value, path=target)
    except secret_store.SecretError as exc:
        return {"ok": False, "steps": steps + [f"❌ {exc}"], "error": str(exc)}

    steps.append("✅ الباسورد اتشفّر بـ DPAPI (machine scope) واتكتب على الجهاز ده.")
    steps.append(
        "بعد ما تعمل الخطوة دي على **كل** سيرفر تطبيق، شيل قيمة password من "
        "الكونفج المشترك — ساعتها مفيش باسورد على الشير خالص."
    )
    return {"ok": True, "steps": steps, "error": None}


def main(argv=None):
    parser = argparse.ArgumentParser(description="ترقية إعدادات FGS Smart ETL إلى كونفج مشترك")
    parser.add_argument("--legacy", action="append", default=[], help="مجلد التثبيت القديم (ممكن يتكرر)")
    parser.add_argument("--shared", default=os.environ.get(app_paths.ENV_CONFIG_PATH),
                        help="مسار الكونفج المشترك (UNC)")
    parser.add_argument("--dry-run", action="store_true", help="اعرض الخطة من غير أي كتابة")
    parser.add_argument("--overwrite", action="store_true", help="استبدال القيم الموجودة في الكونفج المشترك")
    parser.add_argument("--rollback", default=None, help="مسار نسخة احتياطية للرجوع")
    parser.add_argument("--seal-password", action="store_true",
                        help="شفّر باسورد قاعدة البيانات على الجهاز ده (DPAPI) واخرج")
    parser.add_argument("--db-password", default=None,
                        help="الباسورد المطلوب تشفيره (مع --seal-password)")
    parser.add_argument("--secret-path", default=None,
                        help="مسار ملف السر المحلي (افتراضي: %%PROGRAMDATA%%\\FGS_Smart_ETL\\db_secret.dat)")
    args = parser.parse_args(argv)

    if args.seal_password:
        result = seal_password(args.shared, password=args.db_password,
                               dry_run=args.dry_run, secret_path=args.secret_path)
        print("\n".join(result["steps"]))
        return 0 if result["ok"] else 1

    if args.rollback:
        result = rollback(args.shared, args.rollback)
        print("\n".join(result["steps"]))
        return 0 if result["ok"] else 1

    installs = find_legacy_installs(extra_dirs=args.legacy)
    if not installs:
        print("مفيش تثبيت قديم اتلقى. استخدم --legacy <مجلد> لو تعرف مكانه.")
        return 2

    legacy = installs[0]
    if len(installs) > 1:
        print("أكتر من تثبيت قديم اتلقى، هيتم استخدام الأول:")
        for item in installs:
            print(f"  - {item.describe()}")

    shared_data = {}
    user_data = config_store.UserSettings.load().data
    if args.shared and os.path.exists(args.shared):
        existing, error = config_store._read_json_file(args.shared)
        if existing is not None:
            shared_data = existing
        elif error:
            print(f"⚠️ {error}")

    plan = build_migration_plan(legacy, shared_data, user_data, overwrite=args.overwrite)
    report = apply_migration(plan, args.shared, dry_run=args.dry_run)
    paths = [] if args.dry_run else write_report(report)
    print_summary(plan, report, paths)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
