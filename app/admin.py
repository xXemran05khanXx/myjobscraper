from django.contrib import admin

from .models import FundingLead, Job, ScrapeRun

admin.site.register(Job)
admin.site.register(FundingLead)


@admin.register(ScrapeRun)
class ScrapeRunAdmin(admin.ModelAdmin):
    list_display = ["started", "finished", "status", "jobs_found"]
    list_filter = ["status"]
    readonly_fields = ["started", "finished", "status", "jobs_found", "log"]

    def has_add_permission(self, request):
        return False  # runs are created by the scraper only
