from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase
from accounts.models import MarketerProfile
from system_settings.models import AuditEvent, AccessPolicy
from system_settings.policy import base_matrix

class SettingsTests(APITestCase):
    def setUp(self):
        self.user=get_user_model().objects.create_user(username='manager',role='MANAGER',password='Original!5829pass')
        self.login()
    def login(self):
        r=self.client.post('/api/accounts/login/',{'role':'MANAGER','password':'Original!5829pass'})
        self.assertEqual(r.status_code,200)
        self.access=r.data['access']; self.refresh=r.data['refresh']
        self.client.credentials(HTTP_AUTHORIZATION='Bearer '+self.access)
    def test_profile_edit_and_audit_redacts_password(self):
        self.assertEqual(self.client.get('/api/settings/me/').status_code,200)
        self.assertEqual(self.client.patch('/api/settings/me/',{'full_name':'New Name','national_id':'12345'}).status_code,200)
        self.user.refresh_from_db();self.assertEqual(self.user.get_full_name(),'New Name')
        events=self.client.get('/api/settings/audit/').data['results']
        self.assertTrue(events)
        event=events[0];self.assertEqual(event['after']['first_name'],'New Name')
        self.assertNotIn('password',event['after']);self.assertNotIn('token_version',event['after'])
        self.assertEqual(self.client.patch('/api/settings/me/',{'role':'MARKETER'}).status_code,400)
    def test_create_user_and_permission_enforcement(self):
        r=self.client.post('/api/settings/users/',{'full_name':'Marketer','role':'MARKETER','password':'NewUser!9284strong','phone_number':'09120000000'})
        self.assertEqual(r.status_code,201,r.data);pk=r.data['id']
        self.assertNotIn('password',r.data);self.assertEqual(MarketerProfile.objects.filter(user_id=pk).count(),1)
        matrix=base_matrix('MARKETER');matrix['activities']['view']=False
        r=self.client.put(f'/api/settings/users/{pk}/access/',{'matrix':matrix},format='json');self.assertEqual(r.status_code,200,r.data)
        matrix['sales']['view']=True
        self.assertEqual(self.client.put(f'/api/settings/users/{pk}/access/',{'matrix':matrix},format='json').status_code,400)
        login=self.client.post('/api/accounts/login/',{'role':'MARKETER','password':'NewUser!9284strong'})
        self.assertEqual(login.status_code,200,login.data)
        self.client.credentials(HTTP_AUTHORIZATION='Bearer '+login.data['access'])
        self.assertEqual(self.client.get('/api/activities/').status_code,403)
        self.assertEqual(self.client.get('/api/settings/users/').status_code,403)
        self.assertEqual(self.client.get('/api/settings/audit/').status_code,403)
    def test_logout_all_revokes_access_and_refresh_and_allows_new_login(self):
        self.assertEqual(self.client.post('/api/settings/logout-all/').status_code,200)
        self.assertEqual(self.client.get('/api/settings/me/').status_code,401)
        self.assertEqual(self.client.post('/api/auth/token/refresh/',{'refresh':self.refresh}).status_code,401)
        self.login()
        self.assertEqual(self.client.get('/api/settings/me/').status_code,200)
    def test_password_checks_and_revokes_sessions(self):
        body={'current_password':'wrong','new_password':'Changed!5829pass','confirm_password':'Changed!5829pass'}
        self.assertEqual(self.client.post('/api/settings/password/',body).status_code,400)
        body['current_password']='Original!5829pass'
        self.assertEqual(self.client.post('/api/settings/password/',body).status_code,200)
        self.assertEqual(self.client.get('/api/settings/me/').status_code,401)
        self.user.refresh_from_db();self.assertTrue(self.user.check_password(body['new_password']))
        self.assertEqual(AuditEvent.objects.filter(action='PASSWORD_CHANGE').count(),1)
        for event in AuditEvent.objects.all():
            self.assertNotIn('password',event.before);self.assertNotIn('password',event.after)
    def test_manager_cannot_be_locked_out(self):
        self.assertEqual(self.client.put(f'/api/settings/users/{self.user.pk}/access/',{'matrix':{}},format='json').status_code,400)
        self.assertEqual(self.client.patch(f'/api/settings/users/{self.user.pk}/',{'is_active':False}).status_code,400)
    def test_generic_jwt_endpoint_uses_session_version(self):
        self.client.post('/api/settings/logout-all/')
        token=self.client.post('/api/auth/token/',{'username':'manager','password':'Original!5829pass'})
        self.assertEqual(token.status_code,200)
        self.client.credentials(HTTP_AUTHORIZATION='Bearer '+token.data['access'])
        self.assertEqual(self.client.get('/api/settings/me/').status_code,200)
