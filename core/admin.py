from django.contrib import admin, messages
from django.http import HttpResponseForbidden
from django.shortcuts import redirect, render
from django.urls import path

from .console import CONSOLE_COMMANDS, run_command
from .models import (
    AuditEvent,
    CommandLog,
    ConsentRecord,
    EsiaSettings,
    MaxMessage,
    House,
    Ownership,
    Person,
    ReadingDelegation,
    Tenancy,
    PortalSettings,
    Premise,
    RegistrationRequest,
    VhsConnection,
)


@admin.register(CommandLog)
class CommandLogAdmin(admin.ModelAdmin):
    list_display = ("started_at", "command", "user", "ok", "duration_ms")
    list_filter = ("ok", "command")
    readonly_fields = ("command", "command_line", "user", "started_at", "duration_ms", "ok", "output")

    def has_add_permission(self, request):
        return False


def console_view(request):
    """Страница консоли: только разрешённые команды, только суперпользователь."""
    if not request.user.is_superuser:
        return HttpResponseForbidden("Консоль доступна только суперпользователю.")

    if request.method == "POST":
        name = request.POST.get("command", "")
        spec = CONSOLE_COMMANDS.get(name)

        if spec is None:
            messages.error(request, "Команда не разрешена.")
        elif spec.get("danger") and request.POST.get("confirm") != "1":
            messages.error(request, "Подтвердите риск выполнения команды.")
        else:
            log = run_command(name, request.user, request.POST.dict())
            if log.ok:
                messages.success(request, f"Команда {name} выполнена успешно.")
            else:
                messages.error(request, f"Команда {name} завершилась с ошибкой — смотрите вывод ниже.")

        return redirect("admin:console")

    context = dict(admin.site.each_context(request))
    context.update(
        {
            "title": "Консоль команд",
            "commands": CONSOLE_COMMANDS,
            "logs": CommandLog.objects.select_related("user")[:20],
        }
    )
    return render(request, "admin/console.html", context)


_admin_get_urls = admin.site.get_urls


def _admin_urls_with_console():
    return [
        path("console/", admin.site.admin_view(console_view), name="console"),
    ] + _admin_get_urls()


admin.site.get_urls = _admin_urls_with_console


@admin.register(PortalSettings)
class PortalSettingsAdmin(admin.ModelAdmin):
    list_display = ("__str__", "company_name", "yandex_maps_api_key", "updated_at")
    readonly_fields = ("updated_at",)
    fieldsets = (
        ("Организация", {
            "fields": ("company_name", "company_phone", "company_email", "company_hours", "company_address"),
            "description": (
                "Панель «Управляющая организация» на главной. Пусто — подставится из ГИС ЖКХ "
                "или из карточки дома."
            ),
        }),
        ("Аварийные службы", {
            "fields": ("emergency_phone",),
            "description": "Панель «Аварийные службы»: телефон аварийной службы организации.",
        }),
        ("Карта", {"fields": ("yandex_maps_api_key",)}),
        ("Служебное", {"fields": ("updated_at",), "classes": ("collapse",)}),
    )

    def has_add_permission(self, request):
        return not PortalSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


class OwnershipInline(admin.TabularInline):
    model = Ownership
    extra = 1
    autocomplete_fields = ["person"]


class VhsConnectionInline(admin.StackedInline):
    model = VhsConnection
    extra = 0
    can_delete = False
    verbose_name = "подключение VHS"
    verbose_name_plural = "Подключение VHS (контур дома, API-Key задаёт администратор)"
    fieldsets = (
        ("Контур", {
            "fields": ("is_enabled", "title"),
            "description": (
                "Каждый дом может ходить в свой контур VHS — автономный сервер или локальный. "
                "Настройка живёт в карточке дома."
            ),
        }),
        ("Серверы", {
            "fields": ("streamer_url", "security_url", "public_stream_base", "verify_ssl", "timeout_seconds"),
        }),
        ("Доступ", {"fields": ("api_key", "sso_secret")}),
    )


