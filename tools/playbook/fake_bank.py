# -*- coding: utf-8 -*-
"""
fake_bank — قاعدة بيانات وهمية ببيانات مصرية واقعية، للتصوير والتجريب بس.

مفيش أي بيانات عميل حقيقي هنا. الأسماء والأرقام والمبالغ كلها مؤلّفة.

الاستخدام:
    import fake_bank
    engine = fake_bank.build("C:/temp/demo")     # بيرجع SQLAlchemy engine

الملفات:
    demo/main.db   الجداول العامة (TBL_Branches، TBL_Currency، ...)
    demo/dbo.db    نفس الأسماء تحت سكيما dbo (البرنامج بيكتب [dbo].[X])

SQLite مابيفهمش TOP، فسقف الصفوف بيتطفي وقت التصوير (capture_screens بيعمل ده).
"""
import os
import random
from datetime import date, timedelta
from pathlib import Path

import sqlalchemy as sa

# --------------------------------------------------------------------------
# بيانات مؤلّفة
# --------------------------------------------------------------------------
FIRST_MEN = ["أحمد", "محمد", "مصطفى", "إبراهيم", "خالد", "عمر", "يوسف", "كريم",
             "طارق", "هشام", "شريف", "وليد", "سامح", "أيمن", "عمرو", "حسن",
             "عبد الرحمن", "صلاح", "مجدي", "رامي"]
FIRST_WOMEN = ["فاطمة", "عائشة", "منى", "سومية", "هدى", "نادية", "إيمان", "سارة",
               "مريم", "ياسمين", "دعاء", "هبة", "شيماء", "رانيا", "أميرة"]
FAMILY = ["عبد الستار السيد", "محمود عبد الله", "إبراهيم حسن", "السيد الشافعي",
          "عبد العزيز مرسي", "فتحي الجندي", "علي عثمان", "سعد زغلول", "شعبان خليل",
          "رجب النجار", "عبد الحميد كشك", "مصطفى النحاس", "كامل الشناوي",
          "أنور السادات", "حسين الشافعي", "طلعت حرب", "أحمد عرابي"]
STREETS = ["شارع الجيش", "شارع الجمهورية", "ميدان التحرير", "شارع الهرم",
           "شارع رمسيس", "كورنيش النيل", "شارع صلاح سالم", "شارع الجلاء",
           "شارع ٢٦ يوليو", "شارع سعد زغلول"]
DISTRICTS = ["شبرا", "المعادي", "مدينة نصر", "الدقي", "المنيل", "العباسية",
             "مصر الجديدة", "حلوان", "شبرا الخيمة", "بولاق"]
GOVERNORATES = ["القاهرة", "الجيزة", "القليوبية", "الإسكندرية"]

# الفروع اللي بتظهر في كل الشاشات — تلاتة بس، بالترتيب ده
BRANCHES = [
    ("01", "القاهرة", "TBL_cairo"),
    ("02", "الجيزة", "TBL_giza"),
    ("03", "زيزينيا", "TBL_zizinia"),
]
CURRENCIES = [("001", "جنيه مصري"), ("002", "دولار أمريكي"), ("003", "يورو")]
ACC_TYPES = [("101", "جاري"), ("102", "توفير"), ("103", "جاري بالأشخاص"),
             ("104", "وديعة لأجل"), ("105", "حساب استثماري")]
TRX_CODES = [("1", "إيداع نقدي"), ("2", "تحويل وارد"), ("3", "سحب نقدي"),
             ("4", "شيك"), ("5", "تحويل صادر"), ("6", "مصاريف إدارية"),
             ("7", "فوائد دائنة"), ("8", "أقساط")]
ADD_CODES = [("01", "شيك"), ("02", "تحويل"), ("03", "نقدية"), ("04", "حوالة")]


def _client_name(rng):
    pool = FIRST_MEN if rng.random() < 0.7 else FIRST_WOMEN
    return f"{rng.choice(pool)} {rng.choice(FAMILY)}"


def _address(rng):
    return (f"{rng.randint(1, 120)} {rng.choice(STREETS)}",
            rng.choice(DISTRICTS), rng.choice(GOVERNORATES))


# --------------------------------------------------------------------------
# سكيما الجداول اللي الشاشات بتقرا منها
# --------------------------------------------------------------------------
STRING = sa.String(200)

SCHEMA = {
    "TBL_Branches": ["BranchCode", "BranchName", "TableName", "GL_TableName"],
    "TBL_Currency": ["fcur", "cnm"],
    "TBL_AccTypes": ["ccod", "CNM"],
    "TBL_trx_code": ["ncod1", "ntnm"],
    "TBL_add_codes": ["ccod", "cnm"],
    "TBL_client_name": ["BCLNT", "BNAME", "BSNO1", "BDAT2", "BBR",
                        "BADRS1", "BADRS2", "BADRS3", "BADRS4"],
    "TBL_GL_Codes": ["snmsubb", "ngl", "ncur", "cnm", "SGL", "SSUBB"],
    "TBL_RESTRICTED_NUWAIRY": ["Client_No", "Allowed_User"],
    "TBL_client_name_BCLNT": ["BCLNT", "BNAME"],
}

