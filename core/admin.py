from django.contrib import admin

from .models import House, Ownership, Person, Premise, RegistrationRequest


class OwnershipInline(admin.TabularInline):
    model = Ownership
    extra = 1
    autocomplete_fields = ["person"]


@admin.register(House)
class HouseAdmin(admin.ModelAdmin):
    list_display = ("address", "city", "year_built", "floors", "entrances", "premises_count")
    search_fields = ("address", "cadastral_number")
    list_filter = ("city",)


@admin.register(Premise)
class PremiseAdmin(admin.ModelAdmin):
    list_display = ("number", "house", "kind", "floor", "area", "rooms")
    list_filter = ("house", "kind", "floor")
    search_fields = ("number", "cadastral_number")
    autocomplete_fields = ["house"]
    inlines = [OwnershipInline]


@admin.register(Person)
class PersonAdmin(admin.ModelAdmin):
    list_display = ("full_name", "phone", "email", "user", "is_active")
    search_fields = ("full_name", "phone", "phone_normalized", "email")
    list_filter = ("is_active",)
    raw_id_fields = ("user",)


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
