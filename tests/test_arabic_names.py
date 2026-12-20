# -*- coding: utf-8 -*-
"""
اختبارات قاعدة الأسماء العربية المشتركة (arabic_names).

القاعدة القديمة كانت بتدوّر على «ال» وتفصل قبلها، فكانت بتقسّم «جلالسعد»
«جل» + «السعد» — الحروف بتتنقل بين الكلمتين. الاختبارات هنا بتثبّت:

1. اللام-ألف في أول الاسم مش بتتكسر (جلال/بلال/هلال/طلال/كمال/جمال).
2. الاسم الملزوق بالكامل بيتقسم صح.
3. الاسم السليم ما بيتغيرش، والاسم اللي مش في القاموس بيفضل زي ما هو.
4. مفيش حرف بيتحرك: نفس الحروف بنفس الترتيب، المسافات بس هي اللي بتتزود.
"""
import pathlib
import re

import pytest

import arabic_names


ROOT = pathlib.Path(__file__).resolve().parent.parent

# الحالة اللي المستخدم شافها: عميل 888 في الجيزة
STORED_888 = "جلالسعد حسن شعبان"
CORRECT_888 = "جلال سعد حسن شعبان"

# أسماء فيها لام-ألف في أول الاسم — دي اللي القاعدة القديمة كانت بتكسرها
LAM_ALEF = [
    ("جلالسعد", "جلال سعد"),
    ("بلالسعد", "بلال سعد"),
    ("هلالسعد", "هلال سعد"),
    ("طلالسعد", "طلال سعد"),
    ("نوالسعد", "نوال سعد"),
    ("ابتهالسعد", "ابتهال سعد"),
    ("كمالالسيد", "كمال السيد"),
    ("جمالعبدالرحمن", "جمال عبد الرحمن"),
]

# أسماء ملزوقة بالكامل، ومنها 4 و5 أجزاء
GLUED = [
    ("جلالسعدحسنشعبان", "جلال سعد حسن شعبان"),
    ("سعدحسنشعبان", "سعد حسن شعبان"),
    ("حسنشعبان", "حسن شعبان"),
    ("محمداحمدعليسليمان", "محمد احمد علي سليمان"),
    ("السيدمحمدعلي", "السيد محمد علي"),
    ("محمدبنعلي", "محمد بن علي"),
    ("شمسالدينمحمد", "شمس الدين محمد"),
    ("منهاللهسعد", "منه الله سعد"),
]

# أسماء مركبة بسوابق ونهايات
COMPOUNDS = [
    ("محمدعبدالله", "محمد عبد الله"),
    ("عبدالرحمنمحمد", "عبد الرحمن محمد"),
    ("ابوبكرالسيد", "ابو بكر السيد"),
    ("أبوبكرالسيد", "أبو بكر السيد"),
    ("محمودعبدالعال", "محمود عبد العال"),
    ("سوميهعبدالستارالسيد", "سوميه عبد الستار السيد"),
]

# «ال» جوّه الاسم — أسماء عائلات وأسماء أولى، مش أداة تعريف
INSIDE_AL = [
    ("احمدالسيد", "احمد السيد"),
    ("احمدالشريف", "احمد الشريف"),
    ("محمدالحسيني", "محمد الحسيني"),
    ("سعيدالمرسي", "سعيد المرسي"),
    ("فاطمهالزهراء", "فاطمه الزهراء"),
]

# أسماء سليمة بالفعل — ما يصحّ تتغيرش
ALREADY_FINE = [
    "محمد",
    "محمد عبد الله",
    "جلال سعد حسن شعبان",
    "جلال السعد حسن شعبان",
    "عبد الرحمن محمد السيد",
    "ابو بكر سالم",
    "السيد محمد علي حسن شعبان",
    "سوميه عبد الستار السيد",
]

# كلمات مش في القاموس: بتفضل زي ما هي، مفيش تخمين
UNKNOWN = ["غيرمعروف", "اسم غريب جدا", "حسنين", "علياء", "حسناء", "محمودية"]


@pytest.mark.parametrize("raw,expected", LAM_ALEF + GLUED + COMPOUNDS + INSIDE_AL)
def test_glued_names_are_split_at_the_right_boundary(raw, expected):
    assert arabic_names.fix_arabic_name(raw) == expected


@pytest.mark.parametrize("raw", ALREADY_FINE + UNKNOWN)
def test_a_name_that_is_already_right_is_left_alone(raw):
    assert arabic_names.fix_arabic_name(raw) == raw


