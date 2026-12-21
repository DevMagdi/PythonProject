/*
  الجوب اللي بيحدّث جدول الأسماء الملغاة كل يوم بليل.

  ليه: الجدول الصغير (dbo.TBL_CancelledClients) هو اللي بيخلي اسم العميل الملغي
  يرجع في لمح البصر بدل مسح ٥٦ مليون صف في جدول الحركة. المحتوى بيتبني من
  dbo.usp_RefreshCancelledClients (شوف create_cancelled_clients_lookup.sql).

  التشغيل (بصلاحية أدمن على msdb):
      sqlcmd -S <server> -d msdb -i cancelled_clients_nightly_job.sql -E

  قبل التشغيل:
  - غيّر @database_name لاسم قاعدة البنك (الافتراضي FIB).
  - غيّر @start_time لو عايز ميعاد تاني (الصيغة hhmmss، والافتراضي 01:00:00).
  - اتأكد إن الإجراء dbo.usp_RefreshCancelledClients موجود في القاعدة، وإن
    صاحب الجوب (owner) عنده صلاحية تنفيذه وSELECT على **كل** جداول الفروع
    (مش TBL_cairo لوحده — الإجراء بيقرا اللي في dbo.TBL_Branches كلهم، فحساب
    عنده صلاحية على جدول واحد بس هيفشل عند التاني).

  الملف آمن لو اتشغّل أكتر من مرة: بيشيل جوب بنفس الاسم وينشئه من جديد.
  الميعاد مختار جوه نافذة صيانة، لأن التشغيل بيقرا جداول الحركات كلها مرة واحدة
  (نفس التكلفة اللي البنك بيدفعها كل مرة حد بيدوّر على اسم عميل ملغي).
*/

USE msdb;
GO

SET NOCOUNT ON;

DECLARE @job_name      sysname = N'FGS - تحديث أسماء العملاء الملغاة';
DECLARE @schedule_name sysname = N'FGS - كل يوم 1 صباحاً';
DECLARE @database_name sysname = N'FIB';      /* ← اسم قاعدة البنك */
DECLARE @start_time    int     = 010000;      /* ← 01:00:00 */

IF EXISTS (SELECT 1 FROM dbo.sysjobs WHERE name = @job_name)
    EXEC dbo.sp_delete_job @job_name = @job_name;

EXEC dbo.sp_add_job
     @job_name             = @job_name,
     @enabled              = 1,
     @description          = N'بيبني جدول الأسماء الملغاة من جداول الحركات (جدول لكل فرع) مرة كل يوم، عشان شاشات الاستعلام ماتعملش مسح عليها.',
     @notify_level_eventlog = 2;              /* يتسجل في الـ event log عند الفشل */

EXEC dbo.sp_add_jobstep
     @job_name        = @job_name,
     @step_id         = 1,
     @step_name       = N'تحديث جدول الأسماء الملغاة',
     @subsystem       = N'TSQL',
     @command         = N'EXEC dbo.usp_RefreshCancelledClients;',
     @database_name   = @database_name,
     @retry_attempts  = 2,
     @retry_interval  = 5,                    /* دقايق بين المحاولات */
     @on_success_action = 1,                  /* خلص بنجاح */
     @on_fail_action    = 2;                  /* سجّل الفشل */

EXEC dbo.sp_add_schedule
     @schedule_name     = @schedule_name,
     @freq_type         = 4,                  /* كل يوم */
     @freq_interval     = 1,
     @active_start_time = @start_time;

EXEC dbo.sp_attach_schedule
     @job_name      = @job_name,
     @schedule_name = @schedule_name;

EXEC dbo.sp_add_jobserver
     @job_name = @job_name;

PRINT N'تم إنشاء الجوب: ' + @job_name;
GO
