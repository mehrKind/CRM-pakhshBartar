from django.contrib import admin
from .models import AppRelease

@admin.register(AppRelease)
class AppReleaseAdmin(admin.ModelAdmin):
    list_display = ['version_name','build_number','is_active','created_at']
    list_filter = ['is_active']
    search_fields = ['version_name','notes']
    readonly_fields = ['created_at']


from django import forms
from .models import IntegrationToken, AccountingReceipt

class IntegrationTokenForm(forms.ModelForm):
    raw_token = forms.CharField(label='توکن جدید', required=False, strip=False,
        widget=forms.PasswordInput(render_value=False, attrs={'autocomplete':'new-password'}),
        help_text='توکن تصادفی ۳۲ تا ۲۵۶ کاراکتری وارد کنید. متن توکن ذخیره یا دوباره نمایش داده نمی‌شود؛ هنگام ویرایش، خالی یعنی بدون تغییر.')
    class Meta:
        model = IntegrationToken
        fields = ['name','raw_token','is_active','expires_at']
    def clean_raw_token(self):
        secret = self.cleaned_data.get('raw_token','')
        if not secret and not self.instance.pk: raise forms.ValidationError('توکن را وارد کنید.')
        if secret:
            if not 32 <= len(secret) <= 256 or any(ord(c)<33 or ord(c)>126 for c in secret):
                raise forms.ValidationError('توکن باید ۳۲ تا ۲۵۶ کاراکتر ASCII بدون فاصله باشد.')
            if IntegrationToken.objects.filter(token_digest=IntegrationToken.digest(secret)).exclude(pk=self.instance.pk).exists():
                raise forms.ValidationError('این توکن قبلاً ثبت شده است.')
        return secret
    def save(self, commit=True):
        instance = super().save(commit=False)
        if self.cleaned_data.get('raw_token'): instance.token_digest = IntegrationToken.digest(self.cleaned_data['raw_token'])
        if commit: instance.save()
        return instance

@admin.register(IntegrationToken)
class IntegrationTokenAdmin(admin.ModelAdmin):
    form = IntegrationTokenForm
    list_display = ['name','is_active','expires_at','last_used_at']
    list_filter = ['is_active']
    search_fields = ['name']
    fields = ['name','raw_token','is_active','expires_at','last_used_at','created_at']
    readonly_fields = ['last_used_at','created_at']

@admin.register(AccountingReceipt)
class AccountingReceiptAdmin(admin.ModelAdmin):
    list_display = ['payer_name','method','bank','amount','received_at','due_date','is_void']
    list_filter = ['method','bank','is_void','received_at']
    search_fields = ['payer_name','reference_number','customer__store_name','order__number']
    date_hierarchy = 'received_at'
    autocomplete_fields = ['customer']
    raw_id_fields = ['order']
    readonly_fields = ['created_at']