def test_the_888_name_from_the_branch_table():
    """اللي في الداتابيز (ملزوق) والصح — الاتنين لازم يطلعوا نفس الاسم."""
    assert arabic_names.fix_arabic_name(STORED_888) == CORRECT_888
    assert arabic_names.fix_arabic_name("جلالسعدحسنشعبان") == CORRECT_888


def test_the_lam_alef_is_never_treated_as_the_article():
    """
    «جلال» مش «جل» + «ال». القاعدة القديمة كانت بتطلّع «جل السعد حسن شعبان».
    """
    result = arabic_names.fix_arabic_name(STORED_888)
    assert result != "جل السعد حسن شعبان"
    assert result.split()[0] == "جلال"


@pytest.mark.parametrize("raw", [r for r, _ in LAM_ALEF + GLUED + COMPOUNDS + INSIDE_AL] + ALREADY_FINE)
def test_no_letter_moves_or_disappears(raw):
    """
    نفس الحروف بنفس الترتيب — المسافات بس هي اللي بتتغير.

    ده اللي يمنع أي «قلب» أو إعادة ترتيب: أي حرف بيتحرك معناه إن فيه bug.
    """
    result = arabic_names.fix_arabic_name(raw)
    assert result.replace(" ", "") == raw.replace(" ", "")


@pytest.mark.parametrize("raw", [r for r, _ in LAM_ALEF + GLUED + COMPOUNDS + INSIDE_AL])
def test_applying_it_twice_gives_the_same_answer(raw):
    once = arabic_names.fix_arabic_name(raw)
    assert arabic_names.fix_arabic_name(once) == once


@pytest.mark.parametrize("empty", ["", "   ", None])
def test_no_name_at_all(empty):
    assert arabic_names.fix_arabic_name(empty) == arabic_names.UNKNOWN_NAME


def test_nan_is_not_a_name():
    nan = float("nan")
    assert arabic_names.fix_arabic_name(nan) == arabic_names.UNKNOWN_NAME


def test_the_caller_can_choose_the_placeholder():
    """شاشة البحث عن عميل بتستخدم «—» مش «غير مسجل»."""
    assert arabic_names.fix_arabic_name("", unknown="—") == "—"


def test_a_leading_number_is_dropped_like_before():
    assert arabic_names.fix_arabic_name("123حسن") == "حسن"


def test_it_is_fast_on_a_list_of_names():
    """
    الأسماء بتترسم في قوائم: نفس الاسم بيتكرر، والقاعدة متخزنة بالاسم.
    3000 اسم (100 اسم مختلف × 30) لازم يخلصوا في جزء من الثانية.
    """
    import time

    sample = [raw for raw, _ in LAM_ALEF + GLUED + COMPOUNDS + INSIDE_AL] + ALREADY_FINE + UNKNOWN
    started = time.perf_counter()
    for _ in range(30):
        for raw in sample:
            arabic_names.fix_arabic_name(raw)
    elapsed = time.perf_counter() - started
    assert elapsed < 1.0, f"بطيء: {elapsed:.2f}s لـ{len(sample) * 30} اسم"


# =========================================================
# نسخة واحدة لكل الشاشات
# =========================================================
def _read(relative):
    return (ROOT / relative).read_text(encoding="utf-8")


def test_every_screen_uses_the_shared_implementation():
    assert "arabic_names.fix_arabic_name" in _read("gui/base_inquiry_page.py")
    assert "arabic_names.fix_arabic_name" in _read("gui/pages/customer.py")


def test_the_duplicate_copy_is_gone_from_cancelled_certs():
    source = _read("gui/pages/cancelled_certs.py")
    assert "def fix_arabic_name" not in source          # مفيش نسخة تانية
    assert "self.fix_arabic_name(row['CNAME'])" in source  # بيستخدم المشتركة


def test_the_broken_article_rule_is_not_written_anywhere_else():
    """
    القاعدة اللي كانت بتكسر اللام-ألف: فصل «ال» من غير أي شرط.
    ممنوع ترجع تاني في أي شاشة.
    """
    pattern = re.compile(r"\(\?:ب\|ك\|ف\|و\)\?ال")
    offenders = []
    for path in ROOT.rglob("*.py"):
        if "tests" in path.parts or path.name == "arabic_names.py":
            continue
        if pattern.search(path.read_text(encoding="utf-8")):
            offenders.append(str(path.relative_to(ROOT)))
    assert offenders == []
