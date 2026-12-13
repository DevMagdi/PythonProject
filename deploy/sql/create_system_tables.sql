/*
  إنشاء الجداول النظامية قبل أول تشغيل (بدل ما البرنامج يعملها بنفسه).

  ليه: البرنامج بيعمل الجدول ده أول مرة لوحده، وده معناه إن حساب التشغيل لازم
  تكون عنده صلاحية CREATE TABLE — وكل مستخدم بيشغّل البرنامج بيورث الصلاحية دي.
  لو الأدمن شغّل الملف ده مرة واحدة، حساب التشغيل مش محتاج أي DDL.

  التشغيل (بصلاحية أدمن على قاعدة البيانات):
      sqlcmd -S <server> -d <database> -i create_system_tables.sql -E

  آمن لو اتشغّل أكتر من مرة: كل جملة متغلفة بـ IF OBJECT_ID(...) IS NULL.
  لو الجداول موجودة بالفعل من تشغيل سابق، الملف مش بيلمسها.
*/

SET NOCOUNT ON;
GO

/* ---------------------------------------------------------------
   جدول سجل الخطوات — نفس التعريف اللي في audit_log.SqlSink
   --------------------------------------------------------------- */
IF OBJECT_ID('dbo.FGS_APP_LOG', 'U') IS NULL
BEGIN
    CREATE TABLE dbo.FGS_APP_LOG (
        LOG_ID BIGINT IDENTITY(1,1) PRIMARY KEY,
        TS DATETIME2(3) NOT NULL,
        USER_NAME NVARCHAR(128) NULL,
        MACHINE NVARCHAR(128) NULL,
        SESSION_ID NVARCHAR(64) NULL,
        CORRELATION_ID NVARCHAR(64) NULL,
        SCREEN NVARCHAR(128) NULL,
        STEP NVARCHAR(128) NULL,
        LEVEL NVARCHAR(16) NULL,
        STATUS NVARCHAR(16) NULL,
        DESCRIPTION NVARCHAR(1000) NULL,
        SQL_TEXT NVARCHAR(4000) NULL,
        PARAMS_MASKED NVARCHAR(2000) NULL,
        ROW_COUNT INT NULL,
        DURATION_MS INT NULL,
        RUN_ID NVARCHAR(64) NULL,
        DETAIL NVARCHAR(2000) NULL
    );
END
GO

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_FGS_APP_LOG_TS' AND object_id = OBJECT_ID('dbo.FGS_APP_LOG'))
    CREATE INDEX IX_FGS_APP_LOG_TS ON dbo.FGS_APP_LOG (TS DESC);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_FGS_APP_LOG_USER' AND object_id = OBJECT_ID('dbo.FGS_APP_LOG'))
    CREATE INDEX IX_FGS_APP_LOG_USER ON dbo.FGS_APP_LOG (USER_NAME, TS DESC);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_FGS_APP_LOG_SCREEN' AND object_id = OBJECT_ID('dbo.FGS_APP_LOG'))
    CREATE INDEX IX_FGS_APP_LOG_SCREEN ON dbo.FGS_APP_LOG (SCREEN, STEP, TS DESC);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_FGS_APP_LOG_CORR' AND object_id = OBJECT_ID('dbo.FGS_APP_LOG'))
    CREATE INDEX IX_FGS_APP_LOG_CORR ON dbo.FGS_APP_LOG (CORRELATION_ID);
GO

/* ---------------------------------------------------------------
   جداول نظام الـ ETL — نفس التعريف اللي في etl_db.SqlTarget
   --------------------------------------------------------------- */
IF OBJECT_ID('dbo.SYS_ROW_INDEX', 'U') IS NULL
BEGIN
    CREATE TABLE dbo.SYS_ROW_INDEX (
        DESTINATION NVARCHAR(255) NOT NULL,
        SYS_HASH CHAR(64) NOT NULL,
        CREATED_AT DATETIME NOT NULL DEFAULT GETDATE(),
        CONSTRAINT PK_SYS_ROW_INDEX PRIMARY KEY (DESTINATION, SYS_HASH)
    );
END
GO

IF OBJECT_ID('dbo.SYS_FILES_LOG', 'U') IS NULL
BEGIN
    CREATE TABLE dbo.SYS_FILES_LOG (
        ID INT IDENTITY(1,1) PRIMARY KEY,
        RUN_ID NVARCHAR(64) NULL,
        FILE_NAME NVARCHAR(255) NULL,
        ROW_COUNT INT NULL,
        REJECT_COUNT INT NULL,
        STATUS NVARCHAR(50) NULL,
        MESSAGE NVARCHAR(1000) NULL,
        PROCESSED_AT DATETIME DEFAULT GETDATE()
    );
END
GO

IF OBJECT_ID('dbo.SYS_RUNS', 'U') IS NULL
BEGIN
    CREATE TABLE dbo.SYS_RUNS (
        RUN_ID NVARCHAR(64) NOT NULL PRIMARY KEY,
        ROOT_FOLDER NVARCHAR(500) NULL,
        DESTINATION NVARCHAR(255) NULL,
        STARTED_AT DATETIME NOT NULL DEFAULT GETDATE(),
        FINISHED_AT DATETIME NULL,
        STATUS NVARCHAR(50) NULL,
        TOTAL_NEW INT NULL,
        TOTAL_REJECTS INT NULL,
        SUMMARY NVARCHAR(2000) NULL
    );
END
GO

PRINT 'الجداول النظامية جاهزة.';
GO

/* ---------------------------------------------------------------
   جدول الصفوف المرفوضة — الصف نفسه، مش العدد بس.

   البرنامج بيحتفظ بأول ٥٠ صف مرفوض لكل ملف (الصف + السبب)، والعدد الكامل
   بيفضل في SYS_FILES_LOG.REJECT_COUNT. لو الحساب مالوش صلاحية إنشاء، البرنامج
   بيكمل ويكتب تحذير — السكربت ده بيوفّر الجدول مقدمًا بدل ما يحتاج DDL.
   --------------------------------------------------------------- */
IF OBJECT_ID('dbo.SYS_REJECTED_ROWS', 'U') IS NULL
BEGIN
    CREATE TABLE dbo.SYS_REJECTED_ROWS (
        REJECT_ID BIGINT IDENTITY(1,1) PRIMARY KEY,
        RUN_ID NVARCHAR(50) NOT NULL,
        DESTINATION NVARCHAR(255) NOT NULL,
        FILE_NAME NVARCHAR(255) NOT NULL,
        REASON NVARCHAR(400) NOT NULL,
        ROW_DATA NVARCHAR(MAX) NULL,
        TS DATETIME2(3) NOT NULL
    );
    CREATE INDEX IX_SYS_REJECTED_ROWS_RUN ON dbo.SYS_REJECTED_ROWS (RUN_ID);
END
GO

/* ---------------------------------------------------------------
   جدول تسميات الأعمدة العربية — بديل صف الترويسة المزروع في جدول البيانات.
   --------------------------------------------------------------- */
IF OBJECT_ID('dbo.SYS_COLUMN_LABELS', 'U') IS NULL
BEGIN
    CREATE TABLE dbo.SYS_COLUMN_LABELS (
        DESTINATION NVARCHAR(255) NOT NULL,
        COLUMN_NAME NVARCHAR(255) NOT NULL,
        LABEL_AR NVARCHAR(400) NULL,
        UPDATED_AT DATETIME2(3) NOT NULL,
        CONSTRAINT PK_SYS_COLUMN_LABELS PRIMARY KEY (DESTINATION, COLUMN_NAME)
    );
END
GO
