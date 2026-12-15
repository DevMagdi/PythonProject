# -*- coding: utf-8 -*-
"""بناء صفحة الدليل من صورة الشاشة: يحدد مستطيلات العناصر، ويتحقق من الشارات، ويصوّر."""
import io, json, os, shutil, subprocess
from pathlib import Path
from PIL import Image

HERE = Path(__file__).resolve().parent
ASSET_NAMES = ("bank.png", "fgs_alpha.png")


def assets_dir():
    """مكان أصول الشعارات: PLAYBOOK_ASSETS، أو assets جانب السكربت، أو المستودع."""
    env = os.environ.get("PLAYBOOK_ASSETS")
    if env and (Path(env) / "bank.png").exists():
        return Path(env)
    local = HERE / "assets"
    if (local / "bank.png").exists():
        return local
    if (HERE / "bank.png").exists():
        return HERE
    for parent in HERE.parents:
        candidate = parent / "tools" / "playbook" / "assets"
        if (candidate / "bank.png").exists():
            return candidate
    raise SystemExit("مش لاقي أصول الشعارات (bank.png و fgs_alpha.png) — "
                     "حدد مكانها في PLAYBOOK_ASSETS")


def prepare_assets():
    """ينسخ الشعارات جانب الصفحة عشان الHTML يشتغل من أي مجلد."""
    source = assets_dir()
    for name in ASSET_NAMES:
        target = HERE / name
        if target.resolve() != (source / name).resolve():
            shutil.copyfile(source / name, target)

SHOT = "shot_statement_full.png"
CROP = (20, 10, 1900, 1190)
OUT_HTML = "page_statement.html"
OUT_PNG = "page_statement.png"

# مستطيلات العناصر في إحداثيات الصورة الأصلية (اتأكدت من الألوان والقياس)
TARGETS = {
    1: ("الفرع", (836, 146, 1253, 189)),
    2: ("رقم العميل", (56, 146, 473, 189)),
    3: ("نوع الحساب", (836, 198, 1253, 241)),
    4: ("العملة", (56, 198, 473, 241)),
    5: ("إلى تاريخ", (56, 250, 473, 293)),
    6: ("زر بحث الحركات", (56, 55, 195, 92)),
    7: ("الجدول", (60, 570, 1660, 1085)),
    8: ("رأس الجدول", (60, 515, 1660, 565)),
    9: ("سطر الإجماليات", (60, 1092, 1640, 1112)),
    10: ("بيانات العميل", (1200, 310, 1660, 400)),
}

# مكان الشارة جوه المستطيل: (نسبة من العرض، نسبة من الارتفاع)
ANCHOR = {
    1: (0.09, 0.25), 2: (0.09, 0.25), 3: (0.09, 0.25), 4: (0.09, 0.25), 5: (0.09, 0.25),
    6: (0.50, 0.50), 7: (0.02, 0.50), 8: (0.02, 0.50), 9: (0.03, 0.50), 10: (0.08, 0.30),
}


def badge_positions():
    """يرجّع مكان كل شارة بإحداثيات الصورة المقصوصة، ويتحقق إنها جوه هدفها."""
    ox, oy = CROP[0], CROP[1]
    positions = {}
    for number, (name, (left, top, right, bottom)) in TARGETS.items():
        if number <= 6:
            # شارة عنصر تحكّم: تتعلّق بره حدّه الشمال، عشان ما تغطّيش نص العنصر
            x = left - 14
            y = (top + bottom) / 2
        else:
            fx, fy = ANCHOR[number]
            x = left + (right - left) * fx
            y = top + (bottom - top) * fy
            assert left <= x <= right and top <= y <= bottom, f"الشارة {number} بره {name}"
        assert ox <= x <= CROP[2] and oy <= y <= CROP[3], f"الشارة {number} بره الصورة"
        positions[number] = (x - ox, y - oy)
    return positions


