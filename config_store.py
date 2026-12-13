# -*- coding: utf-8 -*-
"""
config_store — الكونفج المشترك (قراءة فقط) وإعدادات المستخدم.

المطلوب من العميل:

- ملف إعدادات واحد بيقراه كل المستخدمين، وأدمن واحد بس هو اللي بيعدّل فيه.
- على سيتركس فيه أكتر من سيرفر، فالمكان الصح هو share على الشبكة (UNC).
- كل سيرفر عنده نسخة في مجلد البرنامج تبقى **بديل** بيتقرأ بس لو الـ share
  مش متاح، والبرنامج ميكتبش على الـ share من نفسه أبداً.
- مسار الـ share يتحدد وقت التثبيت (ملف إشارة أو متغير بيئة)، مش hardcoded.

ترتيب البحث:

1. ``FGS_CONFIG_PATH`` — مسار كامل لملف الكونفج المشترك.
2. ملف الإشارة ``fgs_config_location.json`` جنب الـ exe (بيكتبه المُثبّت/الأدمن).
3. النسخة المحلية ``config.json`` جنب الـ exe (بديل).

الكتابة وقت التشغيل بتروح لملف المستخدم ``user_settings.json`` بس.
"""
import datetime
import json
import os

import app_paths
import secret_store

CONFIG_FILENAME = "config.json"
LOCATION_FILENAME = "fgs_config_location.json"
USER_SETTINGS_FILENAME = "user_settings.json"

DEFAULT_AUDIT = {
    "enabled": True,
    "table_name": "FGS_APP_LOG",
    "retention_days": 30,
    "local_file_fallback": True,
    "queue_size": 2000,
}


