
from django.contrib import admin

from .models import AppealSign, PollOption, PollVote, Post


class PollOptionInline(admin.TabularInline):
    model = PollOption
    extra = 1


@admin.register(Post)
class PostAdmin(admin.ModelAdmin):
    list_display = ("title", "kind", "author", "status", "is_pinned", "created_at")
    list_filter = ("kind", "status", "is_pinned")
    search_fields = ("title", "text", "author__full_name")
    inlines = [PollOptionInline]


class ReadonlyMixin:
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(PollVote)
class PollVoteAdmin(ReadonlyMixin, admin.ModelAdmin):
    list_display = ("person", "option", "post", "created_at")


@admin.register(AppealSign)
class AppealSignAdmin(ReadonlyMixin, admin.ModelAdmin):
    list_display = ("person", "post", "created_at", "ip")
