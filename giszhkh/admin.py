from django.contrib import admin

from .models import GisExchangeLog, GisMessage, GisSettings
from .sync import sync_houses


@admin.register(GisSettings)
class GisSettingsAdmin(admin.ModelAdmin):
    list_display = (
        "__str__", "is_enabled", "environment", "org_guid",
        "auto_sync", "last_sync_ok", "last_sync_at", "synced_houses",
    )
    fieldsets = (
        ("Подключение", {
            "fields": ("is_enabled", "environment", "endpoint_url", "org_guid", "timeout_seconds"),
            "description": (
                "Адрес можно оставить пустым — подставится адрес выбранного контура. "
                "Проверка доступности: <code>python manage.py gis_check</code>."
            ),
        }),
        ("Авторизация", {
            "fields": ("login", "password", "certificate", "certificate_password"),
            "description": (
                "Для продуктивного контура ГИС ЖКХ требуется сертификат ГОСТ и настройка "
                "доверенных корневых сертификатов на сервере."
            ),
        }),
        ("Синхронизация домов", {
            "fields": (
                "auto_sync", "sync_interval_days", "soap_action", "soap_namespace",
                "last_sync_at", "last_sync_ok", "last_sync_message", "synced_houses",
            ),
            "description": (
                "Дома выгружаются из ГИС ЖКХ по адресам и автоматически ставятся на карту. "
                "Раз в месяц достаточно запускать <code>python manage.py gis_sync_houses</code> "
                "по расписанию; вручную — действием «Синхронизировать дома сейчас»."
            ),
        }),
        ("Последняя проверка связи", {
            "fields": ("last_check_at", "last_check_ok", "last_check_message"),
            "classes": ("collapse",),
        }),
    )
    readonly_fields = (
        "last_check_at", "last_check_ok", "last_check_message",
        "last_sync_at", "last_sync_ok", "last_sync_message", "synced_houses",
    )
    actions = ["sync_now"]

    def has_add_permission(self, request):
        return not GisSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.action(description="Синхронизировать дома из ГИС ЖКХ")
    def sync_now(self, request, queryset):
        message = sync_houses(force=True)
        self.message_user(request, message)


@admin.register(GisMessage)
class GisMessageAdmin(admin.ModelAdmin):
    list_display = ("created_at", "kind", "object_id", "status", "attempts", "sent_at")
    list_filter = ("kind", "status")
    readonly_fields = ("kind", "object_id", "payload", "attempts", "last_error", "created_at", "sent_at")

    def has_add_permission(self, request):
        return False


@admin.register(GisExchangeLog)
class GisExchangeLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "endpoint", "response_status", "ok", "duration_ms", "error")
    list_filter = ("ok", "response_status")
    search_fields = ("endpoint", "error", "request_body", "response_body")
    readonly_fields = (
        "created_at", "message", "endpoint", "request_body", "response_status",
        "response_body", "error", "duration_ms", "ok",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
