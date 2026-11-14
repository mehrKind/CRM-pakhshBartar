# بک‌اند فروش و گزارش‌های مدیریت

## راه‌اندازی دیتابیس

فایل migration ساخته شده است: `sales/migrations/0001_initial.py`.
چهار جدول جدید: `sales_product`, `sales_order`, `sales_orderitem`, `sales_lead`.
در آخرین بررسی، migration فروش و migration جدید فعالیت‌ها در دیتابیس فعلی اعمال‌شده بودند. روی دیتابیس جدید یا محیط دیگر دستور زیر را اجرا کنید.
از پوشه backend با محیط مجازی فعال اجرا کنید:

```powershell
python manage.py migrate
```

نیازی به اجرای مجدد `makemigrations` نیست. برای بررسی: `python manage.py showmigrations sales`.

## احراز هویت و مسیرها

تمام مسیرهای جدید فقط برای MANAGER و با `Authorization: Bearer <access>` هستند.

- `GET/POST /api/sales/products/` و `GET/PUT/PATCH /api/sales/products/{id}/`
- `GET/POST /api/sales/orders/` و `GET/PUT/PATCH /api/sales/orders/{id}/`
- `POST /api/sales/orders/{id}/cancel/`
- `GET/POST /api/sales/leads/` و `GET/PUT/PATCH /api/sales/leads/{id}/`
- `GET /api/reports/sales/`
- `GET /api/reports/customers/`
- `GET /api/reports/marketers/`

حذف رکورد مالی از API مجاز نیست. محصول را غیرفعال و سفارش را لغو کنید.
ویرایش سفارش فقط در حالت DRAFT مجاز است؛ CONFIRMED و CANCELLED تغییرپذیر نیستند.
برای اصلاح یا مرجوعی پس از تأیید، فعلاً سفارش قبلی را لغو و یک سفارش اصلاح‌شده ثبت کنید. مدل مستقل برگشت از فروش با تاریخ اثر مالی جدا هنوز وجود ندارد؛ لغو سفارش آن را از همه گزارش‌های دوره‌ای حذف می‌کند.
فرم ثبت محصول، سفارش و سرنخ در فرانت جزو این تغییر نیست؛ API ثبت اطلاعات آماده است.

## نمونه ثبت داده

قیمت و هزینه همه به **ریال** است. مقدارهای پولی را به‌صورت رشته اعشاری ارسال کنید.
ابتدا محصول:

```json
{"name":"خامه ویژه","sku":"CREAM-01","unit":"kg","sale_price":"150000","cost_price":"100000"}
```

سپس سفارش؛ شناسه مشتری، بازاریاب و محصول را از داده‌های واقعی جایگزین کنید:

```json
{
  "number":"INV-1001",
  "customer":1,
  "marketer":2,
  "status":"CONFIRMED",
  "occurred_at":"2026-10-19T10:00:00+03:30",
  "operating_cost":"20000",
  "items":[{"product":1,"quantity":"10.000","returned_quantity":"1.000","unit_discount":"5000"}]
}
```

`unit_price` و `unit_cost` اگر ارسال نشوند، از محصول گرفته و در قلم سفارش ذخیره می‌شوند. نام و واحد محصول نیز snapshot هستند. تخفیف برای **هر واحد** است. `returned_quantity` بخشی از مقدار همان قلم است و نمی‌تواند از مقدار آن بیشتر باشد. یک سفارش نباید فهرست اقلام خالی داشته باشد.

نمونه سرنخ تبدیل‌شده:

```json
{"name":"مشتری بالقوه","marketer":2,"customer":1,"status":"WON","qualified_at":"2026-10-01T10:00:00+03:30","converted_at":"2026-10-19T10:00:00+03:30"}
```

سرنخ OPEN/LOST تاریخ تبدیل ندارد؛ WON نیازمند مشتری و تاریخ تبدیل معتبر است.

## قرارداد گزارش

پارامترهای مشترک:

