# -*- coding: utf-8 -*-
"""
أرشفة الملفات بعد المعالجة (نقلها لفولدر ``Processed``).

الخيار ``archive_processed`` مقفول افتراضياً، ولازم لما يكون مقفول مفيش أي فرق
في السلوك: مفيش نقل، مفيش تخطي، وفولدرات فرعية زي ``Processed`` بتتقرا زي الأول.
لما يكون مفتوح: الملف اللي بينجح بيتنقل، وفولدر الأرشيف مبيتقراش، والنسخة
المطابقة لملف اتعالج قبل كده بتتخطى — بس لو المحتوى نفسه (sha256)، مش بالاسم.
"""
import os
import shutil

import pytest

from etl import ETLOrchestrator
from tests.fake_target import FakeTarget

HEADER = "CBR,CNO,CCER,CDAT1,CAMT,CNAME,CDAT10"
ROW_A = "1,000123,55,2024-01-31,100.50,أحمد محمد,"
ROW_B = "2,000124,56,2024-02-01,200.00,محمد علي,2024-03-01"
ROW_C = "3,000125,57,2024-03-01,300.00,سامي فؤاد,2024-04-01"


def write_csv(folder, name, lines):
    path = os.path.join(str(folder), name)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")
    return path


def make_orchestrator(folder, target, archive_processed=False, logs=None):
    messages = logs if logs is not None else []
    orch = ETLOrchestrator(
        "server", "db", None, None, str(folder),
        lambda msg, level="INFO": messages.append(msg),
        target=target, archive_processed=archive_processed,
    )
    return orch, messages


@pytest.fixture(autouse=True)
def _chdir_tmp(tmp_path, monkeypatch):
    """الـ ETL بيكتب لوج في مجلد العمل — نخليه في مجلد مؤقت."""
    workdir = tmp_path / "workdir"
    workdir.mkdir()
    monkeypatch.chdir(workdir)


class TestFlagOff:
    """الافتراضي: مفيش أي تغيير في السلوك."""

    def test_the_flag_is_off_by_default(self, tmp_path):
        folder = tmp_path / "Data"
        folder.mkdir()
        orch, _ = make_orchestrator(folder, FakeTarget())
        assert orch.archive_processed is False

    def test_the_file_stays_in_the_inbox(self, tmp_path):
        folder = tmp_path / "Data"
        folder.mkdir()
        source = write_csv(folder, "a.csv", [HEADER, ROW_A, ROW_B])

        target = FakeTarget()
        orch, _ = make_orchestrator(folder, target)
        report = orch.run()

        assert report.ok, report.summary_lines()
        assert os.path.exists(source), "الملف اتنقل رغم إن الخيار مقفول"
        assert not os.path.exists(os.path.join(str(folder), ETLOrchestrator.ARCHIVE_FOLDER))

    def test_archive_and_processed_checks_are_never_called(self, tmp_path, monkeypatch):
        folder = tmp_path / "Data"
        folder.mkdir()
        write_csv(folder, "a.csv", [HEADER, ROW_A])

        target = FakeTarget()
        orch, _ = make_orchestrator(folder, target)

        def boom(*_args, **_kwargs):
            raise AssertionError("اتنادى رغم إن الخيار مقفول")

        monkeypatch.setattr(orch, "archive_file", boom)
        monkeypatch.setattr(orch, "check_if_file_processed", boom)
        monkeypatch.setattr(orch, "_is_already_processed_copy", boom)

        report = orch.run()
        assert report.ok, report.summary_lines()

    def test_a_processed_subfolder_is_still_read_when_the_flag_is_off(self, tmp_path):
        """السلوك القديم: أي فولدر فرعي بيتقرا، حتى لو اسمه Processed."""
        folder = tmp_path / "Data"
        folder.mkdir()
        processed = folder / ETLOrchestrator.ARCHIVE_FOLDER
        processed.mkdir()
        write_csv(processed, "old.csv", [HEADER, ROW_A])

        target = FakeTarget()
        orch, _ = make_orchestrator(folder, target)
        report = orch.run()

        assert report.ok, report.summary_lines()
        assert report.total_new == 1


