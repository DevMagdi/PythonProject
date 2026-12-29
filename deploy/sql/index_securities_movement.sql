/*
  فهارس شاشة «حركة أوراق مالية» (تسجيل الحركة المحاسبية لعملاء البنك):

  1. FSPFTRPT — جدول الحركة: مفتاح على الخمسة اللي الشاشة بتفلتر بيهم مع بعض
     (الفرع، الحساب، رقم الملف، كود الشركة، العملة)، والأعمدة اللي بتتعرض
     INCLUDE، عشان البحث يبقى seek واحد بدل مسح للجدول.
  2. FSPFIWPM — جدول التحديث: مفتاح على رقم الحركة (FSHR) اللي بيتوصل بيه
     بـLEFT JOIN على NSHR، وأعمدة العرض INCLUDE.
  3. FSPCOMPM — ملف الملفات: مفتاح على كود الملف (PCODE) واسمه INCLUDE، عشان
     التحقق من كود الملف واسمه يبقى seek صغير.
  4. tbl_companiesTransactionsHistory — جدول السجل اللي الحفظ بيكتب فيه: مفتاح
     على الخمسة مفاتيح + NDATE + NSEQ، عشان قفل MAX+1 وقت الحفظ يبقى على مدى
     صغير بدل ما يبقى على الجدول كله (القسم 4 تحت).

  أسماء الجداول هنا = "TBL_" + اسم فولدر الاستيراد (etl.py: table_name =
  f"TBL_{folder_clean}")، والورقة سمّت ملفات AS/400 (FSPFTRPT / FSPFIWPM /
  FSPCOMPM) فالاسم في SQL Server هو نفس الاسم ببادئة TBL_.

  أسماء الجداول والأعمدة هنا هي نفسها اللي في screen_queries
  (SECURITIES_MOVEMENT_TABLE / SECURITIES_UPDATE_TABLE / SECURITIES_FILE_TABLE
  وخريطة الأعمدة بتاعتهم). أي خلاف في اسم عند العميل بيتصلّح من الثابت في
  البايثون ومن السكربت ده مع بعض.

  ليه:
  - استعلام الشاشة (screen_queries.securities_movement_rows) بيفلتر على الخمسة
    مفاتيح مع بعض، وكل احتمال لأرقام الفرع والحساب والملف والشركة والعملة
    باراميتر مربوط:
        WHERE m.NBR IN (...) AND m.NCLNT IN (...) AND m.NFILE IN (...)
          AND m.NCOMP IN (...) AND m.NCUR IN (...)
    وترتيب المفاتيح هنا مقصود: الفرع الأول بعدين رقم الملف، لأن استعلام الشاشة
    التاني (عدّ تكرار الملف — ``securities_duplicate_day_query``) بيفلتر على
    الفرع والملف بس. لو NCLNT جه قبل NFILE، عدّ التكرار مايقدرش يعمل seek:
    بيمسح كل حركة الفرع (range scan) في كل بحث. بالترتيب ده الاتنين بياخدوا
    seek: عدّ التكرار على أول عمودين، واستعلام الحركة على الخمسة كلهم (كلهم
    IN، فالسيرفر بيجمع seeks صغيرة على نفس الفهرس).
  - الأعمدة اللي الشاشة بتعرضها بتروح INCLUDE، فالاستعلام ياخد بياناته من
    الفهرس نفسه (covering index) بدل ما يرجع للجدول لكل صف.
  - من غير الفهارس، كل بحث بيمسح حركة كل العملاء في الفرع كله ويقصّها بالـTOP.

  حدود المفتاح:
  - لو أي عمود مفتاحي نوعه nvarchar(max) أو varbinary(max) (max_length = -1)،
    CREATE INDEX بيفشل.
  - ولو مجموع أطوال أعمدة المفتاح عدّى 900 بايت (حد SQL Server)، الفهرس بيفشل
    كمان. السكربت بيحسب الاتنين ويقولهم صريح بدل ما يرمي خطأ.
  - في الحالتين الطريق هو نفس اللي اتعمل في الأسماء الملغاة: جدول بحث صغير
    بيتحدث ليلاً من الجدول الكبير (deploy/sql/create_cancelled_clients_lookup.sql
    وcancelled_clients_nightly_job.sql)، والشاشة تقرا منه.
  - ولو عمود من أعمدة العرض مش موجود في الجدول، السكربت بيقول أي عمود ناقص
    ومابيعملش الفهرس.

  الملف بيعمل الفهارس الناقصة بس، ومابيلمسش أي فهرس موجود.

      sqlcmd -S <server> -d FIBprod -i deploy\sql\index_securities_movement.sql -E

  قبل التنفيذ:
  - خد خطة التنفيذ: شغّل استعلام الشاشة في SSMS مع «Include Actual Execution
    Plan» قبل وبعد، وقارن logical reads.
  - الجدولين FSPFTRPT وFSPFIWPM جداول حركة: بناء الفهرس بيقرا الجدول كله
    ويكتب صفحات جديدة، فشغّله في نافذة صيانة وخد بالك من مساحة الداتا واللوج.
  - لو النسخة Enterprise، ONLINE = ON بيمنع قفل الكتابة وقت البناء (سطر جاهز
    تحت، شيل التعليق عنه).
  - @dry_run = 1 بيطبع الأوامر من غير تنفيذ. خليها 0 عشان تنفّذ.
*/

