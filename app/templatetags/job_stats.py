from collections import Counter

from django import template

from app.models import Job, ScrapeRun
from job_scraper import ND

register = template.Library()


@register.inclusion_tag("admin/job_stats.html", takes_context=True)
def job_stats(context):
    if not context["request"].user.has_perm("app.view_job"):
        return {}
    jobs = list(Job.objects.values("status", "mode", "company", "skills", "data"))
    live = [j for j in jobs if j["status"] != "Closed"]
    statuses = Counter(j["status"] for j in jobs)
    tables = {
        "Work mode": Counter(j["mode"] for j in live),
        "Company": Counter(j["company"] for j in live),
        "City": Counter(j["data"].get("City", ND) for j in live),
        "Skill": Counter(s for j in live for s in j["skills"].split(", ") if s and s != ND),
    }
    return {
        "totals": [("Open jobs", len(live)), ("New", statuses["New"]), ("Closed", statuses["Closed"])],
        "tables": [(name, counts.most_common(10)) for name, counts in tables.items()],
        "last_run": ScrapeRun.objects.first(),
    }
