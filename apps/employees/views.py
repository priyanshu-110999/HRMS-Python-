import csv
import json
from collections import defaultdict
from datetime import timedelta
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q, Sum
from django.core.paginator import Paginator
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.text import slugify
from apps.core.permissions import role_required
from .forms import (
    ActionTypeForm,
    BonusPointForm,
    DepartmentForm,
    DisciplinaryActionForm,
    DocumentRequestForm,
    EmployeeBankForm,
    EmployeeDocumentForm,
    EmployeeEducationForm,
    EmployeeForm,
    EmployeeNoteForm,
    EmployeeWorkHistoryForm,
    EmployeeWorkInfoForm,
    JobPositionForm,
    PolicyForm,
    ShiftForm,
    WorkTypeForm,
)
from .models import (
    ActionType,
    BonusPoint,
    CustomFieldDefinition,
    Department,
    DisciplinaryAction,
    DocumentRequest,
    Employee,
    EmployeeBankDetails,
    EmployeeDocument,
    EmployeeNote,
    EmployeeShift,
    EmployeeTag,
    EmployeeType,
    EmployeeWorkInfo,
    FAQCategory,
    FAQItem,
    JobPosition,
    PenaltyRecord,
    Policy,
    RotatingShift,
    RotatingShiftAssign,
    RotatingWorkType,
    RotatingWorkTypeAssign,
    ShiftRequest,
    ShiftSchedule,
    WorkType,
    WorkTypeRequest,
)


@login_required
@role_required("ADMIN", "MANAGER")
def employee_dashboard(request):
    today = timezone.localdate()
    active_employees = Employee.objects.filter(is_active=True)
    total_active = active_employees.count()

    doc_requests_count = DocumentRequest.objects.filter(status=DocumentRequest.Status.PENDING).count()
    work_type_requests_count = WorkTypeRequest.objects.filter(status=WorkTypeRequest.Status.PENDING).count()
    shift_requests_count = ShiftRequest.objects.filter(status=ShiftRequest.Status.PENDING).count()
    shift_allocation_count = shift_requests_count

    wt_counts = (
        EmployeeWorkInfo.objects.filter(employee__is_active=True)
        .values("work_type__name")
        .annotate(total=Count("id"))
    )
    shift_counts = (
        EmployeeWorkInfo.objects.filter(employee__is_active=True)
        .values("shift__name")
        .annotate(total=Count("id"))
    )
    dept_counts = (
        EmployeeWorkInfo.objects.filter(employee__is_active=True)
        .values("department__name")
        .annotate(total=Count("id"))
    )
    mgr_counts = (
        EmployeeWorkInfo.objects.filter(employee__is_active=True, reporting_manager__isnull=False)
        .values("reporting_manager__first_name", "reporting_manager__last_name")
        .annotate(total=Count("id"))
        .order_by("-total")[:10]
    )

    thirty_days_ago = today - timedelta(days=30)
    new_employees = (
        EmployeeWorkInfo.objects.select_related("employee", "department", "job_position")
        .filter(employee__is_active=True, date_joined__gte=thirty_days_ago)
        .order_by("-date_joined")[:8]
    )

    return render(
        request,
        "employees/dashboard.html",
        {
            "today": today,
            "total_active": total_active,
            "doc_requests_count": doc_requests_count,
            "work_type_requests_count": work_type_requests_count,
            "shift_requests_count": shift_requests_count,
            "shift_allocation_count": shift_allocation_count,
            "wt_labels_json": json.dumps([x["work_type__name"] or "Unassigned" for x in wt_counts]),
            "wt_values_json": json.dumps([x["total"] for x in wt_counts]),
            "shift_labels_json": json.dumps([x["shift__name"] or "Unassigned" for x in shift_counts]),
            "shift_values_json": json.dumps([x["total"] for x in shift_counts]),
            "dept_labels_json": json.dumps([x["department__name"] or "Unassigned" for x in dept_counts]),
            "dept_values_json": json.dumps([x["total"] for x in dept_counts]),
            "mgr_labels_json": json.dumps(
                [f"{m['reporting_manager__first_name']} {m['reporting_manager__last_name']}".strip() for m in mgr_counts]
            ),
            "mgr_values_json": json.dumps([m["total"] for m in mgr_counts]),
            "new_employees": new_employees,
        },
    )


