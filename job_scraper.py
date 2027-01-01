#!/usr/bin/env python3
"""AI Engineering job tracker: public job APIs -> Excel."""

import csv, html, json, logging, os, re, shutil, sys, time
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from urllib import robotparser
from urllib.parse import urlparse
from xml.etree import ElementTree as ET

import requests
from bs4 import BeautifulSoup
from openpyxl import Workbook, load_workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

# ---------------- CONFIG ----------------
BASE = Path(__file__).resolve().parent
XLSX = BASE / "ai_jobs.xlsx"
MANUAL_CSV = BASE / "manual_jobs.csv"
BOARDS = [  # (system, token, organization)
    ("greenhouse", "anthropic", "Anthropic"),
    ("ashby", "openai", "OpenAI"),
    # ("greenhouse", "deepmind", "Google DeepMind"),   # token returns 404
    ("lever", "palantir", "Palantir"),
]
JOB_PAGES = []  # job URLs you're permitted to fetch
LOCATION_FILTER = r""  # e.g. r"India|Bengaluru|Bangalore|Pune|Remote"
USE_ADZUNA = False  # True only once licensed or evaluating
ADZUNA_COUNTRY = "in"
FUNDING_FEED = "https://techcrunch.com/category/venture/feed/"
USER_AGENT = "JobTracker/1.0"
DELAY = 2.0  # seconds between requests

AI = re.compile(
    r"\b(AI|ML|LLMs?|Gen ?AI|Generative AI|Machine Learning|Deep Learning|MLOps)\b",
    re.I,
)
ROLE = re.compile(r"\b(Engineer|Engineering|Developer|Architect)\b", re.I)
SKILLS = {
    "Python": r"\bpython\b",
    "PyTorch": r"\bpytorch\b",
    "TensorFlow": r"\btensorflow\b",
    "JAX": r"\bjax\b",
    "LLMs": r"\bllms?\b|large language model",
    "RAG": r"\bRAG\b|retrieval[- ]augmented",
    "Agents": r"\bagentic\b|\bAI agents?\b",
    "LangChain": r"\blangchain\b",
    "AWS": r"\bAWS\b|amazon web services",
    "Azure": r"\bazure\b",
    "GCP": r"\bGCP\b|google cloud",
    "Docker": r"\bdocker\b",
    "Kubernetes": r"\bkubernetes\b|\bk8s\b",
    "SQL": r"\bSQL\b",
    "C++": r"C\+\+",
    "Computer Vision": r"computer vision",
    "Edge AI": r"\bedge AI\b|\btinyml\b|on-device",
}
ND = "Not Disclosed"
COLUMNS = [
    "Job Title",
    "Organization",
    "City",
    "Work Mode",
    "Location",
    "Job Requirements",
    "Responsibilities",
    "Years of Experience",
    "Skills",
    "Salary Range",
    "Currency",
    "Salary Disclosed",
    "Source URL",
    "Date Posted",
    "Date Scraped",
    "First Seen",
    "Status",
    "Description",
    "Source Key",
    "Notes",
]

# ---------------- HTTP ----------------
session = requests.Session()
session.headers["User-Agent"] = USER_AGENT
session.mount(
    "https://",
    HTTPAdapter(
        max_retries=Retry(
            total=3, backoff_factor=2, status_forcelist=[429, 500, 502, 503, 504]
        )
    ),
)


def get(url, **params):
    time.sleep(DELAY)
    r = session.get(url, params=params or None, timeout=30)
    r.raise_for_status()
    return r


# ---------------- PARSING ----------------
def to_text(markup):
    return BeautifulSoup(html.unescape(markup or ""), "html.parser").get_text(
        "\n", strip=True
    )


