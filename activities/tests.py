from datetime import datetime
from zoneinfo import ZoneInfo
from tempfile import TemporaryDirectory
from django.test import TestCase, override_settings
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken
from accounts.models import User
from customers.models import Customer
from .models import Activity, ActivityAttachment


class ActivityApiTests(TestCase):
    def setUp(self):
        self.manager = User.objects.create_user(username="manager", role="MANAGER")
        self.marketer = User.objects.create_user(username="marketer", role="MARKETER", first_name="علی")
        self.other = User.objects.create_user(username="other", role="MARKETER")
        self.secretary = User.objects.create_user(username="secretary", role="SECRETARY")
        self.customer = Customer.objects.create(store_name="گلستان", manager_name="Owner", phone_number="123", assigned_marketer=self.marketer, created_by=self.manager)
        self.client = APIClient()
        self.login(self.manager)
        self.body = {"marketer": self.marketer.pk, "customer": self.customer.pk, "activity_type": "CALL", "description": "پیگیری", "outcome": "PENDING", "occurred_at": "2026-10-19T09:10:00+03:30"}

    def login(self, user):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {RefreshToken.for_user(user).access_token}")

    def create(self, **changes):
        return self.client.post("/api/activities/", {**self.body, **changes}, format="json")

    def test_manager_assigns_marketer_and_can_edit_delete(self):
        response = self.create()
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["marketer"], self.marketer.pk)
        self.assertEqual(response.data["title"], "تماس")
        url = f'/api/activities/{response.data["id"]}/'
        self.assertEqual(self.client.patch(url, {"description": "ویرایش"}, format="json").status_code, 200)
        self.assertEqual(self.client.delete(url).status_code, 204)

    def test_marketer_scope_and_assignment_cannot_be_spoofed(self):
        created = self.create().data["id"]
        self.login(self.other)
        self.assertEqual(self.client.get("/api/activities/").data["count"], 0)
        self.assertEqual(self.client.delete(f"/api/activities/{created}/").status_code, 404)
        self.assertEqual(self.create(marketer=self.marketer.pk).status_code, 400)
        self.login(self.marketer)
        self.assertEqual(self.create(marketer=self.other.pk).status_code, 400)
        self.assertEqual(self.create().status_code, 201)

    def test_secretary_read_only_and_options_denied(self):
        created = self.create().data["id"]
        self.login(self.secretary)
        self.assertEqual(self.client.get("/api/activities/").data["count"], 1)
        self.assertEqual(self.create().status_code, 403)
        self.assertEqual(self.client.patch(f"/api/activities/{created}/", {"description": "bad"}).status_code, 403)
        self.assertEqual(self.client.get("/api/activities/form-options/").status_code, 403)

    def test_search_filters_and_tehran_date_boundary(self):
        self.create(occurred_at="2026-10-19T00:00:00+03:30")
        self.create(occurred_at="2026-10-20T00:00:00+03:30")
        self.assertEqual(self.client.get("/api/activities/", {"search": "گلستان", "start_date": "2026-10-19", "end_date": "2026-10-20"}).data["count"], 1)
        self.assertEqual(self.client.get("/api/activities/", {"activity_type": "VISIT"}).data["count"], 0)
        self.assertEqual(self.client.get("/api/activities/", {"activity_type": "INVALID"}).status_code, 400)
        self.assertEqual(self.client.get("/api/activities/", {"start_date": "bad"}).status_code, 400)
        self.assertEqual(self.create(description="x" * 501).status_code, 400)

    def test_form_options_are_scoped_and_anonymous_is_rejected(self):
        self.login(self.marketer)
        options = self.client.get("/api/activities/form-options/").data
        self.assertEqual(options["marketers"][0]["id"], self.marketer.pk)
        self.assertEqual(len(options["marketers"]), 1)
        self.assertEqual(options["customers"][0]["id"], self.customer.pk)
        self.client.credentials()
        self.assertEqual(self.client.get("/api/activities/").status_code, 401)

    def test_attachments_require_scoped_auth_and_can_be_deleted(self):
        with TemporaryDirectory() as media, override_settings(MEDIA_ROOT=media):
            activity = self.create().data["id"]
            url = f"/api/activities/{activity}/attachments/"
            upload = self.client.post(url, {"file": SimpleUploadedFile("note.txt", b"hello", content_type="text/plain")}, format="multipart")
            self.assertEqual(upload.status_code, 201, upload.data)
            attachment_id = upload.data["id"]
            file_url = f"{url}{attachment_id}/"
            result = self.client.get(file_url)
            self.assertEqual(result.status_code, 200)
            self.assertEqual(b"".join(result.streaming_content), b"hello")
            self.login(self.other)
            self.assertEqual(self.client.get(file_url).status_code, 404)
            self.login(self.manager)
            self.assertEqual(self.client.post(url, {"file": SimpleUploadedFile("run.exe", b"bad")}, format="multipart").status_code, 400)
            self.assertEqual(self.client.delete(file_url).status_code, 204)
            self.assertEqual(ActivityAttachment.objects.count(), 0)

    def test_order_activity_is_not_a_financial_entry(self):
        self.assertEqual(self.create(activity_type="ORDER").status_code, 400)

    def test_confirmed_order_generates_one_activity_and_cancel_marks_result(self):
        from sales.models import Product
        product = Product.objects.create(name="Cream", sku="cream", sale_price=100, cost_price=50)
        body = {"number": "A-1", "customer": self.customer.pk, "marketer": self.marketer.pk, "status": "DRAFT", "items": [{"product": product.pk, "quantity": "2"}]}
        response = self.client.post("/api/sales/orders/", body, format="json")
        self.assertEqual(response.status_code, 201)
        order_id = response.data["id"]
        self.assertFalse(Activity.objects.filter(order_id=order_id).exists())
        self.assertEqual(self.client.patch(f"/api/sales/orders/{order_id}/", {"status": "CONFIRMED"}, format="json").status_code, 200)
        self.assertEqual(Activity.objects.filter(order_id=order_id).count(), 1)
        event = Activity.objects.get(order_id=order_id)
        self.assertEqual(event.marketer_id, self.marketer.pk)
        self.assertEqual(event.activity_type, "ORDER")
        self.client.post(f"/api/sales/orders/{order_id}/cancel/")
        event.refresh_from_db()
        self.assertEqual(event.outcome, "UNSUCCESSFUL")

    def test_upload_size_limit_and_file_cleanup(self):
        with TemporaryDirectory() as media, override_settings(MEDIA_ROOT=media, ACTIVITY_ATTACHMENT_MAX_BYTES=2):
            activity = self.create().data["id"]
            url = f"/api/activities/{activity}/attachments/"
            self.assertEqual(self.client.post(url, {"file": SimpleUploadedFile("too-big.txt", b"123")}, format="multipart").status_code, 400)
            uploaded = self.client.post(url, {"file": SimpleUploadedFile("ok.txt", b"12")}, format="multipart").data
            attachment = ActivityAttachment.objects.get(pk=uploaded["id"])
            name, storage = attachment.file.name, attachment.file.storage
            self.assertTrue(storage.exists(name))
            with self.captureOnCommitCallbacks(execute=True):
                self.client.delete(f"/api/activities/{activity}/")
            self.assertFalse(storage.exists(name))
