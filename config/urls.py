from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from core import views as core_views
from inspections import views as inspection_views
from meters import views as meter_views
from reports import views as report_views
from tickets import views as ticket_views
from video import views as video_views
from giszhkh import views as gis_views

urlpatterns = [
    path("", core_views.home, name="home"),
    path("about/", core_views.about, name="about"),
    path("house/<int:pk>/", core_views.house_detail, name="house_detail"),
    path("desk/houses/new/", core_views.house_new, name="house_new"),
    path("login/", core_views.login_view, name="login"),
    path("esia/login/", core_views.esia_login, name="esia_login"),
    path("esia/callback/", core_views.esia_callback, name="esia_callback"),
    path("my/esia/", core_views.my_esia_link, name="my_esia_link"),
    path("my/ownership/", core_views.my_ownership, name="my_ownership"),
    path("desk/proofs/", core_views.desk_proofs, name="desk_proofs"),
    path("desk/demo/", core_views.desk_demo, name="desk_demo"),
    path("desk/gis/", gis_views.desk_gis, name="desk_gis"),
    path("desk/gis/switch/", gis_views.desk_gis_switch_environment, name="desk_gis_switch"),
    path("desk/gis/test-message/", gis_views.desk_gis_test_message, name="desk_gis_test_message"),
    path("desk/demo/clear/", core_views.desk_demo_clear, name="desk_demo_clear"),
    path("register/", core_views.register, name="register"),
    path("desk/", core_views.desk, name="desk"),
    path("registrations/", core_views.registrations, name="registrations"),
    path("logout/", core_views.logout_view, name="logout"),
    path("my/", core_views.my_meters, name="my_meters"),
    path("my/reading/", core_views.submit_reading, name="submit_reading"),
    path("api/ocr/reading/", core_views.api_ocr_reading, name="api_ocr_reading"),
    path("api/ocr/frames/", core_views.api_ocr_frames, name="api_ocr_frames"),
    path("my/meter/<int:pk>/", core_views.meter_detail, name="meter_detail"),
    path("my/meter/<int:pk>/scan/", core_views.scan_meter, name="scan_meter"),
    path("my/meter/add/", core_views.add_meter, name="add_meter"),
    path("desk/meters/", meter_views.desk_meters, name="desk_meters"),
    path("tickets/", ticket_views.my_tickets, name="my_tickets"),
    path("tickets/new/", ticket_views.create_ticket, name="create_ticket"),
    path("desk/tickets/", ticket_views.desk_tickets, name="desk_tickets"),
    path("desk/tickets/journal/", ticket_views.desk_ticket_journal, name="desk_ticket_journal"),
    path("desk/tickets/<int:pk>/", ticket_views.desk_ticket, name="desk_ticket"),
    path("desk/inspections/", inspection_views.desk_inspections, name="desk_inspections"),
    path("desk/inspections/<int:pk>/", inspection_views.desk_inspection, name="desk_inspection"),
    path("desk/inspections/<int:pk>/act/", inspection_views.inspection_act, name="inspection_act"),
    path("desk/defects/", inspection_views.desk_defects, name="desk_defects"),
    path("desk/defects/new/", inspection_views.create_defect, name="create_defect"),
    path("desk/defects/<int:pk>/", inspection_views.desk_defect, name="desk_defect"),
    path("desk/reports/", report_views.desk_report, name="desk_report"),
    path("desk/cameras/", video_views.desk_cameras, name="desk_cameras"),
    path("my/cameras/", video_views.my_cameras, name="my_cameras"),
    path("report/", report_views.public_report, name="public_report"),
    path("verification/", meter_views.verification, name="verification"),
    path("export/", meter_views.export_page, name="export_page"),
    path("export/readings.xlsx", meter_views.export_readings, name="export_readings"),
    path("", include("acts.urls")),
    path("", include("voting.urls")),
    path("", include("chat.urls")),
    path("", include("keys.urls")),
    path("admin/", admin.site.urls),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