@login_required
def employee_list(request):
    query = request.GET.get("q", "").strip()
    dept_id = request.GET.get("department", "").strip()
    shift_id = request.GET.get("shift", "").strip()
    work_type_id = request.GET.get("work_type", "").strip()
    emp_type_id = request.GET.get("employee_type", "").strip()
    status_filter = request.GET.get("status", "active").strip()
    view_mode = request.GET.get("view", "list").strip()
    group_by = request.GET.get("group_by", "").strip()
    sort_by = request.GET.get("sort", "employee_id").strip()
    sort_dir = request.GET.get("dir", "asc").strip()

    employees = Employee.objects.select_related(
        "user",
        "work_info__department",
        "work_info__job_position",
        "work_info__shift",
        "work_info__work_type",
        "work_info__reporting_manager",
    )

    if status_filter == "archived":
        employees = employees.filter(is_active=False)
    elif status_filter == "all":
        pass
    else:
        employees = employees.filter(is_active=True)

    if query:
        employees = employees.filter(
            Q(first_name__icontains=query)
            | Q(last_name__icontains=query)
            | Q(employee_id__icontains=query)
            | Q(email__icontains=query)
            | Q(phone__icontains=query)
        )
    if dept_id:
        employees = employees.filter(work_info__department_id=dept_id)
    if shift_id:
        employees = employees.filter(work_info__shift_id=shift_id)
    if work_type_id:
        employees = employees.filter(work_info__work_type_id=work_type_id)
    if emp_type_id:
        employees = employees.filter(work_info__employee_type_id=emp_type_id)

    sort_map = {
        "employee": "first_name",
        "email": "email",
        "phone": "phone",
        "employee_id": "employee_id",
        "job_position": "work_info__job_position__name",
        "department": "work_info__department__name",
        "shift": "work_info__shift__name",
        "work_type": "work_info__work_type__name",
    }
    order_field = sort_map.get(sort_by, "employee_id")
    if sort_dir == "desc":
        order_field = f"-{order_field}"
    employees = employees.order_by(order_field, "id")

    grouped_employees = None
    if group_by:
        groups = defaultdict(list)
        for emp in employees:
            wi = getattr(emp, "work_info", None)
            if group_by == "department":
                key = wi.department.name if wi and wi.department else "Unassigned"
            elif group_by == "shift":
                key = wi.shift.name if wi and wi.shift else "Unassigned"
            elif group_by == "work_type":
                key = wi.work_type.name if wi and wi.work_type else "Unassigned"
            elif group_by == "manager":
                mgr = wi.reporting_manager if wi else None
                key = f"{mgr.first_name} {mgr.last_name}".strip() if mgr else "No Manager"
            else:
                key = "All"
            groups[key].append(emp)
        grouped_employees = dict(groups)

    online_count = employees.filter(user__isnull=False, is_active=True).count()
    offline_count = max(employees.count() - online_count, 0)

    total_filtered_count = employees.count()
    per_page_raw = request.GET.get("per_page", "10").strip()
    try:
        per_page = int(per_page_raw)
    except ValueError:
        per_page = 10
    if per_page not in (10, 20, 50, 100):
        per_page = 10
    per_page_options = [10, 20, 50, 100]
    paginator = Paginator(employees, per_page)
    page_obj = paginator.get_page(request.GET.get("page"))

    context = {
        "employees": employees,
        "grouped_employees": grouped_employees,
        "departments": Department.objects.filter(is_active=True),
        "shifts": EmployeeShift.objects.filter(is_active=True),
        "work_types": WorkType.objects.filter(is_active=True),
        "employee_types": EmployeeType.objects.filter(is_active=True),
        "query": query,
        "selected_dept": dept_id,
        "selected_shift": shift_id,
        "selected_work_type": work_type_id,
        "selected_emp_type": emp_type_id,
        "selected_status": status_filter,
        "view_mode": view_mode,
        "group_by": group_by,
        "sort_by": sort_by,
        "sort_dir": sort_dir,
        "online_count": online_count,
        "offline_count": offline_count,
        "total_filtered_count": total_filtered_count,
        "page_obj": page_obj,
        "paginator": paginator,
        "per_page": per_page,
        "per_page_options": [10, 20, 50, 100],
    }
    if getattr(request, "htmx", False):
        return render(request, "employees/partials/employee_results.html", context)
    return render(request, "employees/employee_list.html", context)


@login_required
def org_chart(request):
    from apps.core.permissions import get_scoped_employees
    employees = (
        get_scoped_employees(request.user)
        .select_related("work_info", "work_info__department", "work_info__job_position", "work_info__reporting_manager")
        .order_by("employee_id", "id")
    )

    nodes_by_id = {}
    for emp in employees:
        wi = getattr(emp, "work_info", None)
        mgr = getattr(wi, "reporting_manager", None) if wi else None
        dept = getattr(wi, "department", None) if wi else None
        pos = getattr(wi, "job_position", None) if wi else None
        full_name = f"{emp.first_name} {emp.last_name}".strip() or emp.employee_id
        initials = f"{(emp.first_name or '')[:1]}{(emp.last_name or '')[:1]}".upper() or "EM"
        nodes_by_id[emp.id] = {
            "id": emp.id,
            "employee_id": emp.employee_id,
            "name": full_name,
            "initials": initials,
            "designation": pos.name if pos else "Unassigned Designation",
            "department": dept.name if dept else "Unassigned",
            "manager_id": mgr.id if mgr else None,
            "manager_name": f"{mgr.first_name} {mgr.last_name}".strip() if mgr else "Top Level",
            "children": [],
        }

    roots = []
    for node in nodes_by_id.values():
        mid = node["manager_id"]
        if mid and mid in nodes_by_id and mid != node["id"]:
            nodes_by_id[mid]["children"].append(node)
        else:
            roots.append(node)

    # Group by designation hierarchy as well if requested
    context = {
        "tree_roots": roots,
        "total_nodes": len(nodes_by_id),
    }
    return render(request, "employees/org_chart.html", context)


