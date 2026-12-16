from datetime import timedelta
import json
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from apps.core.permissions import role_required
from apps.employees.models import Department, Employee, EmployeeWorkInfo
from .models import Candidate, InterviewSchedule, Recruitment, RejectReason, Skill, RecruitmentSurvey, SkillZone, Stage


def _default_stages():
    return Stage.objects.filter(recruitment__isnull=True).order_by("sequence")


@login_required
@role_required("ADMIN", "MANAGER")
def recruitment_dashboard(request):
    today = timezone.localdate()
    open_jobs = Recruitment.objects.filter(closed=False)
    total_vacancies = open_jobs.aggregate(v=Sum("vacancy"))["v"] or 0
    total_candidates = Candidate.objects.count()
    hired_count = Candidate.objects.filter(hired=True).count()
    conversion_rate = round((hired_count / total_candidates) * 100, 1) if total_candidates else 0.0

    upcoming_interviews = InterviewSchedule.objects.select_related("candidate", "candidate__recruitment").filter(
        interview_date__gte=today, status="SCHEDULED"
    )[:6]

    # 1. Pipeline Stage Summary
    stage_counts = (
        Stage.objects.filter(recruitment__isnull=True)
        .annotate(cand_count=Count("candidates"))
        .order_by("sequence")
    )
    stage_labels = [s.stage for s in stage_counts]
    stage_vals = [s.cand_count for s in stage_counts]

    # 2. Vacancy vs Hired (by Job)
    vh_jobs = open_jobs.annotate(hired_num=Count("candidates", filter=Q(candidates__hired=True)))[:8]
    vh_labels = [j.title for j in vh_jobs]
    vh_vacancies = [j.vacancy for j in vh_jobs]
    vh_hired = [j.hired_num for j in vh_jobs]

    # 3. Monthly Joinings (Last 6 Months)
    join_labels, join_vals = [], []
    for i in range(5, -1, -1):
        m_date = (today.replace(day=1) - timedelta(days=i * 28)).replace(day=1)
        cnt = Candidate.objects.filter(hired=True, updated_at__year=m_date.year, updated_at__month=m_date.month).count()
        join_labels.append(m_date.strftime("%b %Y"))
        join_vals.append(cnt)

    # 4. Source of Hire
    source_map = dict(Candidate.SOURCE_CHOICES)
    src_qs = Candidate.objects.values("referral_source").annotate(total=Count("id")).order_by("-total")
    src_labels = [source_map.get(x["referral_source"], x["referral_source"]) for x in src_qs]
    src_vals = [x["total"] for x in src_qs]

    # 5. Openings by Department
    dept_jobs = open_jobs.values("department__name").annotate(vac=Sum("vacancy")).order_by("-vac")
    dept_labels = [d["department__name"] or "General" for d in dept_jobs]
    dept_vals = [d["vac"] or 0 for d in dept_jobs]

    # 6. Rejection Reasons
    rej_qs = (
        Candidate.objects.filter(canceled=True)
        .values("reject_reason__title")
        .annotate(total=Count("id"))
        .order_by("-total")
    )
    rej_labels = [r["reject_reason__title"] or "Unspecified" for r in rej_qs]
    rej_vals = [r["total"] for r in rej_qs]

    # 7. Talent Pool & Hiring Managers
    talent_pools = SkillZone.objects.annotate(cand_count=Count("candidates")).order_by("-cand_count")[:5]
    hiring_managers = (
        Employee.objects.filter(managed_recruitments__closed=False)
        .annotate(open_count=Count("managed_recruitments", distinct=True))
        .order_by("-open_count")[:5]
    )

    return render(request, "recruitment/dashboard.html", {
        "today": today,
        "open_jobs_count": open_jobs.count(),
        "total_vacancies": total_vacancies,
        "total_candidates": total_candidates,
        "hired_count": hired_count,
        "conversion_rate": conversion_rate,
        "upcoming_interviews": upcoming_interviews,
        "talent_pools": talent_pools,
        "hiring_managers": hiring_managers,
        "stage_labels_json": json.dumps(stage_labels),
        "stage_vals_json": json.dumps(stage_vals),
        "vh_labels_json": json.dumps(vh_labels),
        "vh_vacancies_json": json.dumps(vh_vacancies),
        "vh_hired_json": json.dumps(vh_hired),
        "join_labels_json": json.dumps(join_labels),
        "join_vals_json": json.dumps(join_vals),
        "src_labels_json": json.dumps(src_labels),
        "src_vals_json": json.dumps(src_vals),
        "dept_labels_json": json.dumps(dept_labels),
        "dept_vals_json": json.dumps(dept_vals),
        "rej_labels_json": json.dumps(rej_labels),
        "rej_vals_json": json.dumps(rej_vals),
    })
