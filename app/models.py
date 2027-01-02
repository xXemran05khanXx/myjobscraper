from django.conf import settings
from django.contrib.auth.signals import user_logged_in
from django.db import models
from django.dispatch import receiver

class Job(models.Model):
    key = models.CharField(max_length=500, unique=True)  # blocks duplicates
    title = models.CharField(max_length=300)
    url = models.URLField(max_length=500, blank=True)
    company = models.CharField(max_length=500)
    mode = models.CharField(max_length=100)
    status = models.CharField(max_length=100)
    location = models.TextField(blank=True, default="")
    skills = models.TextField(blank=True, default="")
    first_seen = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True, default="")
    data = models.JSONField(default=dict, blank=True)  # the full scraped row

    def __str__(self):
        return f"{self.title} - {self.company}"


class FundingLead(models.Model):
    link = models.URLField(max_length=500, unique=True)
    title = models.CharField(max_length=500)
    published = models.CharField(max_length=100, blank=True)

    def __str__(self):
        return self.title


class ScrapeRun(models.Model):
    started = models.DateTimeField(auto_now_add=True)
    finished = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=20, default="Running")  # Running, Success, Failed
    jobs_found = models.PositiveIntegerField(default=0)
    log = models.TextField(blank=True)

    class Meta:
        ordering = ["-started"]

    def __str__(self):
        return f"{self.started:%Y-%m-%d %H:%M} - {self.status}"


class UserActivity(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE)
    action = models.CharField(max_length=20)  # Login, Search
    detail = models.CharField(max_length=200, blank=True)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created"]
        verbose_name_plural = "user activity"

    def __str__(self):
        return f"{self.user or 'Visitor'} - {self.action}"


@receiver(user_logged_in)
def record_login(sender, request, user, **kwargs):
    UserActivity.objects.create(user=user, action="Login")


class Profile(models.Model):
    MODES = [("Remote", "Remote"), ("Hybrid", "Hybrid"), ("Onsite", "Onsite")]

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    skills = models.JSONField(default=list, blank=True)  # e.g. ["Python", "AWS"]
    locations = models.CharField(max_length=300, blank=True)  # e.g. "Pune, Bangalore"
    mode = models.CharField(max_length=20, blank=True, choices=MODES)  # empty means any
    years = models.PositiveSmallIntegerField("years of experience", null=True, blank=True)

    def __str__(self):
        return f"Profile of {self.user}"