@login_required
def requests_hub(request):
    tab = request.GET.get("tab", "shift_requests")

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "create_shift_request":
            emp = get_object_or_404(Employee, pk=request.POST.get("employee"))
            req_shift = get_object_or_404(EmployeeShift, pk=request.POST.get("requested_shift"))
            ShiftRequest.objects.create(
                employee=emp,
                requested_shift=req_shift,
                start_date=request.POST.get("start_date"),
                end_date=request.POST.get("end_date") or None,
                reason=request.POST.get("description") or request.POST.get("reason", ""),
                status=ShiftRequest.Status.PENDING,
            )
            messages.success(request, "Shift request submitted.")
        elif action == "update_shift_request":
            sr = get_object_or_404(ShiftRequest, pk=request.POST.get("pk"))
            new_status = (request.POST.get("status") or "").lower()
            if new_status in (ShiftRequest.Status.APPROVED, ShiftRequest.Status.REJECTED):
                sr.status = new_status
                sr.reviewed_by = request.user
                sr.save()
                if new_status == ShiftRequest.Status.APPROVED:
                    wi, _ = EmployeeWorkInfo.objects.get_or_create(employee=sr.employee)
                    wi.shift = sr.requested_shift
                    wi.save()
                messages.success(request, f"Request marked as {sr.get_status_display()}.")
        elif action == "create_wt_request":
            emp = get_object_or_404(Employee, pk=request.POST.get("employee"))
            req_wt = get_object_or_404(WorkType, pk=request.POST.get("requested_work_type"))
            WorkTypeRequest.objects.create(
                employee=emp,
                requested_work_type=req_wt,
                start_date=request.POST.get("start_date"),
                end_date=request.POST.get("end_date") or None,
                reason=request.POST.get("description") or request.POST.get("reason", ""),
                status=WorkTypeRequest.Status.PENDING,
            )
            messages.success(request, "Work type request submitted.")
        elif action == "update_wt_request":
            wtr = get_object_or_404(WorkTypeRequest, pk=request.POST.get("pk"))
            new_status = (request.POST.get("status") or "").lower()
            if new_status in (WorkTypeRequest.Status.APPROVED, WorkTypeRequest.Status.REJECTED):
                wtr.status = new_status
                wtr.reviewed_by = request.user
                wtr.save()
                if new_status == WorkTypeRequest.Status.APPROVED:
                    wi, _ = EmployeeWorkInfo.objects.get_or_create(employee=wtr.employee)
                    wi.work_type = wtr.requested_work_type
                    wi.save()
                messages.success(request, f"Work type request {wtr.get_status_display()}.")
        elif action == "create_doc_request":
            form = DocumentRequestForm(request.POST)
            if form.is_valid():
                obj = form.save(commit=False)
                obj.save()
                form.save_m2m()
                messages.success(request, "Document request created.")
        return redirect(f"{request.path}?tab={tab}")

    return render(
        request,
        "employees/requests.html",
        {
            "tab": tab,
            "shift_requests": ShiftRequest.objects.select_related("employee", "requested_shift").order_by("-created_at"),
            "shift_allocations": ShiftRequest.objects.select_related("employee", "requested_shift").filter(
                status=ShiftRequest.Status.APPROVED
            ).order_by("-created_at"),
            "wt_requests": WorkTypeRequest.objects.select_related("employee", "requested_work_type").order_by("-created_at"),
            "doc_requests": DocumentRequest.objects.prefetch_related("employees").order_by("-created_at"),
            "employees": Employee.objects.filter(is_active=True),
            "shifts": EmployeeShift.objects.filter(is_active=True),
            "work_types": WorkType.objects.filter(is_active=True),
            "doc_form": DocumentRequestForm(),
        },
    )


@login_required
@role_required("ADMIN")
def work_schedules(request):
    tab = request.GET.get("tab", "rotating_shift")

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "assign_rot_shift":
            emp = get_object_or_404(Employee, pk=request.POST.get("employee"))
            rot = get_object_or_404(RotatingShift, pk=request.POST.get("rotating_shift"))
            RotatingShiftAssign.objects.create(
                employee=emp,
                rotating_shift=rot,
                start_date=request.POST.get("start_date") or timezone.localdate(),
                end_date=request.POST.get("end_date") or None,
                is_active=True,
            )
            messages.success(request, "Rotating shift assigned.")
        elif action == "assign_rot_wt":
            emp = get_object_or_404(Employee, pk=request.POST.get("employee"))
            rot = get_object_or_404(RotatingWorkType, pk=request.POST.get("rotating_work_type"))
            RotatingWorkTypeAssign.objects.create(
                employee=emp,
                rotating_work_type=rot,
                start_date=request.POST.get("start_date") or timezone.localdate(),
                end_date=request.POST.get("end_date") or None,
                is_active=True,
            )
            messages.success(request, "Rotating work type assigned.")
        return redirect(f"{request.path}?tab={tab}")

    return render(
        request,
        "employees/work_schedules.html",
        {
            "tab": tab,
            "rot_shift_assigns": RotatingShiftAssign.objects.select_related("employee", "rotating_shift").all(),
            "rot_wt_assigns": RotatingWorkTypeAssign.objects.select_related("employee", "rotating_work_type").all(),
            "roster_employees": Employee.objects.select_related("work_info__shift", "work_info__department").filter(is_active=True),
            "employees": Employee.objects.filter(is_active=True),
            "rotating_shifts": RotatingShift.objects.filter(is_active=True),
            "rotating_work_types": RotatingWorkType.objects.filter(is_active=True),
        },
    )


