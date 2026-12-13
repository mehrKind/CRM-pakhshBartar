# CRM-pakhshBartar

Django REST API for the Pakhsh Bartar CRM.

## Local setup (PowerShell)

```powershell
python -m venv env
.\env\Scripts\Activate.ps1
pip install -r requirements.txt
$env:DJANGO_SECRET_KEY = 'replace-with-a-unique-secret-key'
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

`.env.example` documents the required environment variable; `.env` files are not loaded automatically. Set `DJANGO_SECRET_KEY` in your shell or deployment environment. An existing local `.local_secret_key` is supported for local development and is excluded from Git.

The local SQLite database, uploaded media, virtual environment, and secrets are excluded from the repository. Run migrations to create a fresh database.

The current settings are for development (`DEBUG=True` and unrestricted hosts). Configure production settings before deployment.

## Checks

```powershell
python manage.py check
python manage.py test
```

See [SALES_REPORTS.md](SALES_REPORTS.md) for sales reporting documentation.
See [SALES_INVOICES.md](SALES_INVOICES.md) for sales invoices, returns and Android 1.0.2 deployment.
See [RELEASE_1.0.2_BUILD4.md](RELEASE_1.0.2_BUILD4.md) for notification badges, customer cards and web_1.0.2 deployment.


## انتشار نسخه جدید برنامه اندروید

پس از دریافت این تغییرات، `python manage.py migrate` را اجرا و سرویس بک‌اند را
راه‌اندازی مجدد کنید. جدول جدید `system_settings.AppRelease` به پنل `/admin/`
با عنوان «نسخه‌های برنامه اندروید» اضافه می‌شود.

1. نسخه برنامه را در `pubspec.yaml` بالا ببرید؛ مثلاً `1.0.2+3`، یا هنگام ساخت
   از `flutter build apk --release --build-name 1.0.2 --build-number 3` استفاده کنید.
2. در پنل ادمین نام نسخه `1.0.2`، شماره ساخت `3` و توضیحات را ثبت کنید.
3. دقیقاً یکی از فایل APK (حداکثر ۲۰۰ مگابایت) یا لینک HTTP/HTTPS مستقیم دانلود
   را وارد و «انتشار فعال» را روشن کنید. شماره ساخت پنل باید با APK یکسان باشد.
4. برنامه بزرگ‌ترین شماره ساخت فعال را با شماره واقعی نصب‌شده روی اندروید مقایسه
   می‌کند. بررسی در شروع، بازگشت به برنامه و هر ۱۵ دقیقه در زمان فعالیت انجام
   می‌شود. یک نسخه در هر بار اجرای برنامه یک بار پیشنهاد می‌شود؛ «بعداً» اختیاری است.

`GET /api/app/releases/latest/` عمومی است و در نبود انتشار فعال پاسخ 204 می‌دهد.
فایل آپلودشده از مسیر عمومی `/api/app/releases/<id>/download/` با Content-Disposition
دانلود ارائه می‌شود؛ نیاز به افزودن مسیر media در urls نیست. با غیرفعال کردن انتشار،
دانلود آن هم قطع می‌شود. فایل‌ها در MEDIA_ROOT ذخیره می‌شوند و وارد Git نمی‌شوند.

نسخه‌های قدیمی فاقد این قابلیت باید یک بار به نسخه دارای اعلان آپدیت ارتقا یابند.
نسخه پایه این قابلیت `1.0.1+2` است؛ انتشار بعدی باید شماره ساخت بالاتر از 2 داشته باشد.
به‌روزرسانی APK باید با همان applicationId و کلید امضای نسخه نصب‌شده ساخته شود تا
اندروید آن را جایگزین کند. دانلود و نصب با اقدام و تأیید کاربر انجام می‌شود.


## API ربات گزارش حسابداری

راهنمای توکن‌های نام‌دار، ثبت دریافت پوز/چک/نقدی، انتخاب محصولات خامه و قرارداد JSON:
[ACCOUNTING_API.md](ACCOUNTING_API.md).
