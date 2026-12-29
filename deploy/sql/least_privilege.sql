/*
  حساب ودور التشغيل بأقل صلاحية ممكنة.

  المشكلة (B5): كل المستخدمين بيشغّلوا البرنامج بنفس حساب قاعدة البيانات، والحساب
  ده محتاج CREATE TABLE (عشان الجداول النظامية بتتعمل أول مرة) و DELETE (عشان
  تنضيف السجل القديم). يعني أي مستخدم — أو أي برنامج على جهازه — يقدر يمسح جدول
  إنتاج.

  الحل: الأدمن يشغّل create_system_tables.sql مرة واحدة، وبعدها الحساب ده محتاج
  الصلاحيات اللي تحت بس.

  التشغيل (بصلاحية securityadmin أو sysadmin):
      sqlcmd -S <server> -d <database> -i least_privilege.sql -E ^
             -v AppLogin="FGS_APP" AppPassword="<كلمة سر قوية>"

  ==========================================================================
  كل عملية بيعملها البرنامج وقت التشغيل، والصلاحية اللي محتاجها، ومصدرها
  ==========================================================================

  | العملية في الكود                          | الصلاحية            | من السكربت |
  | ----------------------------------------- | ------------------- | ---------- |
  | audit_log.SqlSink.write_batch (INSERT)     | INSERT على FGS_APP_LOG | القسم 2 |
  | audit_log.SqlSink.ensure_table (IF OBJECT_ID) | SELECT على FGS_APP_LOG | القسم 2 |
  | audit_log.SqlSink.purge (DELETE)           | DELETE على FGS_APP_LOG | القسم 2 (أو job في القسم 4) |
  | etl_db.publish / count_new (فهرس التكرار)  | SELECT, INSERT على SYS_ROW_INDEX | القسم 2 |
  | etl_db.start_run / finish_run              | INSERT, UPDATE, SELECT على SYS_RUNS | القسم 2 |
  | etl_db.record_file / history               | INSERT, SELECT على SYS_FILES_LOG | القسم 2 |
  | INFORMATION_SCHEMA.COLUMNS (فحص الأعمدة)   | بيتغطى تلقائياً بأي صلاحية على الجدول | — |
  | etl_db.ensure_table / stage / publish / drop_table_if_exists (جداول الوجهة والـ staging) | CREATE TABLE, ALTER, INSERT, SELECT, DROP | **مش في السكربت** — القسم 3-ب |
  | access_migrator (sp_rename / ALTER / DROP) | ALTER على الجداول + EXECUTE sp_rename | **مش في السكربت** — القسم 3-ج، بحساب ترحيل منفصل |
  | شاشات الاستعلام (SELECT على جداول البنك)   | SELECT | **مش في السكربت** — القسم 3-أ |
  | sp_getapplock / sp_releaseapplock          | EXECUTE (ممنوحة لـ public افتراضياً) | مش محتاجة grant |

  يعني: السكربت ده لوحده **ما بيكفيش** للـ ETL ولا لترحيل Access ولا لشاشات
  الاستعلام. القسم 3 بيقول بالظبط إيه اللي لسه محتاج صلاحية أعلى، ومين يدّيها.
  اللي بيغطيه السكربت كامل هو السجل وجداول النظام.
*/

SET NOCOUNT ON;
GO

/* ---------------------------------------------------------------
   1) الـ login وحساب قاعدة البيانات
   --------------------------------------------------------------- */
IF NOT EXISTS (SELECT 1 FROM sys.server_principals WHERE name = '$(AppLogin)')
BEGIN
    CREATE LOGIN [$(AppLogin)] WITH PASSWORD = N'$(AppPassword)',
        CHECK_POLICY = ON, CHECK_EXPIRATION = ON;
END
GO

IF NOT EXISTS (SELECT 1 FROM sys.database_principals WHERE name = '$(AppLogin)')
BEGIN
    CREATE USER [$(AppLogin)] FOR LOGIN [$(AppLogin)];
END
GO

/* ---------------------------------------------------------------
   2) دور التشغيل — الصلاحيات اللي البرنامج محتاجها فعلاً
   --------------------------------------------------------------- */
