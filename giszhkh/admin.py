from django.contrib import admin

from .models import GisSettings


@admin.register(GisSettings)
class GisSettingsAdmin(admin.ModelAdmin):
    list_display = ("__str__", "is_enabled", "environment", "org_guid", "last_check_ok", "last_check_at")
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
        ("Последняя проверка", {
            "fields": ("last_check_at", "last_check_ok", "last_check_message"),
            "classes": ("collapse",),
        }),
    )
    readonly_fields = ("last_check_at", "last_check_ok", "last_check_message")

    def has_add_permission(self, request):
        return not GisSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False
