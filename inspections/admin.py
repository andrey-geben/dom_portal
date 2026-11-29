from django.contrib import admin

from .models import Defect, Inspection, InspectionItem


class InspectionItemInline(admin.TabularInline):
    model = InspectionItem
    extra = 0
    fields = ("element", "question", "result", "comment", "order")
    ordering = ("order",)


@admin.register(Inspection)
class InspectionAdmin(admin.ModelAdmin):
    list_display = ("planned_date", "kind", "status", "inspector", "is_overdue")
    list_filter = ("kind", "status", "house")
    search_fields = ("inspector", "notes")
    date_hierarchy = "planned_date"
    inlines = [InspectionItemInline]

    @admin.display(boolean=True, description="просрочен")
    def is_overdue(self, obj: Inspection) -> bool:
        return obj.is_overdue


@admin.register(Defect)
class DefectAdmin(admin.ModelAdmin):
    list_display = ("title", "element", "severity", "status", "found_at", "contractor")
    list_filter = ("status", "severity", "element", "house")
    search_fields = ("title", "description", "contractor")
    date_hierarchy = "found_at"
    list_editable = ("status",)
