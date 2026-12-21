/*
  جدول الأسماء الملغاة — بديل البحث في أعمدة nvarchar(max) على جداول الحركات.

  ليه:
  - البرنامج بيقرا اسم العميل الملغي من جدول الفرع بمفتاحين: EBBR + EBCLNT.
  - الأعمدة دي — ومعاها EBNAME — نوعها nvarchar(max)، وSQL Server بيرفض أي
    فهرس عليها:
        Msg 1919: Column 'EBBR' in table 'TBL_cairo' is of a type that is
                  invalid for use as a key column in an index.
  - يعني كل بحث عن اسم عميل ملغي = مسح كامل لجدول الحركات. على TBL_cairo ده
    ٥٦ مليون صف، ومفيش مهلة استعلام تكفي (شكوى العميل 19152).

  الحل: جدول صغير مفهرس (EBBR, EBCLNT) بيتحدث مرة كل يوم بليل، والشاشات بتقرا
  منه. جداول الحركات مايتلمسش خالص، ومفيش أي تغيير في هيكلها.

  مهم: البنك عنده جدول حركة لكل فرع (TBL_cairo، TBL_assyut، ...)، والأسماء
  الملغاة متوزعة عليهم كلهم. التحديث بيقرا من كل الجداول اللي في
  dbo.TBL_Branches واللي فيها أعمدة الملغاة — مش من TBL_cairo لوحده. لو قرا من
  جدول واحد بس، كل عميل ملغي في فرع تاني كان هيطلع «مش ملغي» من غير أي خطأ.

  اللي بيعمله الملف:
  1) بينشئ dbo.TBL_CancelledClients بمفتاح أساسي (EBBR, EBCLNT).
  2) بيدي SELECT لدور التشغيل FGS_RUNTIME لو الدور موجود.
  3) بينشئ dbo.usp_RefreshCancelledClients اللي بيبني الجدول من كل جداول الفروع.

  التشغيل (بصلاحية أدمن على قاعدة البنك):
      sqlcmd -S <server> -d <database> -i create_cancelled_clients_lookup.sql -E

  آمن لو اتشغّل أكتر من مرة: الجدول مايتلمسش لو موجود، والإجراء بيتبني بـCREATE
  أول مرة وبـALTER بعد كده (مش CREATE OR ALTER، عشان يشتغل على إصدارات أقدم من
  2016 SP1).

  بعد الإنشاء شغّل الإجراء مرة واحدة عشان الجدول يتملى — أول تشغيل بيقرا جداول
  الحركات كلها، فخليه في نافذة صيانة:
      EXEC dbo.usp_RefreshCancelledClients;
  التحديث اليومي بيتظبط بسكربت الجوب: cancelled_clients_nightly_job.sql.

  لحد ما الجدول يتملى، البرنامج بيفضل على الاستعلام القديم (البطيء) زي ما هو —
  مفيش شاشة بتقع ومفيش رد غلط.
*/

SET NOCOUNT ON;
GO

/* ---------------------------------------------------------------
   1) الجدول
   --------------------------------------------------------------- */
IF OBJECT_ID('dbo.TBL_CancelledClients', 'U') IS NULL
BEGIN
    CREATE TABLE dbo.TBL_CancelledClients (
        EBBR         NVARCHAR(20)  NOT NULL,
        EBCLNT       NVARCHAR(20)  NOT NULL,
        EBNAME       NVARCHAR(200) NULL,
        EBADRS1      NVARCHAR(200) NULL,
        EBADRS2      NVARCHAR(200) NULL,
        EBADRS3      NVARCHAR(200) NULL,
        EBADRS4      NVARCHAR(200) NULL,
        REFRESHED_AT DATETIME2(0)  NOT NULL
            CONSTRAINT DF_TBL_CancelledClients_AT DEFAULT SYSUTCDATETIME(),
        CONSTRAINT PK_TBL_CancelledClients PRIMARY KEY CLUSTERED (EBBR, EBCLNT)
    );
