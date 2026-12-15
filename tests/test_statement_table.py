# -*- coding: utf-8 -*-
"""
حساب أعمدة جدول الكشف: توزيع العروض على المساحة الفعلية، والقص بـ«…».

الباج اللي بيتحرَس: عروض الأعمدة كانت قايمة ثابتة مجموعها 1860px، والمساحة
الحقيقية عند المستخدم حوالي 970px، فالسكرول الأفقي كان مضمون وكل عمود مضغوط.
"""
from gui import statement_table


def _fake_measure(char_width=7):
    """قياس نص مزيّف: كل حرف بعرض ثابت — عشان الدوال تتختبر من غير Tk."""
    return lambda text: len(str(text)) * char_width


def test_widths_fill_the_available_space_exactly():
    layout = statement_table.widths_for(972)
    assert layout.fits is True
    assert sum(layout.widths) == 972
    assert len(layout.widths) == len(statement_table.COLUMNS)


def test_the_description_column_gets_the_most_room():
    layout = statement_table.widths_for(972)
    assert layout.widths[1] == max(layout.widths), layout.widths


def test_nothing_is_narrower_than_its_minimum():
    layout = statement_table.widths_for(972)
    for width, column in zip(layout.widths, statement_table.COLUMNS):
        assert width >= column.minimum, (column.title, width)


def test_a_narrow_window_reports_that_it_does_not_fit_instead_of_squeezing():
    """تحت الحد الأدنى بنقول الحقيقة: السكرول الأفقي مطلوب، مفيش ضغط للنص."""
    layout = statement_table.widths_for(statement_table.MIN_TOTAL - 50)
    assert layout.fits is False
    assert layout.widths == [column.minimum for column in statement_table.COLUMNS]


def test_a_wider_window_gives_the_extra_to_the_description():
    narrow = statement_table.widths_for(972).widths
    wide = statement_table.widths_for(1400).widths
    assert wide[1] > narrow[1]
    assert sum(wide) == 1400


def test_short_text_is_left_alone():
    assert statement_table.ellipsize("شيك", 200, _fake_measure()) == "شيك"


def test_long_text_is_cut_with_an_ellipsis_and_never_exceeds_the_width():
    measure = _fake_measure()
    text = "شيك / 7/1 قسط 7 برسم التحصيل من فرع مدينة نصر"
    cut = statement_table.ellipsize(text, 100, measure)
    assert cut.endswith("…")
    assert len(cut) < len(text)
    assert measure(cut) <= 100


def test_display_rows_shorten_the_copy_and_leave_the_original_alone():
    rows = [["2016-08-25", "شيك / 7/1 قسط 7 برسم التحصيل من فرع مدينة نصر", "", "1.00", "2.00",
             "خصم", "حساب رئيسي 1", "فرعي 1", "100001", "7", "شيك"]]
    widths = statement_table.widths_for(972).widths
    display = statement_table.display_rows(rows, widths, _fake_measure())
    assert display[0][1].endswith("…")
    assert rows[0][1] == "شيك / 7/1 قسط 7 برسم التحصيل من فرع مدينة نصر"   # الأصل زي ما هو
    assert display[0][4] == "2.00"                                        # الأرقام ماتلمستش


def test_numbers_and_dates_are_not_ellipsized():
    rows = [["2016-08-25", "بيان", "57,348.50", "1,250.75", "113,480.00", "خصم",
             "حساب رئيسي 1", "فرعي 1", "100001", "7", "شيك"]]
    widths = statement_table.widths_for(972).widths
    display = statement_table.display_rows(rows, widths, _fake_measure(char_width=1))
    assert display[0] == rows[0]


def test_every_header_title_fits_in_one_line_inside_its_column():
    """
    عنوان العمود حد أدنى زي الأرقام بالظبط.

    «الحساب الرئيسي» و«نوع المستند» أوسع من العمود، ولما العمود يضيق عنهم
    بيتلف على سطرين — وعلى بعض الأنظمة السطر التاني بيضيع والموظف بيشوف
    «الحساب» بس. الاختبار بيقيس بخط الرأس وبيتأكد إن كل عنوان داخل عموده.
    """
    def header_measure(text):
        return len(text) * 9

    minimums = statement_table.measured_minimums(
        _fake_measure(), header_measure=header_measure
    )
    for index, column in enumerate(statement_table.COLUMNS):
        assert minimums[index] >= header_measure(column.title), column.title


def test_header_minimums_are_used_when_the_space_allows():
    def header_measure(text):
        return len(text) * 9

    minimums = statement_table.measured_minimums(
        _fake_measure(), header_measure=header_measure
    )
    layout = statement_table.widths_for(sum(minimums) + 400, minimums)
    assert layout.fits
    for index, column in enumerate(statement_table.COLUMNS):
        assert layout.widths[index] >= header_measure(column.title), column.title


def test_wide_cell_values_widen_the_column_so_nothing_is_ellipsized():
    """أوسع قيمة فعلية في الكشف بتوسّع عمودها، والسقف بيمنع عمود ياكل الشاشة."""
    rows = [["2024-12-27", "صرف شيك رقم 905585", "", "3,969.64", "3,969.64",
             "إيداع نقدي", "جاري", "0", "14", "01", "شيك"]]
    base = statement_table.widths_for(972).widths
    measure = _fake_measure(char_width=14)
    widened = statement_table.content_minimums(rows, measure, base)
    assert widened[1] > base[1]
    assert widened[1] <= 260
