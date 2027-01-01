import logging
from unittest.mock import patch

from django.core.management import CommandError, call_command
from django.test import TestCase

from app.models import Job, ScrapeRun
from job_scraper import COLUMNS


def scraped(title, source):
    row = {c: "" for c in COLUMNS} | {"Job Title": title, "Source Key": source}
    return {(title.lower(), "acme", "pune"): row}


class ScrapeTests(TestCase):
    def run_scrape(self, found, complete):
        with patch("job_scraper.collect", return_value=(found, complete, [])), \
             patch("job_scraper.funding_leads", return_value=[]):
            call_command("scrape", verbosity=0)

    def test_status_follows_the_runs_and_notes_survive(self):
        jobs = scraped("AI Engineer", "lever:acme")
        self.run_scrape(jobs, {"lever:acme"})
        self.assertEqual(Job.objects.get().status, "New")
        Job.objects.update(notes="call back")
        self.run_scrape(jobs, {"lever:acme"})
        self.assertEqual(Job.objects.get().status, "Existing")
        self.run_scrape({}, set())  # source failed: absence proves nothing
        self.assertEqual(Job.objects.get().status, "Existing")
        self.run_scrape({}, {"lever:acme"})
        job = Job.objects.get()
        self.assertEqual((job.status, job.notes), ("Closed", "call back"))

    def test_each_run_is_recorded_with_its_log(self):
        def broken():
            logging.error("boom app_key=secret123")
            return {}, set(), ["adzuna"]

        with patch("job_scraper.collect", side_effect=broken), \
             patch("job_scraper.funding_leads", return_value=[]), \
             self.assertRaises(CommandError):
            call_command("scrape", verbosity=0)
        run = ScrapeRun.objects.get()
        self.assertEqual(run.status, "Failed")
        self.assertIn("boom app_key=***", run.log)
        self.assertNotIn("secret123", run.log)
        self.assertIsNotNone(run.finished)
