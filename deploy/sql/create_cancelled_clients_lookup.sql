/*
  جدول الأسماء الملغاة — بديل البحث في أعمدة nvarchar(max) على جدول الحركات.

  ليه:
  - البرنامج بيقرا اسم العميل الملغي من جدول الفرع بمفتاحين: EBBR + EBCLNT.
  - الأعمدة دي — ومعاها EBNAME — نوعها nvarchar(max)، وSQL Server بيرفض أي
    فهرس عليها:
        Msg 1919: Column 'EBBR' in table 'TBL_cairo' is of a type that is
                  invalid for use as a key column in an index.
  - يعني كل بحث عن اسم عميل ملغي = مسح كامل لجدول الحركات. على TBL_cairo ده
    ٥٦ مليون صف، ومفيش مهلة استعلام تكفي (شكوى العميل 19152).

  الحل: جدول صغير مفهرس (EBBR, EBCLNT) بيتحدث مرة كل يوم بليل، والشاشات بتقرا
  منه. جدول الحركات مايتلمسش خالص، ومفيش أي تغيير في هيكله.

  اللي بيعمله الملف:
  1) بينشئ dbo.TBL_CancelledClients بمفتاح أساسي (EBBR, EBCLNT).
  2) بيدي SELECT لدور التشغيل FGS_RUNTIME لو الدور موجود.
  3) بينشئ dbo.usp_RefreshCancelledClients اللي بيبني الجدول من TBL_cairo.

  التشغيل (بصلاحية أدمن على قاعدة البنك):
      sqlcmd -S <server> -d <database> -i create_cancelled_clients_lookup.sql -E

  آمن لو اتشغّل أكتر من مرة: الجدول مايتلمسش لو موجود، والإجراء بيتبني بـCREATE أول
  مرة وبـALTER بعد كده (مش CREATE OR ALTER، عشان يشتغل على إصدارات أقدم من
  2016 SP1).

  بعد الإنشاء شغّل الإجراء مرة واحدة عشان الجدول يتملى — أول تشغيل بيقرا جدول
  الحركات كله، فخليه في نافذة صيانة:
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
   - بناء النسخة الجديدة في جدول مؤقت (Stage) بره أي ترانزاكشن على الجدول
     اللي الشاشات بتقرا منه: القراءة الطويلة (مسح TBL_cairo) مابتمسكش قفل على
     الجدول الأساسي.
   - بعدين تبديل المحتوى في ترانزاكشن قصير: القارئ بيشوف القديم لحد الـCOMMIT،
     فالجدول مايفضلش فاضي في النص حتى لو القراءة بتاعته وقعت في اللحظة دي.
   - لو المسح رجع صفر صف (داتا مش موجودة، عمود اتغير، صلاحية)، التحديث بيفشل
     بخطأ واضح والجدول القديم بيفضل زي ما هو — مابنمسحش بيانات ونستنى بكرة.

   الاسم الأحدث لكل عميل: أكبر SYS_ID (العمود اللي بيزيد مع كل صف جديد)، مش
   أول صف ولا آخر صف في الترتيب الفيزيائي. لو الجدول مش فيه SYS_ID، غيّر
   ORDER BY لحاجة بتزيد مع الوقت (زي ndatm) قبل ما تشغّل الملف.
   --------------------------------------------------------------- */
/* أول مرة: الإجراء مايكونش موجود، فبننشئ هيكل فاضي بـCREATE، وبعده الـALTER
   بيحط الجسم الحقيقي. المرات اللي بعدها الـCREATE بيتخطى والـALTER لوحده
   بيشتغل — وده اللي بيخلي الملف آمن لو اتشغّل مرتين، ويشتغل على أي إصدار. */
IF OBJECT_ID('dbo.usp_RefreshCancelledClients', 'P') IS NULL
    EXEC(N'CREATE PROCEDURE dbo.usp_RefreshCancelledClients AS BEGIN SET NOCOUNT ON; END');
GO

ALTER PROCEDURE dbo.usp_RefreshCancelledClients
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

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

    /* المسح الوحيد على جدول الحركات: مرة واحدة في اليوم، مش مع كل بحث.
       المفتاح بيتخزن مقصوص من المسافات، عشان اللي مكتوب ' 01' يتلاقى بـ'01'.
       الترتيب بـSYS_ID جوه مجموعة كل عميل، فالصف اللي اسمه أحدث هو اللي يفوز. */
    INSERT INTO dbo.TBL_CancelledClients_Stage
        (EBBR, EBCLNT, EBNAME, EBADRS1, EBADRS2, EBADRS3, EBADRS4)
    SELECT EBBR, EBCLNT, EBNAME, EBADRS1, EBADRS2, EBADRS3, EBADRS4
    FROM (
        SELECT SRC.*,
               ROW_NUMBER() OVER (PARTITION BY EBBR, EBCLNT ORDER BY SYS_ID DESC) AS RN
        FROM (
            SELECT
                CAST(LTRIM(RTRIM(EBBR))   AS NVARCHAR(20)) AS EBBR,
                CAST(LTRIM(RTRIM(EBCLNT)) AS NVARCHAR(20)) AS EBCLNT,
                LEFT(EBNAME,  200) AS EBNAME,
                LEFT(EBADRS1, 200) AS EBADRS1,
                LEFT(EBADRS2, 200) AS EBADRS2,
                LEFT(EBADRS3, 200) AS EBADRS3,
                LEFT(EBADRS4, 200) AS EBADRS4,
                SYS_ID
            FROM dbo.TBL_cairo
            WHERE EBCLNT IS NOT NULL AND LTRIM(RTRIM(EBCLNT)) <> ''
              AND EBBR   IS NOT NULL AND LTRIM(RTRIM(EBBR))   <> ''
              AND EBNAME IS NOT NULL AND LTRIM(RTRIM(EBNAME)) <> ''
        ) AS SRC
    ) AS RANKED
    WHERE RN = 1;

    DECLARE @rows BIGINT = (SELECT COUNT_BIG(*) FROM dbo.TBL_CancelledClients_Stage);

    IF @rows = 0
    BEGIN
        DROP TABLE dbo.TBL_CancelledClients_Stage;
        RAISERROR(N'التحديث رجع صفر صف: الجدول القديم زي ما هو. راجع أعمدة EBBR / EBCLNT / EBNAME في TBL_cairo.', 16, 1);
        RETURN;
    END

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
