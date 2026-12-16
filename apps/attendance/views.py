import calendar
import json
from datetime import date, datetime, timedelta
from decimal import Decimal
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Avg, Count, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from apps.core.permissions import get_scoped_employees, get_user_employee, get_user_role, role_required
from apps.employees.models import Employee
from apps.leave.models import Holiday, LeaveRequest
from .models import (
    AttendanceActivity,
    AttendanceRecord,
    AttendanceRequest,
    GraceTime,
    LateComeEarlyOut,
    ValidationCondition,
)


@login_required
def clock_toggle(request):
    if request.method == "POST":
        role = get_user_role(request.user)
        emp = get_user_employee(request.user) or (Employee.objects.filter(is_active=True).first() if role == "ADMIN" else None)
        if not emp:
            messages.warning(request, "No employee profile linked to your account.")
            return redirect(request.META.get("HTTP_REFERER", "dashboard"))

        now = timezone.localtime()
        today = now.date()
        wi = getattr(emp, "work_info", None)
        shift = wi.shift if wi else None

        active_activity = AttendanceActivity.objects.filter(employee=emp, attendance_date=today, clock_out__isnull=True).first()
        record, _ = AttendanceRecord.objects.get_or_create(
            employee=emp, attendance_date=today, defaults={"shift": shift, "created_by": request.user}
        )

        if active_activity:
            active_activity.clock_out = now
            active_activity.duration_minutes = int((now - active_activity.clock_in).total_seconds() // 60)
            active_activity.save()

            record.clock_out = now
            if shift:
                shift_end = timezone.make_aware(datetime.combine(today, shift.end_time))
                if now < shift_end:
                    record.is_early_out = True
                    early_mins = int((shift_end - now).total_seconds() // 60)
                    LateComeEarlyOut.objects.get_or_create(
                        employee=emp, attendance=record, record_type="EARLY_OUT", defaults={"minutes": early_mins}
                    )
            record.recalculate_hours()
            messages.success(request, f"Clocked out at {now.strftime('%H:%M:%S')}.")
        else:
            AttendanceActivity.objects.create(employee=emp, attendance_date=today, clock_in=now, created_by=request.user)
            if not record.clock_in:
                record.clock_in = now
                if shift:
                    grace_obj = GraceTime.objects.filter(is_default=True).first()
                    grace_mins = grace_obj.allowed_time_minutes if grace_obj else shift.grace_period_minutes
                    shift_start = timezone.make_aware(datetime.combine(today, shift.start_time)) + timedelta(minutes=grace_mins)
                    if now > shift_start:
                        record.is_late = True
                        late_mins = int((now - shift_start).total_seconds() // 60)
                        LateComeEarlyOut.objects.get_or_create(
                            employee=emp, attendance=record, record_type="LATE_COME", defaults={"minutes": late_mins}
                        )
                record.save()
            messages.success(request, f"Clocked in at {now.strftime('%H:%M:%S')}.")

    return redirect(request.META.get("HTTP_REFERER", "attendance:my_attendances"))


@login_required
@role_required("ADMIN", "MANAGER")
def attendance_dashboard(request):
    today = timezone.localdate()
    scoped_emps = get_scoped_employees(request.user)
    total_employees = scoped_emps.count() or 1

    today_records = AttendanceRecord.objects.select_related("employee", "shift").filter(
        attendance_date=today, employee__in=scoped_emps
    )
    checked_in_count = today_records.filter(clock_in__isnull=False).count()
    late_today = today_records.filter(is_late=True).count()
    on_time_today = max(checked_in_count - late_today, 0)
    not_checked_in = max(scoped_emps.count() - checked_in_count, 0)
    pending_ot = AttendanceRecord.objects.filter(
        employee__in=scoped_emps, overtime_hours__gt=0, is_overtime_approved=False
    ).count()

    month_att = AttendanceRecord.objects.filter(
        employee__in=scoped_emps,
        attendance_date__year=today.year,
        attendance_date__month=today.month,
    )

    # 1. Daily Attendance Rate (%)
    days_in_month = calendar.monthrange(today.year, today.month)[1]
    day_labels = [str(d) for d in range(1, days_in_month + 1)]
    month_recs = (
        month_att.filter(clock_in__isnull=False)
        .values("attendance_date__day")
        .annotate(present=Count("employee_id", distinct=True))
    )
    present_map = {r["attendance_date__day"]: r["present"] for r in month_recs}
    day_percentages = [round((present_map.get(d, 0) / total_employees) * 100, 1) for d in range(1, days_in_month + 1)]

    # 2. Frequent Absentees
    elapsed_weekdays = sum(1 for d in range(1, today.day + 1) if date(today.year, today.month, d).weekday() < 5)
    emp_present_counts = dict(
        month_att.filter(clock_in__isnull=False).values_list("employee_id").annotate(c=Count("id"))
    )
    absentees = []
    for emp in scoped_emps:
        p = emp_present_counts.get(emp.id, 0)
        ab = max(elapsed_weekdays - p, 0)
        if ab > 0:
            absentees.append({"employee": emp, "present": p, "working": elapsed_weekdays, "absent": ab})
    absentees.sort(key=lambda x: x["absent"], reverse=True)

    # 3. Absence Percentage (Shift-wise)
    shift_emp_counts = (
        scoped_emps.values("work_info__shift__name")
        .annotate(emp_total=Count("id"))
    )
    shift_present_counts = dict(
        month_att.filter(clock_in__isnull=False)
        .values_list("employee__work_info__shift__name")
        .annotate(c=Count("id"))
    )
    shift_labels, shift_absence_pct = [], []
    for s in shift_emp_counts:
        sname = s["work_info__shift__name"] or "Unassigned"
        expected = max(s["emp_total"] * max(elapsed_weekdays, 1), 1)
        present = shift_present_counts.get(s["work_info__shift__name"], 0)
        pct = round(max((expected - present) / expected * 100, 0), 1)
        shift_labels.append(sname)
        shift_absence_pct.append(pct)

    # 4. Late Arrival & Early Departure (By Department)
    le_month = LateComeEarlyOut.objects.filter(
        employee__in=scoped_emps,
        attendance__attendance_date__year=today.year,
        attendance__attendance_date__month=today.month,
    )
    le_by_dept = (
        le_month.values("employee__work_info__department__name")
        .annotate(
            late_cnt=Count("id", filter=Q(record_type="LATE_COME")),
            early_cnt=Count("id", filter=Q(record_type="EARLY_OUT")),
        )
        .order_by("-late_cnt")
    )
    le_dept_labels = [x["employee__work_info__department__name"] or "Unassigned" for x in le_by_dept]
    le_late_vals = [x["late_cnt"] for x in le_by_dept]
    le_early_vals = [x["early_cnt"] for x in le_by_dept]

    # 5. Frequent Early Departures
    early_emp_counts = (
        le_month.filter(record_type="EARLY_OUT")
        .values("employee_id", "employee__first_name", "employee__last_name")
        .annotate(early_days=Count("id"))
        .order_by("-early_days")[:8]
    )
    frequent_early = [
        {
            "name": f"{e['employee__first_name']} {e['employee__last_name']}".strip(),
            "early_days": e["early_days"],
            "present": emp_present_counts.get(e["employee_id"], 0),
        }
        for e in early_emp_counts
    ]

    # 6. Avg Working Hours (By Department)
    avg_hrs_qs = (
        month_att.filter(worked_hours__gt=0)
        .values("employee__work_info__department__name")
        .annotate(avg_h=Avg("worked_hours"))
        .order_by("-avg_h")
    )
    avg_dept_labels = [x["employee__work_info__department__name"] or "Unassigned" for x in avg_hrs_qs]
    avg_dept_vals = [round(float(x["avg_h"]), 1) for x in avg_hrs_qs]

    # 7. Overtime by Department (Approved vs Pending)
    ot_dept_qs = (
        month_att.filter(overtime_hours__gt=0)
        .values("employee__work_info__department__name")
        .annotate(
            approved=Sum("overtime_hours", filter=Q(is_overtime_approved=True)),
            pending=Sum("overtime_hours", filter=Q(is_overtime_approved=False)),
        )
    )
    ot_dept_labels = [x["employee__work_info__department__name"] or "Unassigned" for x in ot_dept_qs]
    ot_approved_vals = [round(float(x["approved"] or 0), 1) for x in ot_dept_qs]
    ot_pending_vals = [round(float(x["pending"] or 0), 1) for x in ot_dept_qs]

    # 8. Hours Distribution (Pending validation hours by Department)
    pending_hrs_qs = (
        month_att.filter(is_validated=False, worked_hours__gt=0)
        .values("employee__work_info__department__name")
        .annotate(total_h=Sum("worked_hours"))
        .order_by("-total_h")
    )
    dist_dept_labels = [x["employee__work_info__department__name"] or "Unassigned" for x in pending_hrs_qs]
    dist_dept_vals = [round(float(x["total_h"] or 0), 1) for x in pending_hrs_qs]

    return render(request, "attendance/dashboard.html", {
        "today": today,
        "checked_in_count": checked_in_count,
        "on_time_today": on_time_today,
        "late_today": late_today,
        "not_checked_in": not_checked_in,
        "pending_ot": pending_ot,
        "day_labels_json": json.dumps(day_labels),
        "day_percentages_json": json.dumps(day_percentages),
        "absentees": absentees[:8],
        "absentees_count": len(absentees),
        "shift_labels_json": json.dumps(shift_labels),
        "shift_absence_pct_json": json.dumps(shift_absence_pct),
        "le_dept_labels_json": json.dumps(le_dept_labels),
        "le_late_vals_json": json.dumps(le_late_vals),
        "le_early_vals_json": json.dumps(le_early_vals),
        "frequent_early": frequent_early,
        "frequent_early_count": len(frequent_early),
        "avg_dept_labels_json": json.dumps(avg_dept_labels),
        "avg_dept_vals_json": json.dumps(avg_dept_vals),
        "ot_dept_labels_json": json.dumps(ot_dept_labels),
        "ot_approved_vals_json": json.dumps(ot_approved_vals),
        "ot_pending_vals_json": json.dumps(ot_pending_vals),
        "dist_dept_labels_json": json.dumps(dist_dept_labels),
        "dist_dept_vals_json": json.dumps(dist_dept_vals),
    })
@login_required
def my_attendances(request):
    emp = get_user_employee(request.user)
    records = AttendanceRecord.objects.select_related("employee", "shift").filter(employee=emp) if emp else AttendanceRecord.objects.none()
    return render(request, "attendance/my_attendances.html", {"records": records})


@login_required
@role_required("ADMIN", "MANAGER")
def attendance_list(request):
    scoped_emps = get_scoped_employees(request.user)
    tab = request.GET.get("tab", "to_validate")
    q = request.GET.get("q", "").strip()

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "create":
            emp = get_object_or_404(scoped_emps, pk=request.POST.get("employee"))
            att_date = datetime.strptime(request.POST.get("attendance_date"), "%Y-%m-%d").date()
            cin = timezone.make_aware(datetime.combine(att_date, datetime.strptime(request.POST.get("clock_in"), "%H:%M").time()))
            cout = timezone.make_aware(datetime.combine(att_date, datetime.strptime(request.POST.get("clock_out"), "%H:%M").time()))
            wi = getattr(emp, "work_info", None)
            rec, _ = AttendanceRecord.objects.update_or_create(
                employee=emp, attendance_date=att_date,
                defaults={"shift": wi.shift if wi else None, "clock_in": cin, "clock_out": cout, "created_by": request.user},
            )
            rec.recalculate_hours()
            messages.success(request, "Attendance record saved.")
        elif action == "validate":
            rec = get_object_or_404(AttendanceRecord, pk=request.POST.get("pk"), employee__in=scoped_emps)
            rec.is_validated = True
            rec.save()
            messages.success(request, f"Validated attendance for {rec.employee.full_name}.")
        elif action == "approve_ot":
            rec = get_object_or_404(AttendanceRecord, pk=request.POST.get("pk"), employee__in=scoped_emps)
            rec.is_overtime_approved = True
            rec.save()
            messages.success(request, f"Approved OT for {rec.employee.full_name}.")
        elif action == "delete":
            get_object_or_404(AttendanceRecord, pk=request.POST.get("pk"), employee__in=scoped_emps).delete()
            messages.success(request, "Attendance record deleted.")
        return redirect(f"{request.path}?tab={tab}")

    base_qs = AttendanceRecord.objects.select_related("employee", "shift").filter(employee__in=scoped_emps)
    if q:
        base_qs = base_qs.filter(Q(employee__first_name__icontains=q) | Q(employee__last_name__icontains=q) | Q(employee__badge_id__icontains=q))

    to_validate_count = base_qs.filter(is_validated=False).count()
    ot_count = base_qs.filter(overtime_hours__gt=0).count()
    validated_count = base_qs.filter(is_validated=True).count()

    if tab == "to_validate":
        records = base_qs.filter(is_validated=False)
    elif tab == "ot":
        records = base_qs.filter(overtime_hours__gt=0)
    else:
        records = base_qs.filter(is_validated=True)

    return render(request, "attendance/attendance_list.html", {
        "tab": tab,
        "q": q,
        "records": records,
        "to_validate_count": to_validate_count,
        "ot_count": ot_count,
        "validated_count": validated_count,
        "employees": scoped_emps,
    })


@login_required
def attendance_requests(request):
    role = get_user_role(request.user)
    scoped_emps = get_scoped_employees(request.user)
    tab = request.GET.get("tab", "requested")

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "create":
            emp = get_object_or_404(scoped_emps, pk=request.POST.get("employee")) if role in ("ADMIN", "MANAGER") else get_user_employee(request.user)
            if emp:
                AttendanceRequest.objects.create(
                    employee=emp,
                    attendance_date=request.POST.get("attendance_date"),
                    requested_clock_in=request.POST.get("requested_clock_in"),
                    requested_clock_out=request.POST.get("requested_clock_out"),
                    reason=request.POST.get("reason", ""),
                    created_by=request.user,
                )
                messages.success(request, "Attendance request submitted.")
        elif action in ("APPROVED", "REJECTED") and role in ("ADMIN", "MANAGER"):
            req = get_object_or_404(AttendanceRequest, pk=request.POST.get("pk"), employee__in=scoped_emps)
            req.status = action
            req.save()
            if action == "APPROVED":
                cin = timezone.make_aware(datetime.combine(req.attendance_date, req.requested_clock_in))
                cout = timezone.make_aware(datetime.combine(req.attendance_date, req.requested_clock_out))
                wi = getattr(req.employee, "work_info", None)
                rec, _ = AttendanceRecord.objects.get_or_create(
                    employee=req.employee, attendance_date=req.attendance_date, defaults={"shift": wi.shift if wi else None}
                )
                rec.clock_in = cin
                rec.clock_out = cout
                rec.is_validated = True
                rec.recalculate_hours()
            messages.success(request, f"Request {action.lower()}.")
        return redirect(f"{request.path}?tab={tab}")

    req_qs = AttendanceRequest.objects.select_related("employee").filter(employee__in=scoped_emps)
    all_qs = AttendanceRecord.objects.select_related("employee", "shift").filter(employee__in=scoped_emps)
    return render(request, "attendance/requests.html", {
        "tab": tab,
        "requests": req_qs,
        "req_count": req_qs.filter(status="PENDING").count(),
        "all_records": all_qs,
        "all_count": all_qs.count(),
        "employees": scoped_emps,
    })


@login_required
def checkin_log(request):
    role = get_user_role(request.user)
    scoped_emps = get_scoped_employees(request.user)
    q = request.GET.get("q", "").strip()

    if request.method == "POST" and role == "ADMIN":
        get_object_or_404(AttendanceActivity, pk=request.POST.get("pk")).delete()
        messages.success(request, "Activity log entry deleted.")
        return redirect("attendance:checkin_log")

    logs = AttendanceActivity.objects.select_related("employee").filter(employee__in=scoped_emps)
    if q:
        logs = logs.filter(Q(employee__first_name__icontains=q) | Q(employee__last_name__icontains=q) | Q(employee__badge_id__icontains=q))
    return render(request, "attendance/checkin_log.html", {"logs": logs, "q": q})


@login_required
def late_come_early_out(request):
    role = get_user_role(request.user)
    scoped_emps = get_scoped_employees(request.user)
    if request.method == "POST" and role == "ADMIN":
        get_object_or_404(LateComeEarlyOut, pk=request.POST.get("pk")).delete()
        messages.success(request, "Record deleted.")
        return redirect("attendance:late_early")

    records = LateComeEarlyOut.objects.select_related("employee", "attendance").filter(employee__in=scoped_emps)
    return render(request, "attendance/late_early.html", {"records": records})


@login_required
@role_required("ADMIN", "MANAGER")
def monthly_summary(request):
    today = timezone.localdate()
    scoped_emps = get_scoped_employees(request.user).select_related("work_info__department")
    q = request.GET.get("q", "").strip()
    if q:
        scoped_emps = scoped_emps.filter(Q(first_name__icontains=q) | Q(last_name__icontains=q) | Q(badge_id__icontains=q))

    days_in_month = calendar.monthrange(today.year, today.month)[1]
    week_offs = sum(1 for d in range(1, days_in_month + 1) if date(today.year, today.month, d).weekday() >= 5)
    holidays_count = Holiday.objects.filter(start_date__year=today.year, start_date__month=today.month).count()
    working_days = max(days_in_month - week_offs - holidays_count, 0)

    rows = []
    for emp in scoped_emps:
        present = AttendanceRecord.objects.filter(
            employee=emp, attendance_date__year=today.year, attendance_date__month=today.month, clock_in__isnull=False
        ).count()
        paid_leave = LeaveRequest.objects.filter(
            employee=emp, status="APPROVED", leave_type__payment_type="PAID", start_date__year=today.year, start_date__month=today.month
        ).aggregate(total=Sum("requested_days"))["total"] or Decimal("0")
        unpaid_leave = LeaveRequest.objects.filter(
            employee=emp, status="APPROVED", leave_type__payment_type="UNPAID", start_date__year=today.year, start_date__month=today.month
        ).aggregate(total=Sum("requested_days"))["total"] or Decimal("0")
        absent = max(Decimal(working_days) - Decimal(present) - paid_leave - unpaid_leave, Decimal("0"))
        rows.append({
            "employee": emp,
            "dept": emp.work_info.department.name if hasattr(emp, "work_info") and emp.work_info.department else "—",
            "present": present,
            "absent": absent,
            "paid_leave": paid_leave,
            "unpaid_leave": unpaid_leave,
            "working_days": working_days,
            "week_offs": week_offs,
            "holidays": holidays_count,
        })

    return render(request, "attendance/monthly_summary.html", {
        "rows": rows,
        "q": q,
        "period_start": date(today.year, today.month, 1),
        "period_end": date(today.year, today.month, days_in_month),
        "working_days": working_days,
    })


@login_required
@role_required("ADMIN")
def time_policies(request):
    tab = request.GET.get("tab", "grace")

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "create_grace":
            GraceTime.objects.create(
                allowed_time_minutes=int(request.POST.get("allowed_time_minutes") or 15),
                apply_clock_in=bool(request.POST.get("apply_clock_in")),
                apply_clock_out=bool(request.POST.get("apply_clock_out")),
                is_default=bool(request.POST.get("is_default")),
                created_by=request.user,
            )
            messages.success(request, "Grace time policy saved.")
        elif action == "delete_grace":
            get_object_or_404(GraceTime, pk=request.POST.get("pk")).delete()
            messages.success(request, "Grace time deleted.")
        elif action == "create_condition":
            ValidationCondition.objects.create(
                validation_at_work_hours=Decimal(request.POST.get("validation_at_work_hours") or "8.00"),
                minimum_overtime_minutes=int(request.POST.get("minimum_overtime_minutes") or 30),
                overtime_cutoff_hours=Decimal(request.POST.get("overtime_cutoff_hours") or "4.00"),
                created_by=request.user,
            )
            messages.success(request, "Validation condition saved.")
        elif action == "delete_condition":
            get_object_or_404(ValidationCondition, pk=request.POST.get("pk")).delete()
            messages.success(request, "Validation condition deleted.")
        return redirect(f"{request.path}?tab={tab}")

    return render(request, "attendance/time_policies.html", {
        "tab": tab,
        "grace_times": GraceTime.objects.all(),
        "conditions": ValidationCondition.objects.all(),
    })


@login_required
def hour_account(request):
    return redirect("attendance:monthly_summary")

