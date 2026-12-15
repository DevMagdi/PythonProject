# أدوات دليل الاستخدام (playbook)

تولّد صور الشاشات وهندستها، وتبني منها صفحات A4، وتجمعها في PDF.

## المتطلبات
- نفس متطلبات المشروع (customtkinter, tksheet, arabic_reshaper, bidi, pandas, sqlalchemy).
- `xvfb-run` و`scrot` و`google-chrome` على لينكس.
- بايثون عنده tkinter. لو مش موجود: `bash tools/playbook/setup_tk.sh` (بينزّل python3-tk
  المطابق للنسخة اللي شغالة ويحطها في `~/tk310`، من غير root).

## على ساندبوكس جديد (من الصفر)
    git clone https://github.com/DevMagdi/PythonProject.git
    cd PythonProject
    git checkout ci/playbook-tools
    pip install -r requirements.txt
    bash tools/playbook/run_capture.sh nuwairy /downloads/playbook/shot_nuwairy.png

`run_capture.sh` بيجهّز Tk لوحده (بينادي `setup_tk.sh`)، فمش محتاج تظبيط
متغيرات بيئة. المستودع عام، فالclone مش محتاج توكن؛ الـpush بس هو اللي محتاج.

## تصوير شاشة واحدة (الأمر الحرفي)
من جذر المستودع بعد `pip install -r requirements.txt`:

    LD_LIBRARY_PATH=/tmp PYTHONPATH=~/tk310 xvfb-run -a -s "-screen 0 1920x1200x24" \
      python3 -u tools/playbook/capture_one.py <key> <out.png>

مثال:

    LD_LIBRARY_PATH=/tmp PYTHONPATH=~/tk310 xvfb-run -a -s "-screen 0 1920x1200x24" \
      python3 -u tools/playbook/capture_one.py nuwairy /downloads/playbook/shot_nuwairy.png

الناتج: الصورة `<out.png>` (1920x1200، النافذة 1900x1180 في +0+0) وملف هندسة
`playbook_shots/one_<key>.json` فيه كل ويدجت بـ x,y,w,h ونصه.

## العنوان الفرعي (ثابت في كل الصفحات)
العنوان الفرعي في الترويسة والتذييل والغلاف هو `User Manual` بالحرف — لا
"دليل الموظف" ولا "Manual User Guide". الترويسة: `User Manual · <القسم> · <الشاشة>`،
والتذييل: `FIB - ETL System · User Manual`.

## الشعارات
`assets/bank.png` و`assets/fgs_alpha.png` هما اللي الترويسة بتحتاجهم.
`build_page.py` بيدوّر عليهم بالترتيب: `PLAYBOOK_ASSETS`، وبعده `assets/`
جانب السكربت، وبعده `tools/playbook/assets` في المستودع، وبيعمل نسخة منهم
جانب الصفحة وقت البناء. خلي سكربت الصفحة جوه نسخة المستودع.

## أرقام الصفحات
الصفحة اللي بيطلعها `build_page.py` **من غير رقم**. `build_pdf.py` هو اللي
بيرقّم وقت التجميع: الغلاف بلا رقم، وكل صفحة بعده بتاخد "صفحة N" في تذييلها
الشمال، بالترتيب اللي في `pages.txt`.

## بناء صفحة
`build_page.py` قالب صفحة واحدة: فيه `SHOT` و`CROP` و`TARGETS` (مستطيلات العناصر)
و`ANCHOR` (مكان الشارة جوه مستطيلها) ونص الصفحة. لكل شاشة:
1. انسخ `build_page.py` لاسم الشاشة.
2. خد المستطيلات من `one_<key>.json` (مش بالتخمين).
3. شغّل `python3 <الملف>` — بيكتب HTML وPNG بمقاس A4 1240x1754، وبيفشل لو شارة خرجت بره هدفها.

## تجميع PDF
`pages.txt` فيه اسم صورة في كل سطر بالترتيب، وبعده:

    python3 tools/playbook/build_pdf.py

بيقرا الصور من نفس مجلد السكربت ويكتب `FIB-ETL-playbook.pdf`.

## ملاحظات
- `harness.py` بيكتب كونفج ديمو بباسورد `demo` — قيمة وهمية للعرض فقط، مش سر.
- `arabic_render.install()` لازم يتنادى قبل بناء النافذة، وإلا العربي يطلع معكوس.
- `fake_bank.py` بيبني قاعدة SQLite وهمية (3 فروع، ~60 عميل).
