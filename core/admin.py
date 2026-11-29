from django.contrib import admin

from .models import (
    House,
    Ownership,
    Person,
    PortalSettings,
    Premise,
    RegistrationRequest,
    VhsConnection,
)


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