SET NOCOUNT ON;

DECLARE @dry_run bit = 1;          /* 0 = نفّذ فعلاً */

/* الأعمدة المفتاحية لكل جدول، بترتيب الشرط في الكود بالظبط */
DECLARE @keys TABLE (tbl sysname NOT NULL, ordinal int NOT NULL, name sysname NOT NULL,
                     PRIMARY KEY (tbl, ordinal));
INSERT INTO @keys (tbl, ordinal, name) VALUES
    (N'TBL_FSPFTRPT', 1, N'NBR'),
    (N'TBL_FSPFTRPT', 2, N'NFILE'),
    (N'TBL_FSPFTRPT', 3, N'NCLNT'),
    (N'TBL_FSPFTRPT', 4, N'NCOMP'),
    (N'TBL_FSPFTRPT', 5, N'NCUR'),
    (N'TBL_FSPFIWPM', 1, N'FSHR'),
    (N'TBL_FSPCOMPM', 1, N'PCODE');

/* أعمدة العرض اللي هتروح INCLUDE، صف لكل عمود.
   قايمة في جدول متغير مش STRING_SPLIT: STRING_SPLIT محتاج SQL Server 2016+
   ومستوى توافق 130، وقاعدة قديمة متظبطة على 100 كانت هتوقف السكربت قبل ما أي
   رسالة من الحرّاس تطلع. */
DECLARE @includes TABLE (tbl sysname NOT NULL, name sysname NOT NULL,
                         PRIMARY KEY (tbl, name));
INSERT INTO @includes (tbl, name) VALUES
    (N'TBL_FSPFTRPT', N'NCOD'), (N'TBL_FSPFTRPT', N'NSHR'), (N'TBL_FSPFTRPT', N'NDATE'),
    (N'TBL_FSPFTRPT', N'NTIM'), (N'TBL_FSPFTRPT', N'NCOD2'),
    (N'TBL_FSPFIWPM', N'FDATE'), (N'TBL_FSPFIWPM', N'FCOD2'), (N'TBL_FSPFIWPM', N'FMODE'),
    (N'TBL_FSPCOMPM', N'PNAME');

