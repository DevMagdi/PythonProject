# -*- coding: utf-8 -*-
"""
مفيش سقف صامت في أي شاشة.

السقف الصامت هو نفس عيب `TOP 5000` اللي بدأنا بيه: العميل بياخد أرقام ناقصة
وهو فاكرها كلها. كل شاشة بتسقّف لازم تقول للمستخدم، بطريقة من الاتنين:
- شاشة على الجدول المشترك: بتبعت علامة «فيه أكتر» لسطر العدد في الجدول
- شاشة من غير جدول: بتبعت `notice=` للغلاف، وهو بيحط سطر «معروض أول N»
"""
import glob
import io
import os

import gui.query_cap as cap

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TABLE_SCREENS = {
    "returned_cheques", "stopped_cheques", "rejected_cheques",
    "cancelled_certs", "mandates", "instructions", "cheques_and_promissory",
    "securities_movement",
}
# شاشة «تسجيل شركات الأوراق المالية» خرجت من القايمة دي مع إعادة بنائها: مابقاش
# فيها جدول نتايج ولا قراءة مسقّفة — بقت زرارين وفورم، وقراءة سجلات شركة واحدة
# بكودها (صفوف الشركة نفسها، مش حركة ملايين).


def _sources():
    for path in sorted(glob.glob(os.path.join(ROOT, "gui", "pages", "*.py"))):
        with io.open(path, encoding="utf-8") as handle:
            yield os.path.basename(path)[:-3], handle.read()


def test_no_screen_caps_without_telling_the_user():
    silent = []
    for name, source in _sources():
        if "query_cap.read_sql(" not in source:
            continue
        if name in TABLE_SCREENS:
            if "LAST_RESULT_MORE" in source or "_rows_more" in source:
                continue
            silent.append(name)
            continue
        if "notice=" in source:
            continue
        silent.append(name)
    assert not silent, "شاشات بتسقّف من غير ما تقول: " + ", ".join(silent)


def test_every_read_outside_the_table_screens_announces():
    missing = []
    for name, source in _sources():
        if name in TABLE_SCREENS:
            continue
        reads = source.count("query_cap.read_sql(")
        notices = source.count("notice=")
        if reads and notices < reads:
            missing.append(f"{name} ({reads} reads, {notices} notices)")
    assert not missing, "قراءات من غير إعلان: " + ", ".join(missing)


def test_the_table_screens_still_pass_the_more_flag():
    missing = []
    for name in sorted(TABLE_SCREENS):
        source = dict(_sources())[name]
        if 'query_cap.LAST_RESULT_MORE["more"]' not in source and "_rows_more" not in source:
            missing.append(name)
    assert not missing, "شاشات جدول مابتبعتش علامة «فيه أكتر»: " + ", ".join(missing)


def test_no_screen_still_reads_from_pandas_directly():
    offenders = [name for name, source in _sources() if "pd.read_sql(" in source]
    assert offenders == ["returned_cheques"], f"قراءات مباشرة من pandas: {offenders}"


def test_the_notice_line_says_it_out_loud():
    assert "أكتر" in cap.count_line(5000, more=True)
    assert cap.count_line(5000, more=True) != cap.count_line(5000)
