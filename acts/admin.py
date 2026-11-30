from django.contrib import admin

from .models import Act, ActItem, ActSignature, Agreement


class ActItemInline(admin.TabularInline):
    model = ActItem
    extra = 1


@admin.register(Act)
class ActAdmin(admin.ModelAdmin):
    list_display = ("number", "house", "period", "status", "representative", "signed_at")
    list_filter = ("status", "house")
    search_fields = ("number", "contractor_name")
    date_hierarchy = "period"
    inlines = [ActItemInline]
    readonly_fields = ("document_hash", "sign_code_hash", "sign_code_sent_at", "signed_at")

    fieldsets = (
        ("Акт", {"fields": ("house", "number", "period", "status", "comment")}),
        ("Исполнитель", {"fields": ("contractor_name", "contractor_inn")}),
        ("Подписание", {
            "fields": ("representative", "sign_code_hash", "sign_code_sent_at", "signed_at", "document_hash"),
        }),
    )


@admin.register(ActSignature)
class ActSignatureAdmin(admin.ModelAdmin):
    list_display = ("act", "role", "person", "signed_at", "ip")
    list_filter = ("role",)
    readonly_fields = ("act", "person", "role", "method", "document_hash", "ip", "user_agent", "signed_at")

    def has_add_permission(self, request):
        return False


@admin.register(Agreement)
class AgreementAdmin(admin.ModelAdmin):
    list_display = ("house", "number", "signed_on", "protocol", "representative", "is_active")
    list_filter = ("is_active",)