DECLARE @plan TABLE (
    tbl sysname PRIMARY KEY,
    index_name sysname NOT NULL,
    key_list nvarchar(200) NOT NULL,
    include_list nvarchar(400) NULL
);
INSERT INTO @plan (tbl, index_name, key_list, include_list) VALUES
    (N'TBL_FSPFTRPT',
     N'IX_SecuritiesMovement_NBR_NFILE_NCLNT_NCOMP_NCUR',
     N'NBR, NFILE, NCLNT, NCOMP, NCUR',
     N'NCOD, NSHR, NDATE, NTIM, NCOD2'),
    (N'TBL_FSPFIWPM',
     N'IX_SecuritiesUpdate_FSHR',
     N'FSHR',
     N'FDATE, FCOD2, FMODE'),
    (N'TBL_FSPCOMPM',
     N'IX_SecuritiesFile_PCODE',
     N'PCODE',
     N'PNAME');

DECLARE @table sysname, @index sysname, @keys_text nvarchar(200), @include nvarchar(400);

DECLARE plan_cursor CURSOR LOCAL FAST_FORWARD FOR
    SELECT tbl, index_name, key_list, include_list FROM @plan ORDER BY tbl;
OPEN plan_cursor;
FETCH NEXT FROM plan_cursor INTO @table, @index, @keys_text, @include;

WHILE @@FETCH_STATUS = 0
BEGIN
    DECLARE @object_id int = OBJECT_ID(N'dbo.' + @table);

    IF @object_id IS NULL
        PRINT N'الجدول dbo.' + @table + N' مش موجود في قاعدة البيانات دي.';
    ELSE
    BEGIN
        /* 1) كل عمود مفتاحي موجود فعلاً؟ */
        DECLARE @missing nvarchar(400) = N'';
        SELECT @missing = @missing + N' ' + k.name
        FROM @keys AS k
        WHERE k.tbl = @table
          AND NOT EXISTS (SELECT 1 FROM sys.columns AS c
                          WHERE c.object_id = @object_id AND c.name = k.name);

        /* 2) أي عمود مفتاحي من نوع max؟ (max_length = -1) */
        DECLARE @too_large nvarchar(400) = N'';
        SELECT @too_large = @too_large + N' ' + c.name + N'(' + t.name + N')'
        FROM sys.columns AS c
        JOIN sys.types AS t ON t.user_type_id = c.user_type_id
        JOIN @keys AS k ON k.name = c.name AND k.tbl = @table
        WHERE c.object_id = @object_id
          AND c.max_length = -1;

        /* 3) مجموع أطوال أعمدة المفتاح بالبايت (حد الفهرس 900) */
        DECLARE @key_bytes int = 0;
        SELECT @key_bytes = ISNULL(SUM(c.max_length), 0)
        FROM sys.columns AS c
        JOIN @keys AS k ON k.name = c.name AND k.tbl = @table
        WHERE c.object_id = @object_id
          AND c.max_length <> -1;

        /* 4) أعمدة العرض اللي هتروح INCLUDE — الناقص منها بيمنع الفهرس */
        DECLARE @missing_include nvarchar(400) = N'';
        SELECT @missing_include = @missing_include + N' ' + i.name
        FROM @includes AS i
        WHERE i.tbl = @table
          AND NOT EXISTS (SELECT 1 FROM sys.columns AS c
                          WHERE c.object_id = @object_id AND c.name = i.name);

        /* 5) فيه فهرس بنفس المفاتيح بنفس الترتيب؟ */
        DECLARE @existing sysname = NULL;
        SELECT TOP 1 @existing = i.name
        FROM sys.indexes AS i
        JOIN sys.index_columns AS ic
          ON ic.object_id = i.object_id AND ic.index_id = i.index_id
        JOIN sys.columns AS c
          ON c.object_id = ic.object_id AND c.column_id = ic.column_id
        JOIN @keys AS k ON k.name = c.name AND k.tbl = @table AND k.ordinal = ic.key_ordinal
        WHERE i.object_id = @object_id
          AND ic.is_included_column = 0
        GROUP BY i.index_id, i.name
        HAVING COUNT(*) = (SELECT COUNT(*) FROM @keys WHERE tbl = @table);

        IF @missing <> N''
            PRINT N'[' + @table + N'] مفيش فهرس: الأعمدة دي مش موجودة:' + @missing;
        ELSE IF @too_large <> N''
        BEGIN
            PRINT N'[' + @table + N'] مينفعش فهرس: الأعمدة دي نوعها max ومش بتدخل مفتاح فهرس:' + @too_large;
            PRINT N'الطريق البديل (زي الأسماء الملغاة): جدول بحث صغير بيتحدث ليلاً من الجدول الكبير،';
            PRINT N'والشاشة تقرا منه بدل ما تمسح الجدول. راجع deploy/sql/create_cancelled_clients_lookup.sql.';
        END
        ELSE IF @key_bytes > 900
        BEGIN
            PRINT N'[' + @table + N'] مينفعش فهرس: مجموع أطوال المفاتيح ' + CAST(@key_bytes AS nvarchar(10))
                + N' بايت، وحد SQL Server للمفتاح 900 بايت.';
            PRINT N'الطريق البديل هو نفسه: جدول بحث صغير بيتحدث ليلاً، والشاشة تقرا منه.';
        END
        ELSE IF @missing_include <> N''
        BEGIN
            PRINT N'[' + @table + N'] مفيش فهرس: أعمدة العرض دي مش موجودة في الجدول:' + @missing_include;
            PRINT N'صحّح أسماء الأعمدة في screen_queries (خرايط أعمدة حركة أوراق مالية) وفي السكربت ده.';
        END
        ELSE IF @existing IS NOT NULL
            PRINT N'[' + @table + N'] مفيش حاجة تتعمل: فيه فهرس بالفعل بنفس المفاتيح (' + @existing + N').';
        ELSE
        BEGIN
            DECLARE @ddl nvarchar(max) =
                  N'CREATE NONCLUSTERED INDEX ' + QUOTENAME(@index)
                + N' ON [dbo].' + QUOTENAME(@table)
                + N' (' + @keys_text + N')'
                + CASE WHEN @include IS NULL OR @include = N'' THEN N''
                       ELSE N' INCLUDE (' + @include + N')' END
                /* + N' WITH (ONLINE = ON)' */      /* Enterprise فقط */
                + N';';

            PRINT N'الأمر اللي هيتنفذ:';
            PRINT @ddl;

            IF @dry_run = 0
            BEGIN
                PRINT N'جاري التنفيذ...';
                EXEC sp_executesql @ddl;
            END
            ELSE
                PRINT N'دي تجربة (dry run). غيّر @dry_run لـ 0 عشان تنفّذ.';
        END
    END

    FETCH NEXT FROM plan_cursor INTO @table, @index, @keys_text, @include;
