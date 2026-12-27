/*
  فهرس لشاشة «تسجيل شركات الأوراق المالية»: مفتاح واحد على كود الشركة (ccom)
  في جدول tbl_brokerageCompanies، والأعمدة التسعة اللي الشاشة بتعرضها INCLUDE،
  عشان البحث يبقى seek واحد بدل مسح للجدول.

  اسم الجدول: tbl_brokerageCompanies — نفس الاسم اللي في
  screen_queries.BROKERAGE_COMPANIES_TABLE. SQL Server مابيفرقش بين حالة
  الأحرف في الأسماء افتراضياً، فلو قاعدة البيانات بتكتبه بحالة تانية مفيش حاجة
  تتعمل؛ لو الاسم نفسه مختلف، غيّره من المتغيّر اللي تحت ومن ثابت البايثون مع
  بعض.

  ليه:
  - استعلام الشاشة (screen_queries.brokerage_company_rows) بيفلتر على ccom لوحده،
    وبكل أشكاله المتخزنة (1001 و001001 و0001001):
        WHERE ccom IN (:company_0, :company_1, :company_2, :company_3)
    والكود مش فريد — الشركة الواحدة ليها أكتر من سجل بأسماء مختلفة — فالفهرس
    بيلاقي كل صفوف الكود في seek واحد، والصفوف بتترتب في الاستعلام نفسه.
    الـIN على عمود واحد لسه seek: كل احتمال بيتترجم إلى seek صغير على نفس
    الفهرس، والنتايج بتتجمع.
  - الأعمدة التسعة اللي الشاشة بتعرضها بتروح INCLUDE، فالاستعلام ياخد بياناته
    من الفهرس نفسه (covering index) بدل ما يرجع للجدول لكل صف.
  - من غير الفهرس، كل بحث بيمسح الجدول كله ويقصّ النتيجة بالـTOP.

  حدود المفتاح:
  - لو عمود المفتاح (ccom) نوعه nvarchar(max) أو varbinary(max)
    (max_length = -1)، CREATE INDEX بيفشل.
  - ولو طوله عدّى 900 بايت (حد SQL Server للمفتاح)، الفهرس بيفشل كمان.
  - في الحالتين الطريق هو نفس اللي اتعمل في الأسماء الملغاة: جدول بحث صغير
    بيتحدث ليلاً من الجدول الكبير (deploy/sql/create_cancelled_clients_lookup.sql
    وcancelled_clients_nightly_job.sql)، والشاشة تقرا منه بكود الشركة.
  - ولو عمود من أعمدة العرض مش موجود في الجدول، السكربت بيقول أي عمود ناقص
    ومابيعملش الفهرس (CREATE INDEX كان هيفشل).

  الملف بيعمل الفهرس الناقص بس، ومابيلمسش أي فهرس موجود.

      sqlcmd -S <server> -d FIBprod -i deploy\sql\index_brokerage_companies.sql -E

  قبل التنفيذ:
  - خد خطة التنفيذ: شغّل الاستعلام في SSMS مع «Include Actual Execution Plan»
    قبل وبعد، وقارن logical reads.
  - @dry_run = 1 بيطبع الأمر من غير تنفيذ. خليها 0 عشان تنفّذ.
  - لو النسخة Enterprise، ONLINE = ON بيمنع قفل الكتابة وقت البناء (سطر جاهز
    تحت، شيل التعليق عنه).
*/

SET NOCOUNT ON;

DECLARE @dry_run bit = 1;          /* 0 = نفّذ فعلاً */

DECLARE @table sysname = N'tbl_brokerageCompanies';
DECLARE @index sysname = N'IX_BrokerageCompanies_ccom';
DECLARE @key_columns nvarchar(200) = N'ccom';
DECLARE @include_columns nvarchar(400) =
    N'cname, CAMT1D, CAMT1P, CAMT2D, CAMT2P, CDAT, CNO, CDATL, CAMT';

DECLARE @object_id int = OBJECT_ID(N'dbo.' + @table);

IF @object_id IS NULL
    PRINT N'الجدول dbo.' + @table + N' مش موجود في قاعدة البيانات دي.';
