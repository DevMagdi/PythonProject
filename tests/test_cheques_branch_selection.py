# -*- coding: utf-8 -*-
"""اختيار الفرع في شاشة الشيكات يتبع السلوك المشترك دون override."""
import ast
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = os.path.join(ROOT, "gui", "pages", "cheques_and_promissory.py")
BASE = os.path.join(ROOT, "gui", "base_inquiry_page.py")


def _source(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _class_methods(source, class_name):
    module = ast.parse(source)
    klass = next(node for node in module.body
                 if isinstance(node, ast.ClassDef) and node.name == class_name)
    return {node.name for node in klass.body if isinstance(node, ast.FunctionDef)}


def test_cheques_inherits_branch_loading_and_validation_without_overrides():
    source = _source(PAGE)
    methods = _class_methods(source, "ChequesAndPromissoryPage")
    assert "BaseInquiryPage" in next(
        node for node in ast.parse(source).body
        if isinstance(node, ast.ClassDef) and node.name == "ChequesAndPromissoryPage"
    ).bases[0].id
    assert not {"_schedule_branch_load", "selected_branch", "require_branch"} & methods


def test_search_uses_the_base_branch_requirement():
    source = _source(PAGE)
    module = ast.parse(source)
    klass = next(node for node in module.body
                 if isinstance(node, ast.ClassDef) and node.name == "ChequesAndPromissoryPage")
    on_search = next(node for node in klass.body
                     if isinstance(node, ast.FunctionDef) and node.name == "on_search")
    assert "self.require_branch()" in ast.unparse(on_search)


def test_base_loader_keeps_the_shared_first_branch_default():
    base = _source(BASE)
    assert "self.branch_combo.set(branches[0])" in base


def test_base_branch_validation_remains_the_only_validation_path():
    base = _source(BASE)
    assert "def require_branch(self)" in base
    assert "برجاء اختيار فرع صحيح" in base
    page = _source(PAGE)
    assert "def require_branch(self)" not in page


def test_no_screen_specific_branch_prompt_or_duplicate_helper_is_present():
    page = _source(PAGE)
    assert "BRANCH_PROMPT" not in page
    assert "build_branch_options" not in page
    assert "branch_options" not in page