IF NOT EXISTS (SELECT 1 FROM sys.database_principals WHERE name = 'FGS_RUNTIME' AND type = 'R')
BEGIN
    CREATE ROLE FGS_RUNTIME AUTHORIZATION dbo;
END
GO

/* السجل: كتابة وقراءة وتنضيف.
   DELETE موجود هنا عشان البرنامج بينضف السجل بنفسه (retention_days) — من غيره
   التنضيف بيقف ويبقى محتاج الـ job في القسم 4. لو عايز تشيله، شوف القسم 4. */
GRANT INSERT, SELECT, DELETE ON dbo.FGS_APP_LOG TO FGS_RUNTIME;
GO

/* جداول النظام: البرنامج بيقرا ويكتب فيها. فهرس التكرار محتاج INSERT و SELECT
   بس (الصفوف مبتتعدلش ومبتتمسحش). */
GRANT SELECT, INSERT ON dbo.SYS_ROW_INDEX TO FGS_RUNTIME;
GO
GRANT SELECT, INSERT ON dbo.SYS_FILES_LOG TO FGS_RUNTIME;
GO
GRANT SELECT, INSERT, UPDATE ON dbo.SYS_RUNS TO FGS_RUNTIME;
GO

ALTER ROLE FGS_RUNTIME ADD MEMBER [$(AppLogin)];
GO

/* ---------------------------------------------------------------
   3) اللي لازم يتحدد يدوياً — ومفيش طريقة نعرفه من الكود
   --------------------------------------------------------------- */

/* أ) قراءة جداول البنك اللي شاشات الاستعلام بتقراها.
      من غير الصلاحية دي كل شاشة استعلام بترجع خطأ "مفيش صلاحية".
      أسماء الجداول بتختلف من قاعدة لقاعدة، فالأدمن يختار:

      GRANT SELECT ON SCHEMA::dbo TO FGS_RUNTIME;                 -- الأوسع
      -- أو أدق، مثال:
      GRANT SELECT ON dbo.TBL_client_name TO FGS_RUNTIME;
      GRANT SELECT ON dbo.TBL_Branches    TO FGS_RUNTIME;

      الأدق: دور FGS_READONLY على جداول الاستعلام بس، وضيف FGS_RUNTIME كعضو فيه.
*/

/* ب) الـ ETL: بيعمل جداول وجهة (TBL_<folder>) وجداول staging، وبيزود أعمدة،
      وبيمسح الـ staging بعد النشر. ده DDL حقيقي.

      **db_ddladmin مش الحل الموصى به.** الدور ده بيسمح بتعديل وإسقاط أي جدول
      في القاعدة — بما فيها جداول البنك نفسها. وباسورد الحساب بيتقرا من ملف
      الإعدادات المشترك، فأي تسريب للباسورد يبقى تسريب صلاحية على كل القاعدة.
      ما تدّيش الدور ده لحساب التشغيل اليومي.

      المسار الموصى به — الأدمن بيعمل جداول الوجهة مرة واحدة، والحساب بيمشي
      على DML بس:

      1) الأدمن يعمل جدول الوجهة لكل مجلد مصدر (نفس شكل البرنامج: أعمدة
         NVARCHAR(MAX) + SYS_FOLDER و SYS_FILE و SYS_CREATED و SYS_HASH
         و SYS_ID IDENTITY)، وبعده:

         GRANT SELECT, INSERT, DELETE ON SCHEMA::dbo TO FGS_RUNTIME;  -- لو مقبول
         -- أو أدق، على الجداول نفسها:
         -- GRANT SELECT, INSERT, DELETE ON dbo.TBL_<folder> TO FGS_RUNTIME;

      2) الـ staging: البرنامج بيعمل جدول STG_* لكل تشغيل ويمسحه بعد النشر.
         من غير CREATE TABLE على السكيمة، التشغيل بيفشل. الحل الأنضف: سكيمة
         مخصصة للـ staging:

         CREATE SCHEMA fgs_stg AUTHORIZATION dbo;
         GRANT CREATE TABLE, ALTER, SELECT, INSERT, DELETE ON SCHEMA::fgs_stg TO FGS_RUNTIME;

         (السكيمة دي محتاجة تعديل في الكود: etl_db بيعمل الجداول في dbo
         النهارده. لحد ما يتغيّر، الخيار الوحيد لـ staging هو CREATE TABLE على
         dbo — وده أقل خطر بكتير من db_ddladmin لأنه مالوش علاقة بجداول
         موجودة.)

      3) لو الأدمن مش عايز يعمل الجداول بإيده: أدّي
         GRANT CREATE TABLE, ALTER ON SCHEMA::dbo TO FGS_RUNTIME;
         وده **مش** db_ddladmin (مالوش سيطرة على جداول تانية بنفس الاتساع)،
         بس لسه بيسمح بتعديل جداول dbo الموجودة. سجّل القرار ده كتابةً.

      ملاحظة: البرنامج بيعمل الجداول النظامية لو مش موجودة (fallback)، فلو
      الحساب مالوش CREATE TABLE والجداول مش موجودة، المحاولة بتفشل والبرنامج
      بيكمل بالملف المحلي ويكتب التحذير. عشان تشيل الـ DDL من الحساب: شغّل
      create_system_tables.sql الأول.
*/

