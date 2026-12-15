/*
  فهرس على (EBBR, EBCLNT) في كل جدول فرع، عشان استعلام اسم العميل يبقى seek
  على صف واحد بدل scan على الجدول كله.

  ليه:
  - استعلام البيانات الملغاة في البرنامج (statement_balance.client_header_cancelled_query)
    بيدور بمفتاحين: رقم الفرع EBBR ورقم العميل EBCLNT، وبياخد أول صف (TOP 1).
  - من غير فهرس، SQL Server بيمسح جدول الحركات كله لكل بحث. على TBL_cairo المسح
    بيعدّي مهلة الاستعلام ويرجع [HY00] Query timeout expired (شكوى العميل 19152).
  - TOP 1 لوحده بيوقف عند أول صف مطابق، لكن لو العميل مش موجود مفيش صف يوقف
    عنده، فالمسح بيكمل لآخر الجدول. الفهرس هو اللي بيمنع المسح في الحالتين.

  ترتيب المفاتيح: EBBR الأول وبعده EBCLNT، بنفس ترتيب الشرط في الكود
  (WHERE EBBR = :branch_no AND EBCLNT = :client_no). الفهرس اللي بيبدأ بـEBBR
  بس بيستخدم أول عمود منه ويرمي الباقي، فالفهرسين مع بعض هما المطلوبين.
  الأعمدة المعروضة (الاسم وأربع مقاطع عنوان) بتروح INCLUDE عشان الاستعلام
  يتجاوب من الفهرس نفسه من غير ما يلمس الجدول.

  الملف بيعمل الفهارس الناقصة بس، ومابيلمسش أي فهرس موجود.

      sqlcmd -S <server> -d FIB -i deploy\sql\index_header_lookup.sql -E

  قبل التنفيذ:
  - راجع التشخيص الأول: deploy\sql\diagnose_header_lookup.sql
  - الجداول دي جداول حركات، فبناء الفهرس بيقرا الجدول كله ويكتب صفحات جديدة:
    شغّله في نافذة صيانة، وخد بالك من مساحة الداتا واللوج.
  - لو النسخة Enterprise، ONLINE = ON بيمنع قفل الكتابة وقت البناء (سطر جاهز
    تحت، شيل التعليق عنه).
  - @dry_run = 1 بيطبع الأوامر من غير تنفيذ. خليها 0 عشان تنفّذ.
*/

SET NOCOUNT ON;

DECLARE @dry_run bit = 1;          /* 0 = نفّذ فعلاً */

DECLARE @ddl nvarchar(max) = N'';

SELECT @ddl = @ddl
     + N'CREATE NONCLUSTERED INDEX ' + QUOTENAME(N'IX_' + t.name + N'_EBBR_EBCLNT')
     + N' ON ' + QUOTENAME(SCHEMA_NAME(t.schema_id)) + N'.' + QUOTENAME(t.name)
     + N' (EBBR, EBCLNT) INCLUDE (EBNAME, EBADRS1, EBADRS2, EBADRS3, EBADRS4)'
     /* + N' WITH (ONLINE = ON)' */      /* Enterprise فقط */
     + N';' + CHAR(10)
FROM sys.tables AS t
JOIN dbo.TBL_Branches AS b ON b.TableName = t.name
WHERE EXISTS (SELECT 1 FROM sys.columns AS c
              WHERE c.object_id = t.object_id AND c.name = N'EBBR')
  AND EXISTS (SELECT 1 FROM sys.columns AS c
              WHERE c.object_id = t.object_id AND c.name = N'EBCLNT')
  AND EXISTS (SELECT 1 FROM sys.columns AS c
              WHERE c.object_id = t.object_id AND c.name = N'EBNAME')
  AND NOT EXISTS (
        SELECT 1
        FROM sys.indexes AS i
        JOIN sys.index_columns AS ic
          ON ic.object_id = i.object_id AND ic.index_id = i.index_id
        JOIN sys.columns AS c
          ON c.object_id = ic.object_id AND c.column_id = ic.column_id
        WHERE i.object_id = t.object_id
          AND ic.is_included_column = 0
          AND ((ic.key_ordinal = 1 AND c.name = N'EBBR')
            OR (ic.key_ordinal = 2 AND c.name = N'EBCLNT'))
        GROUP BY i.index_id
        HAVING COUNT(*) = 2
  );

IF @ddl = N''
    PRINT N'مفيش حاجة تتعمل: كل جدول فرع عنده فهرس مفتاحه (EBBR, EBCLNT).';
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
