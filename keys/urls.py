from django.urls import path

from . import views

urlpatterns = [
    path("desk/keys/", views.desk_keys, name="desk_keys"),
    path("desk/keys/new/", views.desk_key_new, name="desk_key_new"),
    path("desk/keys/storages/", views.desk_storages, name="desk_storages"),
    path("desk/keys/journal/", views.key_journal, name="key_journal"),
    path("desk/keys/<int:pk>/", views.desk_key, name="desk_key"),
    path("desk/keys/<int:pk>/edit/", views.desk_key_edit, name="desk_key_edit"),
    path("desk/keys/<int:pk>/issue/", views.desk_key_issue, name="desk_key_issue"),
    path("desk/keys/<int:pk>/return/", views.desk_key_return, name="desk_key_return"),
]
