from pathlib import Path

from django.conf import settings
from django.http import HttpResponse
from django.shortcuts import redirect, render

from apps.accounts.decorators import get_dashboard_url_name


def _pwa_asset_path(filename):
    frontend_dir = getattr(settings, 'FRONTEND_DIR', None)
    if frontend_dir:
        candidate = Path(frontend_dir) / 'static' / 'pwa' / filename
        if candidate.exists():
            return candidate
    return Path(settings.BASE_DIR) / 'static' / 'pwa' / filename


def dashboard(request):
    """Redirect authenticated users to their role dashboard, or guests to the portal."""
    if request.user.is_authenticated:
        return redirect(get_dashboard_url_name(request.user))
    return redirect('accounts:index')


def offline_page(request):
    """Serve the offline PWA fallback page."""
    offline_path = _pwa_asset_path('offline.html')
    if offline_path.exists():
        return HttpResponse(offline_path.read_text(encoding='utf-8'), content_type='text/html')
    return render(request, 'offline.html')


def favicon(request):
    return redirect('/static/images/icon-192.png')


def manifest(request):
    manifest_path = _pwa_asset_path('manifest.json')
    return HttpResponse(manifest_path.read_bytes(), content_type='application/manifest+json')


def service_worker(request):
    """Serve the PWA service worker from root scope '/'."""
    sw_path = _pwa_asset_path('sw.js')
    response = HttpResponse(sw_path.read_text(encoding='utf-8'), content_type='application/javascript')
    response['Service-Worker-Allowed'] = '/'
    return response
