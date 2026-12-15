/*
  تشخيص بطء استعلام اسم العميل على جدول الفرع (عمود EBCLNT).

  الاستعلام اللي بيقع:
      SELECT DISTINCT EBname, EBADRS3, EBADRS4 FROM [dbo].[TBL_cairo] WHERE EBCLNT = 19152
  بيرجع بعد 30 ثانية بخطأ:
      [HY00] Query timeout expired (0) (SQLExecDirectW)

  الملف ده للقراءة بس: مابيغيّرش أي حاجة ومابيعملش أي فهرس.
      sqlcmd -S <server> -d FIB -i deploy\sql\diagnose_header_lookup.sql -E

  حاجتين معروفين من غير الداتابيز:
  - المهلة دي تنفيذ مش انتظار: البرنامج بيحط LOCK_TIMEOUT 5000 على كل اتصال
    (database.py)، فأي انتظار قفل كان طلع خطأ 1222 قبل الـ30 ثانية. يعني
    الاستعلام نفسه بياخد وقت، مش مستني حد.
  - استعلام الاسم العادي (BCLNT) على نفس الجدول بيرجع بسرعة لنفس العملاء،
    فالمشكلة في عمود EBCLNT تحديداً: فهرس ناقص، أو مقارنة بتحوّل العمود.

  الأقسام:
  1) هل فيه فهرس على EBCLNT؟
  2) أنواع الأعمدة (التحويل الضمني بيمنع استخدام الفهرس)
  3) حجم الجدول
  4) قراءات ووقت الاستعلام الحقيقيين (الحالي مقابل TOP 1)
  5) الفهرس المطلوب في deploy\sql\index_header_lookup.sql
*/

SET NOCOUNT ON;

/* غيّر الاسم ده لو الفرع اللي بيقع عنده ليه جدول تاني (TBL_Branches.TableName). */
DECLARE @tbl sysname = N'TBL_cairo';

PRINT N'--- 1) الفهارس اللي فيها EBCLNT أو الأعمدة اللي الاستعلام بيستخدمها ---';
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
  AND c.name IN (N'EBCLNT', N'EBBR', N'EBNAME', N'EBADRS3', N'EBADRS4', N'BCLNT', N'Bname')
ORDER BY i.index_id, ic.key_ordinal;
GO

PRINT N'--- 2) أنواع الأعمدة: لو EBCLNT نص والپارامتر رقم، المقارنة بتحوّل العمود والفهرس مابيتستخدمش ---';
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
  AND c.name IN (N'EBCLNT', N'EBBR', N'BCLNT', N'EBNAME', N'EBADRS3', N'EBADRS4');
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

PRINT N'--- 4أ) الاستعلام الحالي (DISTINCT): لو logical reads قريبة من صفحات الجدول كله، ده مسح كامل ---';
SET STATISTICS IO ON;
SET STATISTICS TIME ON;
DECLARE @now nvarchar(max) =
    N'SELECT DISTINCT EBname, EBADRS3, EBADRS4 FROM dbo.' + QUOTENAME(@tbl) + N' WHERE EBCLNT = 19152;';
EXEC sp_executesql @now;
SET STATISTICS IO OFF;
SET STATISTICS TIME OFF;
GO

PRINT N'--- 4ب) نفس الاستعلام بـ TOP 1 (اللي بقى في الكود) ---';
SET STATISTICS IO ON;
SET STATISTICS TIME ON;
DECLARE @top nvarchar(max) =
    N'SELECT TOP 1 EBname, EBADRS3, EBADRS4 FROM dbo.' + QUOTENAME(@tbl)
    + N' WHERE EBCLNT = 19152 AND EBname IS NOT NULL AND EBname <> '''';';
EXEC sp_executesql @top;
SET STATISTICS IO OFF;
SET STATISTICS TIME OFF;
GO

PRINT N'--- 4ج) عميل مش موجود في الجدول: دي الحالة اللي TOP 1 لوحده مش بينقذها ---';
SET STATISTICS IO ON;
SET STATISTICS TIME ON;
DECLARE @none nvarchar(max) =
    N'SELECT TOP 1 EBname, EBADRS3, EBADRS4 FROM dbo.' + QUOTENAME(@tbl)
    + N' WHERE EBCLNT = -1 AND EBname IS NOT NULL AND EBname <> '''';';
EXEC sp_executesql @none;
SET STATISTICS IO OFF;
SET STATISTICS TIME OFF;
GO

PRINT N'--- 5) الفهرس المطلوب: deploy\sql\index_header_lookup.sql ---';
