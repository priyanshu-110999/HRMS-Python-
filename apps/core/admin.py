from django.contrib import admin
from .models import CompanySettings, ModuleConfig


@admin.register(ModuleConfig)
class ModuleConfigAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "url_prefix", "is_enabled", "sort_order")
    list_editable = ("is_enabled", "sort_order")


admin.site.register(CompanySettings)