from django.shortcuts import render, redirect
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from .forms import ProfileForm, SignUpForm
from django.http import HttpResponse
from django.db.models import Q
from app.models import Job, Profile, UserActivity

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

def signup_view(request):
    form = SignUpForm(request.POST or None)
    if form.is_valid():
        login(request, form.save())
        return redirect("/")
    return render(request, "signup.html", {"form": form})

@login_required
def profile_view(request):
    # always the logged-in user's own profile; it is only stored once they save
    profile = Profile.objects.filter(user=request.user).first() or Profile(user=request.user)
    form = ProfileForm(request.POST or None, instance=profile)
    if form.is_valid():
        form.save()
        messages.success(request, "Profile saved.")
        return redirect("/profile/")
    return render(request, "profile.html", {"form": form})

def matching_jobs(profile):
    """Open jobs that fit the profile, the ones sharing the most skills first."""
    jobs = Job.objects.exclude(status="Closed").order_by("-first_seen", "company")
    if profile.mode:
        # many postings don't state a work mode, so those are kept
        jobs = jobs.filter(mode__in=[profile.mode, "Not Disclosed"])
    places = [p.strip() for p in profile.locations.split(",") if p.strip()]
    if places:
        # shortcut: plain substring match ("UK" also hits "Ukraine"); normalise locations if that bites
        anywhere = Q()
        for place in places:
            anywhere |= Q(location__icontains=place)
        jobs = jobs.filter(anywhere)
    jobs = list(jobs)
    wanted = set(profile.skills)
    for job in jobs:
        job.matched = [s for s in job.skills.split(", ") if s in wanted]
    return sorted(jobs, key=lambda job: len(job.matched), reverse=True)

@login_required
def for_you(request):
    profile = Profile.objects.filter(user=request.user).first()
    filled = profile and (profile.skills or profile.locations or profile.mode)
    context = {"for_you": True, "filled": filled, "jobs": matching_jobs(profile) if filled else []}
    return render(request, "home.html", context)

def about(request):
    return HttpResponse("About")