@admin.register(House)
class HouseAdmin(admin.ModelAdmin):
    list_display = ("address", "city", "year_built", "floors", "entrances", "premises_count", "data_source")
    search_fields = ("address", "cadastral_number")
    list_filter = ("city", "data_source")
    inlines = [VhsConnectionInline]
    fieldsets = (
        ("Адрес и расположение", {
            "fields": ("name", "city", "address", "latitude", "longitude", "data_source"),
        }),
        ("Паспорт", {
            "fields": (
                "cadastral_number", "year_built", "floors", "entrances",
                "total_area", "living_area", "wall_material", "roof_type", "management",
            ),
        }),
        ("Контакты и аварийные службы", {
            "fields": (
                "management_phone", "management_email", "management_hours", "emergency_phone",
            ),
        }),
        ("Служебное", {"fields": ("notes", "created_at", "updated_at"), "classes": ("collapse",)}),
    )
    readonly_fields = ("created_at", "updated_at")


@admin.register(Premise)
class PremiseAdmin(admin.ModelAdmin):
    list_display = ("number", "house", "kind", "floor", "area", "rooms")
    list_filter = ("house", "kind", "floor")
    search_fields = ("number", "cadastral_number")
    autocomplete_fields = ["house"]
    inlines = [OwnershipInline]


@admin.register(Person)
class PersonAdmin(admin.ModelAdmin):
    list_display = ("full_name", "phone", "email", "role", "entrance", "user", "is_active")
    search_fields = ("full_name", "phone", "phone_normalized", "email")
    list_filter = ("is_active", "role")
    raw_id_fields = ("user",)
    fieldsets = (
        ("Житель", {"fields": ("full_name", "phone", "email", "telegram_id")}),
        ("Доступ", {
            "fields": ("user", "is_active", "role", "entrance"),
            "description": (
                "Роль «Старший по подъезду», «Председатель правления» и «Сотрудник УК» "
                "открывают доступ к панели правления."
            ),
        }),
    )


@admin.register(Ownership)
class OwnershipAdmin(admin.ModelAdmin):
    list_display = ("premise", "person", "share", "is_owner", "date_from", "date_to")
    list_filter = ("is_owner",)
    search_fields = ("person__full_name", "premise__number")
    autocomplete_fields = ["premise", "person"]


@admin.register(RegistrationRequest)
class RegistrationRequestAdmin(admin.ModelAdmin):
    list_display = ("full_name", "premise_number", "phone", "status", "created_at", "reviewed_by")
    list_filter = ("status", "created_at")
    search_fields = ("full_name", "phone", "phone_normalized", "premise_number")
    readonly_fields = ("phone_normalized", "created_at", "reviewed_at")


@admin.register(AuditEvent)
class AuditEventAdmin(admin.ModelAdmin):
    list_display = ("created_at", "user", "action", "object_type", "object_id", "ip")
    list_filter = ("action", "object_type")
    search_fields = ("object_id", "object_repr", "path", "user__username")
    date_hierarchy = "created_at"
    readonly_fields = (
        "created_at", "user", "action", "object_type", "object_id",
        "object_repr", "path", "method", "ip", "user_agent", "note",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ConsentRecord)
class ConsentRecordAdmin(admin.ModelAdmin):
    list_display = ("accepted_at", "full_name", "phone_normalized", "version", "source", "is_active")
    list_filter = ("version", "source", "is_active")
    search_fields = ("full_name", "phone_normalized")
    readonly_fields = ("accepted_at", "text_hash")

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Tenancy)
class TenancyAdmin(admin.ModelAdmin):
    list_display = ("premise", "tenant", "number", "valid_from", "valid_to", "can_submit_readings", "is_active")
    list_filter = ("is_active", "can_submit_readings")
    search_fields = ("tenant__full_name", "premise__number", "number")


@admin.register(ReadingDelegation)
class ReadingDelegationAdmin(admin.ModelAdmin):
    list_display = ("premise", "owner", "delegate", "valid_from", "valid_to", "is_active")
    list_filter = ("is_active",)
    search_fields = ("owner__full_name", "delegate__full_name", "premise__number")


@admin.register(EsiaSettings)
class EsiaSettingsAdmin(admin.ModelAdmin):
    list_display = ("is_enabled", "mock_mode", "client_id", "redirect_uri", "updated_at")

    def has_add_permission(self, request):
        return not EsiaSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(MaxMessage)
class MaxMessageAdmin(admin.ModelAdmin):
    list_display = ("created_at", "person", "user_id", "status", "error")
    list_filter = ("status",)
    readonly_fields = ("person", "user_id", "text", "status", "error", "created_at")

    def has_add_permission(self, request):
        return False