@login_required
@role_required("ADMIN", "MANAGER")
def pipeline_view(request):
    recruitments = Recruitment.objects.filter(closed=False)
    selected_rec_id = request.GET.get("recruitment")
    selected_rec = recruitments.filter(pk=selected_rec_id).first() if selected_rec_id else recruitments.first()

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "move_stage":
            cand = get_object_or_404(Candidate, pk=request.POST.get("candidate_id"))
            new_stage = get_object_or_404(Stage, pk=request.POST.get("stage_id"))
            cand.stage = new_stage
            cand.hired = (new_stage.stage_type == "hired")
            cand.canceled = (new_stage.stage_type == "cancelled")
            cand.save()
            messages.success(request, f"Moved {cand.name} to {new_stage.stage}.")
        return redirect(f"{request.path}?recruitment={selected_rec.id}" if selected_rec else request.path)

    stages = _default_stages()
    columns = []
    for st in stages:
        cands = Candidate.objects.filter(stage=st)
        if selected_rec:
            cands = cands.filter(recruitment=selected_rec)
        columns.append({"stage": st, "candidates": cands})

    return render(request, "recruitment/pipeline.html", {
        "recruitments": recruitments,
        "selected_rec": selected_rec,
        "stages": stages,
        "columns": columns,
    })


@login_required
@role_required("ADMIN", "MANAGER")
def open_recruitments(request):
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "create":
            rec = Recruitment.objects.create(
                title=request.POST.get("title"),
                department_id=request.POST.get("department") or None,
                vacancy=int(request.POST.get("vacancy") or 1),
                start_date=request.POST.get("start_date") or timezone.localdate(),
                end_date=request.POST.get("end_date") or None,
                description=request.POST.get("description", ""),
                created_by=request.user,
            )
            mgr_ids = request.POST.getlist("managers")
            if mgr_ids:
                rec.recruitment_managers.set(mgr_ids)
            messages.success(request, f"Job opening '{rec.title}' created.")
        elif action == "toggle_close":
            rec = get_object_or_404(Recruitment, pk=request.POST.get("pk"))
            rec.closed = not rec.closed
            rec.save()
            messages.success(request, f"Updated status for '{rec.title}'.")
        elif action == "delete":
            get_object_or_404(Recruitment, pk=request.POST.get("pk")).delete()
            messages.success(request, "Job opening deleted.")
        return redirect("recruitment:jobs")

    jobs = Recruitment.objects.select_related("department").annotate(
        total_applicants=Count("candidates"),
        hired_total=Count("candidates", filter=Q(candidates__hired=True)),
    )
    return render(request, "recruitment/jobs.html", {
        "jobs": jobs,
        "departments": Department.objects.filter(is_active=True),
        "employees": Employee.objects.filter(is_active=True),
    })


@login_required
@role_required("ADMIN", "MANAGER")
def candidates_view(request):
    q = request.GET.get("q", "").strip()
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "create":
            default_stage = _default_stages().first()
            Candidate.objects.create(
                name=request.POST.get("name"),
                email=request.POST.get("email"),
                mobile=request.POST.get("mobile", ""),
                recruitment_id=request.POST.get("recruitment"),
                stage_id=request.POST.get("stage") or (default_stage.id if default_stage else None),
                referral_source=request.POST.get("referral_source", "application"),
                rating=int(request.POST.get("rating") or 0),
                resume=request.FILES.get("resume"),
                notes=request.POST.get("notes", ""),
                created_by=request.user,
            )
            messages.success(request, "Candidate added.")
        elif action == "convert_employee":
            cand = get_object_or_404(Candidate, pk=request.POST.get("pk"))
            if not cand.converted_employee:
                parts = cand.name.strip().split(" ", 1)
                first = parts[0]
                last = parts[1] if len(parts) > 1 else ""
                badge = f"EMP{Employee.objects.count() + 1:03d}"
                emp = Employee.objects.create(
                    employee_id=badge,
                    first_name=first,
                    last_name=last,
                    email=cand.email,
                    phone=cand.mobile,
                    created_by=request.user,
                )
                EmployeeWorkInfo.objects.get_or_create(
                    employee=emp,
                    defaults={"department": cand.recruitment.department, "date_joined": timezone.localdate()},
                )
                cand.converted_employee = emp
                cand.hired = True
                cand.save()
                messages.success(request, f"Converted {cand.name} into Employee ({badge}).")
        elif action == "delete":
            get_object_or_404(Candidate, pk=request.POST.get("pk")).delete()
            messages.success(request, "Candidate deleted.")
        return redirect("recruitment:candidates")

    cands = Candidate.objects.select_related("recruitment", "stage", "converted_employee").all()
    if q:
        cands = cands.filter(Q(name__icontains=q) | Q(email__icontains=q) | Q(recruitment__title__icontains=q))

    return render(request, "recruitment/candidates.html", {
        "candidates": cands,
        "q": q,
        "recruitments": Recruitment.objects.filter(closed=False),
        "stages": _default_stages(),
    })


