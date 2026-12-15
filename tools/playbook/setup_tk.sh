#!/usr/bin/env bash
# setup_tk.sh — يجهّز بايثون عنده tkinter لتصوير الشاشات، من غير صلاحيات root.
#
#   bash tools/playbook/setup_tk.sh              # يحط الملفات في ~/tk310
#   TK_PREFIX=/opt/tk bash tools/playbook/setup_tk.sh
#
# لو tkinter موجود أصلًا في python3 بيسكت ويخرج. بعد ما يخلص،
# run_capture.sh بيشتغل لوحده.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PREFIX="${TK_PREFIX:-$HOME/tk310}"
PY="${PYTHON:-python3}"
POOL="${UBUNTU_POOL:-http://archive.ubuntu.com/ubuntu/pool/main/p/python3-stdlib-extensions}"

say() { printf '%s\n' "$*"; }
die() { printf 'setup_tk: %s\n' "$*" >&2; exit 1; }

command -v "$PY" >/dev/null || die "مفيش $PY في PATH"

if "$PY" -c 'import tkinter' 2>/dev/null; then
  say "tkinter موجود في $PY — مش محتاج تجهيز"
  exit 0
fi

VER="$("$PY" -c 'import sys; print("%d.%d" % sys.version_info[:2])')"
say "بايثون $VER: بجهّز tkinter في $PREFIX"

for need in dpkg-deb curl ldd; do
  command -v "$need" >/dev/null || die "محتاج $need"
done

# مكتبات Tk/Tcl النظامية لازم تكون موجودة (بتتثبت بـroot أو بتيجي مع الصورة).
# الاختبار بالتحميل الفعلي مش بـldconfig (الكاش بيفضل فاضي من غير root).
"$PY" -c 'import ctypes; ctypes.CDLL("libtk8.6.so"); ctypes.CDLL("libtcl8.6.so")' 2>/dev/null \
  || die "مفيش libtk8.6/libtcl8.6 على النظام — محتاج: apt-get install libtk8.6 libtcl8.6 tk8.6"
command -v xvfb-run >/dev/null || die "مفيش xvfb-run — محتاج: apt-get install xvfb"

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

# 1) حزمة python3-tk اللي تطابق نسخة بايثون اللي شغالة.
# مستودع أوبونتو بيمنع عرض محتوى المجلدات (403)، فبنجرب أسماء معروفة
# لكل إصدار، وأول رابط بيرد 200 هو اللي بننزّله. لو فشل الكل، بنطلب
# الرابط صريح من PYTHON3_TK_DEB_URL.
candidates() {
  case "$1" in
    3.10) printf '%s\n' 3.10.8-1~22.04 3.10.6-1~22.04 3.10.12-1~22.04 3.10.4-3 ;;
    3.11) printf '%s\n' 3.11.2-6 3.11.4-1~22.04 3.11.6-1~22.04 3.11.8-1~22.04 ;;
    3.12) printf '%s\n' 3.12.3-0ubuntu1 3.12.3-0ubuntu1.1 3.12.7-1~24.04 3.12.3-0ubuntu2 ;;
    3.13) printf '%s\n' 3.13.3-1 3.13.1-1 ;;
    *)    printf '%s\n' "" ;;
  esac
}

file=""
url="${PYTHON3_TK_DEB_URL:-}"
if [ -n "$url" ]; then
  curl -fsSL "$url" -o "$tmp/python3-tk.deb" || die "فشل تنزيل $url"
  file="$url"
else
  for base in \
    "http://archive.ubuntu.com/ubuntu/pool/main/p/python3-stdlib-extensions" \
    "http://archive.ubuntu.com/ubuntu/pool/universe/p/python3-stdlib-extensions" \
    "http://archive.ubuntu.com/ubuntu/pool/main/p/python$VER"; do
    while IFS= read -r cand; do
      [ -n "$cand" ] || continue
      name="python3-tk_${cand}_amd64.deb"
      if curl -fsI "$base/$name" >/dev/null 2>&1; then
        url="$base/$name"; file="$name"; break 2
      fi
    done < <(candidates "$VER")
  done
  [ -n "$file" ] || die "مش لاقي python3-tk لبايثون $VER — ابعت الرابط في PYTHON3_TK_DEB_URL"
  curl -fsSL "$url" -o "$tmp/python3-tk.deb" || die "فشل تنزيل $url"
fi

say "بنزّل $file"
curl -fsSL "$POOL/$file" -o "$tmp/python3-tk.deb" || die "فشل تنزيل $file"
dpkg-deb -x "$tmp/python3-tk.deb" "$tmp/root"

src="$tmp/root/usr/lib/python$VER"
[ -d "$src/tkinter" ] || die "الحزمة مفيهاش tkinter لبايثون $VER"
[ -d "$src/lib-dynload" ] || die "الحزمة مفيهاش lib-dynload"

mkdir -p "$PREFIX"
cp -a "$src/tkinter" "$PREFIX/"
cp -a "$src"/lib-dynload/_tkinter*.so "$PREFIX/"

# 2) بناء أوبونتو لـ_tkinter بيطلب libBLT.2.5.so.8.6 اللي مش جزء من Tk العادي.
if ldd "$PREFIX"/_tkinter*.so | grep -q 'libBLT.*not found'; then
  if [ -f "$HERE/tk/libBLT.2.5.so.8.6" ]; then
    cp -a "$HERE/tk/libBLT.2.5.so.8.6" "$PREFIX/"
    say "اتنسخ libBLT stub"
  elif command -v gcc >/dev/null; then
    gcc -shared -fPIC -o "$PREFIX/libBLT.2.5.so.8.6" "$HERE/tk/blt_stub.c"
    say "اتبني libBLT stub بـgcc"
  else
    die "محتاج libBLT.2.5.so.8.6 ومفيش gcc يبنيها"
  fi
fi

# 3) تحقق حقيقي: نافذة Tk تفتح وتقفل.
if ! LD_LIBRARY_PATH="$PREFIX${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}" \
     PYTHONPATH="$PREFIX${PYTHONPATH:+:$PYTHONPATH}" \
     xvfb-run -a "$PY" -c 'import tkinter; r = tkinter.Tk(); r.destroy()' 2>"$tmp/err"; then
  say "فشل التحقق:"
  cat "$tmp/err" >&2
  die "tkinter اتحط في $PREFIX بس ماشتغلش"
fi

say "تمام. استخدم:"
say "  PYTHONPATH=$PREFIX LD_LIBRARY_PATH=$PREFIX $PY ..."
say "أو شغّل مباشرة: bash tools/playbook/run_capture.sh <key> <out.png>"
