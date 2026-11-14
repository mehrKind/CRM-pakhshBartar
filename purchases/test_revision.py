from decimal import Decimal
from django.test import TestCase
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken
from accounts.models import User
from sales.models import Product
from purchases.models import Purchase, PurchaseExpense
from system_settings.models import AccessPolicy
from system_settings.policy import base_matrix

class RevisionTests(TestCase):
    def setUp(self):
        self.manager=User.objects.create_user(username='manager',role='MANAGER')
        self.staff=User.objects.create_user(username='staff',role='SECRETARY')
        self.product=Product.objects.create(name='Cream',sku='cream',cost_price=100,sale_price=200,stock_quantity=0)
        self.purchase=Purchase.objects.create(product=self.product,supplier='Supplier',invoice_number='1',quantity=10,package_count=2,unit_price=100,sale_price=200,created_by=self.manager)
        self.client=APIClient()
    def login(self,user):
        self.client.credentials(HTTP_AUTHORIZATION='Bearer '+str(RefreshToken.for_user(user).access_token))
    def test_expenses_multiply_by_purchase_quantity_or_cartons(self):
        self.login(self.manager)
        for basis,amount in [('KG','50.00'),('CARTON','10.00'),('TOTAL','5.00')]:
            r=self.client.post(f'/api/purchases/{self.purchase.pk}/expenses/',{'kind':'TRANSPORT','amount':'5','basis':basis},format='json')
            self.assertEqual(r.status_code,201,r.data)
            self.assertEqual(PurchaseExpense.objects.get(pk=r.data['id']).total_amount,Decimal(amount))
        self.purchase.refresh_from_db()
        self.assertEqual(self.purchase.total_cost,Decimal('1065.00'))
    def test_all_permissions_are_assignable_but_financial_values_stay_private(self):
        self.login(self.manager)
        matrix=base_matrix('MANAGER')
        r=self.client.put(f'/api/settings/users/{self.staff.pk}/access/',{'matrix':matrix},format='json')
        self.assertEqual(r.status_code,200,r.data)
        self.assertTrue(all(all(row.values()) for row in r.data['ceiling'].values()))
        self.login(self.staff)
        r=self.client.get('/api/sales/products/')
        self.assertEqual(r.status_code,200,r.data)
        self.assertNotIn('cost_price',str(r.data))
        r=self.client.get(f'/api/purchases/{self.purchase.pk}/')
        self.assertEqual(r.status_code,200,r.data)
        for key in ['unit_price','calculations','expenses']:
            self.assertNotIn(key,r.data)
        r=self.client.get('/api/reports/sales/')
        self.assertEqual(r.status_code,200,r.data)
        self.assertNotIn('profit',r.data['summary'])
        self.assertEqual(self.client.get(f'/api/purchases/{self.purchase.pk}/image/').status_code,403)
        self.login(self.manager)
        r=self.client.get(f'/api/purchases/{self.purchase.pk}/')
        self.assertIn('unit_price',r.data)
        self.assertIn('calculations',r.data)
