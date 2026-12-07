from django.contrib.auth import get_user_model, login, logout
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import redirect, render

User = get_user_model()


def root_redirect(request):
    if request.user.is_authenticated:
        if request.user.role == User.Role.CUSTOMER:
            return redirect('customer-portal')
        return redirect('dashboard')
    return redirect('login')


def login_page(request):
    if request.user.is_authenticated:
        return redirect('dashboard')
    return render(request, 'accounts/login.html')


def customer_register_page(request):
    if request.user.is_authenticated:
        return redirect('dashboard')
    return render(request, 'accounts/customer_register.html')


def register_page(request):
    if request.user.is_authenticated:
        return redirect('dashboard')
    return render(request, 'accounts/register.html')


def logout_page(request):
    logout(request)
    return redirect('login')


@login_required
def dashboard(request):
    if request.user.role == User.Role.CUSTOMER:
        return redirect('customer-portal')
    return render(request, 'dashboard/index.html')


def offline_page(request):
    return render(request, 'offline.html')


def favicon(request):
    return redirect('/static/icons/icon-192.png')


def manifest(request):
    with open(settings.BASE_DIR / 'static' / 'manifest.webmanifest', 'rb') as file:
        content = file.read()
    return HttpResponse(content, content_type='application/manifest+json')


def service_worker(request):
    with open(settings.BASE_DIR / 'static' / 'sw.js', 'rb') as file:
        content = file.read()
    response = HttpResponse(content, content_type='application/javascript')
    response['Service-Worker-Allowed'] = '/'
    return response


@login_required
def customer_portal(request):
    if request.user.role != User.Role.CUSTOMER:
        return redirect('dashboard')
    return render(request, 'portal/index.html')
