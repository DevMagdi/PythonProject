# -*- coding: utf-8 -*-
"""
حجم بركة الاتصالات محدود.

من غير pool_size وmax_overflow، SQLAlchemy بيستخدم 5 + 10 احتياطي، يعني كل
جلسة سيتركس كانت ممكن تحجز 15 اتصال بالسيرفر.
"""
import ast
import io
import os

import database


def test_the_pool_is_small_by_default():
    assert database.POOL_SIZE == 2
    assert database.POOL_MAX_OVERFLOW == 3


def test_the_engine_passes_the_pool_settings():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    source = io.open(os.path.join(root, "database.py"), encoding="utf-8").read()
    tree = ast.parse(source)
    call = None
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "create_engine":
            call = node
            break
    assert call is not None
    keywords = {kw.arg for kw in call.keywords}
    assert "pool_size" in keywords
    assert "max_overflow" in keywords
