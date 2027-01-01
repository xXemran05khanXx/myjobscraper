import io
import logging
import re
from datetime import date

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

import job_scraper
from app.models import FundingLead, Job, ScrapeRun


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

    def add_arguments(self, parser):
        parser.add_argument("--run-id", type=int, help="existing ScrapeRun to record into")

    def handle(self, *args, **options):
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
        run_id = options["run_id"]
        run = ScrapeRun.objects.get(pk=run_id) if run_id else ScrapeRun.objects.create()
        buffer = io.StringIO()
        handler = logging.StreamHandler(buffer)
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        logging.getLogger().addHandler(handler)
        run.status = "Failed"
        try:
            failed = self.scrape(run)
            if not failed:
                run.status = "Success"
        except Exception:
            logging.exception("Scrape crashed")
            raise
        finally:
            logging.getLogger().removeHandler(handler)
            # request errors quote the URL, which can contain API keys
            run.log = re.sub(r"(app_(?:id|key)=)[^&\s]+", r"\1***", buffer.getvalue())
            run.finished = timezone.now()
            run.save()
        if failed:
            raise CommandError(f"Failed sources: {', '.join(failed)}")

    def scrape(self, run):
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
        run.jobs_found = len(found)
        logging.info("Saved %d jobs. Failed sources: %s", len(found), ", ".join(failed) or "none")
        return failed