END
GO

/*
  أحجام الأعمدة مقصودة:
  - المفتاحين 20 حرف: أكواد الفروع 3 وأرقام العملاء 7-10، فالـ20 واسعة. لو
    فيه قيمة أطول من كده في الداتا، التحديث بيفشل بخطأ تقطيع واضح (8152) —
    أحسن من مفتاح متقطوع بيسكّت صفوف من غير ما حد ياخد باله.
  - الاسم والعنوان 200 حرف: بتتاخد بـLEFT(..., 200) وقت التحديث، فالاسم
    الطويل بيتقص مش بيوقف التحديث كله.
  - REFRESHED_AT: بيتكتب وقت كل تحديث، عشان تعرف من غير ما تفتح الجدول إذا
    كان الجوب شغال ولا واقف.
*/

/* ---------------------------------------------------------------
   2) صلاحية القراءة لحساب التشغيل (نفس الدور اللي في least_privilege.sql)
   --------------------------------------------------------------- */
IF EXISTS (SELECT 1 FROM sys.database_principals WHERE name = N'FGS_RUNTIME' AND type = 'R')
    GRANT SELECT ON dbo.TBL_CancelledClients TO FGS_RUNTIME;
GO

/* ---------------------------------------------------------------
   3) إعادة البناء

   الشكل:
   - قايمة جداول الفروع بتتبني من dbo.TBL_Branches + كتالوج النظام (نفس طريقة
     index_header_lookup.sql)، والشرط إن الجدول فيه EBBR وEBCLNT وEBNAME.
     أي جدول فيهم مش فيه SYS_ID بيوقف التحديث برسالة بتسمّي الجدول، بدل ما
     الترتيب يفشل بخطأ مش مفهوم أو ياخد اسم قديم.
   - كل جدول بيقرا منه بـUNION ALL، وبعدين صف واحد لكل (فرع، عميل): الأحدث
     بـSYS_ID.
   - البناء في جدول مؤقت (Stage) بره أي ترانزاكشن على الجدول اللي الشاشات
     بتقرا منه: القراءة الطويلة مابتمسكش قفل على الجدول الأساسي.
   - التبديل (مسح + إدخال) في ترانزاكشن واحد: القارئ بيشوف القديم لحد الـCOMMIT،
     فالجدول مايفضلش فاضي في النص.
   - لو المسح رجع صفر صف (داتا مش موجودة، عمود اتغير، صلاحية)، التحديث بيفشل
     بخطأ واضح والجدول القديم بيفضل زي ما هو — مابنمسحش بيانات ونستنى بكرة.
   --------------------------------------------------------------- */

/* أول مرة: الإجراء مايكونش موجود، فبننشئ هيكل بيرمي خطأ بـCREATE، وبعده الـALTER
   بيحط الجسم الحقيقي. المرات اللي بعدها الـCREATE بيتخطى والـALTER لوحده
   بيشتغل — وده اللي بيخلي الملف آمن لو اتشغّل مرتين، ويشتغل على أي إصدار.
   الهيكل بيرمي خطأ مش بيسكت: لو حد شغّل نص الملف بس (والـALTER ماشتغلش)،
   أول تنفيذ بيقول السبب بدل ما يعدي كأنه نجح. */
IF OBJECT_ID('dbo.usp_RefreshCancelledClients', 'P') IS NULL
    EXEC(N'CREATE PROCEDURE dbo.usp_RefreshCancelledClients AS BEGIN SET NOCOUNT ON; RAISERROR(N''usp_RefreshCancelledClients: جسم الإجراء الحقيقي لسه ماتنفذش — شغّل create_cancelled_clients_lookup.sql كامل'', 16, 1); END');
GO