@login_required
def policies_discipline(request):
    tab = request.GET.get("tab", "policies")

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "create_policy":
            form = PolicyForm(request.POST, request.FILES)
            if form.is_valid():
                obj = form.save()
                form.save_m2m()
                messages.success(request, "Policy created.")
        elif action == "delete_policy":
            get_object_or_404(Policy, pk=request.POST.get("pk")).delete()
            messages.success(request, "Policy deleted.")
        elif action == "create_faq_cat":
            title = (request.POST.get("title") or request.POST.get("name") or "").strip()
            if title:
                FAQCategory.objects.get_or_create(
                    name=title,
                    defaults={"description": request.POST.get("description", "")},
                )
                messages.success(request, "FAQ category added.")
        elif action == "create_faq_item":
            cat = get_object_or_404(FAQCategory, pk=request.POST.get("category"))
            FAQItem.objects.create(
                category=cat,
                question=request.POST.get("question", "").strip(),
                answer=request.POST.get("answer", "").strip(),
            )
            messages.success(request, "FAQ item added.")
        elif action == "create_disciplinary":
            form = DisciplinaryActionForm(request.POST, request.FILES)
            if form.is_valid():
                obj = form.save(commit=False)
                if not obj.issued_by:
                    obj.issued_by = request.user
                obj.save()
                messages.success(request, "Disciplinary action recorded.")
        elif action == "create_penalty":
            emp = get_object_or_404(Employee, pk=request.POST.get("employee"))
            PenaltyRecord.objects.create(
                employee=emp,
                title=(request.POST.get("title") or request.POST.get("reason") or "Penalty")[:150],
                reason=request.POST.get("reason", ""),
                amount=request.POST.get("amount") or 0,
                penalty_date=request.POST.get("penalty_date") or None,
            )
            messages.success(request, "Penalty recorded.")
        return redirect(f"{request.path}?tab={tab}")

    return render(
        request,
        "employees/policies_discipline.html",
        {
            "tab": tab,
            "policies": Policy.objects.filter(is_active=True),
            "policy_form": PolicyForm(),
            "faq_categories": FAQCategory.objects.prefetch_related("items").filter(is_active=True),
            "disciplinary_records": DisciplinaryAction.objects.select_related("employee", "action_type").all(),
            "disciplinary_form": DisciplinaryActionForm(),
            "penalties": PenaltyRecord.objects.select_related("employee").order_by("-penalty_date", "-created_at"),
            "employees": Employee.objects.filter(is_active=True),
        },
    )


