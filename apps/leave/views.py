import json
from datetime import datetime
from decimal import Decimal
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from apps.core.permissions import get_scoped_employees, get_user_employee, get_user_role, role_required
from apps.employees.models import Department, Employee
from .models import (
    Holiday,
    LeaveAllocation,
    LeaveAllocationRequest,
    LeaveRequest,
    LeaveType,
    MultipleApprovalRule,
    RestrictedLeavePeriod,
)


@login_required
def leave_dashboard(request):
    today = timezone.localdate()
    role = get_user_role(request.user)
    is_mgr = role in ("ADMIN", "MANAGER")
    current_emp = get_user_employee(request.user)
    active_leave_types = LeaveType.objects.filter(is_active=True).order_by("name")

    if request.method == "POST" and request.POST.get("action") == "quick_apply_leave":
        if not current_emp:
            messages.warning(request, "No employee profile is linked to your account.")
            return redirect("leave:dashboard")
        leave_type = get_object_or_404(LeaveType, pk=request.POST.get("leave_type"))
        start = datetime.strptime(request.POST.get("start_date"), "%Y-%m-%d").date()
        end = datetime.strptime(request.POST.get("end_date"), "%Y-%m-%d").date()
        breakdown = request.POST.get("breakdown", "FULL")

        if end < start:
            messages.error(request, "End date cannot be before start date.")
            return redirect("leave:dashboard")

        days = Decimal("0.5") if (start == end and breakdown != "FULL") else Decimal((end - start).days + 1)
        LeaveRequest.objects.create(
            employee=current_emp,
            leave_type=leave_type,
            start_date=start,
            end_date=end,
            breakdown=breakdown,
            requested_days=days,
            description=request.POST.get("description", ""),
            created_by=request.user,
        )
        messages.success(request, f"Leave request ({days} day(s)) submitted.")
        return redirect("leave:dashboard")

    # Personal balances & recent leaves for the logged-in user
    my_leave_balances = []
    my_recent_leaves = []
    if current_emp:
        for lt in active_leave_types:
            LeaveAllocation.objects.get_or_create(
                employee=current_emp,
                leave_type=lt,
                year=today.year,
                defaults={"total_days": lt.default_days, "created_by": request.user},
            )
        my_leave_balances = LeaveAllocation.objects.select_related("leave_type").filter(
            employee=current_emp, year=today.year
        ).order_by("leave_type__name")
        my_recent_leaves = LeaveRequest.objects.select_related("leave_type").filter(
            employee=current_emp
        )[:6]

    context = {
        "today": today,
        "my_leave_balances": my_leave_balances,
        "my_recent_leaves": my_recent_leaves,
        "active_leave_types": active_leave_types,
        "upcoming_holidays": Holiday.objects.filter(end_date__gte=today)[:5],
    }

    if is_mgr:
        scoped_emps = get_scoped_employees(request.user)
        qs = LeaveRequest.objects.select_related("employee", "leave_type").filter(employee__in=scoped_emps)
        on_leave_today = qs.filter(status="APPROVED", start_date__lte=today, end_date__gte=today)
        pending_requests = qs.filter(status="REQUESTED")
        approved_this_month = qs.filter(status="APPROVED", start_date__year=today.year, start_date__month=today.month).count()
        type_counts = qs.filter(status="APPROVED").values("leave_type__name", "leave_type__color").annotate(total=Count("id"))

        context.update({
            "on_leave_today": on_leave_today,
            "pending_count": pending_requests.count(),
            "approved_this_month": approved_this_month,
            "leave_types_count": active_leave_types.count(),
            "pending_list": pending_requests[:8],
            "chart_labels_json": json.dumps([x["leave_type__name"] for x in type_counts]),
            "chart_values_json": json.dumps([x["total"] for x in type_counts]),
            "chart_colors_json": json.dumps([x["leave_type__color"] for x in type_counts]),
        })

    return render(request, "leave/dashboard.html", context)
@login_required
def my_leave_requests(request):
    emp = get_user_employee(request.user)
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "create" and emp:
            leave_type = get_object_or_404(LeaveType, pk=request.POST.get("leave_type"))
            start = datetime.strptime(request.POST.get("start_date"), "%Y-%m-%d").date()
            end = datetime.strptime(request.POST.get("end_date"), "%Y-%m-%d").date()
            breakdown = request.POST.get("breakdown", "FULL")
            if end < start:
                messages.error(request, "End date cannot be before start date.")
                return redirect("leave:my_requests")
            days = Decimal("0.5") if (start == end and breakdown != "FULL") else Decimal((end - start).days + 1)
            LeaveRequest.objects.create(
                employee=emp,
                leave_type=leave_type,
                start_date=start,
                end_date=end,
                breakdown=breakdown,
                requested_days=days,
                description=request.POST.get("description", ""),
                created_by=request.user,
            )
            messages.success(request, f"Leave request ({days} day(s)) submitted.")
        elif action == "CANCELED" and emp:
            lr = get_object_or_404(LeaveRequest, pk=request.POST.get("pk"), employee=emp)
            lr.status = "CANCELED"
            lr.save()
            messages.success(request, "Leave request canceled.")
        return redirect("leave:my_requests")

    qs = LeaveRequest.objects.select_related("leave_type").filter(employee=emp) if emp else LeaveRequest.objects.none()
    return render(request, "leave/my_requests.html", {
        "requests": qs,
        "leave_types": LeaveType.objects.filter(is_active=True),
    })


