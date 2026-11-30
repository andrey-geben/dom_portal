from django.urls import path

from . import views

urlpatterns = [
    path("desk/meetings/", views.desk_meetings, name="desk_meetings"),
    path("desk/meetings/new/", views.desk_meeting_new, name="desk_meeting_new"),
    path("desk/meetings/<int:pk>/", views.desk_meeting, name="desk_meeting"),
    path("desk/meetings/<int:pk>/edit/", views.desk_meeting_edit, name="desk_meeting_edit"),
    path("desk/meetings/<int:pk>/open/", views.desk_meeting_open, name="desk_meeting_open"),
    path("desk/meetings/<int:pk>/close/", views.desk_meeting_close, name="desk_meeting_close"),
    path("desk/meetings/<int:pk>/registry.pdf", views.registry_pdf, name="meeting_registry_pdf"),
    path("my/voting/", views.my_meetings, name="my_meetings"),
    path("my/voting/<int:pk>/", views.my_vote, name="my_vote"),
    path("my/voting/<int:pk>/join/", views.my_meeting_join, name="my_meeting_join"),
    path("voting/<int:pk>/protocol.pdf", views.protocol_pdf, name="meeting_protocol_pdf"),
    path("desk/meetings/<int:pk>/ballots.pdf", views.meeting_ballots_pdf, name="meeting_ballots_pdf"),
    path("desk/meetings/<int:pk>/notify-max/", views.desk_meeting_notify_max, name="meeting_notify_max"),
    path("my/voting/<int:pk>/ballot.pdf", views.my_ballot_pdf, name="my_ballot_pdf"),
]