# جدول الحركات في كل فرع: أعمدة الكشف + عمود الاسم والعنوان + أعمدة الملغاة
MOVEMENT_COLUMNS = [
    "NCLNT", "ngl", "ncur", "ndatm", "nbian", "namt", "ncod1", "nsb", "nseq",
    "ncod2", "PBAL", "BCLNT", "Bname", "BADRS3", "BADRS4",
    "EBBR", "EBCLNT", "EBNAME", "EBADRS1", "EBADRS2", "EBADRS3", "EBADRS4",
]


# حركات الأستاذ العام: جدول لكل فرع، بأعمدة الشاشة (AGL/ASB/ACUR).
GL_COLUMNS = ["AGL", "ASB", "ACUR", "ADATM", "ABIAN", "AAMT", "ASEQ", "ACOD1"]
GL_ACCOUNTS = [(str(100 + i), "001", f"حساب رئيسي {i}") for i in range(1, 10)]


def _gl_table_name(movement_table):
    """TBL_cairo -> GBL_cairo (نفس الفرع، جدول الأستاذ العام)."""
    return "GBL_" + movement_table.split("_", 1)[1]


def _movement_table(name, metadata):
    return sa.Table(name, metadata, *[sa.Column(column, STRING) for column in MOVEMENT_COLUMNS])


def _sqlite_engine(main_path, dbo_path):
    engine = sa.create_engine(f"sqlite:///{main_path}")

    @sa.event.listens_for(engine, "connect")
    def _attach(dbapi_connection, _record):
        cursor = dbapi_connection.cursor()
        cursor.execute(f"ATTACH DATABASE '{dbo_path}' AS dbo")
        cursor.close()

    return engine


