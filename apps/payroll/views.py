import calendar
import json
from datetime import date, datetime, timedelta
from decimal import Decimal
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from apps.attendance.models import AttendanceRecord
from apps.core.permissions import get_scoped_employees, get_user_employee, get_user_role, role_required
from apps.employees.models import Employee
from apps.leave.models import LeaveRequest
from .models import (
    Allowance,
    ArrearsRecovery,
    Contract,
    Deduction,
    FilingStatus,
    LoanAdvance,
    PayrollBatch,
    Payslip,
    PayslipAutoGeneration,
    Reimbursement,
    SalaryStructure,
)


def _compute_monthly_tax(annual_gross, filing_status):
    if not filing_status:
        return Decimal("0.00")
    taxable = max(annual_gross - filing_status.standard_deduction, Decimal("0.00"))
    if taxable <= filing_status.rebate_limit:
        return Decimal("0.00")
    # India New Regime FY 2025-26 / 2026-27 slabs
    slabs = [
        (Decimal("400000"), Decimal("0.00")),
        (Decimal("800000"), Decimal("0.05")),
        (Decimal("1200000"), Decimal("0.10")),
        (Decimal("1600000"), Decimal("0.15")),
        (Decimal("2000000"), Decimal("0.20")),
        (Decimal("2400000"), Decimal("0.25")),
    ]
    tax = Decimal("0.00")
    prev = Decimal("0.00")
    for limit, rate in slabs:
        if taxable > prev:
            tax += (min(taxable, limit) - prev) * rate
            prev = limit
    if taxable > Decimal("2400000"):
        tax += (taxable - Decimal("2400000")) * Decimal("0.30")
    # Add 4% Health & Education Cess
    tax = tax * Decimal("1.04")
    return (tax / Decimal("12")).quantize(Decimal("0.01"))


def _generate_employee_payslip(emp, start_date, end_date, batch, user):
    contract = Contract.objects.filter(employee=emp, status="ACTIVE").select_related("salary_structure", "filing_status").first()
    if not contract:
        return None

    wage = contract.wage
    basic = (wage * Decimal("0.40")).quantize(Decimal("0.01"))
    earnings = [{"title": "Basic Pay", "code": "BASIC", "amount": float(basic)}]
    gross = basic

    # Allowances from Salary Structure
    if contract.salary_structure:
        for al in contract.salary_structure.allowances.all():
            if al.code.upper() == "BASIC":
                continue
            if al.calc_type == "FIXED":
                amt = al.amount
            elif al.calc_type == "PERCENT_BASIC":
                amt = (basic * al.amount / Decimal("100")).quantize(Decimal("0.01"))
            else:
                amt = (wage * al.amount / Decimal("100")).quantize(Decimal("0.01"))
            earnings.append({"title": al.title, "code": al.code, "amount": float(amt)})
            gross += amt

    # Approved Overtime from Attendance
    ot_hours = AttendanceRecord.objects.filter(
        employee=emp, attendance_date__range=(start_date, end_date), is_overtime_approved=True
    ).aggregate(total=Sum("overtime_hours"))["total"] or Decimal("0.00")
    if ot_hours > 0:
        hourly_rate = (wage / Decimal("240")).quantize(Decimal("0.01"))
        ot_pay = (ot_hours * hourly_rate).quantize(Decimal("0.01"))
        earnings.append({"title": f"Overtime ({ot_hours}h)", "code": "OT", "amount": float(ot_pay)})
        gross += ot_pay

    # Approved Reimbursements in period
    reimbs = Reimbursement.objects.filter(employee=emp, status="APPROVED", allowance_on__range=(start_date, end_date))
    for r in reimbs:
        earnings.append({"title": r.title, "code": r.reimb_type, "amount": float(r.amount)})
        gross += r.amount

    # Deductions from Salary Structure
    ded_list = []
    total_ded = Decimal("0.00")
    if contract.salary_structure:
        for ded in contract.salary_structure.deductions.all():
            if ded.calc_type == "FIXED":
                amt = ded.amount
            elif ded.calc_type == "PERCENT_BASIC":
                amt = (basic * ded.amount / Decimal("100")).quantize(Decimal("0.01"))
            else:
                amt = (gross * ded.amount / Decimal("100")).quantize(Decimal("0.01"))
            ded_list.append({"title": ded.title, "code": ded.code, "amount": float(amt)})
            total_ded += amt

    # Unpaid Leave deduction from Leave module
    unpaid_days = LeaveRequest.objects.filter(
        employee=emp, status="APPROVED", leave_type__payment_type="UNPAID",
        start_date__lte=end_date, end_date__gte=start_date
    ).aggregate(total=Sum("requested_days"))["total"] or Decimal("0.0")
    if unpaid_days > 0:
        lop = ((wage / Decimal("30")) * unpaid_days).quantize(Decimal("0.01"))
        ded_list.append({"title": f"Unpaid Leave ({unpaid_days}d)", "code": "LOP", "amount": float(lop)})
        total_ded += lop

    # Active Loan / Advance installments
    active_loans = LoanAdvance.objects.filter(employee=emp, installment_start_date__lte=end_date)
    for ln in active_loans:
        if ln.paid_installments < ln.total_installments:
            inst = ln.installment_amount
            ded_list.append({"title": f"{ln.title} (EMI)", "code": ln.loan_type, "amount": float(inst)})
            total_ded += inst

    # Monthly TDS (Income Tax)
    monthly_tax = _compute_monthly_tax(gross * Decimal("12"), contract.filing_status)
    if monthly_tax > 0:
        ded_list.append({"title": "Income Tax (TDS)", "code": "TDS", "amount": float(monthly_tax)})
        total_ded += monthly_tax

    net_pay = max(gross - total_ded, Decimal("0.00"))
    ps, _ = Payslip.objects.update_or_create(
        employee=emp,
        start_date=start_date,
        end_date=end_date,
        defaults={
            "batch": batch,
            "basic_pay": basic,
            "gross_pay": gross,
            "deductions": total_ded,
            "net_pay": net_pay,
            "pay_data": {"earnings": earnings, "deductions": ded_list},
            "status": "DRAFT",
            "created_by": user,
        },
    )
    return ps


