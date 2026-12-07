from pathlib import Path

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import redirect

from accounts.decorators import get_dashboard_url_name


@login_required
def dashboard(request):
    """Redirect authenticated users to their role-specific dashboard."""
    return redirect(get_dashboard_url_name(request.user))


def service_worker(request):
    """Serve the PWA service worker from root scope '/'."""
    sw_path = Path(settings.BASE_DIR) / 'static' / 'pwa' / 'sw.js'
    content = sw_path.read_text(encoding='utf-8')
    response = HttpResponse(content, content_type='application/javascript')
    response['Service-Worker-Allowed'] = '/'
    return response
