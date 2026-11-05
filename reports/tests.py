from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo
from django.test import TestCase
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken
from accounts.models import User, MarketerProfile
from customers.models import Customer
from sales.models import Product, Order, OrderItem

TZ = ZoneInfo("Asia/Tehran")


class ReportsTests(TestCase):
    def setUp(self):
        self.manager = User.objects.create_user(username="manager", role="MANAGER")
        self.marketer = User.objects.create_user(username="marketer", role="MARKETER")
        MarketerProfile.objects.create(user=self.marketer)
        self.customer = Customer.objects.create(store_name="Store", manager_name="Owner", phone_number="123", assigned_marketer=self.marketer, created_by=self.manager)
        Customer.objects.filter(pk=self.customer.pk).update(created_at=datetime(2025, 11, 1, tzinfo=TZ))
        self.product = Product.objects.create(name="Cream", sku="cream", sale_price=100, cost_price=40)
        self.client = APIClient()
        self.login(self.manager)
        self.params = {"start_date": "2026-01-01", "end_date": "2026-02-01", "previous_start_date": "2025-12-01"}

    def login(self, user):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {RefreshToken.for_user(user).access_token}")

    def create_order(self, **overrides):
        body = {"number": "invoice", "customer": self.customer.pk, "marketer": self.marketer.pk, "status": "CONFIRMED", "occurred_at": "2026-01-15T12:00:00+03:30", "operating_cost": "5", "items": [{"product": self.product.pk, "quantity": "2", "returned_quantity": "0.5", "unit_discount": "10"}]}
        body.update(overrides)
        return self.client.post("/api/sales/orders/", body, format="json")

    def report(self, kind="sales", **params):
        return self.client.get(f"/api/reports/{kind}/", {**self.params, **params})

    def test_snapshot_discount_return_and_operating_cost(self):
        response = self.create_order()
        self.assertEqual(response.status_code, 201, response.data)
        Product.objects.filter(pk=self.product.pk).update(cost_price=999, sale_price=999)
        data = self.report().data
        self.assertEqual(data["summary"]["sales"], "135.00")
        self.assertEqual(data["summary"]["profit"], "70.00")
        self.assertEqual(Decimal(data["summary"]["quantity_kg"]), Decimal("1.5"))
        self.assertEqual(sum(Decimal(x["value"]) for x in data["series"]), Decimal("135"))
        self.assertEqual(data["profitable_products"][0]["profit"], "70.00")
        self.assertEqual(data["summary"]["changes"]["sales"], None)

    def test_period_boundaries_cancelled_and_draft_orders(self):
        self.create_order(number="start", occurred_at="2026-01-01T00:00:00+03:30")
        self.create_order(number="end", occurred_at="2026-02-01T00:00:00+03:30")
        self.create_order(number="draft", status="DRAFT")
        cancelled = self.create_order(number="cancelled").data["id"]
        self.assertEqual(self.client.post(f"/api/sales/orders/{cancelled}/cancel/").status_code, 200)
        self.assertEqual(self.report().data["summary"]["sales"], "135.00")
        self.assertEqual(self.report().data["series"][0]["value"], "135.00")

    def test_growth_and_profitability_tiers(self):
        self.create_order(number="old", occurred_at="2025-12-15T12:00:00+03:30", items=[{"product": self.product.pk, "quantity": "1", "unit_discount": "10"}])
        self.create_order()
        data = self.report("customers").data
        self.assertEqual(data["growing"][0]["growth"], "50.00")
        self.assertEqual(data["customers"]["results"][0]["tier"], "C")
        self.assertEqual(sum(x["count"] for x in data["tiers"]), 1)
        self.assertEqual(data["summary"]["active_customers"], 1)

    def test_manager_only_and_no_anonymous_access(self):
        self.client.credentials()
        self.assertEqual(self.report().status_code, 401)
        self.login(self.marketer)
        for kind in ["customers", "marketers", "sales"]:
            self.assertEqual(self.report(kind).status_code, 200)
        self.assertEqual(self.create_order().status_code, 403)

    def test_bad_parameters_and_zero_data(self):
        for params in [{"start_date": "bad"}, {"page": "0"}, {"page_size": "101"}, {"end_date": "2025-01-01"}, {"compare_previous": "yes"}, {"ordering": "password"}]:
            self.assertEqual(self.report("customers", **params).status_code, 400, params)
        data = self.report().data
        self.assertEqual(data["summary"]["sales"], "0.00")
        self.assertFalse(data["meta"]["has_sales"])
        self.assertEqual(data["profitable_customers"], [])
        self.assertEqual(len(data["series"]), 31)

    def test_order_validation_and_financial_immutability(self):
        for line in [{"quantity": "0"}, {"returned_quantity": "3"}, {"unit_discount": "101"}, {"unit_cost": "-1"}]:
            item = {"product": self.product.pk, "quantity": "2", **line}
            self.assertEqual(self.create_order(items=[item]).status_code, 400)
        good = self.create_order().data["id"]
        self.assertEqual(self.client.patch(f"/api/sales/orders/{good}/", {"notes": "edit"}, format="json").status_code, 400)
        self.assertEqual(self.client.delete(f"/api/sales/orders/{good}/").status_code, 405)
        draft = self.create_order(number="draft", status="DRAFT").data["id"]
        self.assertEqual(self.client.patch(f"/api/sales/orders/{draft}/", {"items": [{"product": self.product.pk}]}, format="json").status_code, 400)

    def test_lead_cohort_conversion_and_marketer_highlights(self):
        body = {"name": "Lead", "marketer": self.marketer.pk, "customer": self.customer.pk, "status": "WON", "qualified_at": "2026-01-02T10:00:00+03:30", "converted_at": "2026-01-05T10:00:00+03:30"}
        self.assertEqual(self.client.post("/api/sales/leads/", body, format="json").status_code, 201)
        self.assertEqual(self.client.post("/api/sales/leads/", {**body, "converted_at": None}, format="json").status_code, 400)
        self.create_order()
        data = self.report("marketers").data
        row = data["marketers"]["results"][0]
        self.assertEqual(row["conversion_rate"], "100.00")
        self.assertEqual(row["score"], "100.00")
        self.assertEqual(data["highlights"]["sales"]["id"], self.marketer.pk)
        self.assertEqual(len(data["sales_series"][0]["points"]), 31)

    def test_pagination_and_disabled_comparison(self):
        data = self.report("customers", compare_previous="false", page_size="1").data
        self.assertEqual(data["customers"]["page_size"], 1)
        self.assertTrue(all(value is None for value in data["summary"]["changes"].values()))
        self.assertEqual(self.report("customers", page="2").data["customers"]["results"], [])


    def test_product_cost_allocation_rounding_reconciles(self):
        products = [Product.objects.create(name=f"P{i}", sku=f"p{i}", sale_price="0.01", cost_price=0) for i in range(4)]
        self.create_order(operating_cost="0.02", items=[{"product": p.pk, "quantity": "1"} for p in products])
        data = self.report().data
        self.assertEqual(data["summary"]["profit"], "0.02")
        # Read all product aggregates directly; display endpoint intentionally returns only top 3.
        from reports.services import ReportContext
        ctx = ReportContext(self.params)
        self.assertEqual(sum((row["profit"] for row in ctx.current["products"].values()), Decimal(0)), Decimal("0.02"))
        self.assertTrue(all(row["profit"] >= 0 for row in ctx.current["products"].values()))

    def test_unit_change_after_sales_is_rejected(self):
        self.create_order()
        response = self.client.patch(f"/api/sales/products/{self.product.pk}/", {"unit": "piece"}, format="json")
        self.assertEqual(response.status_code, 400)

    def test_current_month_excludes_future_orders_and_marks_future_points(self):
        from unittest.mock import patch
        with patch("reports.services.timezone.now", return_value=datetime(2026, 1, 16, 12, tzinfo=TZ)):
            self.create_order(number="past")
            self.create_order(number="future", occurred_at="2026-01-25T10:00:00+03:30")
            data = self.report().data
        self.assertEqual(data["summary"]["sales"], "135.00")
        self.assertIsNone(data["series"][-1]["value"])
        self.assertTrue(data["meta"]["previous_end"].startswith("2025-12-16"))

    def test_loss_making_customers_are_not_labeled_profitable(self):
        self.create_order(operating_cost="0", items=[{"product": self.product.pk, "quantity": "1", "unit_price": "10", "unit_cost": "50"}])
        data = self.report().data
        self.assertEqual(data["summary"]["profit"], "-40.00")
        self.assertEqual(data["profitable_customers"], [])
        self.assertEqual(len(data["low_profit_customers"]), 1)


class JalaliBoundaryTests(TestCase):
    def test_default_month_matches_persian_frontend(self):
        from datetime import date
        from reports.calendar import jalali_month_start
        for raw, expected in [('2026-10-20','2026-09-23'), ('2026-03-20','2026-02-20'), ('2026-03-21','2026-03-21'), ('2024-03-20','2024-03-20'), ('2025-03-20','2025-02-19')]:
            self.assertEqual(jalali_month_start(date.fromisoformat(raw)).isoformat(), expected)
