from django.contrib import admin

from .models import LabelStudioProject


@admin.register(LabelStudioProject)
class LabelStudioProjectAdmin(admin.ModelAdmin):
    list_display = ["name", "project_id", "flow_kind", "is_default", "base_url"]
    list_filter = ["flow_kind", "is_default"]
    search_fields = ["name", "base_url"]
