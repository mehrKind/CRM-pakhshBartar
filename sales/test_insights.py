from datetime import timedelta
from decimal import Decimal
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken
from accounts.models import User
from customers.models import Customer
from sales.models import Product, Order, OrderItem

class SalesInsightsTests(TestCase):
    def setUp(self):
        self.manager=User.objects.create_user(username='manager',role='MANAGER')
        self.marketer=User.objects.create_user(username='marketer',role='MARKETER')
        self.customer=Customer.objects.create(store_name='گلستان',manager_name='مدیر',phone_number='0912',assigned_marketer=self.marketer,created_by=self.manager,region='غرب')
        self.p1=Product.objects.create(name='خامه ویژه',sku='1',unit='kg',sale_price=100,cost_price=50,stock_quantity=3)
        self.p2=Product.objects.create(name='خامه دوم',sku='2',unit='box',sale_price=200,cost_price=100)
        now=timezone.now()
        self.order=Order.objects.create(number='1',region='غرب',customer=self.customer,marketer=self.marketer,created_by=self.manager,status='CONFIRMED',occurred_at=now-timedelta(minutes=1),operating_cost=20)
        OrderItem.objects.create(order=self.order,product=self.p1,product_name=self.p1.name,unit='kg',quantity=10,returned_quantity=2,unit_price=100,unit_cost=50,unit_discount=10)
        o2=Order.objects.create(number='2',region='شرق',customer=self.customer,marketer=self.marketer,created_by=self.manager,status='CONFIRMED',occurred_at=now-timedelta(minutes=1))
        OrderItem.objects.create(order=o2,product=self.p2,product_name=self.p2.name,unit='box',quantity=5,unit_price=200,unit_cost=100)
        Order.objects.create(number='void',customer=self.customer,marketer=self.marketer,created_by=self.manager,status='CANCELLED')
        Order.objects.create(number='future',customer=self.customer,marketer=self.marketer,created_by=self.manager,status='CONFIRMED',occurred_at=now+timedelta(days=1))
        self.query={'start_date':(now.date()-timedelta(days=7)).isoformat(),'end_date':(now.date()+timedelta(days=1)).isoformat()}
        self.client=APIClient();self.login(self.manager)
    def login(self,user):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {RefreshToken.for_user(user).access_token}')
    def get(self,section='overview',**extra):
        response=self.client.get('/api/sales/insights/',{**self.query,'section':section,**extra})
        self.assertEqual(response.status_code,200,response.data)
        return response.data
    def test_totals_regions_product_units_and_marketers(self):
        result=self.get()
        self.assertEqual(result['summary']['sales'],'1720.00')
        self.assertEqual(result['summary']['profit'],'800.00')
        self.assertEqual(result['summary']['orders'],2)
        regions=self.get('regions')
        self.assertEqual(regions['table']['count'],2)
        selected=self.get('regions',region='غرب')
        self.assertEqual(selected['customers']['results'][0]['sales'],'720.00')
        self.assertEqual(selected['customers']['results'][0]['profit'],'300.00')
        self.customer.region='شمال';self.customer.save()
        self.assertEqual(self.get('regions',search='غرب')['table']['count'],1)
        self.assertEqual(self.get('regions',search='غرب')['customers']['results'][0]['sales'],'720.00')
        products=self.get('products')['table']['results']
        self.assertEqual({p['unit'] for p in products},{'kg','box'})
        marketers=self.get('marketers')['table']['results']
        self.assertEqual(marketers[0]['customers'],1)
        self.assertEqual(marketers[0]['orders'],2)
    def test_forecast_never_invents_stock_and_validates_inputs(self):
        rows={r['id']:r for r in self.get('forecast')['table']['results']}
        self.assertEqual(rows[self.p1.id]['predicted_quantity'],'8.800')
        self.assertEqual(rows[self.p1.id]['required_supply'],'5.800')
        self.assertIsNone(rows[self.p2.id]['stock'])
        self.assertIsNone(rows[self.p2.id]['required_supply'])
        self.assertEqual(self.client.patch(f'/api/sales/products/{self.p1.id}/',{'stock_quantity':-1},format='json').status_code,400)
        self.assertEqual(self.client.patch(f'/api/sales/products/{self.p1.id}/',{'stock_quantity':10},format='json').status_code,200)
        self.assertEqual({r['id']:r for r in self.get('forecast')['table']['results']}[self.p1.id]['required_supply'],'0.000')
        self.assertEqual(self.get('products',page_size=1)['table']['has_next'],True)
        self.assertEqual(self.client.get('/api/sales/insights/',{**self.query,'page_size':0}).status_code,400)
        self.assertEqual(self.client.get('/api/sales/insights/',{'section':'bad'}).status_code,400)
    def test_snapshot_permissions_and_empty_states(self):
        response=self.client.post('/api/sales/orders/',{'number':'new','customer':self.customer.id,'marketer':self.marketer.id,'items':[{'product':self.p1.id,'quantity':'1'}]},format='json')
        self.assertEqual(response.status_code,201,response.data)
        self.assertEqual(response.data['region'],'غرب')
        self.login(self.marketer)
        self.assertEqual(self.client.get('/api/sales/insights/').status_code,403)
        self.client.credentials()
        self.assertEqual(self.client.get('/api/sales/insights/').status_code,401)
        self.login(self.manager)
        Order.objects.all().delete()
        self.assertEqual(self.get()['summary']['sales'],'0.00')
        self.assertFalse(self.get('forecast')['forecast']['has_history'])
