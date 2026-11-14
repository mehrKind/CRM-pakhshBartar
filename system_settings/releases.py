from django.http import FileResponse
from django.shortcuts import get_object_or_404
from django.urls import reverse
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from .models import AppRelease

class LatestReleaseView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    def get(self, request):
        release = AppRelease.objects.filter(is_active=True).order_by('-build_number').first()
        if release is None: return Response(status=204, headers={'Cache-Control':'no-store'})
        url = request.build_absolute_uri(reverse('app-release-download', args=[release.pk])) if release.apk else release.download_url
        return Response({'version_name':release.version_name,'build_number':release.build_number,'notes':release.notes,'download_url':url}, headers={'Cache-Control':'no-store'})

class ReleaseDownloadView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    def get(self, request, pk):
        from rest_framework.exceptions import NotFound
        release = get_object_or_404(AppRelease, pk=pk, is_active=True)
        if not release.apk: raise NotFound('فایل دانلود موجود نیست.')
        try: file = release.apk.open('rb')
        except FileNotFoundError: raise NotFound('فایل دانلود موجود نیست.')
        response = FileResponse(file, as_attachment=True, filename=f'bartar-{release.version_name}-{release.build_number}.apk', content_type='application/vnd.android.package-archive')
        response['X-Content-Type-Options'] = 'nosniff'
        response['Cache-Control'] = 'no-store'
        return response
