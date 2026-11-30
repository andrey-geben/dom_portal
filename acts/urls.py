from django.urls import path

from . import views

urlpatterns = [
    path("desk/acts/", views.desk_acts, name="desk_acts"),
    path("desk/acts/new/", views.desk_act_new, name="desk_act_new"),
    path("desk/acts/agreement/", views.desk_agreement, name="desk_agreement"),
    path("desk/acts/<int:pk>/", views.desk_act, name="desk_act"),
    path("desk/acts/<int:pk>/edit/", views.desk_act_edit, name="desk_act_edit"),
    path("desk/acts/<int:pk>/send/", views.desk_act_send, name="desk_act_send"),
    path("desk/acts/<int:pk>/sign-contractor/", views.desk_act_sign_contractor, name="desk_act_sign_contractor"),
    path("desk/acts/<int:pk>/import-defects/", views.desk_act_import_defects, name="desk_act_import_defects"),
    path("desk/acts/<int:pk>/upload-signature/", views.desk_act_upload_signature, name="desk_act_upload_signature"),
    path("my/acts/", views.my_acts, name="my_acts"),
    path("my/acts/<int:pk>/sign/", views.my_act_sign, name="my_act_sign"),
    path("my/acts/<int:pk>/reject/", views.my_act_reject, name="my_act_reject"),
    path("acts/<int:pk>/print/", views.act_print, name="act_print"),
]
