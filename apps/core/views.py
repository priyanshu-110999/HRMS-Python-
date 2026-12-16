import json
from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.db.models import Count, Q
from django.shortcuts import redirect, render
from django.utils import timezone
from apps.attendance.models import AttendanceRecord
from apps.core.permissions import get_scoped_employees
from apps.employees.models import Department, Employee, EmployeeWorkInfo
from apps.leave.models import LeaveRequest, LeaveType
from .models import Announcement, EmployeeModuleAccess, ModuleConfig
from apps.core.module_access import MODULE_CATALOG, get_accessible_modules, get_user_role_code


@login_required
def dashboard(request):
    today = timezone.localdate()

    # Handle quick Announcement creation from '+' button
    if request.method == "POST" and request.POST.get("action") == "add_announcement":
        title = request.POST.get("title", "").strip()
        content = request.POST.get("content", "").strip()
        expires_at = request.POST.get("expires_at") or None
        if title and content:
            Announcement.objects.create(
                title=title,
                content=content,
                expires_at=expires_at,
                created_by=request.user,
            )
            messages.success(request, "Announcement posted.")
        return redirect("dashboard")

    selected_module = request.GET.get("module", "all").strip().lower()
    user_role = get_user_role_code(request.user)
    accessible_modules = get_accessible_modules(request.user, selected_module=selected_module)
    all_accessible_codes = {m["code"] for m in get_accessible_modules(request.user)}
    if request.method == "POST" and request.POST.get("action") == "toggle_module_access" and user_role == "ADMIN":
        target_emp_id = request.POST.get("employee_id")
        target_mod = request.POST.get("module_code")
        allow_flag = request.POST.get("is_allowed") == "1"
        if target_emp_id and target_mod:
            emp_obj = Employee.objects.filter(pk=target_emp_id).first()
            if emp_obj:
                EmployeeModuleAccess.objects.update_or_create(
                    employee=emp_obj,
                    module_code=target_mod,
                    defaults={"is_allowed": allow_flag},
                )
                messages.success(request, f"Updated '{target_mod}' access for {emp_obj.first_name}.")
        return redirect("dashboard")
    active_filter = request.GET.get("range", "this_month")
    enabled_codes = set(ModuleConfig.objects.filter(is_enabled=True).values_list("code", flat=True))

    # Role-scoped employees (Admin: all, Manager: team + self, Employee: self)
    scoped_employees = get_scoped_employees(request.user)
    total_employees = scoped_employees.count()
    new_this_month = scoped_employees.filter(created_at__year=today.year, created_at__month=today.month).count()
    no_shift_assigned = EmployeeWorkInfo.objects.filter(employee__in=scoped_employees, shift__isnull=True).count()

    # 1. Live Attendance KPIs
    checked_in_today = (
        AttendanceRecord.objects.filter(
            attendance_date=today, clock_in__isnull=False, employee__in=scoped_employees
        )
        .values("employee_id")
        .distinct()
        .count()
    )
    not_checked_in_today = max(total_employees - checked_in_today, 0)

    # 2. Live Leave KPI & Leave Type Breakdown Chart
    leave_qs = LeaveRequest.objects.filter(employee__in=scoped_employees)
    on_leave_today = (
        leave_qs.filter(status="APPROVED", start_date__lte=today, end_date__gte=today)
        .values("employee_id")
        .distinct()
        .count()
    )

    active_leave_types = LeaveType.objects.filter(is_active=True).order_by("name")
    leave_types_labels = []
    leave_approved_data = []
    leave_pending_data = []
    for lt in active_leave_types:
        leave_types_labels.append(lt.name)
        leave_approved_data.append(leave_qs.filter(leave_type=lt, status="APPROVED").count())
        leave_pending_data.append(leave_qs.filter(leave_type=lt, status="REQUESTED").count())

    # 3. Department Headcount Donut Chart
    dept_counts = (
        Department.objects.filter(is_active=True)
        .annotate(emp_count=Count("work_infos", filter=Q(work_infos__employee__in=scoped_employees)))
        .filter(emp_count__gt=0)
    )
    dept_labels = [d.name for d in dept_counts]
    dept_values = [d.emp_count for d in dept_counts]

    # 4. Future Modules (Recruitment & Helpdesk)
    recruitment_stages = ["Initial", "Applied", "Test", "Interview", "Rejected", "Shortlisted"]
    recruitment_datasets = []
    ticket_priorities = ["High", "Medium", "Low"]
    tickets_new = [0, 0, 0]
    tickets_in_progress = [0, 0, 0]
    tickets_on_hold = [0, 0, 0]
    overdue_tickets = []

    # 5. Right Sidebar Feeds: Announcements & Birthdays/Anniversaries
    announcements = Announcement.objects.filter(is_active=True).filter(
        Q(expires_at__isnull=True) | Q(expires_at__gte=today)
    )
    active_all = Employee.objects.filter(is_active=True)
    birthdays = active_all.filter(date_of_birth__isnull=False, date_of_birth__month=today.month)
    anniversaries = EmployeeWorkInfo.objects.select_related("employee").filter(
        employee__is_active=True,
        date_joined__month=today.month,
    )

    context = {
        "today": today,
        "selected_module": selected_module,
        "module_catalog": MODULE_CATALOG,
        "accessible_modules": accessible_modules,
        "all_accessible_codes": all_accessible_codes,
        "user_role": user_role,
        "is_admin": user_role == "ADMIN",
        "is_admin_or_manager": user_role in ("ADMIN", "MANAGER"),
        "access_employees": Employee.objects.filter(is_active=True).order_by("first_name")[:50] if user_role == "ADMIN" else [],
        "module_overrides": EmployeeModuleAccess.objects.select_related("employee").order_by("employee__first_name", "module_code") if user_role == "ADMIN" else [],
        "active_filter": active_filter,
        "enabled_codes": enabled_codes,
        # KPIs
        "total_employees": total_employees,
        "new_this_month": new_this_month,
        "checked_in_today": checked_in_today,
        "not_checked_in_today": not_checked_in_today,
        "no_shift_assigned": no_shift_assigned,
        "on_leave_today": on_leave_today,
        # Charts JSON
        "dept_labels_json": json.dumps(dept_labels),
        "dept_values_json": json.dumps(dept_values),
        "dept_total": sum(dept_values),
        "leave_types_labels_json": json.dumps(leave_types_labels),
        "leave_approved_json": json.dumps(leave_approved_data),
        "leave_pending_json": json.dumps(leave_pending_data),
        "has_leave_breakdown_data": sum(leave_approved_data + leave_pending_data) > 0,
        "recruitment_stages_json": json.dumps(recruitment_stages),
        "recruitment_datasets_json": json.dumps(recruitment_datasets),
        "ticket_priorities_json": json.dumps(ticket_priorities),
        "tickets_new_json": json.dumps(tickets_new),
        "tickets_in_progress_json": json.dumps(tickets_in_progress),
        "tickets_on_hold_json": json.dumps(tickets_on_hold),
        "has_ticket_data": sum(tickets_new + tickets_in_progress + tickets_on_hold) > 0,
        "overdue_tickets": overdue_tickets,
        # Right Sidebar
        "announcements": announcements,
        "birthdays": birthdays,
        "anniversaries": anniversaries,
    }
    return render(request, "core/dashboard.html", context)


@login_required
def change_password(request):
    if request.method == "POST":
        form = PasswordChangeForm(request.user, request.POST)
        if form.is_valid():
            user = form.save()
            update_session_auth_hash(request, user)
            messages.success(request, "Your password has been updated successfully.")
            return redirect("dashboard")
    else:
        form = PasswordChangeForm(request.user)

    for field in form.fields.values():
        field.widget.attrs["class"] = "form-control"

    return render(request, "core/change_password.html", {"form": form})
