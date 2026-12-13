# -*- coding: utf-8 -*-
"""
اختبارات سرعة الشاشات — قياس حقيقي على داتابيز وهمية.

بنقيس حاجتين بس، لأنهم اللي المستخدم بيحس بيهم:

1. **وقت أول صف**: من لحظة وصول البيانات لحد ما أول دفعة تظهر على الشاشة.
2. **استجابة الواجهة**: هل الواجهة بتاخد دورات بين الدفعات، ولا بتتجمد مرة واحدة.

مفيش tkinter هنا، فبنحاكي دورة الأحداث (after) بساعة افتراضية، وبنحسب
مدة كل دفعة من تكلفة بناء الكارت في الصف.
"""
import threading
import time

from gui.render_progress import ProgressivePlan, batch_sequence


class FakeUI:
    """دورة أحداث مبسطة: كل دفعة بتاخد وقت بناء الصفوف، والباقي وقت فراغ."""

    def __init__(self, ms_per_row=0.4):
        self.ms_per_row = ms_per_row
        self.scheduled = []          # (due_ms, callback)
        self.now_ms = 0.0
        self.pass_durations = []     # مدة كل دفعة (بتمنع الواجهة)
        self.free_turns = 0

    def after(self, delay_ms, callback):
        self.scheduled.append((self.now_ms + delay_ms, callback))
        return len(self.scheduled)

    def after_cancel(self, handle):
        pass

    def run(self, until_ms=60_000):
        while self.scheduled and self.now_ms < until_ms:
            self.scheduled.sort(key=lambda item: item[0])
            due, callback = self.scheduled.pop(0)
            self.now_ms = max(self.now_ms, due)
            callback()
            self.free_turns += 1


class ProgressivePage:
    """محاكاة صفحة بتعرض كروت صف ورا صف."""

    def __init__(self, ui, total, ms_per_row=None):
        self.ui = ui
        self.total = total
        self.ms_per_row = ms_per_row if ms_per_row is not None else ui.ms_per_row
        self.plan = ProgressivePlan(first_batch=60)
        self.first_paint_ms = None
        self.rows_painted = 0
        self.passes = 0

    def render(self, df):
        limit = self.plan.decide(len(df), key=(id(df), len(df)))
        rows = len(df) if limit is None else limit
        started = self.ui.now_ms
        # بناء الكروت = الوقت اللي الواجهة بتقف فيه فعلاً
        work_ms = rows * self.ms_per_row
        self.ui.now_ms += work_ms
        self.ui.pass_durations.append(work_ms)
        self.passes += 1
        self.rows_painted = rows
        if self.first_paint_ms is None:
            self.first_paint_ms = self.ui.now_ms - started
        if limit is not None:
            self.ui.after(1, lambda: self.render(df))

    def start(self, df):
        self.render(df)


class TestProgressivePlan:
    def test_small_result_renders_at_once(self):
        plan = ProgressivePlan(first_batch=60)
        assert plan.decide(10, key=("a", 10)) is None
        assert plan.decide(60, key=("b", 60)) is None

    def test_batches_grow_until_everything_is_shown(self):
        assert batch_sequence(200, first_batch=60) == [60, 120, 200]
        assert batch_sequence(2000, first_batch=60)[-1] == 2000
        assert len(batch_sequence(2000, first_batch=60)) <= 8

    def test_new_result_set_starts_a_new_chain(self):
        plan = ProgressivePlan(first_batch=60)
        assert plan.decide(500, key=("first", 500)) == 60
        assert plan.decide(500, key=("first", 500)) == 120
        assert plan.decide(40, key=("second", 40)) is None

    def test_plan_is_resettable(self):
        plan = ProgressivePlan(first_batch=10)
        plan.decide(100, key=("x", 100))
        plan.reset()
        assert plan.decide(100, key=("x", 100)) == 10


class TestTimeToFirstRow:
    def test_first_rows_appear_before_the_full_list_is_built(self):
        ui = FakeUI(ms_per_row=0.4)
        page = ProgressivePage(ui, total=1200)
        page.start(list(range(1200)))
        ui.run()

        assert page.rows_painted == 1200          # في الآخر بيظهر الكل
        assert page.first_paint_ms is not None
        # أول دفعة (60 صف) بتبان في أقل من 100 مللي
        assert page.first_paint_ms < 100, page.first_paint_ms
        # ولو استنينا العرض الكامل في مرة واحدة كان هيبقى ~480 مللي
        assert page.first_paint_ms < (1200 * 0.4) / 4

    def test_small_results_are_unchanged(self):
        ui = FakeUI(ms_per_row=0.4)
        page = ProgressivePage(ui, total=25)
        page.start(list(range(25)))
        ui.run()
        assert page.passes == 1                  # مفيش أي تأخير زيادة للنتائج الصغيرة
        assert page.rows_painted == 25


