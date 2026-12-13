from decimal import Decimal
from uuid import uuid4
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient
from accounts.models import User
from customers.models import Customer
from system_settings.models import AccountingReceipt
from .models import Invoice, Order, Product


class InvoiceTests(TestCase):
    def setUp(self):
        self.manager = User.objects.create_user(username='manager', role='MANAGER')
        self.marketer = User.objects.create_user(username='marketer', role='MARKETER')
        self.customer = Customer.objects.create(store_name='گلستان', manager_name='مدیر', phone_number='0912', assigned_marketer=self.marketer, created_by=self.manager)
        self.product = Product.objects.create(name='خامه', sku='cream', sale_price=100, cost_price=50, stock_quantity=20)
        self.client = APIClient()
        self.client.force_authenticate(self.manager)

    def body(self, **extra):
        return {'client_reference': str(uuid4()), 'customer': self.customer.pk, 'kind': 'SALE', 'date': str(timezone.localdate()), 'discount_percent': '10', 'tax_percent': '9', 'items': [{'product': self.product.pk, 'quantity': '2', 'unit_price': '100'}], **extra}

    def post(self, body, status=201):
        response = self.client.post('/api/sales/invoices/', body, format='json')
        self.assertEqual(response.status_code, status, response.data)
        return response.data

    def test_sale_totals_inventory_activity_receipts_and_idempotency(self):
        AccountingReceipt.objects.create(customer=self.customer, method='CASH', payer_name='گلستان', amount=30)
        body = self.body()
        sale = self.post(body)
        self.assertEqual(sale['total'], '196.20')
        self.assertEqual(sale['previous_balance'], '-30.00')
        self.assertEqual(sale['discount_amount'], '20.00')
        self.assertEqual(self.post(body, 200)['id'], sale['id'])
        body['tax_percent'] = '8'
        self.post(body, 400)
        self.assertEqual(Invoice.objects.count(), 1)
        order = Order.objects.get(invoice__pk=sale['id'])
        self.assertEqual(order.items.get().unit_discount, Decimal('10'))
        from activities.models import Activity
        self.assertTrue(Activity.objects.filter(order=order).exists())
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 18)
        result = self.client.get('/api/sales/invoices/customer_balance/', {'customer': self.customer.pk})
        self.assertEqual(result.data['balance'], '166.20')

    def test_partial_return_uses_original_price_and_prevents_over_return(self):
        sale = self.post(self.body())
        body = self.body(kind='RETURN', source=sale['id'], discount_percent='0', tax_percent='0', items=[{'product': self.product.pk, 'order_item': sale['items'][0]['order_item'], 'quantity': '1', 'unit_price': '1'}])
        returned = self.post(body)
        self.assertEqual(returned['source_number'], sale['number'])
        self.assertEqual(returned['items'][0]['line_total'], '100.00')
        self.assertEqual(returned['total'], '98.10')
        self.assertEqual(returned['previous_balance'], '196.20')
        self.assertEqual(self.post(body, 200)['id'], returned['id'])
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 19)
        order = Order.objects.get(invoice__pk=sale['id'])
        self.assertEqual(order.items.get().returned_quantity, 1)
        self.assertEqual(self.client.get('/api/sales/invoices/customer_balance/', {'customer': self.customer.pk}).data['balance'], '98.10')
        body['client_reference'] = str(uuid4())
        body['items'][0]['quantity'] = '2'
        self.post(body, 400)
        self.assertEqual(Invoice.objects.count(), 2)

    def test_invalid_stock_empty_items_wrong_customer_and_permissions(self):
        self.post(self.body(items=[]), 400)
        self.post(self.body(discount_percent=101), 400)
        self.post(self.body(items=[{'product': self.product.pk, 'quantity': '21', 'unit_price': '100'}]), 400)
        self.assertFalse(Invoice.objects.exists())
        self.assertFalse(Order.objects.exists())
        sale = self.post(self.body())
        other = Customer.objects.create(store_name='دیگر', manager_name='مدیر', phone_number='0913', assigned_marketer=self.marketer, created_by=self.manager)
        self.post(self.body(kind='RETURN', source=sale['id'], customer=other.pk), 400)
        self.client.force_authenticate(self.marketer)
        self.assertEqual(self.client.get('/api/sales/invoices/').status_code, 403)
        self.assertEqual(self.client.get('/api/sales/invoices/options_data/').status_code, 403)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get('/api/sales/invoices/').status_code, 401)

    def test_search_details_cancelled_source_and_duplicate_return_lines(self):
        sale = self.post(self.body())
        result = self.client.get('/api/sales/invoices/', {'search': sale['number']})
        self.assertEqual(result.data['count'], 1)
        detail = self.client.get(f"/api/sales/invoices/{sale['id']}/")
        self.assertEqual(detail.data['items'][0]['remaining_quantity'], '2.000')
        self.assertEqual(detail.data['items'][0]['line_total'], '200.00')
        self.assertEqual(detail.data['customer_display_name'], 'مدیر / گلستان')
        self.assertEqual(detail.data['previous_balance'], '0.00')
        line = {'product': self.product.pk, 'order_item': sale['items'][0]['order_item'], 'quantity': '1', 'unit_price': '100'}
        self.post(self.body(kind='RETURN', source=sale['id'], items=[line, line]), 400)
        self.assertEqual(Order.objects.get().items.get().returned_quantity, 0)
        self.client.post(f'/api/sales/orders/{Order.objects.get().pk}/cancel/')
        self.post(self.body(kind='RETURN', source=sale['id'], items=[line]), 400)

    def test_fractional_prices_match_ledger_and_large_totals_are_rejected(self):
        sale = self.post(self.body(discount_percent='20', tax_percent='0', items=[{'product': self.product.pk, 'quantity': '.005', 'unit_price': '1'}]))
        self.assertEqual(sale['subtotal'], '0.01')
        self.assertEqual(sale['total'], '0.00')
        self.assertEqual(self.client.get('/api/sales/invoices/customer_balance/', {'customer': self.customer.pk}).data['balance'], '0.00')
        self.post(self.body(items=[{'product': self.product.pk, 'quantity': '99999999999', 'unit_price': '9999999999999999'}]), 400)
