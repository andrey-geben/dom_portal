from django.contrib import admin

from .models import Camera


@admin.register(Camera)
class CameraAdmin(admin.ModelAdmin):
    list_display = ("name", "place", "floor", "stream_path", "is_active", "sort_order")
    list_filter = ("place", "is_active")
    search_fields = ("name", "stream_path", "vhs_camera_id")
    list_editable = ("is_active", "sort_order")
