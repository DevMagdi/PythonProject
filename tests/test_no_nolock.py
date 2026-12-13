# -*- coding: utf-8 -*-
"""
حارس استاتيكي: مفيش `WITH (NOLOCK)` في أي استعلام في المشروع.

الـ hint ده بيرجّع صفوف غير مكمّلة (dirty reads)، وممكن يرجع نفس الصف مرتين أو
يفوت صفوف وقت انقسام الصفحات — على شاشة رصيد أو حركة ده رقم ممكن يكون مش موجود
في أي لحظة حقيقية. اتشال من كل الشاشات، والبديل المقصود هو
`READ_COMMITTED_SNAPSHOT` على قاعدة البيانات (`deploy/sql/read_committed_snapshot.sql`).

الحارس بيقرا الكود من غير التعليقات: الكلام عن الـ hint في تعليق أو وثيقة مش
مشكلة، المشكلة إنه يرجع جوه نص استعلام.

لو فيه مكان محتاج الـ hint فعلاً، مايتضافش في صمت: يتكتب في `ALLOWED` بسبب مكتوب،
والسبب لازم يبقى في الكود والوثائق كمان.
"""
import io
import pathlib
import re
import tokenize

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
HINT = re.compile(r"WITH\s*\(\s*NOLOCK", re.IGNORECASE)
SKIP_DIRS = {".git", "tests", "build", "__pycache__", "main.dist", "main.build"}

# مسار نسبي -> سبب مكتوب. فاضي بقصد: مفيش استثناء واحد في الكود دلوقتي.
ALLOWED = {}


def _strip_python_comments(text):
    """يشيل تعليقات بايثون بس (نصوص الاستعلام بتفضل زي ما هي)."""
    try:
        comments = [
            (tok.start, tok.end)
            for tok in tokenize.generate_tokens(io.StringIO(text).readline)
            if tok.type == tokenize.COMMENT
        ]
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return text
    if not comments:
        return text
    lines = text.splitlines(keepends=True)
    for (srow, scol), (erow, ecol) in comments:
        if srow == erow:
            line = lines[srow - 1]
            lines[srow - 1] = line[:scol] + line[ecol:]
    return "".join(lines)


def _strip_sql_comments(text):
    """يشيل تعليقات T-SQL: /* */ و --."""
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
    return re.sub(r"--[^\n]*", "", text)


def scan(root=ROOT):
    """كل سطر فيه الـ hint جوه كود أو نص استعلام، في شكل path:line: text."""
    root = pathlib.Path(root)
    hits = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in {".py", ".sql"}:
            continue
        rel = path.relative_to(root).as_posix()
        if any(part in SKIP_DIRS for part in rel.split("/")):
            continue
        if rel in ALLOWED:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        code = _strip_python_comments(text) if path.suffix.lower() == ".py" else _strip_sql_comments(text)
        for lineno, line in enumerate(code.splitlines(), 1):
            if HINT.search(line):
                hits.append(f"{rel}:{lineno}: {line.strip()}")
    return hits


def test_no_nolock_hint_anywhere():
    hits = scan()
    if hits:
        # الرسالة بتتبني بـ join مش بـ + ولا f-string: حارس حقن SQL في
        # tests/test_sql_injection_sweep.py بيعتبر أي نص شبه SQL متجمّع خطر.
        pytest.fail("\n".join(["WITH (NOLOCK) رجع في الكود:", *hits]))


def test_the_scanner_catches_a_mutation(tmp_path):
    """الحارس نفسه لازم يشتغل — وإلا الاختبار فوق بيمرّ على الفاضي."""
    (tmp_path / "sample.py").write_text(
        'sql = "SELECT * FROM dbo.T WITH (NOLOCK)"\n', encoding="utf-8"
    )
    (tmp_path / "sample.sql").write_text(
        "SELECT * FROM dbo.T WITH ( nolock )\n", encoding="utf-8"
    )
    hits = scan(tmp_path)
    assert len(hits) == 2


def test_comments_that_mention_the_hint_are_not_flagged(tmp_path):
    """الكلام عنه في تعليق مش مخالفة — وإلا الوثائق جوه الكود هتفشّل الحارس."""
    (tmp_path / "notes.py").write_text(
        '# كان فيه WITH (NOLOCK) هنا واتشال\nsql = "SELECT 1"\n', encoding="utf-8"
    )
    (tmp_path / "notes.sql").write_text(
        "/* اتشال WITH (NOLOCK) */\nSELECT 1;\n-- WITH (NOLOCK) مش مستخدم\n", encoding="utf-8"
    )
    assert scan(tmp_path) == []


def test_the_write_path_locks_are_untouched():
    """
    اللي اتشال هو NOLOCK بس. قفل مسار الكتابة (UPDLOCK, HOLDLOCK) هو اللي بيمنع
    تكرار الصفوف، وممنوع يتلمس.
    """
    source = (ROOT / "etl_db.py").read_text(encoding="utf-8")
    assert "WITH (UPDLOCK, HOLDLOCK)" in source