@login_required
@role_required("ADMIN", "MANAGER")
def payroll_dashboard(request):
    today = timezone.localdate()
    scoped_emps = get_scoped_employees(request.user)
    ps_qs = Payslip.objects.filter(employee__in=scoped_emps)

    totals = ps_qs.aggregate(net=Sum("net_pay"), gross=Sum("gross_pay"), ded=Sum("deductions"))
    net_total = totals["net"] or Decimal("0.00")
    gross_total = totals["gross"] or Decimal("0.00")
    ded_total = totals["ded"] or Decimal("0.00")

    active_loans_qs = LoanAdvance.objects.filter(employee__in=scoped_emps)
    active_loans = [l for l in active_loans_qs if l.paid_installments < l.total_installments]
    loans_total_amt = sum((l.amount for l in active_loans), Decimal("0.00"))
    pending_reimbs = Reimbursement.objects.filter(employee__in=scoped_emps, status="REQUESTED").count()

    # Pipeline counts
    pipeline = {
        "DRAFT": ps_qs.filter(status="DRAFT").count(),
        "REVIEW": ps_qs.filter(status="REVIEW").count(),
        "CONFIRMED": ps_qs.filter(status="CONFIRMED").count(),
        "PAID": ps_qs.filter(status="PAID").count(),
    }

    # Contracts ending in next 60 days
    contracts_ending = Contract.objects.select_related("employee").filter(
        employee__in=scoped_emps, status="ACTIVE",
        end_date__isnull=False, end_date__range=(today, today + timedelta(days=60))
    ).order_by("end_date")[:6]

    # Cost by Department
    dept_cost = (
        ps_qs.values("employee__work_info__department__name")
        .annotate(total_net=Sum("net_pay"))
        .order_by("-total_net")
    )
    dept_labels = [d["employee__work_info__department__name"] or "Unassigned" for d in dept_cost]
    dept_vals = [float(d["total_net"] or 0) for d in dept_cost]

    # 6-month trend
    trend_labels, trend_gross, trend_ded, trend_net = [], [], [], []
    for i in range(5, -1, -1):
        m_date = (today.replace(day=1) - timedelta(days=i * 28)).replace(day=1)
        m_qs = ps_qs.filter(start_date__year=m_date.year, start_date__month=m_date.month)
        m_agg = m_qs.aggregate(g=Sum("gross_pay"), d=Sum("deductions"), n=Sum("net_pay"))
        trend_labels.append(m_date.strftime("%b %Y"))
        trend_gross.append(float(m_agg["g"] or 0))
        trend_ded.append(float(m_agg["d"] or 0))
        trend_net.append(float(m_agg["n"] or 0))

    return render(request, "payroll/dashboard.html", {
        "today": today,
        "net_total": net_total,
        "gross_total": gross_total,
        "ded_total": ded_total,
        "payslip_count": ps_qs.count(),
        "active_loans": active_loans[:6],
        "active_loans_count": len(active_loans),
        "loans_total_amt": loans_total_amt,
        "pending_reimbs": pending_reimbs,
        "pipeline": pipeline,
        "contracts_ending": contracts_ending,
        "dept_labels_json": json.dumps(dept_labels),
        "dept_vals_json": json.dumps(dept_vals),
        "trend_labels_json": json.dumps(trend_labels),
        "trend_gross_json": json.dumps(trend_gross),
        "trend_ded_json": json.dumps(trend_ded),
        "trend_net_json": json.dumps(trend_net),
    })