@login_required
@role_required("ADMIN")
def configuration(request):
    tab = request.GET.get("tab", "shift")

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "create_shift":
            form = ShiftForm(request.POST)
            if form.is_valid():
                form.save()
                messages.success(request, "Shift saved.")
        elif action == "create_schedule":
            shift = get_object_or_404(EmployeeShift, pk=request.POST.get("shift"))
            emp_id = request.POST.get("employee")
            sched_date = request.POST.get("schedule_date") or request.POST.get("date") or timezone.localdate()
            if emp_id:
                emp = get_object_or_404(Employee, pk=emp_id)
                ShiftSchedule.objects.update_or_create(
                    employee=emp,
                    schedule_date=sched_date,
                    defaults={
                        "shift": shift,
                        "is_working_day": not bool(request.POST.get("is_off")),
                    },
                )
                messages.success(request, "Shift schedule saved.")
        elif action == "create_rot_shift":
            name = (request.POST.get("title") or request.POST.get("name") or "").strip()
            if name:
                RotatingShift.objects.get_or_create(
                    name=name,
                    defaults={"description": request.POST.get("description", "")},
                )
                messages.success(request, "Rotating shift created.")
        elif action == "create_work_type":
            WorkType.objects.get_or_create(name=request.POST.get("name", "").strip())
            messages.success(request, "Work type saved.")
        elif action == "create_rot_wt":
            name = (request.POST.get("title") or request.POST.get("name") or "").strip()
            if name:
                RotatingWorkType.objects.get_or_create(
                    name=name,
                    defaults={"description": request.POST.get("description", "")},
                )
                messages.success(request, "Rotating work type created.")
        elif action == "create_emp_type":
            EmployeeType.objects.get_or_create(name=request.POST.get("name", "").strip())
            messages.success(request, "Employee type saved.")
        elif action == "create_tag":
            name = (request.POST.get("title") or request.POST.get("name") or "").strip()
            if name:
                EmployeeTag.objects.get_or_create(
                    name=name,
                    defaults={"color": request.POST.get("color", "#a62328")},
                )
                messages.success(request, "Employee tag created.")
        elif action == "create_custom_field":
            label = (request.POST.get("label") or "").strip()
            if label:
                key = (request.POST.get("key") or slugify(label).replace("-", "_"))[:80]
                ftype = (request.POST.get("field_type") or "text").lower()
                if ftype not in CustomFieldDefinition.FieldType.values:
                    ftype = CustomFieldDefinition.FieldType.TEXT
                CustomFieldDefinition.objects.get_or_create(
                    module="employee",
                    key=key,
                    defaults={
                        "label": label,
                        "field_type": ftype,
                        "is_required": bool(request.POST.get("is_required")),
                    },
                )
                messages.success(request, "Custom field added.")
        elif action == "create_action_type":
            form = ActionTypeForm(request.POST)
            if form.is_valid():
                form.save()
                messages.success(request, "Disciplinary action type saved.")
        elif action == "create_dept":
            DepartmentForm(request.POST).save()
            messages.success(request, "Department saved.")
        elif action == "create_pos":
            JobPositionForm(request.POST).save()
            messages.success(request, "Job position saved.")
        return redirect(f"{request.path}?tab={tab}")

    return render(
        request,
        "employees/configuration.html",
        {
            "tab": tab,
            "shifts": EmployeeShift.objects.filter(is_active=True),
            "shift_form": ShiftForm(),
            "rotating_shifts": RotatingShift.objects.filter(is_active=True),
            "work_types": WorkType.objects.filter(is_active=True),
            "rotating_work_types": RotatingWorkType.objects.filter(is_active=True),
            "employee_types": EmployeeType.objects.filter(is_active=True),
            "tags": EmployeeTag.objects.filter(is_active=True),
            "custom_fields": CustomFieldDefinition.objects.filter(is_active=True),
            "action_types": ActionType.objects.filter(is_active=True),
            "action_type_form": ActionTypeForm(),
            "departments": Department.objects.filter(is_active=True),
            "positions": JobPosition.objects.select_related("department").filter(is_active=True),
            "dept_form": DepartmentForm(),
            "pos_form": JobPositionForm(),
        },
    )


@login_required
@role_required("ADMIN")
def employee_bulk_update(request):
    if request.method == "POST":
        bulk_action = request.POST.get("bulk_action", "update").strip()
        emp_ids = request.POST.getlist("employee_ids")

        if bulk_action == "export":
            return redirect("employees:export_csv")

        if not emp_ids:
            messages.warning(request, "Select at least one employee first.")
            return redirect("employees:list")

        qs = Employee.objects.filter(pk__in=emp_ids)

        if bulk_action == "archive":
            count = qs.update(is_active=False)
            messages.success(request, f"Archived {count} employee(s).")
            return redirect(f"{request.path.replace('bulk-update/', '')}?status=archived")

        if bulk_action == "unarchive":
            count = qs.update(is_active=True)
            messages.success(request, f"Un-archived {count} employee(s).")
            return redirect("employees:list")

        if bulk_action == "delete":
            count = qs.count()
            qs.delete()
            messages.success(request, f"Deleted {count} employee(s).")
            return redirect("employees:list")

        if bulk_action == "reset_password":
            reset_count = 0
            for emp in qs.select_related("user"):
                if emp.user:
                    emp.user.set_password("Welcome@123")
                    emp.user.save()
                    reset_count += 1
            messages.success(request, f"Reset password for {reset_count} linked user account(s).")
            return redirect("employees:list")

        if bulk_action in ("send_invitation", "bulk_mail"):
            from django.conf import settings
            from django.core.mail import send_mail

            subject = request.POST.get("mail_subject") or "HRMS Notification"
            body = request.POST.get("mail_body") or ""
            recipients = [e.email for e in qs if e.email]
            sent = 0
            if recipients:
                try:
                    send_mail(
                        subject,
                        body or "Greetings from HRMS.",
                        getattr(settings, "DEFAULT_FROM_EMAIL", "noreply@hrms.local"),
                        recipients,
                        fail_silently=False,
                    )
                    sent = len(recipients)
                except Exception as exc:
                    messages.warning(request, f"Mail queued/attempted ({len(recipients)} recipients): {exc}")
                    return redirect("employees:list")
            label = "Invitation" if bulk_action == "send_invitation" else "Bulk mail"
            messages.success(request, f"{label} processed for {sent} employee(s).")
            return redirect("employees:list")

        dept_id = request.POST.get("department")
        shift_id = request.POST.get("shift")
        work_type_id = request.POST.get("work_type")
        for emp_id in emp_ids:
            wi, _ = EmployeeWorkInfo.objects.get_or_create(employee_id=emp_id)
            if dept_id:
                wi.department_id = dept_id
            if shift_id:
                wi.shift_id = shift_id
            if work_type_id:
                wi.work_type_id = work_type_id
            wi.save()
        messages.success(request, f"Updated {len(emp_ids)} employees.")
    return redirect("employees:list")