def _as_bool(value, default=False):
    """قيمة بوليانية جاية من JSON: بنقبل true/false و"true"/"false" و1/0."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return default


class ConfigSource:
    """منين جت الإعدادات، وهل إحنا شغالين على البديل المحلي."""

    def __init__(self, kind, path=None, requested_share=None, error=None, warnings=None):
        self.kind = kind                    # "shared" | "fallback" | "missing"
        self.path = path
        self.requested_share = requested_share
        self.error = error
        self.warnings = list(warnings or [])

    @property
    def is_fallback(self):
        return self.kind == "fallback"

    @property
    def ok(self):
        return self.kind in ("shared", "fallback")

    def describe(self):
        """رسالة عربية واضحة للمستخدم/الأدمن عن مصدر الإعدادات."""
        if self.kind == "shared":
            return f"الإعدادات المشتركة: {self.path}"
        if self.kind == "fallback":
            where = f"النسخة المحلية: {self.path}"
            if self.requested_share:
                return (
                    f"⚠️ تعذر الوصول للكونفج المشترك [{self.requested_share}]، "
                    f"البرنامج شغال على {where}. أي تعديل هنا محلي للسيرفر ده بس."
                )
            return f"⚠️ مفيش مسار كونفج مشترك متحدد، البرنامج شغال على {where}."
        return self.error or "مفيش ملف إعدادات متاح."


def _read_json_file(path):
    """
    يقرأ JSON ويرجع (البيانات، رسالة الخطأ).

    كل حالات الفشل (مش موجود، ممنوع، JSON غلط، مش object) بترجع رسالة واضحة،
    مفيش استثناء بيطلع للمستخدم.
    """
    if not path:
        return None, "مفيش مسار متحدد لملف الإعدادات."
    try:
        if not os.path.exists(path):
            return None, f"ملف الإعدادات مش موجود: {path}"
        with open(path, "r", encoding="utf-8-sig") as handle:
            data = json.load(handle)
    except PermissionError:
        return None, f"مفيش صلاحية قراءة لملف الإعدادات: {path} (راجع صلاحيات الـ share)."
    except UnicodeDecodeError:
        return None, f"ملف الإعدادات مش بترميز UTF-8: {path}"
    except json.JSONDecodeError as exc:
        return None, f"ملف الإعدادات فيه JSON غير صالح: {path} (سطر {exc.lineno})"
    except OSError as exc:
        return None, f"تعذر قراءة ملف الإعدادات [{path}]: {exc}"
    except Exception as exc:  # احتياط أخير — مفيش كراش بسبب الكونفج
        return None, f"تعذر قراءة ملف الإعدادات [{path}]: {exc}"

    if not isinstance(data, dict):
        return None, f"ملف الإعدادات لازم يكون object فيه database/app_settings: {path}"
    return data, None


def read_config_location(install_directory=None):
    """
    مسار الكونفج المشترك المتحدد وقت التثبيت.

    بيرجع (المسار أو None، رسالة الخطأ أو None). المصدر: متغير بيئة، وإلا
    ملف الإشارة جنب الـ exe. الملف ممكن يكون JSON أو نص فيه المسار بس.
    """
    env_path = os.environ.get(app_paths.ENV_CONFIG_PATH)
    if env_path and str(env_path).strip():
        return os.path.abspath(str(env_path).strip()), None

    directory = install_directory or app_paths.install_dir()
    pointer = os.path.join(directory, LOCATION_FILENAME)
    if not os.path.exists(pointer):
        return None, None

    try:
        with open(pointer, "r", encoding="utf-8-sig") as handle:
            raw = handle.read().strip()
    except Exception as exc:
        return None, f"تعذر قراءة ملف مكان الكونفج [{pointer}]: {exc}"

    if not raw:
        return None, f"ملف مكان الكونفج فاضي: {pointer}"

    if raw.startswith("{"):
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as exc:
            return None, f"ملف مكان الكونفج فيه JSON غير صالح [{pointer}]: سطر {exc.lineno}"
        if not isinstance(payload, dict):
            return None, f"ملف مكان الكونفج لازم يكون object: {pointer}"
        value = (
            payload.get("shared_config_path")
            or payload.get("config_path")
            or payload.get("path")
            or ""
        )
    else:
        value = raw.splitlines()[0]

    value = str(value or "").strip()
    if not value:
        return None, f"ملف مكان الكونفج مش فيه shared_config_path: {pointer}"
    return value, None


def resolve_config_source(install_directory=None):
    """يحدد مصدر الإعدادات من غير ما يقرأ محتواه (بيستخدمه الاختبار والواجهة)."""
    directory = install_directory or app_paths.install_dir()
    local_path = os.path.join(directory, CONFIG_FILENAME)
    share_path, share_problem = read_config_location(directory)

    warnings = []
    if share_problem:
        warnings.append(share_problem)

    if share_path:
        data, share_error = _read_json_file(share_path)
        if share_error is None:
            return ConfigSource("shared", share_path, share_path, None, warnings)
        warnings.append(share_error)

        data, local_error = _read_json_file(local_path)
        if local_error is None:
            return ConfigSource("fallback", local_path, share_path, None, warnings)
        warnings.append(local_error)
        return ConfigSource(
            "missing",
            None,
            share_path,
            "مفيش إعدادات متاحة: الكونفج المشترك "
            f"[{share_path}] غير متاح، والنسخة المحلية [{local_path}] غير متاحة كمان. "
            "راجع المسار مع الأدمن أو شغّل أداة الترقية.",
            warnings,
        )

    data, local_error = _read_json_file(local_path)
    if local_error is None:
        if not warnings:
            warnings.append(
                f"مفيش مسار كونفج مشترك متحدد ({app_paths.ENV_CONFIG_PATH} أو {LOCATION_FILENAME})."
            )
        return ConfigSource("fallback", local_path, None, None, warnings)

    warnings.append(local_error)
    return ConfigSource(
        "missing",
        None,
        None,
        f"{local_error} — ومفيش مسار كونفج مشترك متحدد. "
        "شغّل أداة الترقية بصلاحية أدمن أو اضبط مسار الـ share.",
        warnings,
    )


class SharedConfig:
    """الكونفج المشترك — قراءة فقط وقت التشغيل."""

    def __init__(self, data, source):
        self.data = data if isinstance(data, dict) else {}
        self.source = source
        self._password_state = None

    @classmethod
    def load(cls, install_directory=None):
        source = resolve_config_source(install_directory)
        if not source.ok:
            return cls({}, source)
        data, error = _read_json_file(source.path)
        if error is not None:
            source.warnings.append(error)
            source.error = error
            source.kind = "missing"
            return cls({}, source)
        return cls(data, source)

    # ---- قراءة قيم ----
    def section(self, name):
        value = self.data.get(name)
        return value if isinstance(value, dict) else {}

    def get(self, *keys, default=None):
        node = self.data
        for key in keys:
            if not isinstance(node, dict) or key not in node:
                return default
            node = node[key]
        return node

    @property
    def password_state(self):
        """
        (الباسورد، المصدر، رسالة الخطأ، هل نص صريح) — بيتحسب مرة واحدة.

        الباسورد بيتشفّر بـ Windows DPAPI (شوف secret_store). القيمة في
        ``config.json`` ممكن تكون ``dpapi:machine:...``، أو سر محلي مشفّر على
        الجهاز، أو نص صريح من تثبيت قديم.

        القاعدة: لو القيمة متشفّرة ومش قادرين نفكها، الباسورد بيرجع فاضي
        ومعاه رسالة خطأ. مفيش رجوع صامت لنص صريح.
        """
        if self._password_state is None:
            raw = self.section("database").get("password", "")
            resolved = secret_store.resolve(raw)
            self._password_state = (
                resolved.password, resolved.source, resolved.error, resolved.is_plaintext,
            )
        return self._password_state

    @property
    def password_error(self):
        """رسالة واضحة لو الباسورد المشفّر مش مقروء على الجهاز ده، وإلا None."""
        return self.password_state[2]

    @property
    def password_is_plaintext(self):
        """الباسورد متخزن نص صريح — لازم يتشفّر."""
        return self.password_state[3]

    @property
    def password_source(self):
        """منين جت قيمة الباسورد: machine-file / config-dpapi / config-plaintext / none."""
        return self.password_state[1]

    @property
    def database(self):
        section = self.section("database")
        return {
            "server": str(section.get("server", "") or ""),
            "db_name": str(section.get("db_name", "") or ""),
            "user": str(section.get("user", "") or ""),
            "password": self.password_state[0],
        }

    @property
    def root_folder(self):
        return str(self.section("app_settings").get("root_folder", "") or "")

    @property
    def archive_processed_files(self):
        """
        أرشفة الملفات بعد المعالجة: نقلها لفولدر ``Processed`` — **مقفولة**.

        الخيار في الكونفج المشترك تحت ``app_settings``::

            "app_settings": { "root_folder": "...", "archive_processed_files": true }

        الافتراضي مقفول بقصد: نقل ملفات العميل من مكانها تغيير في سلوك التشغيل،
        ولازم يبقى قرار الأدمن مكتوب في الكونفج، مش استنتاج من الكود.
        """
        return _as_bool(self.section("app_settings").get("archive_processed_files", False))

    @property
    def license_key(self):
        return str(self.section("license_info").get("key", "") or "")

    @property
    def audit_settings(self):
        settings = dict(DEFAULT_AUDIT)
        section = self.section("audit_log")
        for key, value in section.items():
            settings[key] = value
        try:
            settings["retention_days"] = int(settings.get("retention_days", 30))
        except (TypeError, ValueError):
            settings["retention_days"] = 30
        try:
            settings["queue_size"] = int(settings.get("queue_size", 2000))
        except (TypeError, ValueError):
            settings["queue_size"] = 2000
        settings["table_name"] = str(settings.get("table_name") or "FGS_APP_LOG")
        return settings

    def writable(self):
        """هل الملف المشترك قابل للكتابة من المستخدم الحالي؟ (أدمن بس عادة)."""
        return bool(self.source.path) and os.access(self.source.path, os.W_OK)


class UserSettings:
    """
    إعدادات المستخدم — المكان الوحيد اللي البرنامج بيكتب فيه إعدادات.

    كل تعديل بيتحفظ بكتابة ذرية (ملف مؤقت + replace) عشان مايبوّظش الملف لو
    الجلسة قطعت، وأي فشل كتابة بيرجع رسالة بدل ما يوقع البرنامج.
    """

    def __init__(self, path=None, data=None, load_error=None):
        self.path = path or os.path.join(app_paths.user_data_dir(), USER_SETTINGS_FILENAME)
        self.data = data if isinstance(data, dict) else {}
        self.load_error = load_error

    @classmethod
    def load(cls, path=None):
        target = path or os.path.join(app_paths.user_data_dir(), USER_SETTINGS_FILENAME)
        data, error = _read_json_file(target)
        if error is not None and os.path.exists(target):
            return cls(target, {}, error)
        return cls(target, data or {}, None)

    def get(self, key, default=None):
        return self.data.get(key, default)

    def set(self, key, value):
        self.data[key] = value
        return self.save()

    def update(self, values):
        self.data.update(values or {})
        return self.save()

    def save(self):
        """كتابة ذرية. يرجّع (نجح؟، رسالة الخطأ أو None)."""
        directory = os.path.dirname(self.path)
        if not app_paths.ensure_dir(directory):
            return False, f"تعذر إنشاء مجلد إعدادات المستخدم: {directory}"
        temp_path = f"{self.path}.tmp"
        try:
            with open(temp_path, "w", encoding="utf-8") as handle:
                json.dump(self.data, handle, indent=4, ensure_ascii=False)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_path, self.path)
            self.load_error = None
            return True, None
        except Exception as exc:
            try:
                if os.path.exists(temp_path):
                    os.remove(temp_path)
            except Exception:
                pass
            return False, f"تعذر حفظ إعدادات المستخدم [{self.path}]: {exc}"


def save_shared_config(shared, data, backup=True):
    """
    حفظ الكونفج المشترك — بيتنادى بس من إجراء صريح للأدمن، مش تلقائي.

    - لازم الملف يكون قابل للكتابة من المستخدم الحالي، وإلا بيرجع رسالة.
    - بياخد نسخة احتياطية قبل الكتابة عشان فيه رجوع سهل.
    يرجّع (نجح؟، رسالة، مسار النسخة الاحتياطية أو None).
    """
    path = shared.source.path if shared is not None else None
    if not path:
        return False, "مفيش مسار كونفج مشترك متحدد — اضبط المسار الأول.", None
    directory = os.path.dirname(os.path.abspath(path))
    if not os.path.isdir(directory):
        if not app_paths.ensure_dir(directory):
            return False, (
                f"مجلد الكونفج المشترك مش موجود ومش ممكن يتعمل [{directory}]. "
                "راجع مسار الـ share أو صلاحيات الحساب."
            ), None
    if os.path.exists(path) and not os.access(path, os.W_OK):
        return False, (
            f"مفيش صلاحية كتابة على الكونفج المشترك [{path}]. "
            "التعديل محتاج حساب أدمن على الـ share."
        ), None
    if not os.access(directory, os.W_OK):
        return False, (
            f"مفيش صلاحية كتابة في مجلد الكونفج المشترك [{directory}]. "
            "التعديل محتاج حساب أدمن على الـ share."
        ), None

    backup_path = None
    if backup and os.path.exists(path):
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = f"{path}.bak_{stamp}"
        try:
            with open(path, "r", encoding="utf-8-sig") as src, open(backup_path, "w", encoding="utf-8") as dst:
                dst.write(src.read())
        except Exception as exc:
            return False, f"تعذر عمل نسخة احتياطية قبل الحفظ [{backup_path}]: {exc}", None

    temp_path = f"{path}.tmp"
    try:
        with open(temp_path, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=4, ensure_ascii=False)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, path)
        return True, f"تم حفظ الكونفج المشترك: {path}", backup_path
    except Exception as exc:
        try:
            if os.path.exists(temp_path):
                os.remove(temp_path)
        except Exception:
            pass
        return False, f"تعذر حفظ الكونفج المشترك [{path}]: {exc}", backup_path


def effective_settings(shared, user):
    """
    دمج الكونفج المشترك مع إعدادات المستخدم.

    - بيانات قاعدة البيانات من الكونفج المشترك بس (أدمن).
    - مسار مجلد المصدر: إعداد المستخدم، وإلا الافتراضي المشترك.
    - مفتاح الترخيص: المشترك (بتاع البنك) له الأولوية، وإلا اللي المستخدم فعّله.
    """
    user = user or UserSettings()
    shared = shared or SharedConfig({}, ConfigSource("missing"))
    database = shared.database
    return {
        "database": database,
        "root_folder": str(user.get("root_folder") or shared.root_folder or ""),
        "license_key": shared.license_key or str(user.get("license_key") or ""),
        "license_from_shared": bool(shared.license_key),
        "audit": shared.audit_settings,
        "config_source": shared.source,
        "can_edit_shared": shared.writable(),
    }