def build_html(positions):
    ox, oy = CROP[0], CROP[1]
    width, height = CROP[2] - CROP[0], CROP[3] - CROP[1]
    badges = []
    zones = {7: TARGETS[7][1], 8: TARGETS[8][1], 9: TARGETS[9][1], 10: TARGETS[10][1]}
    for n, (x, y) in positions.items():
        if n in zones:
            left, top, right, bottom = zones[n]
            badges.append(
                f'<div class="zone" style="right:{(width - (right - ox)) / width * 100:.2f}%;'
                f'top:{(top - oy) / height * 100:.2f}%;'
                f'width:{(right - left) / width * 100:.2f}%;'
                f'height:{(bottom - top) / height * 100:.2f}%">'
                f'<span class="znum">{n}</span></div>')
        else:
            badges.append(
                f'<div class="badge" style="right:{(width - x) / width * 100:.2f}%;'
                f'top:{y / height * 100:.2f}%">{n}</div>')
    badges = "\n".join(badges)
    return f"""<!doctype html>
<html dir="rtl" lang="ar"><head><meta charset="utf-8">
<style>
@page {{ size: A4; margin: 0; }}
* {{ box-sizing: border-box; }}
body {{ margin:0; font-family:"Noto Sans Arabic", sans-serif; color:#12221c; background:#fff; }}
.page {{ width:1240px; height:1754px; padding:0 0 16px 0; }}
.top {{ background:#0B5D3B; color:#fff; padding:16px 46px 14px 46px; display:flex; align-items:center; justify-content:space-between; border-bottom:6px solid #C9A227; }}
.top img.fgs {{ height:56px; background:#fff; border-radius:12px; padding:9px 12px; }}
.top img.bank {{ height:86px; }}
.crumb {{ padding:12px 46px 0 46px; color:#6b7280; font-size:16px; }}
h1 {{ font-size:34px; margin:2px 46px 0 46px; color:#0B5D3B; }}
.lead {{ margin:8px 46px 0 46px; font-size:18px; line-height:1.65; color:#1f2937; }}
h2 {{ font-size:22px; margin:14px 46px 8px 46px; color:#0B5D3B; }}
.steps {{ margin:0 46px; padding:0; list-style:none; }}
.steps li {{ display:flex; gap:10px; align-items:flex-start; font-size:17px; line-height:1.5; margin-bottom:6px; }}
.num {{ flex:0 0 26px; width:26px; height:26px; border-radius:50%; background:#C0392B; color:#fff; font-weight:700; font-size:15px; display:flex; align-items:center; justify-content:center; }}
.first {{ background:#FEF3C7; border-right:6px solid #C9A227; padding:9px 14px; border-radius:8px; }}
.shot {{ position:relative; margin:10px 8px 0 8px; border:1px solid #d1d5db; border-radius:8px; overflow:hidden; }}
.shot img {{ width:100%; display:block; }}
.zone {{ position:absolute; border:2px solid #C0392B; border-radius:6px; }}
.znum {{ position:absolute; left:-15px; top:-15px; width:28px; height:28px; border-radius:50%; background:#C0392B; color:#fff; font-weight:700; font-size:15px; display:flex; align-items:center; justify-content:center; }}
.badge {{ position:absolute; transform:translate(-50%,-50%); width:26px; height:26px; border-radius:50%; background:#C0392B; color:#fff; font-weight:700; font-size:15px; display:flex; align-items:center; justify-content:center; box-shadow:0 0 0 3px rgba(255,255,255,.9); }}
.meaning {{ margin:4px 46px 0 46px; font-size:16px; line-height:1.55; }}
.meaning li {{ margin-bottom:5px; }}
.foot {{ margin:12px 46px 0 46px; color:#6b7280; font-size:15px; border-top:1px solid #e5e7eb; padding-top:8px; display:flex; justify-content:flex-start; }}
</style></head><body>
<div class="page">
  <div class="top">
    <img class="bank" src="bank.png">
    <img class="fgs" src="fgs_alpha.png">
  </div>
  <div class="crumb">User Manual · الحسابات العامة · استعلام حركات العملاء</div>
  <h1>استعلام حركات العملاء</h1>
  <p class="lead">هذه الشاشة تعرض كل حركات حساب عميل في فرع معيّن. تختار الفرع الأول، وبعده تكتب رقم العميل، فيظهر الكشف كامل مع الرصيد بعد كل حركة.</p>

  <h2>الخطوات</h2>
  <ol class="steps">
    <li class="first"><span class="num">1</span><span>اختر الفرع من قائمة <b>الفرع</b> الأول. الفرع هو اللي يحدد الجدول اللي البحث بيتنفذ عليه، ولو مش متحدد البرنامج يرفض ويقول إن مفيش كود فرع.</span></li>
    <li><span class="num">2</span><span>اكتب رقم العميل في خانة <b>رقم العميل</b> (مثال: 10001) واضغط Enter. البحث بيقرا الفرع من القائمة ويجيب حسابات العميل من جدول الفرع، وبعدها يملّي قائمة <b>نوع الحساب</b>.</span></li>
    <li><span class="num">3</span><span>اختر نوع الحساب من قائمة <b>نوع الحساب</b>. قائمة <b>العملة</b> بتفضل مقفولة على «اختر نوع الحساب أولاً» لحد ما تختار.</span></li>
    <li><span class="num">4</span><span>اختر العملة من قائمة <b>العملة</b>. القائمة بتتبني من عملات الحساب اللي اخترته.</span></li>
    <li><span class="num">5</span><span>اكتب الفترة في <b>من تاريخ</b> و<b>إلى تاريخ</b>. لازم واحدة منهم على الأقل: لو الاتنين فاضيين البرنامج يرفض البحث ويطلب تحديد الفترة.</span></li>
    <li><span class="num">6</span><span>اضغط زر <b>بحث الحركات</b> (الزر الذهبي أعلى الشاشة).</span></li>
    <li><span class="num">7</span><span>اقرأ الكشف في الجدول، وتأكد من سطر الإجماليات تحته.</span></li>
  </ol>

  <div class="shot">
    <img src="shot_statement_crop.png">
    {badges}
  </div>

  <h2>ماذا تعني النتائج</h2>
  <ul class="meaning">
    <li><b>8 · رأس الجدول:</b> ترتيب الأعمدة من اليمين: التاريخ، البيان، دائن، مدين، الرصيد، اسم الحركة، الحساب الرئيسي، الحساب الفرعي، رقم النمارة، كود المستند، نوع المستند.</li>
    <li><b>9 · سطر الإجماليات:</b> عدد الحركات المطابقة، وإجمالي الدائن والمدين، والرصيد الختامي. محسوبة على الكشف كله وليس على المعروض فقط.</li>
    <li><b>10 · بيانات العميل:</b> اسم العميل وعنوانه كما هما مسجلين في الفرع.</li>
    <li>خانة <b>بحث داخل النتائج</b> تفلتر المعروض في الجدول فقط، من غير ما تعيد الاستعلام.</li>
    <li>الزر <b>مسح</b> يفرّغ الخانات والجدول ويبدأ من جديد.</li>
    <li><b>Export Excel</b> و<b>Export PDF</b> يصدّران الكشف كامل، حتى الصفوف اللي مش ظاهرة على الشاشة.</li>
  </ul>

  <div class="foot"><span>FIB - ETL System · User Manual</span></div>
</div>
</body></html>"""


def main():
    prepare_assets()
    Image.open(SHOT).crop(CROP).save("shot_statement_crop.png")
    positions = badge_positions()
    io.open(OUT_HTML, "w", encoding="utf-8").write(build_html(positions))
    subprocess.run(["google-chrome", "--headless=new", "--disable-gpu", "--no-sandbox",
                    "--hide-scrollbars", "--window-size=1240,1754",
                    f"--screenshot={OUT_PNG}", f"file://{__import__('os').path.abspath(OUT_HTML)}"],
                   check=True, capture_output=True)
    print(json.dumps({n: [round(x), round(y)] for n, (x, y) in positions.items()}, ensure_ascii=False))


if __name__ == "__main__":
    main()