@login_required
@role_required("ADMIN", "MANAGER")
def interviews_view(request):
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "create":
            iv = InterviewSchedule.objects.create(
                candidate_id=request.POST.get("candidate"),
                interview_date=request.POST.get("interview_date"),
                interview_time=request.POST.get("interview_time"),
                description=request.POST.get("description", ""),
                created_by=request.user,
            )
            iv.interviewers.set(request.POST.getlist("interviewers"))
            messages.success(request, "Interview scheduled.")
        elif action in ("COMPLETED", "CANCELLED"):
            iv = get_object_or_404(InterviewSchedule, pk=request.POST.get("pk"))
            iv.status = action
            iv.save()
            messages.success(request, f"Interview marked as {iv.get_status_display()}.")
        elif action == "delete":
            get_object_or_404(InterviewSchedule, pk=request.POST.get("pk")).delete()
        return redirect("recruitment:interviews")

    return render(request, "recruitment/interviews.html", {
        "interviews": InterviewSchedule.objects.select_related("candidate", "candidate__recruitment").prefetch_related("interviewers").all(),
        "candidates": Candidate.objects.filter(canceled=False),
        "employees": Employee.objects.filter(is_active=True),
    })


@login_required
@role_required("ADMIN", "MANAGER")
def skill_zone_view(request):
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "create":
            sz = SkillZone.objects.create(
                title=request.POST.get("title"),
                description=request.POST.get("description", ""),
                created_by=request.user,
            )
            sz.candidates.set(request.POST.getlist("candidates"))
            messages.success(request, "Skill zone created.")
        elif action == "delete":
            get_object_or_404(SkillZone, pk=request.POST.get("pk")).delete()
        return redirect("recruitment:skill_zone")

    return render(request, "recruitment/skill_zone.html", {
        "zones": SkillZone.objects.prefetch_related("candidates").all(),
        "candidates": Candidate.objects.all(),
    })


@login_required
@role_required("ADMIN")
def recruitment_configuration(request):
    tab = request.GET.get("tab", "stages")
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "create_stage":
            Stage.objects.create(
                stage=request.POST.get("stage"),
                stage_type=request.POST.get("stage_type", "initial"),
                sequence=int(request.POST.get("sequence") or 1),
                created_by=request.user,
            )
            messages.success(request, "Stage added.")
        elif action == "delete_stage":
            get_object_or_404(Stage, pk=request.POST.get("pk")).delete()
        elif action == "create_skill":
            Skill.objects.get_or_create(title=request.POST.get("title"), defaults={"created_by": request.user})
            messages.success(request, "Skill added.")
        elif action == "delete_skill":
            get_object_or_404(Skill, pk=request.POST.get("pk")).delete()
        elif action == "create_reason":
            RejectReason.objects.create(
                title=request.POST.get("title"),
                description=request.POST.get("description", ""),
                created_by=request.user,
            )
            messages.success(request, "Reject reason added.")
        elif action == "delete_reason":
            get_object_or_404(RejectReason, pk=request.POST.get("pk")).delete()
        return redirect(f"{request.path}?tab={tab}")

    return render(request, "recruitment/configuration.html", {
        "tab": tab,
        "stages": _default_stages(),
        "skills": Skill.objects.all(),
        "reasons": RejectReason.objects.all(),
    })



@login_required
@role_required("ADMIN", "MANAGER")
def open_recruitments_board(request):
    jobs = Recruitment.objects.filter(closed=False).select_related("department").annotate(
        total_applicants=Count("candidates"),
        hired_total=Count("candidates", filter=Q(candidates__hired=True)),
    )
    return render(request, "recruitment/open_recruitments.html", {"jobs": jobs})


@login_required
@role_required("ADMIN", "MANAGER")
def surveys_view(request):
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "create":
            s = RecruitmentSurvey.objects.create(
                question=request.POST.get("question"),
                question_type=request.POST.get("question_type", "text"),
                options=request.POST.get("options", ""),
                is_mandatory=bool(request.POST.get("is_mandatory")),
                created_by=request.user,
            )
            s.recruitments.set(request.POST.getlist("recruitments"))
            messages.success(request, "Survey question added.")
        elif action == "delete":
            get_object_or_404(RecruitmentSurvey, pk=request.POST.get("pk")).delete()
            messages.success(request, "Survey question deleted.")
        return redirect("recruitment:surveys")

    return render(request, "recruitment/surveys.html", {
        "surveys": RecruitmentSurvey.objects.prefetch_related("recruitments").all(),
        "recruitments": Recruitment.objects.filter(closed=False),
    })
