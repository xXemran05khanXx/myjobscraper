from django.shortcuts import render
from django.http import HttpResponse
from job_scraper import load_old

def home(request):
    saved, leads = load_old()
    q = request.GET.get("q", "").strip()
    status = request.GET.get("status", "")
    mode = request.GET.get("mode", "")
    jobs = []
    for row in saved.values():
        if status and row["Status"] != status:
            continue
        if mode and row["Work Mode"] != mode:
            continue
        text = " ".join([row["Job Title"], row["Organization"], row["Location"], row["Skills"]]).lower()   
        if q.lower() not in text: 
            continue   
        url = row["Source URL"]
        jobs.append(
            {
                "title": row["Job Title"],
                "company": row["Organization"],
                "location": row["Location"],
                "status": row["Status"],
                "mode": row["Work Mode"],
                "url": url if url.startswith("http") else "",
            }
        )
    context = {
        "jobs": jobs,
        "q": q,
        "status": status,
        "mode": mode,
        "statuses": ["New", "Existing", "Closed"],
        "modes": ["Remote", "Hybrid", "Onsite"],
    }
    return render(request, "home.html", context)

def about(request):
    return HttpResponse("About")