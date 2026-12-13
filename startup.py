# -*- coding: utf-8 -*-
"""
startup — بوابة الترخيص: أول حاجة بتحصل، وقبل أي شاشة أو اتصال بالداتابيز.

الترتيب مقصود:
1. فحص الترخيص (ملف على القرص + توقيع + تاريخ) — محلي، أجزاء من الثانية.
2. لو مش سليم: شاشة واحدة بس، ومفيش أي صفحة بتتبني، والبرنامج بيقفل.
3. لو سليم: النافذة الرئيسية بتتبني زي الأول.

مفيش شبكة ولا سيرفر في أي خطوة.
"""
import datetime
import os
import sys

import license_verify

BLOCKED_EXIT_CODE = 2


def _log_blocked(status):
    """سطر في لوج الترخيص — عشان الدعم يعرف السبب من غير ما يخمّن."""
    try:
        import app_paths

        directory = app_paths.user_data_dir()
    except Exception:
        directory = os.path.dirname(os.path.abspath(__file__))
    try:
        os.makedirs(directory, exist_ok=True)
        path = os.path.join(directory, "license.log")
        stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(
                f"[{stamp}] reason={status.reason} | "
                + " | ".join(license_verify.describe(status))
                + "\n"
            )
    except Exception:
        pass


def main(license_path=None, license_screen_module=None):
    """
    يرجّع كود الخروج: 0 لو البرنامج فتح، 2 لو الترخيص منعه.

    ``license_path`` و``license_screen_module`` بيتحطّوا في الاختبارات بس.
    """
    status = license_verify.check_license(license_path)
    if not status.ok:
        _log_blocked(status)
        screen = license_screen_module
        if screen is None:
            import license_screen as screen
        screen.show_blocking(status)
        return BLOCKED_EXIT_CODE

    from gui import FGSApp

    app = FGSApp(license_data=status.as_license_data())
    app.mainloop()
    return 0