/* ج) ترحيل Access: بيغيّر أسماء جداول إنتاج (sp_rename) وبيعمل ALTER و DROP.
      ده أثقل صلاحية في البرنامج، ومستحيل يبقى على حساب المستخدم العادي:

      ALTER ROLE db_ddladmin ADD MEMBER [<حساب الترحيل>];
      GRANT EXECUTE ON dbo.sp_rename TO [<حساب الترحيل>];   -- لو مش متاح لـ public

      التوصية: حساب ترحيل منفصل، بيتشغّل من سيرفر إدارة مش من سيتركس، وفي
      نافذة تغيير معتمدة.
*/

/* ---------------------------------------------------------------
   4) تنضيف السجل: DELETE من الحساب أو job على السيرفر (اختار واحد)
   --------------------------------------------------------------- */

/* الوضع الافتراضي (زي ما البرنامج بيعمل النهاردة): الحساب عنده DELETE على
   FGS_APP_LOG (القسم 2)، والبرنامج بينضف أول ما يتصل.

   لو عايز تشيل DELETE من الحساب (أقل صلاحية):
     1. شغّل الـ job ده.
     2. وبعدها:  REVOKE DELETE ON dbo.FGS_APP_LOG TO FGS_RUNTIME;
   البرنامج هيحاول ينضف، يفشل، ويكتب التحذير في last_error ويكمل — مفيش outage،
   بس التنضيف يبقى مسؤولية الـ job.

   USE msdb;
   GO
   EXEC dbo.sp_add_job @job_name = N'FGS_APP_LOG_retention';
   EXEC dbo.sp_add_jobstep
        @job_name = N'FGS_APP_LOG_retention',
        @step_name = N'purge',
        @command = N'DELETE TOP (10000) FROM dbo.FGS_APP_LOG WHERE TS < DATEADD(day, -30, GETDATE());',
        @database_name = N'<اسم قاعدة البيانات>';
   EXEC dbo.sp_add_schedule @schedule_name = N'FGS_APP_LOG_retention_daily',
        @freq_type = 4, @freq_interval = 1, @active_start_time = 020000;
   EXEC dbo.sp_attach_schedule @job_name = N'FGS_APP_LOG_retention',
        @schedule_name = N'FGS_APP_LOG_retention_daily';
   EXEC dbo.sp_add_jobserver @job_name = N'FGS_APP_LOG_retention';
   GO
*/