ALTER PROCEDURE dbo.usp_RefreshCancelledClients
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    /* 1) جداول الفروع اللي فيها أعمدة الملغاة. */
    DECLARE @tables TABLE (schema_name sysname NOT NULL, table_name sysname NOT NULL);

    INSERT INTO @tables (schema_name, table_name)
    SELECT DISTINCT s.name, t.name
    FROM sys.tables AS t
    JOIN sys.schemas AS s ON s.schema_id = t.schema_id
    JOIN dbo.TBL_Branches AS b ON b.TableName = t.name
    WHERE EXISTS (SELECT 1 FROM sys.columns AS c
                  WHERE c.object_id = t.object_id AND c.name = N'EBBR')
      AND EXISTS (SELECT 1 FROM sys.columns AS c
                  WHERE c.object_id = t.object_id AND c.name = N'EBCLNT')
      AND EXISTS (SELECT 1 FROM sys.columns AS c
                  WHERE c.object_id = t.object_id AND c.name = N'EBNAME');

    IF NOT EXISTS (SELECT 1 FROM @tables)
    BEGIN
        RAISERROR(N'مفيش أي جدول فرع فيه EBBR وEBCLNT وEBNAME، ولا صف في dbo.TBL_Branches بيشاور على جدول فيه الأعمدة دي. الجدول القديم زي ما هو.', 16, 1);
        RETURN;
    END

    /* 2) SYS_ID لازم يكون موجود: عليه بيتحدد الاسم الأحدث. الخطأ بيسمّي الجدول. */
    DECLARE @missing_sys_id nvarchar(300);

    SELECT TOP 1 @missing_sys_id = QUOTENAME(schema_name) + N'.' + QUOTENAME(table_name)
    FROM @tables
    WHERE COL_LENGTH(QUOTENAME(schema_name) + N'.' + QUOTENAME(table_name), N'SYS_ID') IS NULL;

    IF @missing_sys_id IS NOT NULL
    BEGIN
        RAISERROR(N'الجدول %s مالوش عمود SYS_ID، فمش ممكن نعرف أنهي صف أحدث. الجدول القديم زي ما هو.', 16, 1, @missing_sys_id);
        RETURN;
    END

    IF OBJECT_ID('dbo.TBL_CancelledClients_Stage', 'U') IS NOT NULL
        DROP TABLE dbo.TBL_CancelledClients_Stage;

    CREATE TABLE dbo.TBL_CancelledClients_Stage (
        EBBR    NVARCHAR(20)  NOT NULL,
        EBCLNT  NVARCHAR(20)  NOT NULL,
        EBNAME  NVARCHAR(200) NULL,
        EBADRS1 NVARCHAR(200) NULL,
        EBADRS2 NVARCHAR(200) NULL,
        EBADRS3 NVARCHAR(200) NULL,
        EBADRS4 NVARCHAR(200) NULL
    );

    /* 3) نص القراءة: جزء لكل جدول فرع، وأعمدة العنوان بتتحط لو موجودة. */
    DECLARE @union nvarchar(max) = N'';
    DECLARE @sql nvarchar(max);
    DECLARE @full nvarchar(300);
    DECLARE @addr nvarchar(400);
    DECLARE @schema sysname;
    DECLARE @table sysname;

    DECLARE branch_tables CURSOR LOCAL FAST_FORWARD FOR
        SELECT schema_name, table_name FROM @tables ORDER BY schema_name, table_name;

    OPEN branch_tables;
    FETCH NEXT FROM branch_tables INTO @schema, @table;

    WHILE @@FETCH_STATUS = 0
    BEGIN
        SET @full = QUOTENAME(@schema) + N'.' + QUOTENAME(@table);

        SET @addr = N'';
        SET @addr = @addr + CASE WHEN COL_LENGTH(@full, N'EBADRS1') IS NULL
                                 THEN N'CAST(NULL AS NVARCHAR(200)) AS EBADRS1, '
                                 ELSE N'LEFT(EBADRS1, 200) AS EBADRS1, ' END;
        SET @addr = @addr + CASE WHEN COL_LENGTH(@full, N'EBADRS2') IS NULL
                                 THEN N'CAST(NULL AS NVARCHAR(200)) AS EBADRS2, '
                                 ELSE N'LEFT(EBADRS2, 200) AS EBADRS2, ' END;
        SET @addr = @addr + CASE WHEN COL_LENGTH(@full, N'EBADRS3') IS NULL
                                 THEN N'CAST(NULL AS NVARCHAR(200)) AS EBADRS3, '
                                 ELSE N'LEFT(EBADRS3, 200) AS EBADRS3, ' END;
        SET @addr = @addr + CASE WHEN COL_LENGTH(@full, N'EBADRS4') IS NULL
                                 THEN N'CAST(NULL AS NVARCHAR(200)) AS EBADRS4, '
                                 ELSE N'LEFT(EBADRS4, 200) AS EBADRS4, ' END;

        SET @union = @union + CASE WHEN @union = N'' THEN N'' ELSE N' UNION ALL ' END
            + N'SELECT CAST(LTRIM(RTRIM(EBBR)) AS NVARCHAR(20)) AS EBBR, '
            + N'CAST(LTRIM(RTRIM(EBCLNT)) AS NVARCHAR(20)) AS EBCLNT, '
            + N'LEFT(EBNAME, 200) AS EBNAME, '
            + @addr
            + N'SYS_ID FROM ' + @full
            + N' WHERE EBCLNT IS NOT NULL AND LEN(LTRIM(RTRIM(EBCLNT))) > 0'
            + N'   AND EBBR   IS NOT NULL AND LEN(LTRIM(RTRIM(EBBR)))   > 0'
            + N'   AND EBNAME IS NOT NULL AND LEN(LTRIM(RTRIM(EBNAME))) > 0';

        FETCH NEXT FROM branch_tables INTO @schema, @table;
    END

    CLOSE branch_tables;
    DEALLOCATE branch_tables;

    SET @sql = N'INSERT INTO dbo.TBL_CancelledClients_Stage '
             + N'(EBBR, EBCLNT, EBNAME, EBADRS1, EBADRS2, EBADRS3, EBADRS4) '
             + N'SELECT EBBR, EBCLNT, EBNAME, EBADRS1, EBADRS2, EBADRS3, EBADRS4 FROM ('
             + N'SELECT SRC.*, ROW_NUMBER() OVER (PARTITION BY EBBR, EBCLNT ORDER BY SYS_ID DESC) AS RN '
             + N'FROM (' + @union + N') AS SRC) AS RANKED WHERE RN = 1;';

    /* المسح الوحيد على جداول الحركات: مرة واحدة في اليوم، مش مع كل بحث. */
    EXEC sp_executesql @sql;

    DECLARE @rows BIGINT = (SELECT COUNT_BIG(*) FROM dbo.TBL_CancelledClients_Stage);

    IF @rows = 0
    BEGIN
        DROP TABLE dbo.TBL_CancelledClients_Stage;
        RAISERROR(N'التحديث رجع صفر صف: الجدول القديم زي ما هو. راجع أعمدة EBBR / EBCLNT / EBNAME في جداول الفروع.', 16, 1);
        RETURN;
    END

    /* 4) التبديل في ترانزاكشن قصير. */
    BEGIN TRANSACTION;

        DELETE FROM dbo.TBL_CancelledClients;

        INSERT INTO dbo.TBL_CancelledClients
            (EBBR, EBCLNT, EBNAME, EBADRS1, EBADRS2, EBADRS3, EBADRS4, REFRESHED_AT)
        SELECT EBBR, EBCLNT, EBNAME, EBADRS1, EBADRS2, EBADRS3, EBADRS4, SYSUTCDATETIME()
        FROM dbo.TBL_CancelledClients_Stage;

    COMMIT TRANSACTION;

    DROP TABLE dbo.TBL_CancelledClients_Stage;

    PRINT N'تم تحديث جدول الأسماء الملغاة: ' + CAST(@rows AS NVARCHAR(20)) + N' عميل.';
END
GO
