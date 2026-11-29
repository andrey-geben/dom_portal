from django.contrib import admin
from django.urls import path

from core import views as core_views
from meters import views as meter_views

urlpatterns = [
    path("", core_views.home, name="home"),
    path("login/", core_views.login_view, name="login"),
    path("register/", core_views.register, name="register"),
    path("registrations/", core_views.registrations, name="registrations"),
    path("logout/", core_views.logout_view, name="logout"),
    path("my/", core_views.my_meters, name="my_meters"),
    path("my/reading/", core_views.submit_reading, name="submit_reading"),
    path("my/meter/<int:pk>/", core_views.meter_detail, name="meter_detail"),
    path("verification/", meter_views.verification, name="verification"),
    path("admin/", admin.site.urls),
]
