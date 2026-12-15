/*
  تشخيص سرعة استعلام اسم العميل على جدول الفرع (EBBR + EBCLNT).

  الاستعلام اللي في الكود (statement_balance.client_header_cancelled_query):
      SELECT TOP 1 EBNAME, EBADRS1, EBADRS2, EBADRS3, EBADRS4
      FROM [dbo].[TBL_cairo]
      WHERE EBBR = 1 AND EBCLNT = 19152
        AND EBNAME IS NOT NULL AND EBNAME <> ''

  وقبله كان:
      SELECT DISTINCT EBname, EBADRS3, EBADRS4 FROM [dbo].[TBL_cairo] WHERE EBCLNT = 19152
  اللي رجع [HY00] Query timeout expired على العميل 19152.

  الملف ده للقراءة بس: مابيغيّرش أي حاجة ومابيعملش أي فهرس.
      sqlcmd -S <server> -d FIB -i deploy\sql\diagnose_header_lookup.sql -E

  حاجتين معروفين من غير الداتابيز:
  - المهلة دي تنفيذ مش انتظار: البرنامج بيحط LOCK_TIMEOUT 5000 على كل اتصال
    (database.py)، فأي انتظار قفل كان طلع خطأ 1222 قبل مهلة الاستعلام. يعني
    الاستعلام نفسه بياخد وقت، مش مستني حد.
  - استعلام الاسم العادي (BCLNT) على نفس الجدول بيرجع بسرعة لنفس العملاء،
    فالمشكلة في عمود البحث، مش في الجدول.

  الأقسام:
  1) هل فيه فهرس بيبدأ بـEBBR أو EBCLNT؟
  2) أنواع الأعمدة (التحويل الضمني بيمنع استخدام الفهرس)
  3) حجم الجدول
  4) قراءات ووقت الاستعلام الحقيقيين: الاستعلام الجديد، وعميل مش موجود
  5) الفهرس المطلوب في deploy\sql\index_header_lookup.sql — شغّله وبعدين
     كرر القسم 4 وقارن logical reads.
*/

SET NOCOUNT ON;

/* غيّر الاسم ده لو الفرع اللي بيقع عنده ليه جدول تاني (TBL_Branches.TableName). */
DECLARE @tbl sysname = N'TBL_cairo';

PRINT N'--- 1) الفهارس اللي فيها EBBR أو EBCLNT أو الأعمدة المعروضة ---';
SELECT i.name              AS index_name,
       i.type_desc         AS index_type,
       i.is_unique,
       c.name              AS column_name,
       ic.key_ordinal,
       ic.is_included_column
FROM sys.indexes AS i
JOIN sys.index_columns AS ic
  ON ic.object_id = i.object_id AND ic.index_id = i.index_id
JOIN sys.columns AS c
  ON c.object_id = ic.object_id AND c.column_id = ic.column_id
WHERE i.object_id = OBJECT_ID(N'dbo.' + @tbl)
  AND c.name IN (N'EBBR', N'EBCLNT', N'EBNAME', N'EBADRS1', N'EBADRS2',
                 N'EBADRS3', N'EBADRS4', N'BCLNT', N'Bname')
ORDER BY i.index_id, ic.key_ordinal;
GO

PRINT N'--- 2) أنواع الأعمدة: لو EBBR/EBCLNT نوعهم مش نوع الپارامتر، المقارنة بتحوّل العمود والفهرس مابيتستخدمش ---';
SELECT c.name            AS column_name,
       t.name            AS data_type,
       c.max_length,
       c.precision,
       c.scale,
       c.is_nullable,
       c.is_computed,
       cc.definition     AS computed_definition
FROM sys.columns AS c
JOIN sys.types AS t ON t.user_type_id = c.user_type_id
LEFT JOIN sys.computed_columns AS cc
  ON cc.object_id = c.object_id AND cc.column_id = c.column_id
WHERE c.object_id = OBJECT_ID(N'dbo.' + @tbl)
  AND c.name IN (N'EBBR', N'EBCLNT', N'EBNAME', N'EBADRS1', N'EBADRS2',
                 N'EBADRS3', N'EBADRS4', N'BCLNT', N'Bname');
GO

PRINT N'--- 3) حجم الجدول ---';
SELECT SUM(p.rows)                       AS row_count,
       SUM(a.total_pages) * 8 / 1024.0   AS size_mb,
       SUM(a.used_pages) * 8 / 1024.0    AS used_mb
FROM sys.partitions AS p
LEFT JOIN sys.allocation_units AS a ON a.container_id = p.hobt_id
WHERE p.object_id = OBJECT_ID(N'dbo.' + @tbl)
  AND p.index_id IN (0, 1);
GO

PRINT N'--- 4أ) الاستعلام الجديد: عميل موجود (19152) ---';
SET STATISTICS IO ON;
SET STATISTICS TIME ON;
DECLARE @new nvarchar(max) =
    N'SELECT TOP 1 EBNAME, EBADRS1, EBADRS2, EBADRS3, EBADRS4 FROM dbo.'
    + QUOTENAME(@tbl)
    + N' WHERE EBBR = 1 AND EBCLNT = 19152 AND EBNAME IS NOT NULL AND EBNAME <> '''';';
EXEC sp_executesql @new;
SET STATISTICS IO OFF;
SET STATISTICS TIME OFF;
GO

PRINT N'--- 4ب) نفس الاستعلام لعميل مش موجود: دي الحالة اللي TOP 1 لوحده مش بينقذها ---';
SET STATISTICS IO ON;
SET STATISTICS TIME ON;
DECLARE @none nvarchar(max) =
    N'SELECT TOP 1 EBNAME, EBADRS1, EBADRS2, EBADRS3, EBADRS4 FROM dbo.'
    + QUOTENAME(@tbl)
    + N' WHERE EBBR = 1 AND EBCLNT = -1 AND EBNAME IS NOT NULL AND EBNAME <> '''';';
EXEC sp_executesql @none;
SET STATISTICS IO OFF;
SET STATISTICS TIME OFF;
GO

PRINT N'--- 5) بعد ما تشغّل index_header_lookup.sql، كرر 4أ و4ب: المفروض logical reads تنزل لصفوف قليلة ---';
