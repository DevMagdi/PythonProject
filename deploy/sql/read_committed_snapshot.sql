/*
  READ_COMMITTED_SNAPSHOT — الشرط المصاحب لإزالة WITH (NOLOCK).

  ليه: شاشات الاستعلام كانت بتقرا بـ WITH (NOLOCK) عشان متستناش الـ ETL. الـ hint
  ده بيرجّع صفوف غير مكمّلة (dirty reads)، وممكن يرجع نفس الصف مرتين أو يفوت صفوف
  وقت انقسام الصفحات. على شاشة رصيد أو حركة، ده معناه رقم ممكن يكون مش موجود في
  أي لحظة حقيقية. الـ hint اتشال من الكود كله (شوف CHANGELOG.md وSECURITY.md).

  المشكلة لو اتشال وبس: القراءة بقت بتاخد shared locks، فبقت بتستنى كتابة الـ ETL
  (الترحيل بيكتب في نفس الجداول). يعني بدّلنا dirty read بـ blocking.

  RCSI هو اللي بيحل الاتنين: القراءة بتشوف آخر نسخة مكمّلة من الصف من غير ما
  تستنى الكتابة. فالملف ده جزء من التثبيت، مش تحسين اختياري.

  التشغيل (مرة واحدة لكل قاعدة بيانات، بصلاحية db_owner أو sysadmin):
      sqlcmd -S <server> -d master -i read_committed_snapshot.sql -E -v DbName="FIB"

  ملاحظات لازم تعرفها قبل التشغيل:
  - الأمر محتاج مفيش معاملات مفتوحة تانية على القاعدة، وإلا بيستنى. لو علّق،
    استخدم الصيغة التانية تحت (WITH ROLLBACK IMMEDIATE) في نافذة صيانة — دي
    بتقطع أي اتصال تاني فوراً.
  - RCSI بيستخدم version store في tempdb، فمساحة tempdb لازم تكفي حجم التعديلات
    المتزامنة (الافتراضي: نسخ بتتحفظ 14 يوم، وبتتقلّم لو tempdb اتملى).
    الأدمن يراجع حجم tempdb والقرص قبل التشغيل.
  - RCSI مبيأثرش على تعارض الكتابة مع الكتابة، ومش بيغيّر نتايج أي استعلام غير
    إنه بيشوف نسخة مكمّلة بدل غير مكمّلة.
  - الـ ETL والترحيل بيكتبوا بنفس الطريقة زي الأول؛ مفيش تغيير مطلوب في الكود.

  الرجوع (آخر الملف): ALTER DATABASE ... SET READ_COMMITTED_SNAPSHOT OFF;
  الرجوع بيرجّع الـ blocking بدل الـ dirty read — يعني مش حل، ده رجوع لحالة قديمة.
*/

SET NOCOUNT ON;
GO

/* 1) التشغيل. لو علّق بسبب اتصالات مفتوحة، شوف الصيغة التانية في القسم 2. */
ALTER DATABASE [$(DbName)] SET READ_COMMITTED_SNAPSHOT ON;
GO

/* 2) بديل في نافذة صيانة فقط: بيقطع كل الاتصالات التانية على القاعدة.
ALTER DATABASE [$(DbName)] SET READ_COMMITTED_SNAPSHOT ON WITH ROLLBACK IMMEDIATE;
GO
*/

/* 3) التحقق: لازم is_read_committed_snapshot_on = 1 */
SELECT name, is_read_committed_snapshot_on, snapshot_isolation_state_desc
FROM sys.databases
WHERE name = N'$(DbName)';
GO

/* 4) مراجعة مساحة الـ version store (بعد التشغيل، تحت الضغط) */
SELECT reserved_space_kb / 1024.0 AS version_store_mb
FROM sys.dm_tran_version_store_space_usage;
GO

/* 5) الرجوع (لو احتجت، وبعد قرار مكتوب — بيرجّع الـ blocking):
ALTER DATABASE [$(DbName)] SET READ_COMMITTED_SNAPSHOT OFF;
GO
*/