ELSE
BEGIN
    /* 1) عمود المفتاح موجود فعلاً؟ */
    IF NOT EXISTS (SELECT 1 FROM sys.columns
                   WHERE object_id = @object_id AND name = @key_columns)
        PRINT N'[' + @table + N'] مفيش فهرس: عمود المفتاح ' + @key_columns + N' مش موجود.';
    ELSE
    BEGIN
        /* 2) نوع عمود المفتاح وطوله بالبايت */
        DECLARE @key_type nvarchar(200) = NULL, @key_bytes int = 0;
        SELECT @key_type = t.name, @key_bytes = c.max_length
        FROM sys.columns AS c
        JOIN sys.types AS t ON t.user_type_id = c.user_type_id
        WHERE c.object_id = @object_id AND c.name = @key_columns;

        /* 3) أعمدة العرض اللي هتروح INCLUDE — الناقص منها بيمنع الفهرس.
           القايمة في جدول متغير مش STRING_SPLIT: STRING_SPLIT محتاج SQL Server
           2016+ ومستوى توافق 130، وقاعدة قديمة متظبطة على 100 كانت هتوقف
           السكربت قبل ما أي رسالة من الحرّاس تطلع. */
        DECLARE @include TABLE (name sysname NOT NULL PRIMARY KEY);
        INSERT INTO @include (name) VALUES
            (N'cname'), (N'CAMT1D'), (N'CAMT1P'), (N'CAMT2D'), (N'CAMT2P'),
            (N'CDAT'), (N'CNO'), (N'CDATL'), (N'CAMT');

        DECLARE @missing nvarchar(400) = N'';
        SELECT @missing = @missing + N' ' + i.name
        FROM @include AS i
        WHERE NOT EXISTS (SELECT 1 FROM sys.columns AS c
                          WHERE c.object_id = @object_id AND c.name = i.name);

        /* 4) فيه فهرس بالفعل بنفس المفتاح؟ */
        DECLARE @existing sysname = NULL;
        SELECT TOP 1 @existing = i.name
        FROM sys.indexes AS i
        JOIN sys.index_columns AS ic
          ON ic.object_id = i.object_id AND ic.index_id = i.index_id
        JOIN sys.columns AS c
          ON c.object_id = ic.object_id AND c.column_id = ic.column_id
        WHERE i.object_id = @object_id
          AND ic.is_included_column = 0
          AND ic.key_ordinal = 1
          AND c.name = @key_columns;

        IF @key_bytes = -1
        BEGIN
            PRINT N'[' + @table + N'] مينفعش فهرس: عمود المفتاح ' + @key_columns
                + N' نوعه ' + @key_type + N'(max) ومش بيدخل مفتاح فهرس.';
            PRINT N'الطريق البديل (زي الأسماء الملغاة): جدول بحث صغير بيتحدث ليلاً من الجدول الكبير،';
            PRINT N'والشاشة تقرا منه بدل ما تمسح الجدول. راجع deploy/sql/create_cancelled_clients_lookup.sql.';
        END
        ELSE IF @key_bytes > 900
        BEGIN
            PRINT N'[' + @table + N'] مينفعش فهرس: طول المفتاح ' + @key_columns + N' = '
                + CAST(@key_bytes AS nvarchar(10)) + N' بايت، وحد SQL Server للمفتاح 900 بايت.';
            PRINT N'الطريق البديل هو نفسه: جدول بحث صغير بيتحدث ليلاً، والشاشة تقرا منه.';
            PRINT N'راجع deploy/sql/create_cancelled_clients_lookup.sql.';
        END
        ELSE IF @missing <> N''
        BEGIN
            PRINT N'[' + @table + N'] مفيش فهرس: أعمدة العرض دي مش موجودة في الجدول:' + @missing;
            PRINT N'صحّح أسماء الأعمدة في screen_queries.BROKERAGE_COMPANY_COLUMNS وفي السكربت ده.';
        END
        ELSE IF @existing IS NOT NULL
            PRINT N'[' + @table + N'] مفيش حاجة تتعمل: فيه فهرس بالفعل على ' + @key_columns
                + N' (' + @existing + N').';
        ELSE
        BEGIN
            DECLARE @ddl nvarchar(max) =
                  N'CREATE NONCLUSTERED INDEX ' + QUOTENAME(@index)
                + N' ON [dbo].' + QUOTENAME(@table)
                + N' (' + @key_columns + N')'
                + N' INCLUDE (' + @include_columns + N')'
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
END

IF @dry_run = 0
    PRINT N'خلص. قارن logical reads قبل وبعد بنفس الاستعلام.';
