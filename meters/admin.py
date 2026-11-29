from django.contrib import admin

from .models import Meter, Reading, VerificationNotice


@admin.register(Meter)
class MeterAdmin(admin.ModelAdmin):
    list_display = ("serial", "kind", "premise", "installed_on", "verified_on", "verification_label", "status")
    list_filter = ("kind", "status")
    search_fields = ("serial", "premise__number", "model_name")
    autocomplete_fields = ["premise"]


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
