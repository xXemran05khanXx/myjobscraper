from django.core.management.base import BaseCommand
from django.db import transaction

from app.models import Job
from job_scraper import load_old


class Command(BaseCommand):
    help = "Copy the jobs in ai_jobs.xlsx into the database. Safe to run again."

    @transaction.atomic
    def handle(self, *args, **options):
        saved, _ = load_old()
        for key, row in saved.items():
            url = row["Source URL"]
            fields = {
                "title": row["Job Title"],
                "company": row["Organization"],
                "location": row["Location"],
                "mode": row["Work Mode"],
                "status": row["Status"],
                "skills": row["Skills"],
                "url": url if url.startswith("http") else "",
                "first_seen": str(row["First Seen"])[:10] or None,
                "data": {name: str(value) for name, value in row.items() if name},
            }
            # notes are set only on create, so edits made in the admin survive a re-import
            Job.objects.update_or_create(
                key="|".join(key),
                defaults=fields,
                create_defaults={**fields, "notes": row["Notes"]},
            )
        self.stdout.write(f"Imported {len(saved)} jobs")