@login_required
def payslips(request):
    role = get_user_role(request.user)
    scoped_emps = get_scoped_employees(request.user)
    tab = request.GET.get("tab", "payslips")
    q = request.GET.get("q", "").strip()

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "generate" and role == "ADMIN":
            start = datetime.strptime(request.POST.get("start_date"), "%Y-%m-%d").date()
            end = datetime.strptime(request.POST.get("end_date"), "%Y-%m-%d").date()
            batch_name = request.POST.get("batch_name") or f"{start.strftime('%b %Y')} Payroll"
            batch = PayrollBatch.objects.create(name=batch_name, start_date=start, end_date=end, pay_date=end, created_by=request.user)
            count = 0
            for emp in scoped_emps:
                if _generate_employee_payslip(emp, start, end, batch, request.user):
                    count += 1
            messages.success(request, f"Generated {count} payslip(s) in batch '{batch_name}'.")
        elif action == "update_status" and role == "ADMIN":
            ps = get_object_or_404(Payslip, pk=request.POST.get("pk"))
            ps.status = request.POST.get("status", "PAID")
            ps.save()
            messages.success(request, f"Payslip marked as {ps.get_status_display()}.")
        elif action == "delete" and role == "ADMIN":
            get_object_or_404(Payslip, pk=request.POST.get("pk")).delete()
            messages.success(request, "Payslip deleted.")
        return redirect(f"{request.path}?tab={tab}")

    ps_qs = Payslip.objects.select_related("employee", "batch").filter(employee__in=scoped_emps)
    if q:
        ps_qs = ps_qs.filter(Q(employee__first_name__icontains=q) | Q(employee__last_name__icontains=q) | Q(employee__badge_id__icontains=q))

    batches = PayrollBatch.objects.annotate(
        people=Count("payslips"),
        total_gross=Sum("payslips__gross_pay"),
        total_ded=Sum("payslips__deductions"),
        total_net=Sum("payslips__net_pay"),
    )
    today = timezone.localdate()
    default_start = today.replace(day=1).strftime("%Y-%m-%d")
    default_end = date(today.year, today.month, calendar.monthrange(today.year, today.month)[1]).strftime("%Y-%m-%d")

    return render(request, "payroll/payslips.html", {
        "tab": tab,
        "q": q,
        "payslips": ps_qs,
        "payslips_count": ps_qs.count(),
        "batches": batches,
        "batches_count": batches.count(),
        "default_start": default_start,
        "default_end": default_end,
    })


