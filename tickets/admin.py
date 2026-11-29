from django.contrib import admin
from django.utils import timezone

from .models import Ticket


@admin.register(Ticket)
class TicketAdmin(admin.ModelAdmin):
    list_display = ("number", "title", "premise", "category", "status", "priority", "assigned_to", "due_at", "overdue")
    list_filter = ("status", "priority", "category", "house")
    search_fields = ("number", "title", "description", "premise__number", "author__full_name")
    autocomplete_fields = ["house", "premise", "author"]
    readonly_fields = ("number", "created_at", "updated_at")
    date_hierarchy = "created_at"
    list_editable = ("status", "assigned_to")

    @admin.display(boolean=True, description="просрочена")
    def overdue(self, obj: Ticket) -> bool:
        return obj.is_overdue