/* ---------------------------------------------------------------
   4-ج) شاشة «حركة أوراق مالية»: زرارَي إضافة وخصم
   ---------------------------------------------------------------
   الشاشة دي أول شاشة في البرنامج بتكتب على بيانات البنك: بتعدّل رصيد الأسهم
   (FSHR) في جدول التحديث، وبتضيف سجل حركة في جدول السجل. الحساب اللي البرنامج
   بيشتغل بيه معاه SELECT بس على dbo، فمن غير السطرين دول الحفظ بيرجع خطأ
   صلاحية (229) والشاشة بتقولها للموظف.

   أقل صلاحية عملية: UPDATE على جدول التحديث كله، مش منحة على العمود FSHR
   لوحده، لأن منحة العمود بتتكسر أول ما الحفظ يحتاج عمود تاني في نفس الجدول،
   وINSERT على جدول السجل، من غير DELETE ومن غير DDL. الأسماء زي
   screen_queries.SECURITIES_BALANCE_TABLE وSECURITIES_HISTORY_TABLE.
*/
IF OBJECT_ID(N'dbo.tbl_companiestransactionUpdate') IS NOT NULL
    GRANT SELECT, UPDATE ON dbo.tbl_companiestransactionUpdate TO FGS_RUNTIME;
ELSE
    PRINT N'تحذير: جدول tbl_companiestransactionUpdate مش موجود — راجع اسمه مع العميل قبل الشاشة.';
GO
/* جداول شركات الأوراق المالية: شاشة «تسجيل شركات الأوراق المالية».
   - Tbl_companiesBrokerage: قراءة + إضافة سجل جديد (التعديل بيسجل سجل جديد).
   - tbl_Savedcompaniesbrokerage: قراءة + إضافة سجل جديد (الإضافة).
   مفيش UPDATE ومفيش DELETE: كل حفظ بيسجل سجل جديد والتاريخ بيتحفظ. */
IF OBJECT_ID(N'dbo.Tbl_companiesBrokerage') IS NOT NULL
    GRANT SELECT, INSERT ON dbo.Tbl_companiesBrokerage TO FGS_RUNTIME;
ELSE
    PRINT N'تحذير: جدول Tbl_companiesBrokerage مش موجود — راجع اسمه مع العميل قبل الشاشة.';
GO
IF OBJECT_ID(N'dbo.tbl_Savedcompaniesbrokerage') IS NOT NULL
    GRANT SELECT, INSERT ON dbo.tbl_Savedcompaniesbrokerage TO FGS_RUNTIME;
ELSE
    PRINT N'تحذير: جدول tbl_Savedcompaniesbrokerage مش موجود — راجع اسمه مع العميل قبل الشاشة.';
GO

/* قائمة العملات: من غيرها البحث مابيبدأش أصلاً (العملة جزء من المفتاح). */
IF OBJECT_ID(N'dbo.TBL_Currency') IS NOT NULL
    GRANT SELECT ON dbo.TBL_Currency TO FGS_RUNTIME;
ELSE
    PRINT N'تحذير: جدول TBL_Currency مش موجود — راجع اسمه مع العميل قبل الشاشة.';
GO

IF OBJECT_ID(N'dbo.tbl_companiestransactionsHistory') IS NOT NULL
    GRANT SELECT, INSERT ON dbo.tbl_companiestransactionsHistory TO FGS_RUNTIME;
ELSE
    PRINT N'تحذير: جدول tbl_companiestransactionsHistory مش موجود — راجع اسمه مع العميل قبل الشاشة.';
GO

/* ---------------------------------------------------------------
   5) قراءة السجل للدعم
   --------------------------------------------------------------- */
IF NOT EXISTS (SELECT 1 FROM sys.database_principals WHERE name = 'FGS_SUPPORT_READER' AND type = 'R')
BEGIN
    CREATE ROLE FGS_SUPPORT_READER AUTHORIZATION dbo;
END
GO
GRANT SELECT ON dbo.FGS_APP_LOG TO FGS_SUPPORT_READER;
GO
/* بعد كده ضيف فريق الدعم للدور ده:
   ALTER ROLE FGS_SUPPORT_READER ADD MEMBER [<domain group>];
   وبكده المستخدمين العاديين (اللي بيشغّلوا البرنامج) مش قادرين يقراوا السجل
   اللي بيتكلم عنهم. */

PRINT 'دور التشغيل جاهز. لسه محتاج: SELECT على جداول البنك (3-أ)، و DDL للـ ETL (3-ب)، وحساب ترحيل (3-ج).';
GO