- `start_date`, `end_date`: تاریخ میلادی `YYYY-MM-DD`، شروع شامل و پایان غیرشامل. حداکثر ۳۶۶ روز؛ شروع در آینده مجاز نیست.
- `previous_start_date`: ابتدای دوره قبل؛ فرانت مرز واقعی ماه شمسی قبلی را می‌فرستد.
- `compare_previous=true|false`
- `page`, `page_size` (۱ تا ۱۰۰؛ پیش‌فرض ۲۰)
- `ordering`: مشتریان `name,sales,profit,tier` و بازاریاب‌ها `name,score,sales,profit,orders,total_customers,active_customers`؛ `-` برای نزولی.

تاریخ‌ها با منطقه زمانی Asia/Tehran تفسیر می‌شوند. برای ماه جاری، دادهٔ آینده وارد محاسبه نمی‌شود؛ مقایسه با همان مقدار زمان سپری‌شده از ماه قبل انجام می‌شود. `meta.as_of` و `previous_end` مرز مؤثر محاسبه را نشان می‌دهند. نقاط آیندهٔ نمودار null هستند و روزهای گذشته بدون فروش صفر. رشد نسبت به مبنای صفر null است.

پول خروجی رشتهٔ اعشاری با دو رقم، مقدار کالا اعشاری و شمارنده‌ها عدد صحیح هستند. `meta.has_sales=false` یعنی سفارشی در دوره ثبت نشده؛ صفر در این حالت به معنی گزارش خالی است، نه خطای اتصال.
مقدار کارت کیلوگرم فقط محصولات با واحد `kg` را جمع می‌کند؛ `quantity_by_unit` واحدهای دیگر را جدا می‌دهد. محصولات پرفروش براساس مبلغ فروش رتبه‌بندی می‌شوند تا واحدهای متفاوت با هم جمع نشوند.

## قواعد پیش‌فرض قابل‌تنظیم

در `config/settings.py` بخش `REPORT_POLICY`:

- فعال: خرید با مقدار خالص مثبت در ۳۰ روز اخیر؛ این معیار تحلیلی مستقل از فیلد دستی Customer.status است.
- ریزش: حداقل ۶۰ روز بدون خرید؛ برای مشتری بدون خرید، از تاریخ ثبت حساب می‌شود.
- سودآور: سود مثبت در دوره انتخاب‌شده.
- VIP: سود دوره حداقل ۱۰ میلیون ریال؛ A حداقل ۵ میلیون؛ B حداقل ۱ میلیون؛ C سود مثبت حداقل ۰٫۰۱؛ D بقیه.
- امتیاز بازاریاب از ۱۰۰: فروش ۳۰، سود ۴۰، تعداد سفارش ۱۵، مشتری فعال ۱۵؛ هر معیار نسبت به بیشینه مثبت همان معیار میان بازاریاب‌های گزارش نرمال می‌شود. مقادیر منفی در امتیاز صفر می‌گیرند. تساوی‌ها با شناسه صعودی شکسته می‌شوند. این امتیاز گزارش در فیلد دستی مدل ذخیره نمی‌شود.

سود = فروش پس از تخفیف و مرجوعی − هزینه اقلام خالص − `operating_cost` سفارش.
هزینهٔ عملیاتی را با تمام هزینه‌هایی که می‌خواهید از سود کم شوند ثبت کنید؛ مالیات/هزینه جداگانه به‌طور خودکار حدس زده نمی‌شود. مبالغ هر قلم با ROUND_HALF_UP گرد و هزینه عملیاتی بین محصولات به نسبت فروش تقسیم می‌شود؛ باقیمانده گردکردن حفظ می‌شود تا جمع سود محصولات با سود سفارش برابر بماند. اگر فروش صفر باشد هزینه به‌صورت مساوی تقسیم می‌شود.

