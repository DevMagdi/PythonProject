/*
  فهارس شاشة «حركة أوراق مالية» (تسجيل الحركة المحاسبية لعملاء البنك):

  قاعدة البنك فيها تلات جداول، وأسماؤها زي ما محمد كتبها:

  1. tbl_companiestransactionsHistory — سجل الحركات، وهو مصدر القائمة على
     الشاشة: مفتاح على الخمسة (NBR، NCLNT، NDOC، NCOM، NCUR) وأعمدة العرض
     INCLUDE، عشان البحث يبقى seek واحد. القسم 4 تحت بيضيف فهرس تاني عليه
     (نفس المفتاح + NDATE + NSEQ) عشان قفل MAX+1 وقت الحفظ يبقى على مدى صغير.
  2. tbl_companiestransactionUpdate — الرصيد: نفس المفتاح الخمسة، وFSHR /
     FDATE / FMCOD INCLUDE. القراءة المقفولة (UPDLOCK, HOLDLOCK) بتمشي عليه.
  3. tbl_companiesBrokerage — اسم الشركة: مفتاح على ccom والاسم cname INCLUDE.

  الأسماء هنا هي نفسها اللي في screen_queries
  (SECURITIES_HISTORY_TABLE / SECURITIES_BALANCE_TABLE / SECURITIES_COMPANY_TABLE
  وخرايط الأعمدة بتاعتهم). أي خلاف في اسم عند العميل بيتصلّح من الثابت في
  البايثون ومن السكربت ده مع بعض.

  حدود المفتاح: أي عمود مفتاحي نوعه max بيمنع الفهرس، ومجموع أطوال المفتاح
  أكبر من 900 بايت بيمنعه كمان. السكربت بيحسب الاتنين ويقولهم صريح بدل ما يرمي
  خطأ، ومابيعملش أي فهرس لو عمود ناقص.

  الملف بيعمل الفهارس الناقصة بس، ومابيلمسش أي فهرس موجود.

      sqlcmd -S <server> -d FIBprod -i deploy\sql\index_securities_movement.sql -E

  قبل التنفيذ: خد خطة التنفيذ قبل وبعد، وشغّله في نافذة صيانة (بناء الفهرس بيقرا
  الجدول كله). @dry_run = 1 بيطبع الأوامر من غير تنفيذ؛ خليها 0 عشان تنفّذ.
*/

SET NOCOUNT ON;

DECLARE @dry_run bit = 1;          /* 0 = نفّذ فعلاً */

/* الأعمدة المفتاحية لكل جدول، بترتيب الشرط في الكود بالظبط */
DECLARE @keys TABLE (tbl sysname NOT NULL, ordinal int NOT NULL, name sysname NOT NULL,
                     PRIMARY KEY (tbl, ordinal));
INSERT INTO @keys (tbl, ordinal, name) VALUES
    (N'tbl_companiestransactionsHistory', 1, N'NBR'),
    (N'tbl_companiestransactionsHistory', 2, N'NCLNT'),
    (N'tbl_companiestransactionsHistory', 3, N'NDOC'),
    (N'tbl_companiestransactionsHistory', 4, N'NCOM'),
    (N'tbl_companiestransactionsHistory', 5, N'NCUR'),
    (N'tbl_companiestransactionUpdate', 1, N'FBR'),
    (N'tbl_companiestransactionUpdate', 2, N'FCLNT'),
    (N'tbl_companiestransactionUpdate', 3, N'FDOC'),
    (N'tbl_companiestransactionUpdate', 4, N'FCOM'),
    (N'tbl_companiestransactionUpdate', 5, N'FCUR'),
    (N'tbl_companiesBrokerage', 1, N'ccom');

/* أعمدة العرض اللي هتروح INCLUDE، صف لكل عمود. */
DECLARE @includes TABLE (tbl sysname NOT NULL, name sysname NOT NULL,
                         PRIMARY KEY (tbl, name));
INSERT INTO @includes (tbl, name) VALUES
    (N'tbl_companiestransactionsHistory', N'NCODD'),
    (N'tbl_companiestransactionsHistory', N'NSEQ'),
    (N'tbl_companiestransactionsHistory', N'NDATE'),
    (N'tbl_companiestransactionsHistory', N'NTIM'),
    (N'tbl_companiestransactionsHistory', N'NCOD2'),
    (N'tbl_companiestransactionsHistory', N'NSHR'),
    (N'tbl_companiestransactionsHistory', N'NMCOD'),
    (N'tbl_companiestransactionUpdate', N'FSHR'),
    (N'tbl_companiestransactionUpdate', N'FDATE'),
    (N'tbl_companiestransactionUpdate', N'FMCOD'),
    (N'tbl_companiesBrokerage', N'cname');

DECLARE @plan TABLE (
    tbl sysname PRIMARY KEY,
    index_name sysname NOT NULL,
    key_list nvarchar(200) NOT NULL,
    include_list nvarchar(400) NULL
);
INSERT INTO @plan (tbl, index_name, key_list, include_list) VALUES
    (N'tbl_companiestransactionsHistory',
     N'IX_SecuritiesHistory_Key',
     N'NBR, NCLNT, NDOC, NCOM, NCUR',
     N'NCODD, NSEQ, NDATE, NTIM, NCOD2, NSHR, NMCOD'),
    (N'tbl_companiestransactionUpdate',
     N'IX_SecuritiesBalance_Key',
     N'NBR, NCLNT, NDOC, NCOM, NCUR',
     N'FSHR, FDATE, FMCOD'),
    (N'tbl_companiesBrokerage',
     N'IX_SecuritiesBrokerage_CCode',
     N'ccom',
     N'cname');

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
   4) جدول السجل tbl_companiestransactionsHistory: فهرس مسار الحفظ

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
DECLARE @hist_table sysname = N'tbl_companiestransactionsHistory';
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