@login_required
def payslip_detail(request, pk):
    scoped_emps = get_scoped_employees(request.user)
    ps = get_object_or_404(Payslip.objects.select_related("employee", "batch"), pk=pk, employee__in=scoped_emps)
    return render(request, "payroll/payslip_detail.html", {"ps": ps})


@login_required
def loans_advances(request):
    role = get_user_role(request.user)
    scoped_emps = get_scoped_employees(request.user)
    tab = request.GET.get("tab", "LOAN")

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "create":
            emp = get_object_or_404(scoped_emps, pk=request.POST.get("employee")) if role in ("ADMIN", "MANAGER") else get_user_employee(request.user)
            if emp:
                LoanAdvance.objects.create(
                    employee=emp,
                    loan_type=request.POST.get("loan_type", tab),
                    title=request.POST.get("title"),
                    provided_date=request.POST.get("provided_date"),
                    installment_start_date=request.POST.get("installment_start_date"),
                    total_installments=int(request.POST.get("total_installments") or 6),
                    amount=Decimal(request.POST.get("amount") or "0"),
                    description=request.POST.get("description", ""),
                    created_by=request.user,
                )
                messages.success(request, "Record created.")
        elif action == "delete" and role == "ADMIN":
            get_object_or_404(LoanAdvance, pk=request.POST.get("pk")).delete()
            messages.success(request, "Record deleted.")
        return redirect(f"{request.path}?tab={tab}")

    base = LoanAdvance.objects.select_related("employee").filter(employee__in=scoped_emps)
    return render(request, "payroll/loans.html", {
        "tab": tab,
        "records": base.filter(loan_type=tab),
        "loan_count": base.filter(loan_type="LOAN").count(),
        "advance_count": base.filter(loan_type="ADVANCE").count(),
        "fine_count": base.filter(loan_type="FINE").count(),
        "employees": scoped_emps,
    })


@login_required
def reimbursements(request):
    role = get_user_role(request.user)
    scoped_emps = get_scoped_employees(request.user)
    tab = request.GET.get("tab", "REIMBURSEMENT")

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "create":
            emp = get_object_or_404(scoped_emps, pk=request.POST.get("employee")) if role in ("ADMIN", "MANAGER") else get_user_employee(request.user)
            if emp:
                Reimbursement.objects.create(
                    employee=emp,
                    reimb_type=request.POST.get("reimb_type", tab),
                    title=request.POST.get("title"),
                    allowance_on=request.POST.get("allowance_on"),
                    amount=Decimal(request.POST.get("amount") or "0"),
                    description=request.POST.get("description", ""),
                    created_by=request.user,
                )
                messages.success(request, "Request submitted.")
        elif action in ("APPROVED", "REJECTED") and role in ("ADMIN", "MANAGER"):
            r = get_object_or_404(Reimbursement, pk=request.POST.get("pk"), employee__in=scoped_emps)
            r.status = action
            r.save()
            messages.success(request, f"Request {action.lower()}.")
        elif action == "delete" and role == "ADMIN":
            get_object_or_404(Reimbursement, pk=request.POST.get("pk")).delete()
            messages.success(request, "Request deleted.")
        return redirect(f"{request.path}?tab={tab}")

    base = Reimbursement.objects.select_related("employee").filter(employee__in=scoped_emps)
    return render(request, "payroll/reimbursements.html", {
        "tab": tab,
        "records": base.filter(reimb_type=tab),
        "reimb_count": base.filter(reimb_type="REIMBURSEMENT").count(),
        "leave_enc_count": base.filter(reimb_type="LEAVE_ENCASHMENT").count(),
        "bonus_enc_count": base.filter(reimb_type="BONUS_ENCASHMENT").count(),
        "employees": scoped_emps,
    })


