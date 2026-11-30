from django.urls import path

from . import views

urlpatterns = [
    path("my/chat/", views.chat_feed, name="chat_feed"),
    path("my/chat/<int:pk>/vote/", views.chat_vote, name="chat_vote"),
    path("my/chat/<int:pk>/sign/", views.chat_sign, name="chat_sign"),
    path("desk/chat/", views.desk_chat, name="desk_chat"),
    path("desk/chat/<int:pk>/", views.desk_chat, name="desk_chat_post"),
]