def build(directory):
    """ينشئ قاعدة البيانات الوهمية من الصفر ويرجّع المحرك."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    main_path, dbo_path = directory / "main.db", directory / "dbo.db"
    for path in (main_path, dbo_path):
        if path.exists():
            path.unlink()

    engine = _sqlite_engine(main_path, dbo_path)
    rng = random.Random(20261215)

    for schema_name in (None, "dbo"):
        metadata = sa.MetaData()
        tables = {name: sa.Table(name, metadata, *[sa.Column(column, STRING) for column in columns],
                                 schema=schema_name)
                  for name, columns in SCHEMA.items()}
        for name in [branch[2] for branch in BRANCHES]:
            tables[name] = _movement_table(name, metadata) if schema_name is None else \
                sa.Table(name, metadata, *[sa.Column(c, STRING) for c in MOVEMENT_COLUMNS],
                         schema=schema_name)
            gl_name = _gl_table_name(name)
            tables[gl_name] = sa.Table(gl_name, metadata,
                                       *[sa.Column(c, STRING) for c in GL_COLUMNS],
                                       schema=schema_name)
        metadata.create_all(engine)

        with engine.begin() as conn:
            conn.execute(tables["TBL_Branches"].insert(), [
                {"BranchCode": code, "BranchName": name, "TableName": table,
                 "GL_TableName": _gl_table_name(table)}
                for code, name, table in BRANCHES
            ])
            conn.execute(tables["TBL_Currency"].insert(),
                         [{"fcur": c, "cnm": n} for c, n in CURRENCIES])
            conn.execute(tables["TBL_AccTypes"].insert(),
                         [{"ccod": c, "CNM": n} for c, n in ACC_TYPES])
            conn.execute(tables["TBL_trx_code"].insert(),
                         [{"ncod1": c, "ntnm": n} for c, n in TRX_CODES])
            conn.execute(tables["TBL_add_codes"].insert(),
                         [{"ccod": c, "cnm": n} for c, n in ADD_CODES])
            conn.execute(tables["TBL_GL_Codes"].insert(), [
                {"snmsubb": f"حساب رئيسي {i}", "ngl": str(100 + i), "ncur": "001",
                 "cnm": f"حساب رئيسي {i}", "SGL": str(100 + i), "SSUBB": "001"}
                for i in range(1, 10)
            ])
            for code, _name, table in BRANCHES:
                gl_table = tables[_gl_table_name(table)]
                conn.execute(gl_table.insert(), _gl_rows(rng, code))
            conn.execute(tables["TBL_RESTRICTED_NUWAIRY"].insert(),
                         [{"Client_No": "999999", "Allowed_User": "Admin"}])

    _seed_clients(engine, rng)
    return engine


def _gl_rows(rng, branch_code):
    """~14 حركة على الحساب 101/001 بعملة الجنيه، إضافة وخصم، في 2025."""
    rows = []
    for index in range(14):
        month = 1 + (index * 11) // 14
        day = 3 + (index * 5) % 24
        code, label = TRX_CODES[index % len(TRX_CODES)]
        amount = rng.randrange(150, 9000) * 100 / 100
        if index % 3 == 2:
            amount = -amount
        rows.append({
            "AGL": "101", "ASB": "001", "ACUR": "001",
            "ADATM": f"2025-{month:02d}-{day:02d}",
            "ABIAN": f"{label} — فرع {branch_code}",
            "AAMT": f"{amount:.2f}",
            "ASEQ": f"{index + 1:04d}",
            "ACOD1": code,
        })
    return rows


def _seed_clients(engine, rng):
    """
    عملاء + حركات في كل فرع، بفروع مختلفة، وحسابات ملغاة، وعملاء بلا اسم.

    البيانات بتتكتب مرتين: مرة من غير سكيما ومرة تحت ``dbo``، لأن البرنامج
    بيكتب الاتنين (``TBL_cairo`` و``[dbo].[TBL_cairo]``)، وفي SQLite دول
    جدولين مختلفين.
    """
    for schema_name in (None, "dbo"):
        _seed_schema(engine, rng, schema_name)


def _seed_schema(engine, rng, schema_name):
    metadata = sa.MetaData()
    client_name = sa.Table("TBL_client_name", metadata,
                           *[sa.Column(c, STRING) for c in SCHEMA["TBL_client_name"]],
                           schema=schema_name)
    branch_tables = {
        code: sa.Table(table, metadata, *[sa.Column(c, STRING) for c in MOVEMENT_COLUMNS],
                       schema=schema_name)
        for code, _n, table in BRANCHES
    }

    clients = []
    for index in range(60):
        client_no = 10001 + index * 7
        name = _client_name(rng)
        street, district, governorate = _address(rng)
        branch_code = BRANCHES[index % len(BRANCHES)][0]
        clients.append({
            "no": client_no, "name": name, "branch": branch_code,
            "address": (street, district, governorate),
            "cancelled": index % 7 == 3,           # عميل من كل ٧ ملغي (موزّعين على الفروع)
            "nameless": index % 15 == 7,           # عميل بلا صف في الجدول المركزي
        })

    with engine.begin() as conn:
        rows = []
        for client in clients:
            if client["nameless"]:
                continue
            street, district, governorate = client["address"]
            rows.append({
                "BCLNT": str(client["no"]), "BNAME": client["name"],
                "BSNO1": str(200000 + client["no"]), "BDAT2": "2019-03-14",
                "BBR": client["branch"], "BADRS1": street,
                "BADRS2": district, "BADRS3": district, "BADRS4": governorate,
            })
        conn.execute(client_name.insert(), rows)

        today = date(2026, 12, 15)
        for client in clients:
            table = branch_tables[client["branch"]]
            street, district, governorate = client["address"]
            movements = []
            opening = round(rng.uniform(5_000, 250_000), 2)
            balance = opening
            count = rng.randint(40, 120)
            for i in range(count):
                when = today - timedelta(days=rng.randint(1, 730))
                code = rng.choice(["1", "2", "3", "4", "5", "6", "7"])
                amount = round(rng.uniform(150, 45_000), 2)
                if code in ("1", "2", "7"):
                    balance += amount
                else:
                    balance -= amount
                movements.append({
                    "NCLNT": str(client["no"]), "ngl": "101",
                    "ncur": rng.choice(["001", "001", "001", "002"]),
                    "ndatm": when.strftime("%Y%m%d"),
                    "nbian": rng.choice(["إيداع نقدي بفرع " + client["branch"],
                                         "تحويل من حساب 101-22",
                                         "صرف شيك رقم " + str(rng.randint(100000, 999999)),
                                         "مصاريف إدارية شهرية"]),
                    "namt": f"{amount:.2f}", "ncod1": code, "nsb": "0",
                    "nseq": str(i + 1), "ncod2": "01",
                    "PBAL": f"{opening:.2f}",
                    "BCLNT": "" if client["cancelled"] else str(client["no"]),
                    "Bname": "" if client["cancelled"] else client["name"],
                    "BADRS3": district, "BADRS4": governorate,
                    "EBBR": client["branch"] if client["cancelled"] else "",
                    "EBCLNT": str(client["no"]) if client["cancelled"] else "",
                    "EBNAME": f"{client['name']}" if client["cancelled"] else "",
                    "EBADRS1": street, "EBADRS2": district,
                    "EBADRS3": district, "EBADRS4": governorate,
                })
            conn.execute(table.insert(), movements)


if __name__ == "__main__":
    import sys

    target = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.getcwd(), "demo_data")
    build(target)
    print(f"قاعدة بيانات وهمية جاهزة في: {target}")
