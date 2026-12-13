from datetime import timedelta
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APITestCase
from .models import Notification, NotificationRead

class NotificationTests(APITestCase):
    def setUp(self):
        self.manager = get_user_model().objects.create_user(username='manager',role='MANAGER')
        self.client.force_authenticate(self.manager)
        self.body = {'title':'Price changed','content':'New price','kind':'ANNOUNCEMENT','audience':'ALL'}
    def test_crud_filters_and_read_are_persisted(self):
        r=self.client.post('/api/notifications/',self.body)
        self.assertEqual(r.status_code,201)
        pk=r.data['id']
        for _ in range(2): self.assertEqual(self.client.post(f'/api/notifications/{pk}/read/').status_code,200)
        self.assertEqual(NotificationRead.objects.count(),1)
        self.assertTrue(self.client.get(f'/api/notifications/{pk}/').data['is_read'])
        self.assertEqual(self.client.get('/api/notifications/?kind=NOTE').data['count'],0)
        self.assertEqual(self.client.get('/api/notifications/?search=Price').data['count'],1)
        self.assertEqual(self.client.patch(f'/api/notifications/{pk}/',{'title':'Updated'}).status_code,200)
        self.assertEqual(self.client.delete(f'/api/notifications/{pk}/').status_code,204)
        self.assertEqual(NotificationRead.objects.count(),0)
    def test_scheduled_cannot_read_and_reads_are_per_user(self):
        item=Notification.objects.create(created_by=self.manager,publish_at=timezone.now()+timedelta(days=1),**self.body)
        self.assertEqual(self.client.post(f'/api/notifications/{item.pk}/read/').status_code,400)
        item.publish_at=timezone.now()-timedelta(days=1);item.save()
        self.client.post(f'/api/notifications/{item.pk}/read/')
        other=get_user_model().objects.create_user(username='manager2',role='MANAGER')
        self.client.force_authenticate(other)
        self.assertFalse(self.client.get(f'/api/notifications/{item.pk}/').data['is_read'])
    def test_only_managers_and_validation(self):
        self.assertEqual(self.client.post('/api/notifications/',{**self.body,'title':'   '}).status_code,400)
        self.assertEqual(self.client.post('/api/notifications/',{**self.body,'customer':9999}).status_code,400)
        for role in ['MARKETER','SECRETARY']:
            self.client.force_authenticate(get_user_model().objects.create_user(username=role,role=role))
            self.assertEqual(self.client.get('/api/notifications/').status_code,403)
            self.assertEqual(self.client.post('/api/notifications/',self.body).status_code,403)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get('/api/notifications/').status_code,401)

    def test_unread_badge_counts_published_audience_and_current_user(self):
        published = Notification.objects.create(created_by=self.manager, **self.body)
        Notification.objects.create(created_by=self.manager, **{**self.body, 'audience': 'MARKETER'})
        Notification.objects.create(created_by=self.manager, publish_at=timezone.now()+timedelta(days=1), **self.body)
        response = self.client.get('/api/notifications/unread_count/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['unread_count'], 1)
        self.assertEqual(response['Cache-Control'], 'no-store')
        self.client.post(f'/api/notifications/{published.pk}/read/')
        self.assertEqual(self.client.get('/api/notifications/unread_count/').data['unread_count'], 0)
        other = get_user_model().objects.create_user(username='other-manager', role='MANAGER')
        self.client.force_authenticate(other)
        self.assertEqual(self.client.get('/api/notifications/unread_count/').data['unread_count'], 1)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get('/api/notifications/unread_count/').status_code, 401)

    def test_badge_respects_existing_notification_access(self):
        from system_settings.models import AccessPolicy
        secretary = get_user_model().objects.create_user(username='badge-secretary', role='SECRETARY')
        self.client.force_authenticate(secretary)
        self.assertEqual(self.client.get('/api/notifications/unread_count/').status_code, 403)
        AccessPolicy.objects.create(user=secretary, matrix={'notifications': {'view': True}})
        Notification.objects.create(created_by=self.manager, **{**self.body, 'audience': 'SECRETARY'})
        self.assertEqual(self.client.get('/api/notifications/unread_count/').data['unread_count'], 1)
