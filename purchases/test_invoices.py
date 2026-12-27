from uuid import uuid4
from decimal import Decimal
from django.test import TestCase
from rest_framework.test import APIClient
from accounts.models import User
from sales.models import Product
from .models import Purchase, PurchaseInvoice, purchase_today

class PurchaseInvoiceTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='manager', role='MANAGER')
        self.client = APIClient(); self.client.force_authenticate(self.user)
        self.product = Product.objects.create(name='خامه', sku='1', unit='kg', cost_price=100, sale_price=150, stock_quantity=0)
    def body(self, **kwargs):
        return {'client_reference': str(uuid4()), 'kind':'PURCHASE', 'supplier':'تأمین‌کننده', 'date':str(purchase_today()), 'discount_percent':'10', 'tax_percent':'9', 'items':[{'product':self.product.pk,'quantity':'2','unit_price':'100'}, {'product':self.product.pk,'quantity':'1','unit_price':'999','is_gift':True}], **kwargs}
    def post(self, data, status=201):
        r=self.client.post('/api/purchases/invoices/',data,format='json'); self.assertEqual(r.status_code,status,r.data); return r.data
    def test_purchase_gifts_inventory_totals_and_replay(self):
        data=self.body(); row=self.post(data)
        self.assertEqual(row['total'],'196.20'); self.assertEqual(row['items'][1]['unit_price'],'0.00')
        self.assertEqual(self.post(data,200)['id'],row['id'])
        self.product.refresh_from_db(); self.assertEqual(self.product.stock_quantity,3)
        self.assertEqual(self.product.cost_price, Decimal('65.40'))
        self.assertEqual(sum(p.total_cost for p in Purchase.objects.all()), Decimal('196.20'))
        self.assertEqual(self.client.get('/api/purchases/invoices/customer_balance/',{'customer':'تأمین‌کننده'}).data['balance'],'196.20')
        self.assertEqual(self.client.patch(f'/api/purchases/{Purchase.objects.first().pk}/',{'quantity':'4'},format='json').status_code,400)
        self.assertEqual(self.client.delete(f'/api/purchases/{Purchase.objects.first().pk}/').status_code,400)
        self.assertEqual(self.client.post(f'/api/purchases/{Purchase.objects.first().pk}/expenses/', {'kind':'OTHER','amount':'10'}, format='json').status_code,400)
    def test_return_original_price_stock_and_limit(self):
        row=self.post(self.body()); line=row['items'][0]
        data=self.body(kind='RETURN',source=row['id'],items=[{'product':self.product.pk,'order_item':line['order_item'],'quantity':'1','unit_price':'1'}])
        returned=self.post(data); self.assertEqual(returned['total'],'98.10')
        self.product.refresh_from_db(); self.assertEqual(self.product.stock_quantity,2)
        self.assertEqual(self.post(data,200)['id'],returned['id'])
        data['client_reference']=str(uuid4()); data['items'][0]['quantity']='2'; self.post(data,400)
        self.assertEqual(PurchaseInvoice.objects.count(),2)
        self.assertEqual(self.client.get('/api/purchases/invoices/customer_balance/',{'customer':'تأمین‌کننده'}).data['balance'],'98.10')
    def test_invalid_stock_permissions_and_search(self):
        self.product.stock_quantity=None; self.product.save(); self.post(self.body(),400)
        self.assertFalse(PurchaseInvoice.objects.exists())
        self.product.stock_quantity=0; self.product.save(); row=self.post(self.body())
        self.assertEqual(self.client.get('/api/purchases/invoices/',{'search':row['number']}).data['count'],1)
        self.assertEqual(self.client.get(f"/api/purchases/invoices/{row['id']}/").data['supplier'],'تأمین‌کننده')
        self.client.force_authenticate(None); self.assertEqual(self.client.get('/api/purchases/invoices/').status_code,401)
