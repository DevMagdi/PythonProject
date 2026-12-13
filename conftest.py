# -*- coding: utf-8 -*-
"""يضيف جذر المشروع لمسار الاستيراد عشان الاختبارات تلاقي الوحدات."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pytest

import audit_log


@pytest.fixture(autouse=True)
def _shared_mask_key(tmp_path):
    """
    مفتاح التقنيع موجود زي الإنتاج.

    الاختبارات بتشتغل بمفتاح مشترك مؤقت، فالسلوك اللي بتختبره هو سلوك التثبيت
    الحقيقي (بصمة HMAC) مش حالة "مفيش مفتاح".
    """
    share = tmp_path / "conftest_share"
    share.mkdir(exist_ok=True)
    key_path = str(share / "mask_key.bin")
    with open(key_path, "wb") as handle:
        handle.write(b"test-key-" + b"k" * 24)
    audit_log.reset_mask_key_cache(key_path)
    yield
    audit_log.reset_mask_key_cache(None)
