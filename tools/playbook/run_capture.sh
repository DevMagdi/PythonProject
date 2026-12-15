#!/usr/bin/env bash
# run_capture.sh — تصوير شاشة واحدة من غير أي إعداد يدوي.
#
#   bash tools/playbook/run_capture.sh <key> <out.png> [geom.json]
#
# بيجهّز Tk لو ناقص (setup_tk.sh)، وبعدين يشغّل capture_one.py تحت شاشة وهمية.
# الناتج: <out.png> + playbook_shots/one_<key>.json (هندسة العناصر).
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
PREFIX="${TK_PREFIX:-$HOME/tk310}"
PY="${PYTHON:-python3}"

bash "$HERE/setup_tk.sh" >/dev/null

export PYTHONPATH="$PREFIX:$ROOT:$ROOT/tools/playbook${PYTHONPATH:+:$PYTHONPATH}"
export LD_LIBRARY_PATH="$PREFIX${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"

cd "$ROOT"
exec xvfb-run -a -s "-screen 0 1920x1200x24" "$PY" -u tools/playbook/capture_one.py "$@"
