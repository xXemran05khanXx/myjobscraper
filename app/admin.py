import subprocess
import sys
from datetime import timedelta

from django.conf import settings
from django.contrib import admin, messages
from django.contrib.auth.admin import GroupAdmin, UserAdmin
from django.contrib.auth.models import Group, User
from django.core.exceptions import PermissionDenied
from django.http import HttpResponseNotAllowed
from django.shortcuts import redirect
from django.urls import path
from django.utils import timezone
from unfold.admin import ModelAdmin
from unfold.decorators import display
from unfold.forms import AdminPasswordChangeForm, UserChangeForm, UserCreationForm

from .models import FundingLead, Job, Profile, ScrapeRun, UserActivity

admin.site.index_template = "admin/dashboard.html"


# Django's own user and group pages need the theme too
admin.site.unregister(User)
admin.site.unregister(Group)


@admin.register(User)
class ThemedUserAdmin(UserAdmin, ModelAdmin):
    form = UserChangeForm
    add_form = UserCreationForm
    change_password_form = AdminPasswordChangeForm


@admin.register(Group)
class ThemedGroupAdmin(GroupAdmin, ModelAdmin):
    pass


@admin.register(Job)
class JobAdmin(ModelAdmin):
    list_display = ["title", "company", "mode", "status_label", "first_seen"]
    list_filter = ["status", "mode", "company"]
    search_fields = ["title", "company", "location", "skills"]

    @display(description="Status", ordering="status",
             label={"New": "success", "Existing": "info", "Closed": "danger"})
    def status_label(self, job):
        return job.status


@admin.register(FundingLead)
class FundingLeadAdmin(ModelAdmin):
    list_display = ["title", "published"]
    search_fields = ["title"]


@admin.register(ScrapeRun)
class ScrapeRunAdmin(ModelAdmin):
    list_display = ["started", "finished", "status_label", "jobs_found"]
    list_filter = ["status"]
    readonly_fields = ["started", "finished", "status", "jobs_found", "log"]

    def has_add_permission(self, request):
        return False  # runs are created by the scraper only

    @display(description="Status", ordering="status",
             label={"Success": "success", "Running": "warning", "Failed": "danger"})
    def status_label(self, run):
        return run.status

    def get_urls(self):
        run = path("run/", self.admin_site.admin_view(self.run_scraper), name="run_scraper")
        return [run, *super().get_urls()]

    def run_scraper(self, request):
        if request.method != "POST":
            return HttpResponseNotAllowed(["POST"])
        if not request.user.has_perm("app.add_scraperun"):
            raise PermissionDenied
        # a run that was killed stays "Running", so only recent ones block a new run
        recent = timezone.now() - timedelta(hours=1)
        if ScrapeRun.objects.filter(status="Running", started__gte=recent).exists():
            messages.warning(request, "A scrape is already running.")
        else:
            run = ScrapeRun.objects.create()
            # shortcut: a process on the web server; use a job queue or GitHub Actions once deployed
            subprocess.Popen(
                [sys.executable, str(settings.BASE_DIR / "manage.py"), "scrape", "--run-id", str(run.pk)],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            messages.success(request, "Scrape started. Refresh this page to see its status.")
        return redirect("admin:app_scraperun_changelist")


@admin.register(UserActivity)
class UserActivityAdmin(ModelAdmin):
    list_display = ["created", "user", "action", "detail"]
    list_filter = ["action", "user"]
    search_fields = ["detail", "user__username"]

    # a log nobody can write or edit by hand; deleting stays possible to clear old data
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(Profile)
class ProfileAdmin(ModelAdmin):
    list_display = ["user", "mode", "years"]
    search_fields = ["user__username", "locations"]