def sections(text):
    out, mode = {"req": [], "resp": []}, None
    heads = [
        (
            "req",
            r"requirement|qualification|good fit|might thrive|looking for|who you are|you.{0,3}ll need",
        ),
        ("resp", r"responsibilit|what you.{0,3}ll do|what you will do|in this role"),
        (
            None,
            r"benefit|compensation|perks|logistics|about (us|the company)|what we offer|equal opportunity",
        ),
    ]
    for line in text.split("\n"):
        hit = next((m for m, p in heads if re.search(p, line, re.I)), False)
        if hit is not False and len(line) < 90 and not line.endswith("."):
            mode = hit
        elif mode:
            out[mode].append(line)
    return ["\n".join(out[k]) or ND for k in ("req", "resp")]


def experience(text):
    m = re.search(
        r"\b(\d{1,2}\s*(?:\+|(?:-|–|to)\s*\d{1,2}\+?)?)\s*(?:years?|yrs?)\b"
        r"[^.\n]{0,80}?experience",
        text,
        re.I,
    )
    return f"{m.group(1).strip()} years" if m else ND


def salary_from_text(text):
    num = r"(?:\d{1,3}(?:,\d{2,3})+|\d{2,3}\s?[Kk])"
    cur = r"(?:USD|INR|GBP|EUR|\$|£|€|₹)"
    m = re.search(
        rf"{cur}\s?{num}\s*(?:-|–|—|to)\s*{cur}?\s?{num}(?:\s?(?:USD|INR|GBP|EUR|CAD))?",
        text,
    ) or re.search(
        r"(?:₹\s?)?\d{1,3}\s*(?:-|–|to)\s*\d{1,3}\s*(?:LPA|lakhs?)", text, re.I
    )
    if not m:
        return ND, ND
    s = m.group(0)
    code = re.search(r"USD|INR|GBP|EUR|CAD", s)
    if code:
        c = code.group(0)
    elif re.search(r"₹|LPA|lakh", s, re.I):
        c = "INR"
    else:
        c = {"£": "GBP", "€": "EUR"}.get(s[0], "$ (country not stated)")
    return s, c


def make_job(
    key, title, org, location, url, markup, posted="", mode="", salary=None, city=""
):
    text = to_text(markup)
    req, resp = sections(text)
    rng, currency = salary or salary_from_text(text)
    if not mode:
        found = re.search(r"\b(remote|hybrid|on-?site)\b", location or "", re.I)
        mode = found.group(1) if found else ND
    mode = {
        "remote": "Remote",
        "hybrid": "Hybrid",
        "onsite": "Onsite",
        "on-site": "Onsite",
    }.get(mode.lower(), ND)
    city = city or re.split(r"[,|;/]| - ", location or "")[0].strip()
    skills = ", ".join(
        k for k, p in SKILLS.items() if re.search(p, text, 0 if k == "RAG" else re.I)
    )
    values = [
        title.strip(),
        org,
        city or ND,
        mode,
        location or ND,
        req,
        resp,
        experience(text),
        skills or ND,
        rng,
        currency,
        "No" if rng == ND else "Yes",
        url,
        str(posted or ND)[:10],
        date.today().isoformat(),
        "",
        "",
        text or ND,
        key,
        "",
    ]
    return dict(zip(COLUMNS, values))


def wanted(title, location):
    return bool(
        AI.search(title)
        and ROLE.search(title)
        and (not LOCATION_FILTER or re.search(LOCATION_FILTER, location or "", re.I))
    )


# ---------------- SOURCES ----------------
# Each returns (jobs, complete). complete=True means absence implies "Closed".
def greenhouse(token, org):
    base = f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs"
    raw = get(base, content="true").json()["jobs"]
    jobs = []
    for j in raw:
        loc = (j.get("location") or {}).get("name", "")
        if not wanted(j["title"], loc):
            continue
        pay = None
        try:
            ranges = (
                get(f"{base}/{j['id']}", pay_transparency="true")
                .json()
                .get("pay_input_ranges")
            )
            if ranges:
                p = ranges[0]
                pay = (
                    f"{p['min_cents']/100:,.0f} - {p['max_cents']/100:,.0f}",
                    p["currency_type"],
                )
        except Exception as e:
            logging.warning("Pay lookup failed for %s: %s", j["id"], e)
        jobs.append(
            make_job(
                f"greenhouse:{token}",
                j["title"],
                org,
                loc,
                j["absolute_url"],
                j.get("content"),
                j.get("first_published"),
                salary=pay,
            )
        )
    return jobs, bool(raw)