@login_required
@role_required("ADMIN", "MANAGER")
def employee_export_csv(request):
    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = 'attachment; filename="employees_export.csv"'
    writer = csv.writer(response)
    writer.writerow(
        [
            "Employee ID",
            "First Name",
            "Last Name",
            "Email",
            "Phone",
            "Gender",
            "Department",
            "Position",
            "Shift",
            "Work Type",
            "Date Joined",
        ]
    )
    for emp in Employee.objects.select_related(
        "work_info__department", "work_info__job_position", "work_info__shift", "work_info__work_type"
    ).filter(is_active=True):
        wi = getattr(emp, "work_info", None)
        writer.writerow(
            [
                emp.employee_id,
                emp.first_name,
                emp.last_name,
                emp.email,
                emp.phone,
                emp.gender,
                wi.department.name if wi and wi.department else "",
                wi.job_position.name if wi and wi.job_position else "",
                wi.shift.name if wi and wi.shift else "",
                wi.work_type.name if wi and wi.work_type else "",
                wi.date_joined if wi and wi.date_joined else "",
            ]
        )
    return response


@login_required
@role_required("ADMIN")
def employee_import_csv(request):
    if request.method == "POST" and request.FILES.get("csv_file"):
        decoded = request.FILES["csv_file"].read().decode("utf-8").splitlines()
        reader = csv.DictReader(decoded)
        created_count = 0
        for row in reader:
            emp_code = (row.get("Employee ID") or row.get("Badge ID") or "").strip()
            email = (row.get("Email") or "").strip()
            if not emp_code or not email:
                continue
            emp, created = Employee.objects.get_or_create(
                employee_id=emp_code,
                defaults={
                    "first_name": (row.get("First Name") or "").strip(),
                    "last_name": (row.get("Last Name") or "").strip(),
                    "email": email,
                    "phone": (row.get("Phone") or "").strip(),
                    "created_by": request.user,
                },
            )
            if created:
                created_count += 1
            wi, _ = EmployeeWorkInfo.objects.get_or_create(employee=emp)
            dept_name = (row.get("Department") or "").strip()
            if dept_name:
                dept, _ = Department.objects.get_or_create(
                    name=dept_name, defaults={"code": dept_name[:6].upper()}
                )
                wi.department = dept
            wi.save()
        messages.success(request, f"Imported {created_count} new employees.")
    return redirect("employees:list")


@login_required
@role_required("ADMIN")
def employee_create(request):
    if request.method == "POST":
        emp_form = EmployeeForm(request.POST, request.FILES)
        work_form = EmployeeWorkInfoForm(request.POST)
        if emp_form.is_valid() and work_form.is_valid():
            employee = emp_form.save(commit=False)
            employee.created_by = request.user
            employee.save()
            work_info = work_form.save(commit=False)
            work_info.employee = employee
            work_info.save()
            full_name = f"{employee.first_name} {employee.last_name}".strip()
            messages.success(request, f"Employee {full_name} created.")
            return redirect("employees:detail", pk=employee.pk)
    else:
        emp_form = EmployeeForm()
        work_form = EmployeeWorkInfoForm()
    return render(
        request,
        "employees/employee_form.html",
        {"emp_form": emp_form, "work_form": work_form, "title": "Add Employee"},
    )


@login_required
def employee_detail(request, pk):
    employee = get_object_or_404(Employee, pk=pk)
    work_info, _ = EmployeeWorkInfo.objects.get_or_create(employee=employee)
    bank_details = getattr(employee, "bank_details", None)
    active_tab = request.GET.get("tab", "about")

    if request.method == "POST":
        section = request.POST.get("section")
        if section == "bank":
            bank_form = EmployeeBankForm(request.POST, instance=bank_details)
            if bank_form.is_valid():
                obj = bank_form.save(commit=False)
                obj.employee = employee
                obj.save()
                messages.success(request, "Bank details updated.")
                return redirect(f"{request.path}?tab=bank")
        elif section == "document":
            doc_form = EmployeeDocumentForm(request.POST, request.FILES)
            if doc_form.is_valid():
                doc = doc_form.save(commit=False)
                doc.employee = employee
                doc.save()
                messages.success(request, "Document uploaded.")
                return redirect(f"{request.path}?tab=documents")
        elif section == "doc_status":
            doc = get_object_or_404(EmployeeDocument, pk=request.POST.get("doc_id"), employee=employee)
            doc.status = request.POST.get("status", doc.status)
            doc.remarks = request.POST.get("remarks", doc.remarks)
            doc.save()
            messages.success(request, f"Document marked as {doc.get_status_display()}.")
            return redirect(f"{request.path}?tab=documents")
        elif section == "note":
            note_form = EmployeeNoteForm(request.POST, request.FILES)
            if note_form.is_valid():
                note = note_form.save(commit=False)
                note.employee = employee
                note.author = request.user
                note.save()
                messages.success(request, "Note added.")
                return redirect(f"{request.path}?tab=notes")
        elif section == "bonus":
            bonus_form = BonusPointForm(request.POST)
            if bonus_form.is_valid():
                bp = bonus_form.save(commit=False)
                bp.employee = employee
                bp.awarded_by = request.user
                bp.save()
                messages.success(request, "Bonus points awarded.")
                return redirect(f"{request.path}?tab=bonus")

    total_points = employee.bonus_points.aggregate(total=Sum("points"))["total"] or 0

    return render(
        request,
        "employees/employee_detail.html",
        {
            "employee": employee,
            "work_info": work_info,
            "active_tab": active_tab,
            "bank_form": EmployeeBankForm(instance=bank_details),
            "doc_form": EmployeeDocumentForm(),
            "note_form": EmployeeNoteForm(),
            "bonus_form": BonusPointForm(),
            "documents": employee.documents.all(),
            "educations": employee.educations.all(),
            "work_histories": employee.work_histories.all(),
            "doc_requests": employee.document_requests.all(),
            "notes": employee.notes.all(),
            "disciplinary_records": employee.disciplinary_actions.select_related("action_type").all(),
            "bonus_records": employee.bonus_points.all(),
            "total_points": total_points,
        },
    )