@login_required
@role_required("ADMIN", "MANAGER")
def leave_requests(request):
    scoped_emps = get_scoped_employees(request.user)
    status_filter = request.GET.get("status", "")

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "create":
            emp = get_object_or_404(scoped_emps, pk=request.POST.get("employee"))
            leave_type = get_object_or_404(LeaveType, pk=request.POST.get("leave_type"))
            start = datetime.strptime(request.POST.get("start_date"), "%Y-%m-%d").date()
            end = datetime.strptime(request.POST.get("end_date"), "%Y-%m-%d").date()
            breakdown = request.POST.get("breakdown", "FULL")
            if end < start:
                messages.error(request, "End date cannot be before start date.")
                return redirect("leave:requests")
            days = Decimal("0.5") if (start == end and breakdown != "FULL") else Decimal((end - start).days + 1)
            LeaveRequest.objects.create(
                employee=emp, leave_type=leave_type, start_date=start, end_date=end,
                breakdown=breakdown, requested_days=days, description=request.POST.get("description", ""),
                created_by=request.user,
            )
            messages.success(request, f"Leave request ({days} day(s)) created.")
        elif action in ("APPROVED", "REJECTED", "CANCELED"):
            lr = get_object_or_404(LeaveRequest, pk=request.POST.get("pk"), employee__in=scoped_emps)
            prev_status = lr.status
            lr.status = action
            lr.save()

            alloc, _ = LeaveAllocation.objects.get_or_create(
                employee=lr.employee, leave_type=lr.leave_type, year=lr.start_date.year,
                defaults={"total_days": lr.leave_type.default_days},
            )
            if action == "APPROVED" and prev_status != "APPROVED":
                alloc.used_days += lr.requested_days
                alloc.save()
            elif prev_status == "APPROVED" and action != "APPROVED":
                alloc.used_days = max(alloc.used_days - lr.requested_days, Decimal("0.0"))
                alloc.save()
            messages.success(request, f"Leave request marked as {lr.get_status_display()}.")
        return redirect("leave:requests")

    qs = LeaveRequest.objects.select_related("employee", "leave_type").filter(employee__in=scoped_emps)
    if status_filter:
        qs = qs.filter(status=status_filter)

    return render(request, "leave/requests.html", {
        "requests": qs,
        "status_filter": status_filter,
        "employees": scoped_emps,
        "leave_types": LeaveType.objects.filter(is_active=True),
    })


@login_required
def leave_allocation_requests(request):
    role = get_user_role(request.user)
    scoped_emps = get_scoped_employees(request.user)

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "create":
            emp = get_object_or_404(scoped_emps, pk=request.POST.get("employee")) if role in ("ADMIN", "MANAGER") else get_user_employee(request.user)
            lt = get_object_or_404(LeaveType, pk=request.POST.get("leave_type"))
            if emp:
                LeaveAllocationRequest.objects.create(
                    employee=emp,
                    leave_type=lt,
                    requested_days=Decimal(request.POST.get("requested_days") or "1.0"),
                    description=request.POST.get("description", ""),
                    created_by=request.user,
                )
                messages.success(request, "Leave allocation request submitted.")
        elif action in ("APPROVED", "REJECTED") and role in ("ADMIN", "MANAGER"):
            req = get_object_or_404(LeaveAllocationRequest, pk=request.POST.get("pk"), employee__in=scoped_emps)
            req.status = action
            req.save()
            if action == "APPROVED":
                alloc, _ = LeaveAllocation.objects.get_or_create(
                    employee=req.employee,
                    leave_type=req.leave_type,
                    year=timezone.localdate().year,
                    defaults={"total_days": req.leave_type.default_days},
                )
                alloc.total_days += req.requested_days
                alloc.save()
            messages.success(request, f"Allocation request {action.lower()}.")
        return redirect("leave:allocation_requests")

    return render(request, "leave/allocation_requests.html", {
        "requests": LeaveAllocationRequest.objects.select_related("employee", "leave_type").filter(employee__in=scoped_emps),
        "employees": scoped_emps,
        "leave_types": LeaveType.objects.filter(is_active=True),
    })


