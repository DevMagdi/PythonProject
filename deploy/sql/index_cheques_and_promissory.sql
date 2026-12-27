/*
  فهرسين لشاشة «الشيكات والكمبيالات»: واحد على جدول الشيكات وواحد على جدول
  الأسماء، عشان البحث يبقى seek على شيكات عميل واحد في فرع واحد وعملة واحدة
  بدل مسح للجداول.

  اسم الجدول: tbl_cheques_and_promissory_notes — نفس الاسم اللي في
  screen_queries.CHEQUES_AND_PROMISSORY_TABLE. الكود القديم (gui.py) بيكتبه
  TBL_Cheques_and_promissoryNotes؛ لو قاعدة البيانات بتستخدم الاسم القديم،
  غيّره من المتغيّر اللي تحت ومن ثابت البايثون مع بعض.

  ليه:
  - استعلام الشاشة (screen_queries.cheques_and_promissory_rows) بيفلتر على
    التلات مفاتيح مع بعض، وكل احتمال لأرقام الفرع والعميل باراميتر مربوط:
        WHERE cp.CBR IN (:branch_0, :branch_1, :branch_2)
          AND cp.CCLNT IN (:client_0, :client_1, :client_2, :client_3)
          AND cp.CCUR = :currency
    وترتيب مفاتيح الفهرس هنا هو نفس ترتيب الشرط: CBR الأول، بعده CCLNT، بعده
    CCUR — عشان الاستعلام ياخد seek واحد بدل ما يستخدم أول عمود ويرمي الباقي.
    الـIN على أول عمودين لسه seek: كل احتمال بيتترجم إلى seek صغير على نفس
    الفهرس، والنتايج بتتجمع.
  - الأعمدة اللي الشاشة بتعرضها بتروح INCLUDE، فالاستعلام ياخد بياناته من
    الفهرس نفسه (covering index) بدل ما يرجع للجدول لكل صف.
  - الاسم الاحتياطي (BNAME) بييجي من tbl_asher بـOUTER APPLY مع TOP 1 على
    BCLNT، فمحتاج فهرس على BCLNT فيه BNAME كمان، وإلا كل صف دفع مسح للجدول.
  - من غير الفهرسين، كل بحث بيمسح شيكات كل العملات في الفرع كله ويقصّها بالـTOP.

  حدود المفتاح:
  - لو أي عمود مفتاحي نوعه nvarchar(max) أو varbinary(max) (max_length = -1)،
    CREATE INDEX بيفشل.
  - ولو مجموع أطوال أعمدة المفتاح عدّى 900 بايت (حد SQL Server)، الفهرس بيفشل
    كمان. السكربت بيحسب الاتنين ويقولهم صريح بدل ما يرمي خطأ.
  - في الحالتين الطريق هو نفس اللي اتعمل في الأسماء الملغاة: جدول بحث صغير
    بيتحدث ليلاً من الجدول الكبير (deploy/sql/create_cancelled_clients_lookup.sql
    وcancelled_clients_nightly_job.sql)، والشاشة تقرا منه.

  الملف بيعمل الفهرسين الناقصين بس، ومابيلمسش أي فهرس موجود.

      sqlcmd -S <server> -d FIBprod -i deploy\sql\index_cheques_and_promissory.sql -E

  قبل التنفيذ:
  - خد خطة التنفيذ: شغّل الاستعلام في SSMS مع «Include Actual Execution Plan»
    قبل وبعد، وقارن logical reads.
  - الجدول ده جدول حركات: بناء الفهرس بيقرا الجدول كله ويكتب صفحات جديدة،
    فشغّله في نافذة صيانة وخد بالك من مساحة الداتا واللوج.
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
    (N'tbl_cheques_and_promissory_notes', 1, N'CBR'),
    (N'tbl_cheques_and_promissory_notes', 2, N'CCLNT'),
    (N'tbl_cheques_and_promissory_notes', 3, N'CCUR'),
    (N'tbl_asher', 1, N'BCLNT');

DECLARE @plan TABLE (
    tbl sysname PRIMARY KEY,
    index_name sysname NOT NULL,
    key_list nvarchar(200) NOT NULL,
    include_list nvarchar(400) NULL
);
INSERT INTO @plan (tbl, index_name, key_list, include_list) VALUES
    (N'tbl_cheques_and_promissory_notes',
     N'IX_ChequesAndPromissory_CBR_CCLNT_CCUR',
     N'CBR, CCLNT, CCUR',
     N'CCHNO, CCOD1, CCLIENT, CGl, CSUB, CDAT1, CDAT4, CAMT1, CCOD5, CSEQ, CYYY'),
    (N'tbl_asher',
     N'IX_Asher_BCLNT',
     N'BCLNT',
     N'BNAME');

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

        /* 4) فيه فهرس بنفس المفاتيح بنفس الترتيب؟ */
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
        ELSE IF @existing IS NOT NULL
            PRINT N'[' + @table + N'] مفيش حاجة تتعمل: فيه فهرس بالفعل بنفس المفاتيح (' + @existing + N').';
        ELSE
        BEGIN
            DECLARE @ddl nvarchar(max) =
                  N'CREATE NONCLUSTERED INDEX ' + QUOTENAME(@index)
                + N' ON [dbo].' + QUOTENAME(@table)
                + N' (' + @keys_text + N')'
                + CASE WHEN @include IS NULL THEN N'' ELSE N' INCLUDE (' + @include + N')' END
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

IF @dry_run = 0
    PRINT N'خلص. قارن logical reads قبل وبعد بنفس الاستعلام.';
