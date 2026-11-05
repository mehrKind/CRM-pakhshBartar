from rest_framework.test import APITestCase
from accounts.models import User

class LoginIdentityTests(APITestCase):
    def setUp(self):
        self.first=User.objects.create_user(username='marketer-one',role='MARKETER',phone_number='09121111111',password='Shared!8274pass')
        self.second=User.objects.create_user(username='marketer-two',role='MARKETER',phone_number='09122222222',password='Shared!8274pass')
    def login(self,identifier=None,role='MARKETER'):
        body={'role':role,'password':'Shared!8274pass'}
        if identifier is not None: body['identifier']=identifier
        return self.client.post('/api/accounts/login/',body)
    def test_shared_password_does_not_select_an_arbitrary_account(self):
        r=self.login();self.assertEqual(r.status_code,403);self.assertNotIn('access',r.data)
    def test_username_and_phone_identify_correct_account(self):
        for identifier,user in [('marketer-one',self.first),('09122222222',self.second),('۰۹۱۲۱۱۱۱۱۱۱',self.first),('+989122222222',self.second)]:
            r=self.login(identifier);self.assertEqual(r.status_code,200,r.data);self.assertEqual(r.data['user']['id'],user.pk)
    def test_unknown_or_wrong_role_never_falls_back_to_another_account(self):
        self.assertEqual(self.login('unknown').status_code,403)
        User.objects.create_user(username='manager',role='MANAGER',phone_number='09123333333',password='Shared!8274pass')
        self.assertEqual(self.login('manager').status_code,403)
        self.second.is_active=False;self.second.save()
        self.assertEqual(self.login('marketer-two').status_code,403)
    def test_duplicate_phone_stays_ambiguous_but_username_works(self):
        self.second.phone_number=self.first.phone_number;self.second.save()
        self.assertEqual(self.login(self.first.phone_number).status_code,403)
        self.assertEqual(self.login('marketer-two').data['user']['id'],self.second.pk)
    def test_legacy_unique_manager_login_still_works(self):
        user=User.objects.create_user(username='manager',role='MANAGER',password='Shared!8274pass')
        self.assertEqual(self.login(role='MANAGER').data['user']['id'],user.pk)
