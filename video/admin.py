from django.contrib import admin, messages

from .models import Camera


@admin.register(Camera)
class CameraAdmin(admin.ModelAdmin):
    list_display = ("name", "place", "floor", "stream_type", "stream_path", "source_url", "is_active", "sort_order")
    list_filter = ("place", "stream_type", "is_active")
    search_fields = ("name", "stream_path", "vhs_camera_id", "source_url")
    list_editable = ("is_active", "sort_order")
    actions = ["sync_with_streamer"]
    fieldsets = (
        ("Камера", {"fields": ("name", "place", "floor", "is_active", "sort_order", "notes")}),
        ("Источник потока", {
            "fields": ("stream_type", "stream_path", "vhs_camera_id", "source_url"),
            "description": (
                "Для VHS выберите тип «VHS-Streamer» и укажите путь потока или синхронизируйте список. "
                "Для камер, которые только смотрят, выберите HLS/MJPEG/RTSP и вставьте прямую ссылку — "
                "запись по ним не ведётся."
            ),
        }),
    )

    @admin.action(description="Синхронизировать с VHS-Streamer")
    def sync_with_streamer(self, request, queryset):
        from core.models import House
        from .vhs import VhsError, fetch_streams, import_streams

        house = House.objects.first()
        try:
            streams = fetch_streams(house=house)
        except VhsError as exc:
            self.message_user(request, f"Синхронизация не удалась: {exc}", messages.ERROR)
            return

        created = import_streams(streams)
        self.message_user(
            request,
            f"Получено потоков: {len(streams)}. Новых камер: {created}, уже были: {len(streams) - created}.",
            messages.SUCCESS,
        )