@login_required
@role_required("ADMIN", "MANAGER")
def contracts(request):
    role = get_user_role(request.user)
    scoped_emps = get_scoped_employees(request.user)

    if request.method == "POST" and role == "ADMIN":
        action = request.POST.get("action")
        if action == "create":
            emp = get_object_or_404(Employee, pk=request.POST.get("employee"))
            Contract.objects.create(
                title=request.POST.get("title") or f"{emp.full_name} - Standard",
                employee=emp,
                start_date=request.POST.get("start_date"),
                end_date=request.POST.get("end_date") or None,
                wage_type=request.POST.get("wage_type", "MONTHLY"),
                wage=Decimal(request.POST.get("wage") or "50000"),
                filing_status_id=request.POST.get("filing_status") or None,
                salary_structure_id=request.POST.get("salary_structure") or None,
                status=request.POST.get("status", "ACTIVE"),
                created_by=request.user,
            )
            messages.success(request, "Contract saved.")
        elif action == "delete":
            get_object_or_404(Contract, pk=request.POST.get("pk")).delete()
            messages.success(request, "Contract deleted.")
        return redirect("payroll:contracts")

    return render(request, "payroll/contracts.html", {
        "contracts": Contract.objects.select_related("employee", "filing_status", "salary_structure").filter(employee__in=scoped_emps),
        "employees": scoped_emps,
        "filing_statuses": FilingStatus.objects.all(),
        "structures": SalaryStructure.objects.all(),
    })


@login_required
@role_required("ADMIN")
def income_tax(request):
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "create":
            FilingStatus.objects.create(
                name=request.POST.get("name"),
                slabs_summary=request.POST.get("slabs_summary", "7 slabs"),
                standard_deduction=Decimal(request.POST.get("standard_deduction") or "75000"),
                rebate_limit=Decimal(request.POST.get("rebate_limit") or "1200000"),
                top_rate=Decimal(request.POST.get("top_rate") or "30"),
                description=request.POST.get("description", ""),
                created_by=request.user,
            )
            messages.success(request, "Filing status created.")
        elif action == "delete":
            get_object_or_404(FilingStatus, pk=request.POST.get("pk")).delete()
            messages.success(request, "Filing status deleted.")
        return redirect("payroll:income_tax")

    statuses = FilingStatus.objects.annotate(contract_count=Count("contracts"))
    no_filing_contracts = Contract.objects.filter(status="ACTIVE", filing_status__isnull=True).count()
    return render(request, "payroll/income_tax.html", {
        "statuses": statuses,
        "total_contracts_covered": Contract.objects.filter(status="ACTIVE", filing_status__isnull=False).count(),
        "no_filing_contracts": no_filing_contracts,
    })


@login_required
@role_required("ADMIN", "MANAGER")
def component_report(request):
    tab = request.GET.get("tab", "allowances")
    ps_qs = Payslip.objects.filter(employee__in=get_scoped_employees(request.user))

    comp_map = {}
    key = "earnings" if tab == "allowances" else "deductions"
    for ps in ps_qs:
        for item in ps.pay_data.get(key, []):
            code = item.get("code", "OTHER")
            if code not in comp_map:
                comp_map[code] = {"title": item.get("title", code), "code": code, "emp_ids": set(), "payslips": 0, "total": Decimal("0.00")}
            comp_map[code]["emp_ids"].add(ps.employee_id)
            comp_map[code]["payslips"] += 1
            comp_map[code]["total"] += Decimal(str(item.get("amount", 0)))

    rows = []
    grand_total = Decimal("0.00")
    for c in comp_map.values():
        avg = (c["total"] / max(c["payslips"], 1)).quantize(Decimal("0.01"))
        grand_total += c["total"]
        rows.append({"title": c["title"], "code": c["code"], "employees": len(c["emp_ids"]), "payslips": c["payslips"], "average": avg, "total": c["total"]})

    return render(request, "payroll/component_report.html", {
        "tab": tab,
        "rows": rows,
        "grand_total": grand_total,
        "payslip_count": ps_qs.count(),
    })


