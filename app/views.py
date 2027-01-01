from django.shortcuts import render
from django.http import HttpResponse
from django.db.models import Q
from app.models import Job, UserActivity

def home(request):
    q = request.GET.get("q", "").strip()
    status = request.GET.get("status", "")
    mode = request.GET.get("mode", "")
    jobs = Job.objects.order_by("-first_seen", "company")   # newest first
    if q:
        user = request.user if request.user.is_authenticated else None
        UserActivity.objects.create(user=user, action="Search", detail=q[:200])
        jobs = jobs.filter(
            Q(title__icontains=q) | Q(company__icontains=q)
            | Q(location__icontains=q) | Q(skills__icontains=q)
        )
    if status:
        jobs = jobs.filter(status=status)
    if mode:
        jobs = jobs.filter(mode=mode)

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