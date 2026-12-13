# -*- coding: utf-8 -*-
"""
نتيجة فاضية بتتعرض كحالة محايدة، مش كخطأ أحمر.

عميل ماعندوش فواتير أو إجازات سابقة أو استحقاقات كان بيشوف
«❌ حدث خطأ: لم يتم العثور على بيانات...» بالأحمر، وده بيقرأ عند موظف البنك
كإن النظام واقع. تلات شاشات كانت كده، وعشر شاشات بتعرض الحالة المحايدة.
"""
import ast
import io
import os

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCREENS = {
    "medical_bills_movement": "self.bills_results_scroll",
    "previous_leaves_inquiry": "self.leave_results_frame",
    "entitlements_basic_data": "self.basic_data_results_frame",
}


def _tree(name):
    with io.open(os.path.join(ROOT, "gui", "pages", name + ".py"), encoding="utf-8") as handle:
        return ast.parse(handle.read())


@pytest.mark.parametrize("screen", sorted(SCREENS))
def test_an_empty_result_is_not_passed_as_an_error(screen):
    source = io.open(os.path.join(ROOT, "gui", "pages", screen + ".py"), encoding="utf-8").read()
    assert 'error="لم يتم العثور' not in source, "النتيجة الفاضية لسه بتتبعت كخطأ"
    assert 'empty="لم يتم العثور' in source, "النتيجة الفاضية لازم تتبعت كحالة فاضية"


@pytest.mark.parametrize("screen", sorted(SCREENS))
def test_the_render_function_has_an_empty_state(screen):
    tree = _tree(screen)
    render = next((n for n in ast.walk(tree)
                   if isinstance(n, ast.FunctionDef) and n.name == "update_results_ui"), None)
    assert render is not None
    params = [a.arg for a in render.args.args]
    assert "empty" in params, "الدالة مالهاش باراميتر empty"

    body = ast.unparse(render)
    assert "if empty:" in body, "مفيش مسار للحالة الفاضية"
    # الحالة الفاضية بتترسم باللون المحايد، مش بأحمر الخطأ
    empty_block = body.split("if empty:")[1].split("if not emp")[0]
    assert "TEXT_MUTED" in empty_block
    assert "ERROR_RED" not in empty_block


@pytest.mark.parametrize("screen", sorted(SCREENS))
def test_a_real_error_is_still_red(screen):
    """الإصلاح مش المفروض يخفف الأخطاء الحقيقية."""
    body = ast.unparse(next(n for n in ast.walk(_tree(screen))
                            if isinstance(n, ast.FunctionDef) and n.name == "update_results_ui"))
    error_block = body.split("if error:")[1].split("if empty:")[0]
    assert "ERROR_RED" in error_block
