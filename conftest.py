# -*- coding: utf-8 -*-
"""يضيف جذر المشروع لمسار الاستيراد عشان الاختبارات تلاقي الوحدات."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
