# -*- coding: utf-8 -*-
"""
حراسة المكاسب السريعة في الواجهة — اختبارات ثابتة على الكود.

الشاشات دي tkinter، ومش ممكن نفتحها في بيئة الاختبار، فالاختبارات بتتحرس
القرارات اللي اتاخدت في المراجعة: ألوان التباين، اللون الواحد لكل معنى،
نصوص المستخدم، ومفيش مسار مسدود.
"""
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGES = os.path.join(ROOT, "gui", "pages")


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as handle:
        return handle.read()


def page(name):
    return read("gui", "pages", name)


def gui_files():
    for folder in ("gui", os.path.join("gui", "pages")):
        base = os.path.join(ROOT, folder)
        for name in sorted(os.listdir(base)):
            if name.endswith(".py"):
                yield os.path.join(base, name)


class TestPalette:
    def test_one_brand_green(self):
        constants = read("gui", "constants.py")
        assert 'FIB_GREEN = "#005C34"' in constants
        assert 'SECTION_GREEN = FIB_GREEN' in constants
        assert '"#00563B"' not in constants

    def test_pages_do_not_redefine_the_palette(self):
        offenders = []
        for path in gui_files():
            if not path.endswith(".py") or path.endswith("constants.py"):
                continue
            text = open(path, encoding="utf-8").read()
            for line in text.splitlines():
                if re.match(r'^\s*(FIB_GREEN|FIB_GOLD|BG_MAIN|CARD_BG|BOX_BG|TEXT_DARK|TEXT_MUTED)\s*=\s*"#', line):
                    offenders.append(f"{os.path.relpath(path, ROOT)}: {line.strip()}")
        assert not offenders, "ألوان معرّفة محلياً بدل gui.constants:\n" + "\n".join(offenders)

    def test_one_red(self):
        constants = read("gui", "constants.py")
        assert 'ERROR_RED = "#DC2626"' in constants
        assert 'COLOR_RED_ALERT = ERROR_RED' in constants
        assert "#EF4444" not in constants
        for path in gui_files():
            assert "#EF4444" not in open(path, encoding="utf-8").read(), path

    def test_gold_is_not_used_as_text(self):
        offenders = []
        for path in gui_files():
            text = open(path, encoding="utf-8").read()
            if "text_color=FIB_GOLD\n" in text or "text_color=FIB_GOLD)" in text or "text_color=FIB_GOLD," in text:
                offenders.append(os.path.relpath(path, ROOT))
            if "val_color=FIB_GOLD\n" in text or "val_color=FIB_GOLD)" in text or "val_color=FIB_GOLD," in text:
                offenders.append(os.path.relpath(path, ROOT))
        assert not offenders, "ذهبي كلون نص (تباينه 2.46):\n" + "\n".join(offenders)

    def test_footer_is_readable(self):
        main = read("gui", "main_window.py")
        assert 'text_color="#CCC"' not in main
        assert "COLOR_TEXT_FOOTER" in main

    def test_selected_row_is_not_white_on_gold(self):
        main = read("gui", "main_window.py")
        assert "background=[('selected', FIB_GOLD)]" not in main
        assert "background=[('selected', FIB_GREEN)]" in main


class TestUserFacingCopy:
    def test_no_developer_message_for_a_missing_connection(self):
        offenders = []
        for path in gui_files():
            text = open(path, encoding="utf-8").read()
            if "لم يتم العثور على دالة الاتصال" in text:
                offenders.append(os.path.relpath(path, ROOT))
        assert not offenders, offenders
        assert "DB_UNAVAILABLE_MESSAGE" in read("gui", "constants.py")

    def test_licence_card_speaks_arabic(self):
        main = read("gui", "main_window.py")
        assert "ACTIVE LICENSE" not in main
        assert "INACTIVE / DEMO" not in main

    def test_no_config_label_in_english(self):
        main = read("gui", "main_window.py")
        assert "CONFIG: SHARED" not in main
        assert "CONFIG: LOCAL FALLBACK" not in main

    def test_settings_screen_copy_is_arabic(self):
        config = page("config_page.py")
        for english in ("System Configuration", "Server Host Address", "Database Name",
                        "Save Settings", "Test Connection"):
            assert english not in config, english

    def test_dashboard_copy_is_arabic(self):
        dashboard = page("dashboard.py")
        for english in ("System Overview", "Live Monitor", "History Log", "START PROCESS"):
            assert english not in dashboard, english

    def test_no_hidden_diacritic_in_column_names(self):
        assert "ِAdded Rows" not in page("dashboard.py")

    def test_column_codes_are_not_in_user_labels(self):
        for text in ("الرصيد القائم (PBAL)", "المبلغ (PAMTM)", "كود العملة (PCUR)",
                     "كود الحساب (PGL)", "إجمالي المتأخرات (IAMT21)", "كود الإلغاء (IEE)"):
            for path in gui_files():
                assert text not in open(path, encoding="utf-8").read(), (text, path)

    def test_instruction_status_is_labelled(self):
        instructions = page("instructions.py")
        assert 'status_text = "1"' not in instructions
        assert "الحالة: 1" in instructions


class TestNoDeadEnds:
    def test_start_process_does_not_open_a_screen_that_is_not_in_the_build(self):
        main = read("gui", "main_window.py")
        block = main.split("def start_process", 1)[1].split("def run_engine", 1)[0]
        assert 'show_page("config_page")' not in block
        assert "مسار ملفات الاستيراد مش متظبط" in block

    def test_dead_search_box_is_bound(self):
        nuwairy = page("nuwairy.py")
        assert "self.ent_search.bind(" in nuwairy
        assert "def _apply_sheet_filter" in nuwairy

    def test_search_button_keeps_its_label(self):
        nuwairy = page("nuwairy.py")
        assert "SEARCH_BUTTON_TEXT" in nuwairy
        assert 'configure(text="بحث", state="normal")' not in nuwairy

    def test_statement_count_is_on_screen(self):
        # السطر اللي تحت الجدول: إجماليات الكشف كامل + «معروض X من Y» وقت الفلترة
        nuwairy = page("nuwairy.py")
        assert "lbl_statement_summary" in nuwairy
        assert "حركة مطابقة" in nuwairy
        assert "معروض" in nuwairy

    def test_customer_search_says_when_the_list_is_capped(self):
        customer = page("customer.py")
        assert "معروض أول 50 نتيجة" in customer
