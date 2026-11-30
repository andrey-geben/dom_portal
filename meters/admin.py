from django.contrib import admin

from .models import Meter, MeterDocument, Reading, VerificationNotice


class MeterDocumentInline(admin.TabularInline):
    model = MeterDocument
    extra = 0
    fields = ("kind", "title", "file", "uploaded_by", "uploaded_at")
    readonly_fields = ("uploaded_at",)


@admin.register(Meter)
class MeterAdmin(admin.ModelAdmin):
    list_display = (
        "serial", "kind", "premise", "house", "installed_on", "verified_on",
        "verification_label", "status", "review_status", "submitted_by",
    )
    list_filter = ("kind", "status", "review_status", "house")
    search_fields = ("serial", "premise__number", "model_name")
    autocomplete_fields = ["premise"]
    inlines = [MeterDocumentInline]
    readonly_fields = ("submitted_at",)
    fieldsets = (
        ("Прибор", {
            "fields": ("kind", "serial", "model_name", "installed_on", "verified_on", "mpi_months", "location"),
        }),
        ("Тарификация", {
            "fields": ("is_two_tariff",),
            "description": (
                "Только для электроэнергии. Включите, если счётчик двухтарифный: "
                "житель будет подавать показания Т1 (день) и Т2 (ночь) отдельно."
            ),
        }),
        ("Где установлен", {
            "fields": ("premise", "house"),
            "description": "Для квартирного прибора выберите помещение. Для ОДПУ оставьте помещение пустым и укажите дом.",
        }),
        ("Статус", {
            "fields": ("status", "review_status", "submitted_by", "submitted_at", "reject_reason", "photo"),
        }),
    )


@admin.register(MeterDocument)
class MeterDocumentAdmin(admin.ModelAdmin):
    list_display = ("title", "meter", "kind", "uploaded_by", "uploaded_at")
    list_filter = ("kind",)
    search_fields = ("title", "meter__serial")


@admin.register(Reading)
class ReadingAdmin(admin.ModelAdmin):
    list_display = ("meter", "period", "value", "source", "status", "taken_at")
    list_filter = ("status", "source", "period")
    search_fields = ("meter__serial", "meter__premise__number")
    autocomplete_fields = ["meter"]
    date_hierarchy = "period"


@admin.register(VerificationNotice)
class VerificationNoticeAdmin(admin.ModelAdmin):
    list_display = ("meter", "kind", "verification_date", "recipient", "channel", "sent_at")
    list_filter = ("kind", "channel")
    search_fields = ("meter__serial", "recipient__full_name")
    date_hierarchy = "sent_at"
