from django.db import models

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