@login_required
def employee_edit(request, pk):
    employee = get_object_or_404(Employee, pk=pk)
    work_info, _ = EmployeeWorkInfo.objects.get_or_create(employee=employee)
    full_name = f"{employee.first_name} {employee.last_name}".strip()
    if request.method == "POST":
        emp_form = EmployeeForm(request.POST, request.FILES, instance=employee)
        work_form = EmployeeWorkInfoForm(request.POST, instance=work_info)
        if emp_form.is_valid() and work_form.is_valid():
            emp_form.save()
            work_form.save()
            messages.success(request, "Employee profile updated.")
            return redirect("employees:detail", pk=pk)
    else:
        emp_form = EmployeeForm(instance=employee)
        work_form = EmployeeWorkInfoForm(instance=work_info)
    return render(
        request,
        "employees/employee_form.html",
        {"emp_form": emp_form, "work_form": work_form, "title": f"Edit {full_name}"},
    )


@login_required
@role_required("ADMIN", "MANAGER")
def employee_create_tabs(request):
    tabs = [
        ("personal", "Personal Information"),
        ("education", "Education Qualification"),
        ("experience", "Last Work Employment"),
        ("bank", "Bank Details"),
        ("documents", "Documents"),
        ("work", "Work & Shift"),
    ]
    tab_order = [k for k, _ in tabs]
    valid_tabs = set(tab_order)

    emp_id = request.GET.get("employee") or request.POST.get("employee_id")
    employee = None
    if emp_id:
        employee = Employee.objects.filter(pk=emp_id).first()
        if not employee:
            messages.warning(request, f"Employee #{emp_id} was not found. Starting from Personal Information.")

    session_key = f"onboarding_highlighted_{employee.pk if employee else 'new'}"
    highlighted_tabs = set(request.session.get(session_key, []))

    requested_tab = request.GET.get("tab") or request.POST.get("active_tab") or "personal"
    active_tab = requested_tab if requested_tab in valid_tabs else "personal"

    submit_action = request.POST.get("submit_action", "save")
    clicked_btn = request.POST.get("clicked_btn", "")

    if request.method == "POST" and active_tab != "personal" and not employee:
        emp_count = Employee.objects.count() + 1
        employee = Employee.objects.create(
            employee_id=f"EMP{emp_count:04d}",
            first_name="Draft",
            last_name=f"Employee {emp_count}",
            email=f"draft.employee.{emp_count}@hrms.local",
            created_by=request.user,
        )
        session_key = f"onboarding_highlighted_{employee.pk}"
        highlighted_tabs = set(request.session.get(session_key, []))

    work_info = None
    bank_obj = None
    educations = []
    work_histories = []
    documents = []

    if employee:
        work_info = getattr(employee, "work_info", None)
        bank_obj = EmployeeBankDetails.objects.filter(employee=employee).first()
        educations = list(employee.educations.all())
        work_histories = list(employee.work_histories.all())
        documents = list(employee.documents.all())

    emp_form = EmployeeForm(
        request.POST if request.method == "POST" and active_tab == "personal" else None,
        request.FILES if request.method == "POST" and active_tab == "personal" else None,
        instance=employee,
    )
    edu_form = EmployeeEducationForm(
        request.POST if request.method == "POST" and active_tab == "education" and submit_action != "continue_only" else None
    )
    exp_form = EmployeeWorkHistoryForm(
        request.POST if request.method == "POST" and active_tab == "experience" and submit_action != "continue_only" else None
    )
    bank_form = EmployeeBankForm(
        request.POST if request.method == "POST" and active_tab == "bank" else None,
        instance=bank_obj,
    )
    doc_form = EmployeeDocumentForm(
        request.POST if request.method == "POST" and active_tab == "documents" and submit_action != "continue_only" else None,
        request.FILES if request.method == "POST" and active_tab == "documents" and submit_action != "continue_only" else None,
    )
    work_form = EmployeeWorkInfoForm(
        request.POST if request.method == "POST" and active_tab == "work" else None,
        instance=work_info,
    )

    if request.method == "POST":
        if active_tab == "personal":
            if emp_form.is_valid():
                employee = emp_form.save(commit=False)
                if not employee.created_by:
                    employee.created_by = request.user
                employee.save()
                new_key = f"onboarding_highlighted_{employee.pk}"
                hl = set(request.session.get(new_key, []))
                hl.add("personal")
                request.session[new_key] = list(hl)
                full_name = f"{employee.first_name} {employee.last_name}".strip()
                messages.success(request, f"Personal information saved for {full_name}.")
                return redirect(f"{request.path}?employee={employee.pk}&tab=education")

        elif active_tab == "education" and employee:
            if submit_action == "continue_only":
                highlighted_tabs.add("education")
                request.session[session_key] = list(highlighted_tabs)
                return redirect(f"{request.path}?employee={employee.pk}&tab=experience")
            if edu_form.is_valid():
                edu = edu_form.save(commit=False)
                edu.employee = employee
                edu.save()
                if submit_action == "save_and_continue":
                    highlighted_tabs.add("education")
                    request.session[session_key] = list(highlighted_tabs)
                    messages.success(request, "Education qualification saved.")
                    return redirect(f"{request.path}?employee={employee.pk}&tab=experience")
                messages.success(request, "Education qualification saved.")
                return redirect(f"{request.path}?employee={employee.pk}&tab=education&btn=edu_saved")

        elif active_tab == "experience" and employee:
            if submit_action == "continue_only":
                highlighted_tabs.add("experience")
                request.session[session_key] = list(highlighted_tabs)
                return redirect(f"{request.path}?employee={employee.pk}&tab=bank")
            if exp_form.is_valid():
                exp = exp_form.save(commit=False)
                exp.employee = employee
                exp.save()
                if submit_action == "save_and_continue":
                    highlighted_tabs.add("experience")
                    request.session[session_key] = list(highlighted_tabs)
                    messages.success(request, "Last work employment saved.")
                    return redirect(f"{request.path}?employee={employee.pk}&tab=bank")
                messages.success(request, "Last work employment saved.")
                return redirect(f"{request.path}?employee={employee.pk}&tab=experience&btn=exp_saved")

        elif active_tab == "bank" and employee:
            if bank_form.is_valid():
                bank = bank_form.save(commit=False)
                bank.employee = employee
                bank.save()
                highlighted_tabs.add("bank")
                request.session[session_key] = list(highlighted_tabs)
                messages.success(request, "Bank details saved.")
                return redirect(f"{request.path}?employee={employee.pk}&tab=documents")

        elif active_tab == "documents" and employee:
            if submit_action == "continue_only":
                highlighted_tabs.add("documents")
                request.session[session_key] = list(highlighted_tabs)
                return redirect(f"{request.path}?employee={employee.pk}&tab=work")
            if doc_form.is_valid():
                doc = doc_form.save(commit=False)
                doc.employee = employee
                doc.save()
                if submit_action == "save_and_continue":
                    highlighted_tabs.add("documents")
                    request.session[session_key] = list(highlighted_tabs)
                    messages.success(request, "Document uploaded.")
                    return redirect(f"{request.path}?employee={employee.pk}&tab=work")
                messages.success(request, "Document uploaded.")
                return redirect(f"{request.path}?employee={employee.pk}&tab=documents&btn=doc_saved")

        elif active_tab == "work" and employee:
            if work_form.is_valid():
                winfo, _ = EmployeeWorkInfo.objects.get_or_create(employee=employee)
                form_winfo = work_form.save(commit=False)
                winfo.department = form_winfo.department
                winfo.job_position = form_winfo.job_position
                winfo.shift = form_winfo.shift
                winfo.work_type = form_winfo.work_type
                winfo.reporting_manager = form_winfo.reporting_manager
                winfo.date_joined = form_winfo.date_joined
                winfo.probation_end_date = form_winfo.probation_end_date
                winfo.work_location = form_winfo.work_location
                winfo.save()
                highlighted_tabs.add("work")
                request.session[session_key] = list(highlighted_tabs)
                full_name = f"{employee.first_name} {employee.last_name}".strip()
                messages.success(request, f"Work & shift saved for {full_name}.")
                return redirect("employees:detail", pk=employee.pk)

    tab_items = [
        {
            "key": key,
            "label": label,
            "is_active": (active_tab == key),
            "is_highlighted": (key in highlighted_tabs),
            "is_unlocked": True,
        }
        for key, label in tabs
    ]

    return render(
        request,
        "employees/employee_create_tabs.html",
        {
            "tabs": tabs,
            "tab_items": tab_items,
            "active_tab": active_tab,
            "employee": employee,
            "emp_form": emp_form,
            "edu_form": edu_form,
            "exp_form": exp_form,
            "bank_form": bank_form,
            "doc_form": doc_form,
            "work_form": work_form,
            "educations": educations,
            "work_histories": work_histories,
            "documents": documents,
            "btn_state": request.GET.get("btn") or clicked_btn or "",
        },
    )