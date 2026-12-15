/*
  فهرس على EBCLNT في كل جدول فرع، عشان استعلام اسم العميل يبقى seek بدل scan.

  ليه:
  - استعلام الهيدر الاحتياطي في البرنامج (statement_balance.client_header_fallback_query)
    بيدور على عميل برقمه في عمود EBCLNT على جدول حركات الفرع.
  - العمود ده مفيهوش فهرس، فـSQL Server بيمسح الجدول كله. على TBL_cairo المسح
    بيعدّي 30 ثانية (مهلة الاستعلام في البرنامج، DB_QUERY_TIMEOUT) ويرجع:
        [HY00] Query timeout expired
  - الكود بقى بيستخدم TOP 1 بدل DISTINCT، وده بيوقف عند أول صف مطابق: بينقذ
    الحالة اللي العميل موجود فيها. إنما عميل مش موجود في الجدول مفيش صف يوقف
    عنده الـTOP، فالمسح بيكمل لآخر الجدول. ده اللي الفهرس بيمنعه.

  الملف بيعمل الفهارس الناقصة بس (IF NOT EXISTS) على جداول الفروع اللي في
  dbo.TBL_Branches، ومابيلمسش أي فهرس موجود.

      sqlcmd -S <server> -d FIB -i deploy\sql\index_header_lookup.sql -E

  قبل التنفيذ:
  - راجع التشخيص الأول: deploy\sql\diagnose_header_lookup.sql
  - الجداول دي جداول حركات، فبناء الفهرس بيقرا الجدول كله ويكتب صفحات جديدة:
    شغّله في نافذة صيانة، وخد بالك من مساحة الداتا واللوج.
  - لو النسخة Enterprise، ONLINE = ON بيمنع قفل الكتابة وقت البناء (سطر جاهز
    تحت، شيل التعليق عنه).
  - @dry_run = 1 بيطبع الأوامر من غير تنفيذ. خليها 0 عشان تنفّذ.
  - لو EBCLNT عمود محسوب (computed) مش persisted، الفهرس عليه محتاج العمود
    يبقى deterministic و precise — التشخيص بيطلّع is_computed و definition.
*/

SET NOCOUNT ON;

DECLARE @dry_run bit = 1;          /* 0 = نفّذ فعلاً */
-- DECLARE @only_table sysname = N'TBL_cairo';   /* عايز جدول واحد بس؟ شيل التعليق وحط الاسم */

DECLARE @ddl nvarchar(max) = N'';

SELECT @ddl = @ddl
     + N'CREATE NONCLUSTERED INDEX ' + QUOTENAME(N'IX_' + t.name + N'_EBCLNT')
     + N' ON ' + QUOTENAME(SCHEMA_NAME(t.schema_id)) + N'.' + QUOTENAME(t.name)
     + N' (EBCLNT) INCLUDE (EBname, EBADRS3, EBADRS4)'
     /* + N' WITH (ONLINE = ON)' */      /* Enterprise فقط */
     + N';' + CHAR(10)
FROM sys.tables AS t
JOIN dbo.TBL_Branches AS b ON b.TableName = t.name
WHERE EXISTS (SELECT 1 FROM sys.columns AS c
              WHERE c.object_id = t.object_id AND c.name = N'EBCLNT')
  AND EXISTS (SELECT 1 FROM sys.columns AS c
              WHERE c.object_id = t.object_id AND c.name = N'EBname')
  AND NOT EXISTS (
        SELECT 1
        FROM sys.indexes AS i
        JOIN sys.index_columns AS ic
          ON ic.object_id = i.object_id AND ic.index_id = i.index_id
        JOIN sys.columns AS c
          ON c.object_id = ic.object_id AND c.column_id = c.column_id
        WHERE i.object_id = t.object_id
          AND c.name = N'EBCLNT'
          AND ic.key_ordinal = 1
          AND ic.is_included_column = 0
  );

IF @ddl = N''
    PRINT N'مفيش حاجة تتعمل: كل جدول فرع عنده فهرس بيبدأ بـ EBCLNT.';
ELSE
BEGIN
    PRINT N'الأوامر اللي هتتنفذ:';
    PRINT @ddl;

    IF @dry_run = 0
    BEGIN
        PRINT N'جاري التنفيذ...';
        EXEC sp_executesql @ddl;
        PRINT N'خلص. شغّل diagnose_header_lookup.sql تاني وقارن logical reads.';
    END
    ELSE
        PRINT N'دي تجربة (dry run). غيّر @dry_run لـ 0 عشان تنفّذ.';
END
