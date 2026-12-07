from django.urls import path

from apps.shops import frontend_views

app_name = 'shop'

urlpatterns = [
    path('', frontend_views.index, name='index'),
]