نرخ تبدیل: تعداد سرنخ‌های WON از cohort سرنخ‌های qualified در همان دوره که تا پایان مؤثر دوره تبدیل شده‌اند، تقسیم بر تعداد آن cohort. بدون سرنخ، نرخ null است. پیگیری، شمارش فعالیت FOLLOW_UP در دوره است. جذب مشتری از اولین تاریخچهٔ تخصیص مشتریان جدید به دست می‌آید؛ بدون تاریخچه، جذب حدس زده نمی‌شود. شمار مشتریان منتسب بازاریاب در این نسخه براساس مسئول فعلی CRM است، نه مسئول تاریخی در پایان یک ماه قدیمی.

گزارش‌ها مدل حسابداری رسمی یا تسویه پرداخت نیستند؛ منبع فروش، سفارش تأییدشده است. دادهٔ قدیمی سفارش/سود یا قیمت تمام‌شده از مدل‌های موجود قابل بازسازی نیست و باید با اطلاعات واقعی ثبت یا وارد شود.

## تست و محدودیت اجرا

```powershell
python manage.py test reports accounts.test_dashboard
python manage.py makemigrations --check --dry-run
```

دریافت گزارش هیچ داده‌ای را تغییر نمی‌دهد. در نسخه فعلی تاریخچه سفارش‌های تأییدشده تا پایان بازه برای محاسبه وضعیت مشتری در حافظه بررسی می‌شود؛ برای دیتاست بزرگ، تجمیع و snapshot دوره‌ای لازم خواهد شد. هیچ رکورد نمونه‌ای در دیتابیس اصلی ساخته نشده است.



## Staff dashboards and personal reports

`GET /api/accounts/dashboard/` now includes `overview` for SECRETARY and MARKETER.
The secretary sees all customers; the marketer sees currently assigned customers,
their own activity trend, and their own profile link. Dashboard recency and tiers
use REPORT_POLICY, consistently with reports. The activity trend covers 30 local
calendar days. Explicit customer-view restrictions deny the dashboard; activity
view restrictions suppress the activity series.

MARKETER can read `/api/reports/sales/`, `customers/`, and `marketers/`.
The authenticated user fixes the scope on the server; request parameters cannot
select another marketer. Sales use orders attributed to that user (including
historical orders for reassigned customers). Customer portfolio lists use current
assignments. The performance tab contains only the current user, and the same global-period relative score as the manager report (other users
are used only for the denominator and are never returned). Secretary reports have read-only access to all-company sales, customers and
marketer highlights. Manager-only comparison tables are omitted in the secretary
UI to match the supplied design. Explicit reports.view=false still denies access.

`GET /api/accounts/me/` returns only the authenticated account's public profile
fields. No schema changes or migrations are required for this feature.


## Unified scoring

Profiles and dashboards use the current Tehran calendar month; reports use the
selected period. Customer score is clamp(profit / VIP profit threshold * 100, 0,
100), using the same financial calculation as tiers. Positive-profit customers
are ranked by profit, then id for stable ties. Marketer score uses REPORT_POLICY
weights and global-period maxima, even for personal reports. A missing/zero
metric contributes zero. Scores are calculated on read, never written into
manual_score or persisted performance fields. API performance_score and its
calculation timestamp reflect the computed value; manual_score remains separate
legacy metadata. No migration, training or ML is involved. ML is reserved for
sales forecasting.


## Rial, financial privacy and purchase expense basis

All stored amounts are already rials. No conversion or data migration multiplies
prices. The client groups digits with commas and uses rial labels. Non-manager
DRF responses omit purchase prices, costs, profit/loss and margin fields,
including nested reports, product lists and audit snapshots. Purchase invoice
images are manager-only. Explicit resource/action grants no longer have a role
ceiling, and are honored by formerly manager-only API permissions. Financial
privacy remains mandatory independently of grants.

PurchaseExpense.basis is TOTAL (legacy default), KG (rate times quantity), or
CARTON (rate times package_count). CARTON requires a nonzero package count.
Both nested purchase expenses and separate expense CRUD use this rule; product
cost refresh uses the resulting total. Apply purchases migration 0003 before
running this version. No existing amounts change.
