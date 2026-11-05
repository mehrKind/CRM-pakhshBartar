from django.test import TestCase
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from accounts.models import User, MarketerProfile
from customers.models import Customer


class DashboardApiTests(TestCase):
    def setUp(self):
        self.manager = User.objects.create_user(username="manager", role="MANAGER")
        self.marketer = User.objects.create_user(username="marketer", role="MARKETER")
        other = User.objects.create_user(username="other", role="MARKETER")
        MarketerProfile.objects.create(user=self.marketer)
        for owner, status in [(self.marketer, "ACTIVE"), (other, "NEW")]:
            Customer.objects.create(store_name=status, manager_name="Owner", phone_number="123", assigned_marketer=owner, created_by=self.manager, status=status)
        self.client = APIClient()

    def authenticate(self, user):
        token = str(RefreshToken.for_user(user).access_token)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def test_manager_can_use_login_token_and_get_all_stats(self):
        self.authenticate(self.manager)
        response = self.client.get("/api/accounts/dashboard/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["user"]["role"], "MANAGER")
        self.assertEqual(response.data["stats"], {"total_customers": 2, "new_customers": 1, "active_customers": 1, "inactive_customers": 0, "total_marketers": 1})

    def test_marketer_only_sees_own_customers(self):
        self.authenticate(self.marketer)
        response = self.client.get("/api/accounts/dashboard/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["stats"]["total_customers"], 1)
        self.assertNotIn("total_marketers", response.data["stats"])

    def test_anonymous_and_invalid_tokens_are_rejected(self):
        self.assertEqual(self.client.get("/api/accounts/dashboard/").status_code, 401)
        self.client.credentials(HTTP_AUTHORIZATION="Bearer invalid")
        self.assertEqual(self.client.get("/api/accounts/dashboard/").status_code, 401)
