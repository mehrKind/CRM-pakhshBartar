from decimal import Decimal
from datetime import timedelta
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken
from accounts.models import User
from customers.models import Customer
from sales.models import Product, Order, OrderItem


class CustomerApiTests(TestCase):
    def setUp(self):
        self.manager = User.objects.create_user(username="manager", role="MANAGER")
        self.marketer = User.objects.create_user(username="marketer", role="MARKETER")
        self.other = User.objects.create_user(username="other", role="MARKETER")
        self.vip = self.customer("گلستان", "ACTIVE", self.marketer)
        self.new = self.customer("جدید", "NEW", self.marketer)
        self.inactive = self.customer("قدیمی", "INACTIVE", self.other)
        Customer.objects.filter(pk=self.inactive.pk).update(created_at=timezone.now() - timedelta(days=90))
        self.product = Product.objects.create(name="Cream", sku="p1", sale_price=3000000, cost_price=1000000)
        order = Order.objects.create(number="o1", customer=self.vip, marketer=self.marketer, created_by=self.manager, status="CONFIRMED", occurred_at=timezone.now() - timedelta(minutes=1))
        OrderItem.objects.create(order=order, product=self.product, product_name="Cream", unit="kg", quantity=5, unit_price=3000000, unit_cost=1000000)
        self.client = APIClient()
        self.login(self.manager)

    def customer(self, name, status, marketer):
        return Customer.objects.create(store_name=name, manager_name="مدیر", phone_number="09123456789", assigned_marketer=marketer, status=status, created_by=self.manager)

    def login(self, user):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {RefreshToken.for_user(user).access_token}")

    def test_categories_and_real_purchase_details(self):
        overview = self.client.get("/api/customers/overview/")
        self.assertEqual(overview.status_code, 200, overview.data)
        self.assertEqual(overview.data["categories"], {"ALL": 3, "NEW": 1, "ACTIVE": 1, "INACTIVE": 1, "VIP": 1, "CHURN": 1})
        row = self.client.get("/api/customers/", {"category": "VIP"}).data["results"][0]
        self.assertEqual(row["id"], self.vip.pk)
        self.assertEqual(row["tier"], "VIP")
        self.assertEqual(row["total_purchase"], "15000000.00")
        self.assertIsNotNone(row["last_purchase_at"])

    def test_search_pagination_and_category_validation(self):
        self.assertEqual(self.client.get("/api/customers/", {"search": "گلستان"}).data["count"], 1)
        self.assertEqual(len(self.client.get("/api/customers/", {"page_size": 1}).data["results"]), 1)
        self.assertEqual(self.client.get("/api/customers/", {"category": "CHURN"}).data["results"][0]["id"], self.inactive.pk)
        self.assertEqual(self.client.get("/api/customers/", {"category": "bad"}).status_code, 400)

    def test_marketer_scoping_and_jwt_auth(self):
        self.login(self.marketer)
        self.assertEqual(self.client.get("/api/customers/overview/").data["categories"]["ALL"], 2)
        self.assertEqual(self.client.get(f"/api/customers/{self.inactive.pk}/").status_code, 404)
        self.client.credentials()
        self.assertEqual(self.client.get("/api/customers/").status_code, 401)

    def test_customer_creation_records_assignment_history(self):
        response = self.client.post("/api/customers/", {"store_name": "فروشگاه تازه", "manager_name": "مدیر", "phone_number": "09120000000", "assigned_marketer": self.marketer.pk, "registered_at": "2026-07-02T07:15:00Z", "description": "یادداشت ثبت"}, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        customer = Customer.objects.get(pk=response.data["id"])
        self.assertEqual(customer.registered_at.isoformat(), "2026-07-02T07:15:00+00:00")
        self.assertEqual(customer.description, "یادداشت ثبت")
        self.assertEqual(customer.assignment_history.count(), 1)
        self.assertEqual(customer.created_by_id, self.manager.pk)
        options = self.client.get("/api/customers/form-options/")
        self.assertEqual(options.status_code, 200)
        self.assertEqual(len(options.data["marketers"]), 2)

    def test_profile_history_scope_totals_and_period(self):
        from activities.models import Activity
        Activity.objects.create(customer=self.vip, marketer=self.marketer, activity_type="CALL", title="تماس", occurred_at=timezone.now(), outcome="SUCCESS")
        path = f"/api/customers/{self.vip.pk}/profile-history/"
        purchases = self.client.get(path)
        self.assertEqual(purchases.status_code, 200, purchases.data)
        self.assertEqual(purchases.data["summary"]["order_count"], 1)
        self.assertEqual(Decimal(purchases.data["summary"]["total_purchase"]), Decimal("15000000"))
        self.assertEqual(len(purchases.data["results"]), 1)
        activities = self.client.get(path, {"kind": "activities"})
        self.assertEqual(activities.status_code, 200, activities.data)
        self.assertEqual(activities.data["results"][0]["title"], "تماس")
        self.assertEqual(self.client.get(path, {"days": 1}).status_code, 400)
        self.assertEqual(self.client.get(path, {"kind": "invalid"}).status_code, 400)
        self.login(self.other)
        self.assertEqual(self.client.get(path).status_code, 404)
