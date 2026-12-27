from uuid import uuid4
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient
from accounts.models import User
from customers.models import Customer
from .models import TreasuryEntry, AccountingReceipt

class TreasuryTests(TestCase):
    def setUp(self):
        self.manager=User.objects.create_user(username='manager',role='MANAGER')
        marketer=User.objects.create_user(username='marketer',role='MARKETER')
        self.customer=Customer.objects.create(store_name='گلستان',manager_name='مدیر',phone_number='0912',assigned_marketer=marketer,created_by=self.manager)
        self.client=APIClient();self.client.force_authenticate(self.manager)
    def data(self,**kwargs): return {'client_reference':str(uuid4()),'direction':'IN','method':'CASH','party_name':'گلستان','customer':self.customer.pk,'date':str(timezone.localdate()),'amount':'100',**kwargs}
    def test_receipt_replay_and_permissions(self):
        data=self.data();r=self.client.post('/api/treasury/',data,format='json');self.assertEqual(r.status_code,201,r.data)
        self.assertEqual(AccountingReceipt.objects.count(),1)
        self.assertEqual(self.client.post('/api/treasury/',data,format='json').status_code,200)
        self.assertEqual(AccountingReceipt.objects.count(),1)
        data['amount']='200';self.assertEqual(self.client.post('/api/treasury/',data,format='json').status_code,400)
        self.client.force_authenticate(None);self.assertEqual(self.client.get('/api/treasury/').status_code,401)
    def test_payments_reduce_supplier_balance_and_cheque_validation(self):
        data=self.data(direction='OUT',party_name='تأمین‌کننده');data.pop('customer')
        r=self.client.post('/api/treasury/',data,format='json');self.assertEqual(r.status_code,201,r.data)
        self.assertEqual(AccountingReceipt.objects.count(),0)
        from purchases.invoices import supplier_balance
        self.assertEqual(supplier_balance('تأمین‌کننده'),-100)
        data=self.data(method='CHEQUE');self.assertEqual(self.client.post('/api/treasury/',data,format='json').status_code,400)
        self.assertEqual(TreasuryEntry.objects.count(),1)
