from django.contrib import admin

# Register your models here.

from django.contrib import admin

from .models import Key, KeyIssue, StoragePlace


@admin.register(StoragePlace)
class StoragePlaceAdmin(admin.ModelAdmin):
    list_display = ("name", "house", "location", "responsible", "is_locked")
    search_fields = ("name", "location")


@admin.register(Key)
class KeyAdmin(admin.ModelAdmin):
    list_display = ("code", "title", "kind", "house", "status", "storage_place", "responsible")
    list_filter = ("status", "kind", "house")
    search_fields = ("code", "title")


@admin.register(KeyIssue)
class KeyIssueAdmin(admin.ModelAdmin):
    list_display = ("key", "issued_to", "issued_at", "planned_return_at", "returned_at")
    list_filter = ("key__house",)
    search_fields = ("issued_to", "key__code", "organization")
    readonly_fields = ("issued_at", "returned_at", "issued_by", "returned_to")

    def has_add_permission(self, request):
        return False
    def has_delete_permission(self, request, obj=None):
        return False
