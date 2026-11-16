from datetime import datetime, date, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo
from django.test import TestCase, override_settings
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken
from accounts.models import User
from customers.models import Customer
from sales.models import Product, Order, OrderItem
from system_settings.models import IntegrationToken, AccountingReceipt, AuditEvent
from system_settings.admin import IntegrationTokenForm
from reports.accounting import DailyQuery, jalali_string

TZ=ZoneInfo('Asia/Tehran')
BASE='/api/integrations/accounting/'
SECRET_A='test-only-accounting-token-A-0123456789'
SECRET_B='test-only-accounting-token-B-0123456789'

@override_settings(ACCOUNTING_API_REQUIRE_HTTPS=False)
class AccountingIntegrationTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client=APIClient()
        self.token=IntegrationToken.objects.create(name='Telegram bot A',token_digest=IntegrationToken.digest(SECRET_A))
        self.token_b=IntegrationToken.objects.create(name='Telegram bot B',token_digest=IntegrationToken.digest(SECRET_B))
        self.admin=User.objects.create_superuser(username='admin',password='Admin!9284strong')
        self.marketer=User.objects.create_user(username='marketer',role='MARKETER')
        self.customer=Customer.objects.create(store_name='Store',manager_name='Owner',phone_number='123',assigned_marketer=self.marketer,created_by=self.admin)
        self.cream=Product.objects.create(name='Cream',sku='cream',unit='kg',cost_price=30,sale_price=100,include_in_daily_cream_report=True)
        self.other=Product.objects.create(name='Other',sku='other',unit='kg',cost_price=10,sale_price=50)
        self.stamp=datetime(2026,10,24,12,tzinfo=TZ)
        self.client.credentials(HTTP_AUTHORIZATION='Bearer '+SECRET_A)
    def order(self, number, stamp=None,status='CONFIRMED', product=None,qty='2',returned='0'):
        product=product or self.cream
        order=Order.objects.create(number=number,customer=self.customer,marketer=self.marketer,created_by=self.admin,occurred_at=stamp or self.stamp,status=status)
        OrderItem.objects.create(order=order,product=product,product_name=product.name,unit=product.unit,quantity=Decimal(qty),returned_quantity=Decimal(returned),unit_price=product.sale_price,unit_cost=product.cost_price,unit_discount=0)
        return order
    def receipt(self,method='POS',amount='100',**kwargs):
        values={'method':method,'payer_name':'Payer','amount':Decimal(amount),'received_at':self.stamp,'bank':'MEHR' if method=='POS' else ''}
        values.update(kwargs)
        return AccountingReceipt.objects.create(**values)
    def test_tokens_required_active_expiring_read_only_and_scoped(self):
        for headers in [{},{'HTTP_AUTHORIZATION':'Bearer invalid'},{'HTTP_AUTHORIZATION':'Basic '+SECRET_A}]:
            self.client.credentials(**headers)
            for path in ['health/','daily-report/','receipts/','invoices/']:
                self.assertEqual(self.client.get(BASE+path).status_code,401,path)
        for secret,name in [(SECRET_A,'Telegram bot A'),(SECRET_B,'Telegram bot B')]:
            self.client.credentials(HTTP_AUTHORIZATION='Bearer '+secret)
            self.assertEqual(self.client.get(BASE+'health/').data['token_name'],name)
            self.assertEqual(self.client.post(BASE+'daily-report/',{}).status_code,405)
        self.assertEqual(self.client.get('/api/settings/users/').status_code,401)
        self.token_b.is_active=False;self.token_b.save()
        self.assertEqual(self.client.get(BASE+'health/').status_code,401)
        self.client.credentials(HTTP_AUTHORIZATION='Bearer '+SECRET_A)
        self.token.expires_at=timezone.now()-timedelta(seconds=1);self.token.save()
        self.assertEqual(self.client.get(BASE+'health/').status_code,401)
        self.client.credentials(HTTP_AUTHORIZATION='Bearer '+str(RefreshToken.for_user(self.admin).access_token))
        self.assertEqual(self.client.get(BASE+'health/').status_code,401)
    def test_daily_totals_dates_returns_and_receipts_are_independent(self):
        self.order('cream',qty='10',returned='1')
        self.order('other',product=self.other,qty='3')
        self.order('draft',status='DRAFT');self.order('cancelled',status='CANCELLED')
        self.order('next',stamp=datetime(2026,10,25,tzinfo=TZ))
        self.receipt(amount='100')
        self.receipt(amount='200',bank='POST_BANK')
        self.receipt(method='CHEQUE',amount='300',bank='MELLI',due_date=date(2026,11,1))
        self.receipt(method='CASH',amount='50')
        self.receipt(amount='999',is_void=True)
        self.receipt(amount='999',received_at=datetime(2026,10,25,tzinfo=TZ))
        r=self.client.get(BASE+'daily-report/',{'date':'1405-08-02'})
        self.assertEqual(r.status_code,200,r.data)
        self.assertEqual(r.data['meta']['date'],'2026-10-24')
        self.assertEqual(r.data['meta']['jalali_date'],'1405-08-02')
        self.assertEqual(r.data['meta']['currency'],'IRR')
        self.assertEqual(r.data['summary'],{'pos_amount':'300.00','cheque_amount':'300.00','cash_amount':'50.00','receipt_count':4,'issued_invoice_count':2,'net_sales_amount':'1050.00','cream_sales_kg':'9.000'})
        self.assertEqual(len(r.data['cream_breakdown']),1)
        self.assertNotIn('unit_cost',str(r.data))
        self.assertNotIn('cost_price',str(r.data))
        self.assertEqual(r['Cache-Control'],'no-store')
        self.token.refresh_from_db();self.assertIsNotNone(self.token.last_used_at)
        self.assertNotIn(SECRET_A,str(r.data))
        self.assertEqual(self.client.get(BASE+'daily-report/',{'date':'۲۰۲۶/۱۰/۲۴'}).data['summary'],r.data['summary'])
    def test_pagination_filters_and_unknown_cream_configuration(self):
        self.receipt();self.receipt(method='CASH')
        self.order('1');self.order('2')
        r=self.client.get(BASE+'receipts/',{'date':'2026-10-24','method':'CASH','page_size':1})
        self.assertEqual(r.data['count'],1);self.assertEqual(r.data['results'][0]['method'],'CASH')
        r=self.client.get(BASE+'invoices/',{'date':'1405-08-02','page_size':1,'page':2})
        self.assertEqual(r.data['count'],2);self.assertEqual(len(r.data['results']),1)
        self.assertNotIn('unit_cost',str(r.data))
        Product.objects.all().update(include_in_daily_cream_report=False)
        data=self.client.get(BASE+'daily-report/',{'date':'1405-08-02'}).data
        self.assertFalse(data['cream_tracking_configured']);self.assertIsNone(data['summary']['cream_sales_kg'])
        for params in [{'date':'1405-13-01'},{'date':'1405-12-30'},{'date':'bad'},{'page_size':501},{'page':0}]:
            self.assertEqual(self.client.get(BASE+'daily-report/',params).status_code,400,params)
        self.assertEqual(jalali_string(date(2025,3,20)),'1403-12-30')
    def test_admin_token_hash_rotation_and_validation(self):
        secret='new-test-only-secret-token-0123456789'
        form=IntegrationTokenForm(data={'name':'third bot','raw_token':secret,'is_active':True})
        self.assertTrue(form.is_valid(),form.errors)
        token=form.save()
        self.assertEqual(token.token_digest,IntegrationToken.digest(secret));self.assertNotEqual(token.token_digest,secret)
        self.assertFalse(IntegrationTokenForm(data={'name':'duplicate','raw_token':secret}).is_valid())
        self.assertFalse(IntegrationTokenForm(data={'name':'weak','raw_token':'123'}).is_valid())
        self.client.force_login(self.admin)
        response=self.client.get(f'/admin/system_settings/integrationtoken/{token.pk}/change/')
        self.assertEqual(response.status_code,200)
        self.assertNotContains(response,secret);self.assertNotContains(response,token.token_digest)
        self.assertNotIn('token_digest',str(list(AuditEvent.objects.values('before','after'))))
        rotated=secret+'-rotated'
        form=IntegrationTokenForm(instance=token,data={'name':'third bot','raw_token':rotated,'is_active':True})
        self.assertTrue(form.is_valid(),form.errors);form.save()
        self.client.credentials(HTTP_AUTHORIZATION='Bearer '+secret)
        self.assertEqual(self.client.get(BASE+'health/').status_code,401)
        self.client.credentials(HTTP_AUTHORIZATION='Bearer '+rotated)
        self.assertEqual(self.client.get(BASE+'health/').status_code,200)
        with self.assertRaises(ValidationError): AccountingReceipt(method='CHEQUE',payer_name='Payer',amount=1).full_clean()

    def test_https_and_daily_midnight_boundary(self):
        with override_settings(ACCOUNTING_API_REQUIRE_HTTPS=True):
            self.assertEqual(self.client.get(BASE+'health/').status_code,401)
            self.assertEqual(self.client.get(BASE+'health/',secure=True).status_code,200)
        self.receipt(received_at=datetime(2026,10,23,20,29,59,tzinfo=ZoneInfo('UTC')))
        self.receipt(received_at=datetime(2026,10,23,20,30,tzinfo=ZoneInfo('UTC')),amount='17')
        self.assertEqual(self.client.get(BASE+'daily-report/',{'date':'1405-08-02'}).data['summary']['pos_amount'],'17.00')
    def test_admin_posts_do_not_write_secret_to_audit(self):
        secret='admin-post-test-only-token-01234567890'
        self.client.force_login(self.admin)
        response=self.client.post('/admin/system_settings/integrationtoken/add/',{'name':'admin-posted','raw_token':secret,'is_active':'on','_save':'Save'})
        self.assertEqual(response.status_code,302)
        event=AuditEvent.objects.filter(resource='system_settings.IntegrationToken').last()
        self.assertIsNotNone(event)
        self.assertNotIn('token_digest',event.after)
        self.assertNotIn(secret,str(event.after))
