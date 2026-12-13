"""Tests that only end-user pages can be opened in this build."""
import ast
from pathlib import Path


def test_internal_pages_are_not_registered_or_imported():
    source = Path(__file__).parents[1] / "gui" / "pages" / "__init__.py"
    module = ast.parse(source.read_text(encoding="utf-8"))
    registry = next(node for node in module.body if isinstance(node, ast.Assign)
                    and any(isinstance(target, ast.Name) and target.id == "PAGE_REGISTRY"
                            for target in node.targets))
    page_keys = {key.value for key in registry.value.keys}
    assert {"dashboard", "config_page", "reports"}.isdisjoint(page_keys)


def test_opening_unregistered_page_is_rejected_before_factory():
    source = Path(__file__).parents[1] / "gui" / "main_window.py"
    module = ast.parse(source.read_text(encoding="utf-8"))
    cls = next(node for node in module.body if isinstance(node, ast.ClassDef) and node.name == "MainWindow")
    show_page = next(node for node in cls.body if isinstance(node, ast.FunctionDef) and node.name == "show_page")
    guard = next(node for node in show_page.body if isinstance(node, ast.If))
    condition = ast.unparse(guard.test)
    assert condition == "name not in PAGE_REGISTRY"
    assert any(isinstance(node, ast.Return) for node in guard.body)