class TestFlagOn:
    """الخيار مفتوح: الملف بينتقل، وفولدر الأرشيف مبيتقراش."""

    def test_a_processed_file_moves_to_the_archive_folder(self, tmp_path):
        folder = tmp_path / "Data"
        folder.mkdir()
        source = write_csv(folder, "a.csv", [HEADER, ROW_A, ROW_B])

        target = FakeTarget()
        orch, messages = make_orchestrator(folder, target, archive_processed=True)
        report = orch.run()

        assert report.ok, report.summary_lines()
        archived = os.path.join(str(folder), ETLOrchestrator.ARCHIVE_FOLDER, "a.csv")
        assert not os.path.exists(source)
        assert os.path.exists(archived)
        assert any("📦 a.csv" in m for m in messages)

    def test_the_archive_folder_is_not_read_again(self, tmp_path):
        folder = tmp_path / "Data"
        folder.mkdir()
        write_csv(folder, "a.csv", [HEADER, ROW_A])

        target = FakeTarget()
        orch, _ = make_orchestrator(folder, target, archive_processed=True)
        orch.run()

        orch2, messages2 = make_orchestrator(folder, target, archive_processed=True)
        report = orch2.run()

        assert report.total_new == 0
        assert any("No files found" in m for m in messages2)

    def test_a_failed_file_stays_in_the_inbox(self, tmp_path):
        folder = tmp_path / "Data"
        folder.mkdir()
        source = write_csv(folder, "bad.csv", [HEADER, ROW_A])

        target = FakeTarget()
        target.fail_publish = True
        orch, _ = make_orchestrator(folder, target, archive_processed=True)
        report = orch.run()

        assert not report.ok
        assert os.path.exists(source), "ملف فشل اتنقل للأرشيف"

    def test_an_identical_copy_put_back_is_skipped(self, tmp_path):
        folder = tmp_path / "Data"
        folder.mkdir()
        source = write_csv(folder, "a.csv", [HEADER, ROW_A, ROW_B])

        target = FakeTarget()
        orch, _ = make_orchestrator(folder, target, archive_processed=True)
        orch.run()

        archived = os.path.join(str(folder), ETLOrchestrator.ARCHIVE_FOLDER, "a.csv")
        shutil.copy2(archived, source)

        orch2, messages2 = make_orchestrator(folder, target, archive_processed=True)
        report = orch2.run()

        assert report.total_new == 0
        assert any("نسخة مطابقة" in m for m in messages2)

    def test_same_name_with_new_content_is_processed(self, tmp_path):
        """
        الحالة الخطرة: ملف بينزل بنفس الاسم كل شهر بمحتوى جديد. التخطي بالاسم
        لوحده كان هيضيّع الشهر الجديد — فالمقارنة بالمحتوى.
        """
        folder = tmp_path / "Data"
        folder.mkdir()
        write_csv(folder, "monthly.csv", [HEADER, ROW_A])

        target = FakeTarget()
        orch, _ = make_orchestrator(folder, target, archive_processed=True)
        orch.run()

        write_csv(folder, "monthly.csv", [HEADER, ROW_C])
        orch2, _ = make_orchestrator(folder, target, archive_processed=True)
        report = orch2.run()

        assert report.ok, report.summary_lines()
        assert report.total_new == 1
        assert any(row["CNO"] == "000125" for row in target.data_rows("TBL_Data"))

    def test_an_empty_file_is_not_archived(self, tmp_path):
        """ملف مفيهوش صفوف بيتسجل EMPTY وبيفضل مكانه عشان حد يشوفه."""
        folder = tmp_path / "Data"
        folder.mkdir()
        source = write_csv(folder, "empty.csv", [HEADER])

        target = FakeTarget()
        orch, _ = make_orchestrator(folder, target, archive_processed=True)
        orch.run()

        assert os.path.exists(source)


class TestConfigFlag:
    """مصدر الخيار: الكونفج المشترك تحت app_settings، والافتراضي مقفول."""

    def _shared(self, app_settings):
        import config_store

        source = config_store.ConfigSource("shared", "/share/config.json", "/share/config.json")
        return config_store.SharedConfig({"app_settings": app_settings}, source)

    def test_missing_key_means_off(self):
        assert self._shared({}).archive_processed_files is False
        assert self._shared({"root_folder": "\\\\srv\\share"}).archive_processed_files is False

    @pytest.mark.parametrize("value", [True, "true", "TRUE", 1, "1", "yes", "on"])
    def test_truthy_values_turn_it_on(self, value):
        assert self._shared({"archive_processed_files": value}).archive_processed_files is True

    @pytest.mark.parametrize("value", [False, "false", 0, "0", "no", "", None])
    def test_falsey_values_keep_it_off(self, value):
        assert self._shared({"archive_processed_files": value}).archive_processed_files is False
