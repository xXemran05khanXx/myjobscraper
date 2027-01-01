from unittest.mock import patch

from django.core.management import call_command
from django.test import TestCase

from app.models import Job
from job_scraper import COLUMNS


class ImportJobsTests(TestCase):
    def test_rerun_keeps_one_job_and_admin_notes(self):
        row = {c: "" for c in COLUMNS} | {"Job Title": "AI Engineer", "First Seen": "2026-12-28"}
        saved = {("ai engineer", "acme", "pune"): row}
        with patch("app.management.commands.import_jobs.load_old", return_value=(saved, [])):
            call_command("import_jobs", verbosity=0)
            Job.objects.update(notes="call back")
            call_command("import_jobs", verbosity=0)
        job = Job.objects.get()
        self.assertEqual((job.notes, str(job.first_seen)), ("call back", "2026-12-28"))
