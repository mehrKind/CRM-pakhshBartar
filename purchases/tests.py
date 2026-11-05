from datetime import timedelta
from decimal import Decimal
from io import BytesIO
from tempfile import TemporaryDirectory
from PIL import Image
from django.test import TestCase, override_settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken
from accounts.models import User
from customers.models import Customer
from sales.models import Product, OrderItem
from .models import Purchase, PurchaseExpense

class PurchaseTests(TestCase):
    def setUp(self):
        self.manager=User.objects.create_user(username='manager',role='MANAGER')
        self.marketer=User.objects.create_user(username='marketer',role='MARKETER')
        self.customer=Customer.objects.create(store_name='shop',manager_name='owner',phone_number='0912',assigned_marketer=self.marketer,created_by=self.manager)
        self.product=Product.objects.create(name='cream',sku='cream',unit='kg',sale_price=150,cost_price=100,stock_quantity=0)
        self.client=APIClient();self.login(self.manager)
    def login(self,user):self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {RefreshToken.for_user(user).access_token}')
    def create(self,**extra):
        data={'supplier':'Supplier','product':self.product.pk,'invoice_number':'P1','quantity':'10','package_count':2,'unit_price':'100','sale_price':'150','expenses':[{'kind':'TRANSPORT','amount':'20'},{'kind':'DISCOUNT','amount':'5'}],**extra}
        response=self.client.post('/api/purchases/',data,format='json')
        self.assertEqual(response.status_code,201,response.data)
        return response.data
    def test_create_edit_delete_purchase_updates_stock_without_double_counting(self):
        row=self.create();self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity,10)
        self.assertEqual(self.product.cost_price,Decimal('101.50'))
        self.assertEqual(Decimal(row['calculations']['total_cost']),1015)
        path=f'/api/purchases/{row["id"]}/'
        edited=self.client.patch(path,{'quantity':'12'},format='json')
        self.assertEqual(edited.status_code,200,edited.data)
        self.product.refresh_from_db();self.assertEqual(self.product.stock_quantity,12)
        self.assertEqual(self.client.patch(path,{'quantity':'12'},format='json').status_code,200)
        self.product.refresh_from_db();self.assertEqual(self.product.stock_quantity,12)
        self.assertEqual(self.client.delete(path).status_code,204)
        self.product.refresh_from_db();self.assertEqual(self.product.stock_quantity,0)
    def test_expense_crud_discount_validation_and_summary(self):
        row=self.create();path=f'/api/purchases/{row["id"]}/expenses/'
        expense=self.client.post(path,{'kind':'TAX','amount':'100','description':'tax'},format='json')
        self.assertEqual(expense.status_code,201,expense.data)
        self.product.refresh_from_db();self.assertEqual(self.product.cost_price,Decimal('111.50'))
        detail=f'{path}{expense.data["id"]}/'
        self.assertEqual(self.client.patch(detail,{'amount':'50'},format='json').status_code,200)
        self.assertEqual(self.client.delete(detail).status_code,204)
        self.assertEqual(self.client.post(path,{'kind':'DISCOUNT','amount':'100000'},format='json').status_code,400)
        overview=self.client.get('/api/purchases/overview/')
        self.assertEqual(overview.status_code,200,overview.data)
        self.assertEqual(Decimal(overview.data['purchased_kg']),10)
        self.assertEqual(Decimal(overview.data['inventory_value']),Decimal('1015'))
        self.assertEqual(self.client.get('/api/purchases/',{'search':'Supplier'}).data['count'],1)
    def test_confirm_and_cancel_order_affect_known_stock_once_and_preserve_cost(self):
        row=self.create()
        response=self.client.post('/api/sales/orders/',{'number':'S1','status':'CONFIRMED','customer':self.customer.pk,'marketer':self.marketer.pk,'items':[{'product':self.product.pk,'quantity':'3'}]},format='json')
        self.assertEqual(response.status_code,201,response.data)
        item=OrderItem.objects.get(order_id=response.data['id'])
        self.assertTrue(item.inventory_applied);self.assertEqual(item.unit_cost,Decimal('101.50'))
        self.product.refresh_from_db();self.assertEqual(self.product.stock_quantity,7)
        self.assertEqual(self.client.delete(f'/api/purchases/{row["id"]}/').status_code,400)
        self.assertTrue(Purchase.objects.filter(pk=row['id']).exists())
        self.assertEqual(self.client.patch(f'/api/purchases/{row["id"]}/',{'unit_price':'200'},format='json').status_code,200)
        item.refresh_from_db();self.assertEqual(item.unit_cost,Decimal('101.50'))
        path=f'/api/sales/orders/{response.data["id"]}/cancel/'
        self.assertEqual(self.client.post(path).status_code,200)
        self.assertEqual(self.client.post(path).status_code,200)
        self.product.refresh_from_db();self.assertEqual(self.product.stock_quantity,10)
    def test_unknown_stock_new_product_future_date_and_access(self):
        Product.objects.filter(pk=self.product.pk).update(stock_quantity=None)
        response=self.client.post('/api/purchases/',{'supplier':'s','product':self.product.pk,'invoice_number':'x','quantity':2,'unit_price':10,'sale_price':20},format='json')
        self.assertEqual(response.status_code,400,response.data)
        row=self.create(opening_stock='5');self.product.refresh_from_db();self.assertEqual(self.product.stock_quantity,15)
        response=self.client.post('/api/purchases/',{'supplier':'s','product_name':'new cream','invoice_number':'new','quantity':2,'unit_price':10,'sale_price':20},format='json')
        self.assertEqual(response.status_code,201,response.data)
        self.assertEqual(Decimal(response.data['stock']),2)
        future=(timezone.now().date()+timedelta(days=3)).isoformat()
        self.assertEqual(self.client.patch(f'/api/purchases/{row["id"]}/',{'purchased_at':future},format='json').status_code,400)
        self.login(self.marketer)
        self.assertEqual(self.client.get('/api/purchases/').status_code,403)
        self.assertEqual(self.client.delete(f'/api/purchases/{row["id"]}/').status_code,403)
    def test_private_image_validation_and_retrieval(self):
        row=self.create();path=f'/api/purchases/{row["id"]}/image/'
        with TemporaryDirectory() as directory, override_settings(MEDIA_ROOT=directory):
            self.assertEqual(self.client.post(path,{'file':SimpleUploadedFile('bad.png',b'invalid')},format='multipart').status_code,400)
            buffer=BytesIO();Image.new('RGB',(8,8),'white').save(buffer,format='PNG')
            upload=self.client.post(path,{'file':SimpleUploadedFile('image.png',buffer.getvalue(),content_type='image/png')},format='multipart')
            self.assertEqual(upload.status_code,200,upload.data)
            response=self.client.get(path);self.assertEqual(response.status_code,200);response.close()
            self.client.credentials();self.assertEqual(self.client.get(path).status_code,401)
    def test_inventory_shortage_rolls_back_order_and_alert_overrides(self):
        response=self.client.post('/api/sales/orders/',{'number':'bad','status':'CONFIRMED','customer':self.customer.pk,'marketer':self.marketer.pk,'items':[{'product':self.product.pk,'quantity':1}]},format='json')
        self.assertEqual(response.status_code,400,response.data)
        self.product.refresh_from_db();self.assertEqual(self.product.stock_quantity,0)
        self.assertFalse(OrderItem.objects.filter(order__number='bad').exists())
        key='unknown_region';path=f'/api/sales/notices/{key}/'
        self.assertEqual(self.client.patch(path,{'title':'عنوان جدید','detail':'شرح'},format='json').status_code,200)
        self.assertEqual(self.client.delete(path).status_code,204)
        from sales.models import SalesNotice
        self.assertTrue(SalesNotice.objects.get(key=key).hidden)
        self.login(self.marketer);self.assertEqual(self.client.patch(path,{'title':'x'},format='json').status_code,403)

    def test_replayed_registration_is_idempotent(self):
        from uuid import uuid4
        reference=str(uuid4())
        data={'client_reference':reference,'supplier':'S','product':self.product.pk,'invoice_number':'same','quantity':2,'unit_price':10,'sale_price':20}
        first=self.client.post('/api/purchases/',data,format='json')
        self.assertEqual(first.status_code,201,first.data)
        second=self.client.post('/api/purchases/',data,format='json')
        self.assertEqual(second.status_code,200,second.data)
        self.assertEqual(first.data['id'],second.data['id'])
        self.product.refresh_from_db();self.assertEqual(self.product.stock_quantity,2)
        self.assertEqual(Purchase.objects.count(),1)

    def test_draft_confirmation_and_duplicate_lines_use_combined_stock(self):
        self.create()
        data={'number':'combined','status':'CONFIRMED','customer':self.customer.pk,'marketer':self.marketer.pk,'items':[{'product':self.product.pk,'quantity':6},{'product':self.product.pk,'quantity':6}]}
        response=self.client.post('/api/sales/orders/',data,format='json')
        self.assertEqual(response.status_code,400,response.data)
        self.product.refresh_from_db();self.assertEqual(self.product.stock_quantity,10)
        data.update(number='draft',status='DRAFT',items=[{'product':self.product.pk,'quantity':4}])
        created=self.client.post('/api/sales/orders/',data,format='json')
        self.assertEqual(created.status_code,201,created.data)
        self.product.refresh_from_db();self.assertEqual(self.product.stock_quantity,10)
        response=self.client.patch(f'/api/sales/orders/{created.data["id"]}/',{'status':'CONFIRMED'},format='json')
        self.assertEqual(response.status_code,200,response.data)
        self.product.refresh_from_db();self.assertEqual(self.product.stock_quantity,6)
