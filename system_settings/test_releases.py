from io import BytesIO
from tempfile import TemporaryDirectory
from zipfile import ZipFile
from django.test import TestCase, override_settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.exceptions import ValidationError
from rest_framework.test import APIClient
from accounts.models import User
from .models import AppRelease

class ReleaseTests(TestCase):
    def setUp(self): self.client=APIClient()
    def release(self, **kwargs):
        return AppRelease.objects.create(**{'version_name':'1.0.2','build_number':3,'download_url':'https://example.com/bartar.apk','is_active':True, **kwargs})
    def test_latest_public_active_build_and_no_release(self):
        self.assertEqual(self.client.get('/api/app/releases/latest/').status_code,204)
        self.release()
        self.release(build_number=4,is_active=False)
        r=self.client.get('/api/app/releases/latest/')
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.data['build_number'],3)
        self.assertEqual(r['Cache-Control'],'no-store')
        self.release(build_number=5)
        self.assertEqual(self.client.get('/api/app/releases/latest/').data['build_number'],5)
    def test_upload_validation_download_and_unpublish(self):
        with TemporaryDirectory() as directory, override_settings(MEDIA_ROOT=directory):
            stream=BytesIO()
            with ZipFile(stream,'w') as archive: archive.writestr('AndroidManifest.xml','test manifest')
            release=AppRelease(version_name='1.0.2',build_number=3,apk=SimpleUploadedFile('bartar.apk',stream.getvalue()),is_active=True)
            release.full_clean();release.save()
            result=self.client.get('/api/app/releases/latest/')
            self.assertIn(f'/{release.pk}/download/',result.data['download_url'])
            result=self.client.get(f'/api/app/releases/{release.pk}/download/')
            self.assertEqual(result.status_code,200)
            self.assertEqual(b''.join(result.streaming_content),stream.getvalue())
            self.assertIn('attachment',result['Content-Disposition'])
            release.is_active=False;release.save()
            self.assertEqual(self.client.get(f'/api/app/releases/{release.pk}/download/').status_code,404)
    def test_invalid_release_and_admin_permissions(self):
        for release in [AppRelease(version_name='1',build_number=3),AppRelease(version_name='1',build_number=3,download_url='ftp://example.com/app.apk'), AppRelease(version_name='1',build_number=3,apk=SimpleUploadedFile('bad.apk',b'not an apk'))]:
            with self.assertRaises(ValidationError): release.full_clean()
        self.assertEqual(self.client.get('/admin/system_settings/apprelease/').status_code,302)
        admin=User.objects.create_superuser(username='admin',password='Admin!92843secure')
        self.client.force_login(admin)
        self.assertEqual(self.client.get('/admin/system_settings/apprelease/').status_code,200)