def lever(token, org):
    raw = get(f"https://api.lever.co/v0/postings/{token}", mode="json").json()
    jobs = []
    for j in raw:
        loc = (j.get("categories") or {}).get("location", "")
        if not wanted(j["text"], loc):
            continue
        body = (
            j.get("description", "")
            + "".join(
                f"<h3>{x['text']}</h3><ul>{x['content']}</ul>"
                for x in j.get("lists", [])
            )
            + j.get("additional", "")
        )
        s, pay = j.get("salaryRange"), None
        if s and s.get("min") and s.get("max"):
            pay = (
                f"{s['min']:,} - {s['max']:,} {s.get('interval', '')}",
                s.get("currency", ND),
            )
        posted = ""
        if j.get("createdAt"):
            posted = datetime.fromtimestamp(j["createdAt"] / 1000, timezone.utc).date()
        jobs.append(
            make_job(
                f"lever:{token}",
                j["text"],
                org,
                loc,
                j["hostedUrl"],
                body,
                posted,
                j.get("workplaceType") or "",
                pay,
            )
        )
    return jobs, bool(raw)


def ashby(token, org):
    raw = get(
        f"https://api.ashbyhq.com/posting-api/job-board/{token}",
        includeCompensation="true",
    ).json()["jobs"]
    jobs = []
    for j in raw:
        loc = j.get("location", "")
        all_locs = " | ".join(
            [loc] + [x.get("location", "") for x in j.get("secondaryLocations", [])]
        )
        if j.get("isListed") is False or not wanted(j["title"], all_locs):
            continue
        pay = None
        for c in (j.get("compensation") or {}).get("summaryComponents", []):
            if (
                c.get("compensationType") == "Salary"
                and c.get("minValue")
                and c.get("maxValue")
            ):
                pay = (
                    f"{c['minValue']:,} - {c['maxValue']:,} {c.get('interval', '')}",
                    c.get("currencyCode") or ND,
                )
                break
        mode = j.get("workplaceType") or ("Remote" if j.get("isRemote") else "")
        jobs.append(
            make_job(
                f"ashby:{token}",
                j["title"],
                org,
                all_locs,
                j["jobUrl"],
                j.get("descriptionHtml"),
                j.get("publishedAt"),
                mode,
                pay,
            )
        )
    return jobs, bool(raw)


def allowed(url):
    p = urlparse(url)
    time.sleep(DELAY)
    r = session.get(f"{p.scheme}://{p.netloc}/robots.txt", timeout=30)
    if r.status_code == 404:
        return True
    if r.status_code != 200:
        return False
    rp = robotparser.RobotFileParser()
    rp.parse(r.text.splitlines())
    return rp.can_fetch(USER_AGENT, url)


def job_page(url):
    if not allowed(url):
        raise RuntimeError("blocked by robots.txt")
    try:
        page = get(url).text
    except requests.HTTPError as e:
        if e.response.status_code in (404, 410):
            return [], True
        raise
    jobs = []
    for tag in BeautifulSoup(page, "html.parser").find_all(
        "script", type="application/ld+json"
    ):
        data = json.loads(tag.string or "{}")
        items = data if isinstance(data, list) else data.get("@graph", [data])
        for j in items:
            if j.get("@type") != "JobPosting":
                continue
            place = j.get("jobLocation") or {}
            place = place[0] if isinstance(place, list) else place
            a = place.get("address") or {}
            loc = ", ".join(
                str(a[k])
                for k in ("addressLocality", "addressRegion", "addressCountry")
                if isinstance(a.get(k), str)
            )
            s = j.get("baseSalary") or {}
            v, pay = s.get("value") or {}, None
            if isinstance(v, dict) and v.get("minValue") and v.get("maxValue"):
                pay = (
                    f"{v['minValue']} - {v['maxValue']} {v.get('unitText', '')}",
                    s.get("currency", ND),
                )
            mode = "Remote" if j.get("jobLocationType") == "TELECOMMUTE" else ""
            jobs.append(
                make_job(
                    f"page:{url}",
                    j.get("title", ""),
                    (j.get("hiringOrganization") or {}).get("name", ND),
                    loc,
                    url,
                    j.get("description"),
                    j.get("datePosted"),
                    mode,
                    pay,
                )
            )
    if not jobs:
        raise RuntimeError("no JobPosting data found")
    return jobs, True


