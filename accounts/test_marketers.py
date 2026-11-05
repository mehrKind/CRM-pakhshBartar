from django.test import TestCase
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken
from accounts.models import User, MarketerProfile
from customers.models import Customer

class MarketerApiTests(TestCase):
    def setUp(self):
        self.manager=User.objects.create_user(username="manager",role="MANAGER")
        self.user=User.objects.create_user(username="seller",first_name="سارا",last_name="محمدی",role="MARKETER")
        self.profile=MarketerProfile.objects.create(user=self.user)
        self.client=APIClient()
        self.login(self.manager)
    def login(self,user):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {RefreshToken.for_user(user).access_token}")
    def test_search_create_update_and_hashed_password(self):
        response=self.client.get('/api/accounts/marketers/',{'search':'سارا'})
        self.assertEqual(response.status_code,200,response.data)
        self.assertEqual(response.data['count'],1)
        self.assertEqual(response.data['results'][0]['customer_count'],0)
        data={'username':'new','password':'new-strong-pass','first_name':'علی','last_name':'احمدی','phone_number':'09120000000','national_id':'1234567890'}
        created=self.client.post('/api/accounts/marketers/',data,format='json')
        self.assertEqual(created.status_code,201,created.data)
        self.assertNotIn('password',created.data)
        user=User.objects.get(username='new');self.assertTrue(user.check_password(data['password']))
        updated=self.client.patch(f'/api/accounts/marketers/{created.data["id"]}/',{'first_name':'رضا','is_active':False},format='json')
        self.assertEqual(updated.status_code,200,updated.data)
        user.refresh_from_db();self.assertEqual(user.first_name,'رضا');self.assertFalse(user.is_active)
    def test_delete_protected_history_and_role_scope(self):
        customer=Customer.objects.create(store_name='shop',manager_name='manager',phone_number='0912',assigned_marketer=self.user,created_by=self.manager)
        path=f'/api/accounts/marketers/{self.profile.pk}/'
        self.assertEqual(self.client.delete(path).status_code,400)
        self.assertTrue(MarketerProfile.objects.filter(pk=self.profile.pk).exists())
        self.login(self.user)
        self.assertEqual(self.client.get('/api/accounts/marketers/').data['count'],1)
        self.assertEqual(self.client.patch(path,{'is_active':False},format='json').status_code,403)
        self.assertEqual(self.client.delete(path).status_code,403)
        customer.delete();self.login(self.manager)
        self.assertEqual(self.client.delete(path).status_code,204)
        self.assertFalse(User.objects.filter(pk=self.user.pk).exists())

    def test_profile_summary_customers_activities_and_private_notes(self):
        from datetime import timedelta
        from django.utils import timezone
        from activities.models import Activity
        from sales.models import Order
        c=Customer.objects.create(store_name='گلستان',manager_name='مدیر',phone_number='0912',assigned_marketer=self.user,created_by=self.manager,manual_score=42)
        first=timezone.now()-timedelta(days=50)
        Activity.objects.create(marketer=self.user,customer=c,activity_type='CALL',title='تماس قدیمی',occurred_at=first,outcome='SUCCESS')
        Activity.objects.create(marketer=self.user,customer=c,activity_type='VISIT',title='بازدید',occurred_at=timezone.now()-timedelta(minutes=1),outcome='PENDING')
        Order.objects.create(number='M1',customer=c,marketer=self.user,created_by=self.manager,status='CONFIRMED')
        Order.objects.create(number='M2',customer=c,marketer=self.user,created_by=self.manager,status='CANCELLED')
        path=f'/api/accounts/marketers/{self.profile.pk}/profile/'
        summary=self.client.get(path)
        self.assertEqual(summary.status_code,200,summary.data)
        self.assertEqual(summary.data['stats']['customer_count'],1)
        self.assertEqual(summary.data['stats']['order_count'],1)
        self.assertEqual(summary.data['stats']['completed_activities'],1)
        self.assertEqual(summary.data['stats']['started_at'],first.isoformat())
        customers=self.client.get(path,{'section':'customers','page_size':1})
        self.assertEqual(customers.data['count'],1)
        self.assertEqual(customers.data['results'][0]['display_score'],'0.00')
        self.assertIsNotNone(customers.data['results'][0]['last_purchase_at'])
        activities=self.client.get(path,{'section':'activities'})
        self.assertEqual(activities.data['count'],1)
        self.assertEqual(self.client.get(path,{'section':'activities','days':90}).data['count'],2)
        self.assertEqual(self.client.get(path,{'section':'activities','days':0}).status_code,400)
        self.assertEqual(self.client.get(path,{'section':'bad'}).status_code,400)
        notes=f'/api/accounts/marketers/{self.profile.pk}/notes/'
        self.assertEqual(self.client.post(notes,{'text':'  '},format='json').status_code,400)
        saved=self.client.post(notes,{'text':'یادداشت مدیر'},format='json')
        self.assertEqual(saved.status_code,201,saved.data)
        self.assertEqual(self.client.get(notes).data['count'],1)
        self.login(self.user)
        self.assertEqual(self.client.get(path).status_code,200)
        self.assertEqual(self.client.get(notes).status_code,403)
        self.assertEqual(self.client.post(notes,{'text':'x'},format='json').status_code,403)
        other=User.objects.create_user(username='another',role='MARKETER')
        self.login(other)
        self.assertEqual(self.client.get(path).status_code,404)
        self.client.credentials()
        self.assertEqual(self.client.get(path).status_code,401)

    def test_simple_marketer_form_and_note_edit_delete_scoping(self):
        from datetime import timedelta
        from django.utils import timezone
        from accounts.models import MarketerNote
        data={'full_name':'رضا محمدی','national_id':'1234567890','phone_number':'09121111111','registered_at':'2026-07-01T07:15:00Z','description':'توضیح'}
        created=self.client.post('/api/accounts/marketers/',data,format='json')
        self.assertEqual(created.status_code,201,created.data)
        profile=MarketerProfile.objects.get(pk=created.data['id'])
        self.assertEqual(profile.user.get_full_name(),'رضا محمدی')
        self.assertFalse(profile.user.has_usable_password())
        self.assertEqual(profile.registered_at.isoformat(),'2026-07-01T07:15:00+00:00')
        patch=self.client.patch(f'/api/accounts/marketers/{profile.pk}/',{'full_name':'مریم رضایی'},format='json')
        self.assertEqual(patch.status_code,200,patch.data)
        self.assertEqual(patch.data['full_name'],'مریم رضایی')
        notes=f'/api/accounts/marketers/{profile.pk}/notes/'
        response=self.client.post(notes,{'title':'شکایت کیفیت','kind':'COMPLAINT','outcome':'PENDING','text':'توضیحات'},format='json')
        self.assertEqual(response.status_code,201,response.data)
        note_id=response.data['id']
        detail=f'{notes}{note_id}/'
        edited=self.client.patch(detail,{'outcome':'REVIEWED','text':'پیگیری شد'},format='json')
        self.assertEqual(edited.status_code,200,edited.data)
        self.assertEqual(edited.data['outcome'],'REVIEWED')
        self.assertEqual(edited.data['title'],'شکایت کیفیت')
        self.assertEqual(self.client.patch(detail,{'kind':'bad'},format='json').status_code,400)
        self.assertEqual(self.client.delete(f'/api/accounts/marketers/{self.profile.pk}/notes/{note_id}/').status_code,404)
        MarketerNote.objects.filter(pk=note_id).update(created_at=timezone.now()-timedelta(days=60))
        self.assertEqual(self.client.get(notes,{'days':30}).data['count'],0)
        self.assertEqual(self.client.get(notes,{'days':90}).data['count'],1)
        self.assertEqual(self.client.get(notes,{'days':'invalid'}).status_code,400)
        self.login(self.user)
        self.assertEqual(self.client.patch(detail,{'text':'x'},format='json').status_code,403)
        self.assertEqual(self.client.delete(detail).status_code,403)
        self.login(self.manager)
        self.assertEqual(self.client.delete(detail).status_code,204)
        self.assertFalse(MarketerNote.objects.filter(pk=note_id).exists())