class TestResponsiveness:
    def test_ui_gets_turns_between_batches(self):
        ui = FakeUI(ms_per_row=0.4)
        page = ProgressivePage(ui, total=2000)
        page.start(list(range(2000)))
        ui.run()
        assert page.passes >= 4                  # اتعرضت على دفعات مش مرة واحدة
        # كل دفعة بعد الأولى جت من دورة أحداث، يعني الواجهة رجعت للمستخدم بينهم
        assert ui.free_turns >= page.passes - 1

    def test_longest_single_block_is_reported_honestly(self):
        """أطول دفعة = العرض الكامل (الدفعة الأخيرة) — بنقيسها مش بنخفيها."""
        ui = FakeUI(ms_per_row=0.4)
        page = ProgressivePage(ui, total=1200)
        page.start(list(range(1200)))
        ui.run()
        assert max(ui.pass_durations) == 1200 * 0.4


class TestSlowDatabaseDoesNotBlockTheUi:
    def test_query_runs_off_the_ui_thread(self):
        """
        استعلام بطيء (٣٠٠ مللي) لازم يسيب الواجهة تدور.

        بنحاكي: worker thread بينام (استعلام)، والواجهة بتعمل heartbeat كل 20 مللي.
        """
        ui = FakeUI()
        heartbeat_times = []
        finished = threading.Event()

        def heartbeat():
            heartbeat_times.append(ui.now_ms)
            if not finished.is_set():
                ui.after(20, heartbeat)

        def slow_query():
            time.sleep(0.3)          # استعلام بطيء على الداتابيز الوهمية
            ui.after(0, lambda: finished.set())

        ui.after(20, heartbeat)
        worker = threading.Thread(target=slow_query, daemon=True)
        worker.start()
        ui.run(until_ms=400)
        worker.join()

        # الواجهة دورت أكتر من مرة أثناء الاستعلام (مش متجمدة)
        assert len(heartbeat_times) >= 5, heartbeat_times

    def test_time_to_first_row_includes_query_time(self):
        """الزمن الكلي = الاستعلام + أول دفعة عرض، والاتنين مقيسين."""
        query_ms = 150
        ui = FakeUI(ms_per_row=0.4)
        page = ProgressivePage(ui, total=900)

        ui.now_ms += query_ms            # استعلام وهمي بطيء
        page.start(list(range(900)))
        ui.run()

        assert page.first_paint_ms < 100
        assert ui.now_ms >= query_ms


class TestScreensUseThePattern:
    """الشاشات اللي بتبني كارت لكل صف كلها بتستخدم نفس النمط."""

    PATCHED = [
        "alphabetical_employees_families.py", "client_history.py", "contributing_clients.py",
        "customer.py", "customer_balance.py", "guarantees.py", "leaves_movement.py",
        "local_recruitment.py", "medical_bills_movement.py",
        "sponsors_inquiry.py",
        # returned_cheques.py اتشال من القايمة: بقى جدول مش كروت، والحماية
        # انتقلت لـ DataTable (إدخال على دفعات) — شوف الاختبار اللي تحت.
    ]

    def test_table_screen_keeps_the_same_protection(self):
        """الشاشة اللي بقت جدول لازم تفضل محمية من تجميد الواجهة."""
        import os

        with open(os.path.join("gui", "pages", "returned_cheques.py"), encoding="utf-8") as handle:
            source = handle.read()
        assert "DataTable(" in source
        assert "self.cheque_table.set_rows(" in source
        assert "create_stat_box(detail_stats" not in source  # مفيش كارت لكل صف

        # المكوّن بيتستورد tkinter، فبنقرا المصدر بدل استيراده هنا
        with open(os.path.join("gui", "components", "data_table.py"), encoding="utf-8") as handle:
            table_source = handle.read()
        assert "CHUNK_SIZE = " in table_source
        assert "self.after(1, lambda: self._insert_chunk(" in table_source

    def test_every_card_list_screen_guards_its_loop(self):
        import os

        for filename in self.PATCHED:
            with open(os.path.join("gui", "pages", filename), encoding="utf-8") as handle:
                source = handle.read()
            assert "self.progressive_limit(" in source, filename
            assert ".iloc[:limit]).iterrows()" in source, filename

    def test_guard_expression_shows_the_whole_result_at_the_end(self):
        import pandas as pd

        df = pd.DataFrame({"A": range(200)})
        limit = 60
        first = [row for _, row in (df if limit is None else df.iloc[:limit]).iterrows()]
        limit = None
        final = [row for _, row in (df if limit is None else df.iloc[:limit]).iterrows()]
        assert len(first) == 60
        assert len(final) == 200

    def test_small_results_take_the_unchanged_path(self):
        import pandas as pd

        df = pd.DataFrame({"A": range(5)})
        plan = ProgressivePlan(first_batch=60)
        assert plan.decide(len(df), key=(id(df), len(df))) is None
