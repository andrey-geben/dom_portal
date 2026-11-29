from django.contrib import admin
from django.utils import timezone

from .models import Ticket, TicketPhoto


class TicketPhotoInline(admin.TabularInline):
    model = TicketPhoto
    extra = 0
    fields = ("image", "kind", "caption")


@admin.register(Ticket)
class TicketAdmin(admin.ModelAdmin):
    list_display = ("number", "title", "premise", "category", "status", "priority", "assigned_to", "due_at", "overdue")
    list_filter = ("status", "priority", "category", "house")
    search_fields = ("number", "title", "description", "premise__number", "author__full_name")
    autocomplete_fields = ["house", "premise", "author"]
    readonly_fields = ("number", "created_at", "updated_at")
    date_hierarchy = "created_at"
    list_editable = ("status", "assigned_to")
    inlines = [TicketPhotoInline]

    @admin.display(boolean=True, description="просрочена")
    def overdue(self, obj: Ticket) -> bool:
        return obj.is_overdue


@admin.register(TicketPhoto)
class TicketPhotoAdmin(admin.ModelAdmin):
    list_display = ("ticket", "kind", "caption", "created_at")
    list_filter = ("kind",)
    search_fields = ("ticket__number", "caption")
