import logging
from datetime import date

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

import job_scraper
from app.models import FundingLead, Job


def job_fields(job):
    url = job["Source URL"]
    return {
        "title": job["Job Title"],
        "company": job["Organization"],
        "location": job["Location"],
        "mode": job["Work Mode"],
        "skills": job["Skills"],
        "url": url if url.startswith("http") else "",
        "data": job,
    }


@transaction.atomic
def save_jobs(found, complete):
    keys = {"|".join(k): job for k, job in found.items()}
    for key, job in keys.items():
        fields = job_fields(job)
        # status and first_seen differ for a new job; notes are never overwritten
        Job.objects.update_or_create(
            key=key,
            defaults={**fields, "status": "Existing"},
            create_defaults={**fields, "status": "New", "first_seen": date.today(), "notes": job["Notes"]},
        )
    for old in Job.objects.exclude(key__in=keys):
        sources = set(old.data.get("Source Key", "").split("; "))
        scraped = old.data.get("Date Scraped")
        stale = "adzuna" in sources and scraped and (date.today() - date.fromisoformat(scraped)).days > 30
        if sources <= complete or stale:
            old.status = "Closed"
        elif old.status == "New":
            old.status = "Existing"
        old.save(update_fields=["status"])


class Command(BaseCommand):
    help = "Fetch jobs from every source and save them to the database."

    def handle(self, *args, **options):
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
        found, complete, failed = job_scraper.collect()
        save_jobs(found, complete)
        try:
            for title, link, published in job_scraper.funding_leads():
                if link and link.startswith("http"):
                    FundingLead.objects.get_or_create(
                        link=link, defaults={"title": title or link, "published": published or ""}
                    )
        except Exception as e:
            logging.error("Funding feed failed: %s", e)
            failed.append("funding")
        self.stdout.write(f"Saved {len(found)} jobs")
        if failed:
            raise CommandError(f"Failed sources: {', '.join(failed)}")
