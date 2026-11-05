"""تنظیمات و تابع پنل پیامکی فقط در این فایل سرور نگهداری می‌شوند.

قالب پیش‌فرض یک API سفارشی JSON است؛ نام فیلدها و شرط پاسخ موفق را
طبق مستندات پنل خود در send_reset_sms تنظیم کنید، سپس ارسال را فعال کنید.
"""
import json
import os
from urllib.request import Request, urlopen
from django.core.exceptions import ImproperlyConfigured

class ApiInstructor:
    SMS_PANEL_API_URL = os.environ.get('SMS_PANEL_API_URL', '')
    SMS_PANEL_API_KEY = os.environ.get('SMS_PANEL_API_KEY', '')
    SMS_PANEL_ENABLED = os.environ.get('SMS_PANEL_ENABLED', '0') == '1'

    @classmethod
    def is_sms_ready(cls):
        return bool(cls.SMS_PANEL_ENABLED and cls.SMS_PANEL_API_URL and cls.SMS_PANEL_API_KEY)

    @classmethod
    def send_reset_sms(cls, phone, code):
        if not cls.is_sms_ready():
            raise ImproperlyConfigured('سرویس پیامک بازیابی هنوز تنظیم نشده است.')
        # این بدنه و هدر را متناسب با پنل خود تغییر دهید. کلید در APK نباشد.
        payload = {'to': phone, 'message': f'کد بازیابی پخش برتر: {code}\nاعتبار: ۵ دقیقه'}
        req = Request(cls.SMS_PANEL_API_URL, data=json.dumps(payload).encode('utf-8'), headers={
            'Content-Type': 'application/json',
            'Authorization': 'Bearer ' + cls.SMS_PANEL_API_KEY,
        }, method='POST')
        with urlopen(req, timeout=12) as response:
            result = json.loads(response.read())
            # پاسخ نمونه API سفارشی؛ برای پنل خود این شرط را تطبیق دهید.
            if not 200 <= response.status < 300 or result.get('success') is not True:
                raise RuntimeError('ارسال پیامک توسط پنل تأیید نشد.')
