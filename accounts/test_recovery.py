from datetime import timedelta
from unittest.mock import patch
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken
from accounts.models import User, PasswordResetChallenge
from accounts.API_instructor import ApiInstructor
from system_settings.models import AuditEvent

class PasswordRecoveryTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.user=User.objects.create_user(username='manager',role='MANAGER',phone_number='09121234567',password='Original!7491pass')
        ready=patch.object(ApiInstructor,'is_sms_ready',return_value=True);self.addCleanup(ready.stop);ready.start()
        sender=patch.object(ApiInstructor,'send_reset_sms');self.addCleanup(sender.stop);self.sender=sender.start()
    def request_code(self,phone='09121234567'):
        return self.client.post('/api/accounts/password-reset/request/',{'role':'MANAGER','phone':phone})
    def confirm(self,challenge,code):
        return self.client.post('/api/accounts/password-reset/confirm/',{'challenge_id':challenge,'code':code,'new_password':'Changed!82641pass','confirm_password':'Changed!82641pass'})
    def test_valid_code_is_single_use_and_invalidates_old_sessions(self):
        token=str(RefreshToken.for_user(self.user).access_token)
        r=self.request_code('۰۹۱۲۱۲۳۴۵۶۷');self.assertEqual(r.status_code,200,r.data)
        code=self.sender.call_args.args[1];challenge=r.data['challenge_id']
        self.assertNotIn(code,str(r.data));self.assertNotEqual(PasswordResetChallenge.objects.get(pk=challenge).code_hash,code)
        self.assertEqual(self.confirm(challenge,code).status_code,200)
        self.user.refresh_from_db();self.assertTrue(self.user.check_password('Changed!82641pass'))
        self.assertEqual(self.confirm(challenge,code).status_code,400)
        self.client.credentials(HTTP_AUTHORIZATION='Bearer '+token)
        self.assertEqual(self.client.get('/api/accounts/dashboard/').status_code,401)
        events=list(AuditEvent.objects.values('before','after'))
        self.assertNotIn('code_hash',str(events));self.assertNotIn('Changed!82641pass',str(events))
    def test_five_wrong_attempts_remain_counted(self):
        challenge=self.request_code().data['challenge_id'];code=self.sender.call_args.args[1]
        wrong='111111' if code!='111111' else '222222'
        for _ in range(5): self.assertEqual(self.confirm(challenge,wrong).status_code,400)
        self.assertEqual(PasswordResetChallenge.objects.get(pk=challenge).attempts,5)
        self.assertEqual(self.confirm(challenge,code).status_code,400)
    def test_expiry_and_account_password_changes_invalidate_code(self):
        challenge=self.request_code().data['challenge_id'];code=self.sender.call_args.args[1]
        PasswordResetChallenge.objects.filter(pk=challenge).update(expires_at=timezone.now()-timedelta(seconds=1))
        self.assertEqual(self.confirm(challenge,code).status_code,400)
        PasswordResetChallenge.objects.filter(pk=challenge).update(expires_at=timezone.now()+timedelta(minutes=5))
        self.user.token_version+=1;self.user.save()
        self.assertEqual(self.confirm(challenge,code).status_code,400)
    def test_unmatched_account_has_same_response_and_cannot_reset(self):
        r=self.request_code('09129999999');self.assertEqual(r.status_code,200);self.sender.assert_not_called()
        self.assertEqual(set(r.data),{'challenge_id','expires_in','retry_after','detail'})
        self.assertEqual(self.confirm(r.data['challenge_id'],'123456').status_code,400)
    def test_cooldown_and_delivery_failures(self):
        self.assertEqual(self.request_code().status_code,200)
        self.assertEqual(self.request_code().status_code,429)
        cache.clear()
        self.sender.side_effect=RuntimeError('private API key must not leak')
        r=self.request_code('09121111111');self.assertEqual(r.status_code,200)
        User.objects.filter(pk=self.user.pk).update(phone_number='09123333333')
        r=self.request_code('09123333333');self.assertEqual(r.status_code,503);self.assertNotIn('private API',str(r.data))
    def test_unconfigured_panel_returns_honest_error(self):
        with patch.object(ApiInstructor,'is_sms_ready',return_value=False):
            self.assertEqual(self.request_code().status_code,503)
            self.assertEqual(PasswordResetChallenge.objects.count(),0)
    def test_phone_and_password_validation(self):
        self.assertEqual(self.request_code('123').status_code,400)
        r=self.request_code();code=self.sender.call_args.args[1]
        r=self.client.post('/api/accounts/password-reset/confirm/',{'challenge_id':r.data['challenge_id'],'code':code,'new_password':'12345678','confirm_password':'12345678'})
        self.assertEqual(r.status_code,400);self.user.refresh_from_db();self.assertTrue(self.user.check_password('Original!7491pass'))