def adzuna():
    jobs = []
    for page in (1, 2):
        data = get(
            f"https://api.adzuna.com/v1/api/jobs/{ADZUNA_COUNTRY}/search/{page}",
            app_id=os.environ["ADZUNA_APP_ID"],
            app_key=os.environ["ADZUNA_APP_KEY"],
            what_phrase="AI engineer",
            results_per_page=50,
        ).json()
        for j in data.get("results", []):
            loc = (j.get("location") or {}).get("display_name", "")
            if not wanted(j["title"], loc):
                continue
            pay = (ND, ND)  # predicted salaries are not disclosed salaries
            if str(j.get("salary_is_predicted")) != "1" and j.get("salary_min"):
                pay = (
                    f"{j['salary_min']} - {j.get('salary_max', j['salary_min'])}",
                    "INR" if ADZUNA_COUNTRY == "in" else ND,
                )
            jobs.append(
                make_job(
                    "adzuna",
                    j["title"],
                    j.get("company", {}).get("display_name", ND),
                    loc,
                    j["redirect_url"],
                    j.get("description"),
                    j.get("created"),
                    salary=pay,
                )
            )
    return jobs, False  # partial search: absence proves nothing


def manual():
    jobs = []
    with open(MANUAL_CSV, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            if not row.get("Job Title"):
                continue
            job = {c: (row.get(c) or "").strip() or ND for c in COLUMNS}
            job.update(
                {
                    "Salary Disclosed": "No" if job["Salary Range"] == ND else "Yes",
                    "Date Scraped": date.today().isoformat(),
                    "First Seen": "",
                    "Status": "",
                    "Source Key": "manual",
                    "Notes": row.get("Notes") or "",
                }
            )
            jobs.append(job)
    return jobs, True


def funding_leads():
    root = ET.fromstring(get(FUNDING_FEED).content)
    return [
        (i.findtext("title"), i.findtext("link"), i.findtext("pubDate"))
        for i in root.iter("item")
        if re.search(
            r"raises|raised|funding|series [a-f]\b", i.findtext("title") or "", re.I
        )
    ]


# ---------------- MERGE AND EXCEL ----------------
def dedupe_key(j):
    return tuple(
        re.sub(r"\W+", " ", str(j.get(c) or "").lower()).strip()
        for c in ("Job Title", "Organization", "City")
    )


def merge(a, b):
    if a["Salary Range"] == ND and b["Salary Range"] != ND:
        for c in ("Salary Range", "Currency", "Salary Disclosed"):
            a[c] = b[c]
    for c in COLUMNS:
        if a[c] == ND:
            a[c] = b[c]
    a["Source Key"] = "; ".join(
        sorted(set(a["Source Key"].split("; ") + [b["Source Key"]]))
    )


def load_old():
    if not XLSX.exists():
        return {}, []
    wb = load_workbook(XLSX)
    rows = wb["Jobs"].iter_rows(values_only=True)
    head = next(rows)
    jobs = [
        {c: "" for c in COLUMNS} | {h: v or "" for h, v in zip(head, r)} for r in rows
    ]
    leads = []
    if "Funding Leads" in wb.sheetnames:
        leads = list(wb["Funding Leads"].iter_rows(min_row=2, values_only=True))
    return {dedupe_key(j): j for j in jobs}, leads


def add_sheet(wb, name, header, rows):
    ws = wb.create_sheet(name)
    ws.append(header)
    for row in rows:
        ws.append(
            [
                ILLEGAL_CHARACTERS_RE.sub("", v)[:32000] if isinstance(v, str) else v
                for v in row
            ]
        )
        for cell in ws[ws.max_row]:
            if isinstance(cell.value, str):
                cell.data_type = "s"  # never run scraped text as a formula
            cell.alignment = Alignment(vertical="top")
    for cell in ws[1]:
        cell.font = Font(bold=True)
        ws.column_dimensions[cell.column_letter].width = 24
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions


def save(jobs, leads):
    wb = Workbook()
    wb.remove(wb.active)
    add_sheet(wb, "Jobs", COLUMNS, [[j[c] for c in COLUMNS] for j in jobs])
    live = [j for j in jobs if j["Status"] != "Closed"]
    summary = []
    for label, counts in [
        ("City", Counter(j["City"] for j in live)),
        ("Organization", Counter(j["Organization"] for j in live)),
        (
            "Skill",
            Counter(s for j in live for s in j["Skills"].split(", ") if s and s != ND),
        ),
    ]:
        summary += [(label, name, n) for name, n in counts.most_common()]
    add_sheet(wb, "Summary", ["Category", "Value", "Open Jobs"], summary)
    add_sheet(wb, "Funding Leads", ["Headline", "Link", "Published"], leads)
    tmp = XLSX.with_suffix(".tmp.xlsx")
    wb.save(tmp)
    if XLSX.exists():
        shutil.copy2(XLSX, XLSX.with_suffix(".backup.xlsx"))
    os.replace(tmp, XLSX)  # fails if the file is open in Excel


# ---------------- MAIN ----------------
def main():
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s"
    )
    tasks = [
        (
            f"{s}:{t}",
            lambda s=s, t=t, o=o: {
                "greenhouse": greenhouse,
                "lever": lever,
                "ashby": ashby,
            }[s](t, o),
        )
        for s, t, o in BOARDS
    ]
    tasks += [(f"page:{u}", lambda u=u: job_page(u)) for u in JOB_PAGES]
    if USE_ADZUNA:
        tasks.append(("adzuna", adzuna))
    if MANUAL_CSV.exists():
        tasks.append(("manual", manual))

    found, complete, failed = {}, set(), []
    for key, fetch in tasks:
        try:
            jobs, is_complete = fetch()
        except Exception as e:
            logging.error("%s failed: %s", key, e)
            failed.append(key)
            continue
        logging.info("%s: %d matching jobs", key, len(jobs))
        if is_complete:
            complete.add(key)
        for job in jobs:
            k = dedupe_key(job)
            if k in found:
                merge(found[k], job)
            else:
                found[k] = job

    old, leads = load_old()
    today = date.today().isoformat()
    for k, job in found.items():
        prev = old.get(k)
        job["Status"] = "Existing" if prev else "New"
        job["First Seen"] = prev["First Seen"] if prev else today
        if prev:
            job["Notes"] = prev["Notes"]
    for k, prev in old.items():
        if k in found:
            continue
        keys = set(prev["Source Key"].split("; "))
        stale = (
            "adzuna" in keys
            and (date.today() - date.fromisoformat(prev["Date Scraped"])).days > 30
        )
        if keys <= complete or stale:
            prev["Status"] = "Closed"
        elif prev["Status"] == "New":
            prev["Status"] = "Existing"
        found[k] = prev

    try:
        known = {row[1] for row in leads}
        leads += [x for x in funding_leads() if x[1] not in known]
    except Exception as e:
        logging.error("Funding feed failed: %s", e)
        failed.append("funding")

    order = {"New": 0, "Existing": 1, "Closed": 2}
    save(
        sorted(
            found.values(), key=lambda j: (order.get(j["Status"], 3), j["Organization"])
        ),
        leads,
    )
    logging.info("Saved %d rows. Failed sources: %s", len(found), failed or "none")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