@login_required
def leave_allocations(request):
    role = get_user_role(request.user)
    scoped_emps = get_scoped_employees(request.user)
    current_year = timezone.localdate().year

    if request.method == "POST" and role in ("ADMIN", "MANAGER"):
        emp = get_object_or_404(scoped_emps, pk=request.POST.get("employee"))
        lt = get_object_or_404(LeaveType, pk=request.POST.get("leave_type"))
        days = Decimal(request.POST.get("total_days") or lt.default_days)
        year = int(request.POST.get("year") or current_year)
        LeaveAllocation.objects.update_or_create(
            employee=emp, leave_type=lt, year=year, defaults={"total_days": days, "created_by": request.user}
        )
        messages.success(request, f"Allocated {days} days of {lt.name} to {emp.full_name}.")
        return redirect("leave:allocations")

    return render(request, "leave/allocations.html", {
        "allocations": LeaveAllocation.objects.select_related("employee", "leave_type").filter(employee__in=scoped_emps).order_by("-year", "employee__first_name"),
        "employees": scoped_emps,
        "leave_types": LeaveType.objects.filter(is_active=True),
        "current_year": current_year,
    })


@login_required
def restricted_leaves(request):
    role = get_user_role(request.user)
    if request.method == "POST" and role == "ADMIN":
        action = request.POST.get("action")
        if action == "create":
            RestrictedLeavePeriod.objects.create(
                title=request.POST.get("title"),
                start_date=request.POST.get("start_date"),
                end_date=request.POST.get("end_date"),
                department_id=request.POST.get("department") or None,
                description=request.POST.get("description", ""),
                created_by=request.user,
            )
            messages.success(request, "Restricted leave period added.")
        elif action == "delete":
            get_object_or_404(RestrictedLeavePeriod, pk=request.POST.get("pk")).delete()
            messages.success(request, "Restricted leave period removed.")
        return redirect("leave:restricted")

    return render(request, "leave/restricted_leaves.html", {
        "periods": RestrictedLeavePeriod.objects.select_related("department").all(),
        "departments": Department.objects.filter(is_active=True),
    })


@login_required
def holidays(request):
    role = get_user_role(request.user)
    if request.method == "POST" and role == "ADMIN":
        action = request.POST.get("action")
        if action == "create":
            Holiday.objects.create(
                name=request.POST.get("name"),
                start_date=request.POST.get("start_date"),
                end_date=request.POST.get("end_date"),
                recurring=bool(request.POST.get("recurring")),
                created_by=request.user,
            )
            messages.success(request, "Public holiday added.")
        elif action == "delete":
            get_object_or_404(Holiday, pk=request.POST.get("pk")).delete()
            messages.success(request, "Public holiday deleted.")
        return redirect("leave:holidays")

    return render(request, "leave/holidays.html", {"holidays": Holiday.objects.all()})


@login_required
@role_required("ADMIN")
def leave_configuration(request):
    tab = request.GET.get("tab", "types")
    q = request.GET.get("q", "").strip()
    payment = request.GET.get("payment", "")

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "create_type":
            LeaveType.objects.create(
                name=request.POST.get("name"),
                code=request.POST.get("code").upper(),
                color=request.POST.get("color", "#4b5563"),
                payment_type=request.POST.get("payment_type", "PAID"),
                default_days=Decimal(request.POST.get("default_days") or "12.0"),
                require_approval=bool(request.POST.get("require_approval")),
                carry_forward=bool(request.POST.get("carry_forward")),
                encashable=bool(request.POST.get("encashable")),
                conditions=request.POST.get("conditions") or "None",
                created_by=request.user,
            )
            messages.success(request, "Leave type created.")
        elif action == "delete_type":
            get_object_or_404(LeaveType, pk=request.POST.get("pk")).delete()
            messages.success(request, "Leave type deleted.")
        elif action == "create_rule":
            MultipleApprovalRule.objects.create(
                department_id=request.POST.get("department"),
                condition_operator=request.POST.get("condition_operator", "GT"),
                condition_days=int(request.POST.get("condition_days") or 3),
                approver_1_id=request.POST.get("approver_1") or None,
                approver_2_id=request.POST.get("approver_2") or None,
                created_by=request.user,
            )
            messages.success(request, "Multiple approval rule saved.")
        elif action == "delete_rule":
            get_object_or_404(MultipleApprovalRule, pk=request.POST.get("pk")).delete()
            messages.success(request, "Approval rule deleted.")
        return redirect(f"{request.path}?tab={tab}")

    types_qs = LeaveType.objects.all()
    if q:
        types_qs = types_qs.filter(Q(name__icontains=q) | Q(code__icontains=q))
    if payment in ("PAID", "UNPAID"):
        types_qs = types_qs.filter(payment_type=payment)

    rules_qs = MultipleApprovalRule.objects.select_related("department", "approver_1", "approver_2").all()

    return render(request, "leave/configuration.html", {
        "tab": tab,
        "q": q,
        "payment": payment,
        "leave_types": types_qs,
        "types_count": LeaveType.objects.count(),
        "rules": rules_qs,
        "rules_count": rules_qs.count(),
        "departments": Department.objects.filter(is_active=True),
        "employees": Employee.objects.filter(is_active=True),
    })