END

CLOSE plan_cursor;
DEALLOCATE plan_cursor;


/* ------------------------------------------------------------------
   4) جدول السجل tbl_companiesTransactionsHistory: فهرس مسار الحفظ

   الحفظ بياخد رقم النمارة بـ MAX(NSEQ) + 1 لنفس المفتاح ونفس اليوم، والقفل
   (UPDLOCK, HOLDLOCK في screen_queries.securities_next_serial_query) بيغطي
   المدى ده. من غير فهرس مناسب، السيرفر بيمسك مدى أوسع، وممكن قفل على الجدول
   كله، فكل حفظ بيستنى اللي قبله. الفهرس ده بيخلي المدى المقفول صفوف المفتاح
   واليوم بس.

   الترتيب مقصود: الخمسة مفاتيح، بعدهم NDATE، بعدهم NSEQ، نفس ترتيب شرط
   الاستعلام في الكود. خد بالك من أسماء الأعمدة هنا: رقم الملف في جدول السجل
   اسمه NDOC (مش NFILE) والشركة NCOM، زي خريطة SECURITIES_HISTORY_COLUMNS.

   الفهرس عادي مش UNIQUE، عن قصد: هو بيضيّق القفل، مش بيضمن التفرد. UNIQUE على
   نفس الأعمدة هو الضمانة الأقوى لو حصل إدخال من برنامج تاني، لكنه بيرفض
   التركيب لو فيه تكرار موجود في الداتا، فالقرار للبنك. السطر جاهز تحت: شيل
   التعليق عن UNIQUE لو البنك وافق.

   نفس الحرّاس بتوع القسم اللي فوق: الأعمدة لازم تكون موجودة، ومش نوع max،
   ومجموع طول المفتاح في حدود 900 بايت.
------------------------------------------------------------------ */
DECLARE @hist_table sysname = N'tbl_companiesTransactionsHistory';
DECLARE @hist_index sysname = N'IX_SecuritiesHistory_Key_Date_Serial';
DECLARE @hist_keys nvarchar(300) = N'NBR, NCLNT, NDOC, NCOM, NCUR, NDATE, NSEQ';
DECLARE @hist_object_id int = OBJECT_ID(N'dbo.' + @hist_table);

