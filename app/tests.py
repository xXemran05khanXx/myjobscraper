import logging
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.management import CommandError, call_command
from django.db import IntegrityError
from django.test import TestCase

from app.models import Job, Profile, ScrapeRun, UserActivity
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


class RunButtonTests(TestCase):
    url = "/admin/app/scraperun/run/"

    @patch("app.admin.subprocess.Popen")
    def test_only_a_permitted_post_starts_one_scrape(self, popen):
        self.client.force_login(User.objects.create_user("staff", is_staff=True))
        self.assertEqual(self.client.post(self.url).status_code, 403)
        self.client.force_login(User.objects.create_superuser("boss"))
        self.assertEqual(self.client.get(self.url).status_code, 405)
        self.client.post(self.url)
        self.client.post(self.url)  # second click while running
        popen.assert_called_once()
        self.assertContains(self.client.get("/admin/app/scraperun/"), "Run scraper")


class DashboardTests(TestCase):
    def test_stats_count_open_jobs_and_need_permission(self):
        for key, status in [("a", "New"), ("b", "Existing"), ("c", "Closed")]:
            Job.objects.create(key=key, title=key, company="Acme", status=status, skills="Python, SQL")
        self.client.force_login(User.objects.create_user("staff", is_staff=True))
        self.assertNotContains(self.client.get("/admin/"), "Open jobs")
        self.client.force_login(User.objects.create_superuser("boss"))
        page = self.client.get("/admin/")
        self.assertEqual(page.context["totals"], [("Open jobs", 2), ("New", 1), ("Closed", 1)])
        self.assertIn(("Skill", [("Python", 2), ("SQL", 2)]), page.context["tables"])


class ActivityTests(TestCase):
    def test_logins_and_searches_are_recorded(self):
        self.client.get("/")  # no search, nothing to record
        self.client.get("/", {"q": "x" * 500})
        self.client.force_login(User.objects.create_superuser("boss"))
        self.client.get("/", {"q": "python"})
        rows = [(str(a.user), a.action, len(a.detail)) for a in UserActivity.objects.order_by("pk")]
        self.assertEqual(rows, [("None", "Search", 200), ("boss", "Login", 0), ("boss", "Search", 6)])
        self.assertContains(self.client.get("/admin/app/useractivity/"), "python")


class LoginTests(TestCase):
    def test_everyone_sees_jobs_and_login_logout_return_home(self):
        User.objects.create_user("a@b.com", password="Pw!12345xyz")
        self.assertContains(self.client.get("/"), "0 jobs")
        r = self.client.post("/login/", {"username": "a@b.com", "password": "Pw!12345xyz"})
        self.assertRedirects(r, "/")
        page = self.client.get("/")
        self.assertContains(page, "Log out")
        self.assertContains(page, 'href="/profile/"')
        self.assertContains(page, "0 jobs")
        self.assertRedirects(self.client.post("/logout/"), "/")
        self.assertContains(self.client.get("/"), "Log in")


class SignUpTests(TestCase):
    def signup(self, email):
        password = "Pw!12345xyz"
        return self.client.post("/signup/", {"username": email, "password1": password, "password2": password})

    def test_email_is_one_account_whatever_the_case(self):
        self.assertNotContains(self.client.get("/signup/"), "This field is required")
        self.assertRedirects(self.signup("New@Example.com"), "/")
        user = User.objects.get()
        self.assertEqual((user.username, user.is_staff), ("new@example.com", False))
        self.assertEqual(user.email, "new@example.com")
        self.assertContains(self.client.get("/"), "Log out")
        self.client.logout()
        self.assertContains(self.signup("NEW@example.com"), "already exists")
        self.assertEqual(User.objects.count(), 1)
        r = self.client.post("/login/", {"username": "NEW@EXAMPLE.COM", "password": "Pw!12345xyz"})
        self.assertRedirects(r, "/")


class ProfileTests(TestCase):
    def test_one_profile_per_user_and_admin_pages_load(self):
        boss = User.objects.create_superuser("boss")
        Profile.objects.create(user=boss, skills=["Python"])
        self.client.force_login(boss)
        self.assertContains(self.client.get("/admin/app/profile/"), "boss")
        self.assertContains(self.client.get("/admin/app/profile/add/"), "Years of experience")
        with self.assertRaises(IntegrityError):
            Profile.objects.create(user=boss)


class ProfilePageTests(TestCase):
    def test_users_save_and_see_only_their_own_profile(self):
        self.assertRedirects(self.client.get("/profile/"), "/login/?next=/profile/")
        other = User.objects.create_user("other@x.com")
        Profile.objects.create(user=other, locations="Tokyo")
        me = User.objects.create_user("me@x.com")
        self.client.force_login(me)
        self.assertNotContains(self.client.get("/profile/"), "Tokyo")
        self.assertFalse(Profile.objects.filter(user=me).exists())  # viewing creates nothing

        data = {"skills": ["Python", "AWS"], "locations": "Pune", "mode": "Remote", "years": 2}
        self.assertRedirects(self.client.post("/profile/", data), "/profile/")
        saved = Profile.objects.get(user=me)
        self.assertEqual((saved.skills, saved.mode, saved.years), (["Python", "AWS"], "Remote", 2))
        self.assertContains(self.client.get("/profile/"), 'value="Pune"')
        self.assertContains(self.client.get("/profile/"), "checked", count=2)
        self.client.post("/profile/", {"skills": ["Cooking"]})  # not on the list
        self.assertEqual(Profile.objects.get(user=me).skills, ["Python", "AWS"])
        self.assertEqual(Profile.objects.get(user=other).locations, "Tokyo")


class ForYouTests(TestCase):
    def test_matches_follow_the_profile(self):
        def job(title, mode="Remote", location="Pune, India", skills="", status="Existing"):
            Job.objects.create(key=title, title=title, company="Acme", mode=mode,
                               location=location, skills=skills, status=status)

        job("one-skill", skills="Python")
        job("two-skills", skills="Python, AWS")
        job("unstated-mode", mode="Not Disclosed")
        job("wrong-mode", mode="Onsite")
        job("wrong-place", location="Tokyo, Japan")
        job("closed", status="Closed")
        user = User.objects.create_user("me@x.com")
        self.client.force_login(user)
        self.assertContains(self.client.get("/for-you/"), "Fill in your profile")

        Profile.objects.create(user=user, mode="Remote", locations="pune, London", skills=["Python", "AWS"])
        page = self.client.get("/for-you/")
        self.assertEqual([j.title for j in page.context["jobs"]], ["two-skills", "one-skill", "unstated-mode"])
        self.assertContains(page, "Matches: Python, AWS")
        self.client.logout()
        self.assertRedirects(self.client.get("/for-you/"), "/login/?next=/for-you/")
