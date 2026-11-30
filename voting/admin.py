from django.contrib import admin

from .models import AgendaItem, Meeting, Vote


class AgendaInline(admin.TabularInline):
    model = AgendaItem
    extra = 1


@admin.register(Meeting)
class MeetingAdmin(admin.ModelAdmin):
    list_display = ("title", "house", "form", "status", "opens_at", "closes_at", "protocol_number")
    list_filter = ("status", "form", "house")
    search_fields = ("title", "protocol_number")
    inlines = [AgendaInline]
    readonly_fields = ("protocol_number", "protocol_date", "created_at", "updated_at")


@admin.register(Vote)
class VoteAdmin(admin.ModelAdmin):
    list_display = ("person", "item", "choice", "area", "method", "cast_at")
    list_filter = ("choice", "method")
    search_fields = ("person__full_name", "item__title")
    readonly_fields = ("person", "item", "meeting", "choice", "area", "method", "is_valid",
                       "ip", "user_agent", "document_hash", "cast_at")

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