IF @hist_object_id IS NULL
    PRINT N'جدول السجل dbo.' + @hist_table + N' مش موجود: راجع اسمه مع العميل قبل الشاشة.';
ELSE
BEGIN
    DECLARE @hist_missing nvarchar(400) = N'';
    SELECT @hist_missing = @hist_missing + N' ' + k.name
    FROM (VALUES (N'NBR'), (N'NCLNT'), (N'NDOC'), (N'NCOM'), (N'NCUR'),
                 (N'NDATE'), (N'NSEQ')) AS k(name)
    WHERE NOT EXISTS (SELECT 1 FROM sys.columns AS c
                      WHERE c.object_id = @hist_object_id AND c.name = k.name);

    DECLARE @hist_too_large nvarchar(400) = N'';
    SELECT @hist_too_large = @hist_too_large + N' ' + c.name
    FROM sys.columns AS c
    WHERE c.object_id = @hist_object_id
      AND c.max_length = -1
      AND c.name IN (N'NBR', N'NCLNT', N'NDOC', N'NCOM', N'NCUR', N'NDATE', N'NSEQ');

    DECLARE @hist_bytes int = 0;
    SELECT @hist_bytes = ISNULL(SUM(c.max_length), 0)
    FROM sys.columns AS c
    WHERE c.object_id = @hist_object_id
      AND c.max_length <> -1
      AND c.name IN (N'NBR', N'NCLNT', N'NDOC', N'NCOM', N'NCUR', N'NDATE', N'NSEQ');

    IF @hist_missing <> N''
        PRINT N'[' + @hist_table + N'] مفيش فهرس: الأعمدة دي مش موجودة:' + @hist_missing;
    ELSE IF @hist_too_large <> N''
        PRINT N'[' + @hist_table + N'] مينفعش فهرس: الأعمدة دي نوعها max:' + @hist_too_large;
    ELSE IF @hist_bytes > 900
        PRINT N'[' + @hist_table + N'] مينفعش فهرس: مجموع أطوال المفتاح '
            + CAST(@hist_bytes AS nvarchar(10)) + N' بايت، وحد SQL Server 900 بايت.';
    ELSE IF EXISTS (SELECT 1 FROM sys.indexes
                    WHERE object_id = @hist_object_id AND name = @hist_index)
        PRINT N'[' + @hist_table + N'] مفيش حاجة تتعمل: الفهرس ' + @hist_index + N' موجود.';
    ELSE
    BEGIN
        DECLARE @hist_ddl nvarchar(max) =
              N'CREATE ' + /* N'UNIQUE ' + */ N'NONCLUSTERED INDEX ' + QUOTENAME(@hist_index)
            + N' ON [dbo].' + QUOTENAME(@hist_table) + N' (' + @hist_keys + N');';

        PRINT N'الأمر اللي هيتنفذ:';
        PRINT @hist_ddl;

        IF @dry_run = 0
        BEGIN
            PRINT N'جاري التنفيذ...';
            EXEC sp_executesql @hist_ddl;
        END
        ELSE
            PRINT N'دي تجربة (dry run). غيّر @dry_run لـ 0 عشان تنفّذ.';
    END
END

IF @dry_run = 0
    PRINT N'خلص. قارن logical reads قبل وبعد بنفس استعلام الشاشة.';