@login_required
@role_required("ADMIN")
def payroll_configuration(request):
    tab = request.GET.get("tab", "structures")

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "create_structure":
            s = SalaryStructure.objects.create(title=request.POST.get("title"), created_by=request.user)
            s.allowances.set(request.POST.getlist("allowances"))
            s.deductions.set(request.POST.getlist("deductions"))
            messages.success(request, "Salary structure created.")
        elif action == "delete_structure":
            get_object_or_404(SalaryStructure, pk=request.POST.get("pk")).delete()
        elif action == "create_allowance":
            Allowance.objects.create(
                title=request.POST.get("title"), code=request.POST.get("code").upper(),
                is_taxable=bool(request.POST.get("is_taxable")), calc_type=request.POST.get("calc_type", "FIXED"),
                amount=Decimal(request.POST.get("amount") or "0"), created_by=request.user,
            )
            messages.success(request, "Allowance created.")
        elif action == "delete_allowance":
            get_object_or_404(Allowance, pk=request.POST.get("pk")).delete()
        elif action == "create_deduction":
            Deduction.objects.create(
                title=request.POST.get("title"), code=request.POST.get("code").upper(),
                is_pretax=bool(request.POST.get("is_pretax")), calc_type=request.POST.get("calc_type", "FIXED"),
                amount=Decimal(request.POST.get("amount") or "0"), created_by=request.user,
            )
            messages.success(request, "Deduction created.")
        elif action == "delete_deduction":
            get_object_or_404(Deduction, pk=request.POST.get("pk")).delete()
        elif action == "create_arrear":
            ArrearsRecovery.objects.create(
                employee_id=request.POST.get("employee"), entry_type=request.POST.get("entry_type", "ARREARS"),
                title=request.POST.get("title"), amount=Decimal(request.POST.get("amount") or "0"),
                effective_month=request.POST.get("effective_month"), created_by=request.user,
            )
            messages.success(request, "Arrears/Recovery entry saved.")
        elif action == "create_autogen":
            PayslipAutoGeneration.objects.create(
                company_name=request.POST.get("company_name", "My Company"),
                period_runs=request.POST.get("period_runs", "1st (calendar month)"),
                pay_day=request.POST.get("pay_day", "5 days after the period end"),
                auto_generate=bool(request.POST.get("auto_generate")),
                created_by=request.user,
            )
            messages.success(request, "Auto generation setting saved.")
        return redirect(f"{request.path}?tab={tab}")

    system_defaults = [
        ("Loan", "LOAN", "Earning", "Taxable", "What an employee is paid when a loan is granted."),
        ("Salary advance", "SALARY_ADVANCE", "Earning", "Taxable", "What an employee is paid when salary is advanced."),
        ("Reimbursement", "REIMBURSEMENT", "Earning", "Taxable", "An approved expense paid back to an employee."),
        ("Arrears", "ARREARS", "Earning", "Not Taxable", "Back pay owed to an employee, paid in a chosen month."),
        ("Leave encashment", "LEAVE_ENCASHMENT", "Earning", "Taxable", "Unused leave days paid out."),
        ("Bonus point encashment", "BONUS_ENCASHMENT", "Earning", "Taxable", "Bonus points paid out."),
        ("Loan repayment", "LOAN_REPAYMENT", "Pre-Tax Deduction", "Pre-Tax", "Each instalment taken back from an employee's pay."),
        ("Salary advance repayment", "ADVANCE_REPAYMENT", "Pre-Tax Deduction", "Pre-Tax", "Each instalment of an advance taken back from pay."),
        ("Fine", "FINE", "Pre-Tax Deduction", "Pre-Tax", "A penalty charged to an employee, taken in instalments."),
        ("Attendance penalty", "ATTENDANCE_PENALTY", "Pre-Tax Deduction", "Pre-Tax", "A late-come, early-out or leave penalty."),
        ("Recovery", "RECOVERY", "Pre-Tax Deduction", "Pre-Tax", "Excess pay taken back from an employee, in instalments."),
    ]

    return render(request, "payroll/configuration.html", {
        "tab": tab,
        "structures": SalaryStructure.objects.prefetch_related("allowances", "deductions").all(),
        "allowances": Allowance.objects.all(),
        "deductions": Deduction.objects.all(),
        "system_defaults": system_defaults,
        "arrears": ArrearsRecovery.objects.select_related("employee").all(),
        "autogens": PayslipAutoGeneration.objects.all(),
        "employees": Employee.objects.filter(is_active=True),
    })
