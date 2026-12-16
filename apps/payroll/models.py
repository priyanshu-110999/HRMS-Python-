from decimal import Decimal
from django.db import models
from django.utils import timezone
from apps.core.models import BaseModel
from apps.employees.models import Employee


class FilingStatus(BaseModel):
    name = models.CharField(max_length=120, unique=True)
    slabs_summary = models.CharField(max_length=60, default="7 slabs")
    standard_deduction = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("75000.00"))
    rebate_limit = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("1200000.00"))
    top_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("30.00"))
    applied_to = models.CharField(max_length=60, default="Taxable Gross Pay")
    description = models.TextField(blank=True)

    def __str__(self):
        return self.name


class Allowance(BaseModel):
    CALC_CHOICES = [("FIXED", "Fixed Amount"), ("PERCENT_BASIC", "% of Basic"), ("PERCENT_CTC", "% of Wage")]
    title = models.CharField(max_length=120)
    code = models.CharField(max_length=20, unique=True)
    is_taxable = models.BooleanField(default=True)
    calc_type = models.CharField(max_length=20, choices=CALC_CHOICES, default="FIXED")
    amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))

    def __str__(self):
        return f"{self.title} ({self.code})"


class Deduction(BaseModel):
    CALC_CHOICES = [("FIXED", "Fixed Amount"), ("PERCENT_BASIC", "% of Basic"), ("PERCENT_GROSS", "% of Gross")]
    title = models.CharField(max_length=120)
    code = models.CharField(max_length=20, unique=True)
    is_pretax = models.BooleanField(default=False)
    calc_type = models.CharField(max_length=20, choices=CALC_CHOICES, default="FIXED")
    amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    employer_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0.00"))

    def __str__(self):
        return f"{self.title} ({self.code})"


class SalaryStructure(BaseModel):
    title = models.CharField(max_length=120, unique=True)
    allowances = models.ManyToManyField(Allowance, blank=True, related_name="structures")
    deductions = models.ManyToManyField(Deduction, blank=True, related_name="structures")

    def __str__(self):
        return self.title


class Contract(BaseModel):
    WAGE_CHOICES = [("MONTHLY", "Monthly"), ("HOURLY", "Hourly"), ("DAILY", "Daily")]
    STATUS_CHOICES = [("DRAFT", "Draft"), ("ACTIVE", "Active"), ("EXPIRED", "Expired"), ("TERMINATED", "Terminated")]

    title = models.CharField(max_length=150)
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="contracts")
    start_date = models.DateField(default=timezone.localdate)
    end_date = models.DateField(null=True, blank=True)
    wage_type = models.CharField(max_length=15, choices=WAGE_CHOICES, default="MONTHLY")
    wage = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("50000.00"))
    filing_status = models.ForeignKey(FilingStatus, on_delete=models.SET_NULL, null=True, blank=True, related_name="contracts")
    salary_structure = models.ForeignKey(SalaryStructure, on_delete=models.SET_NULL, null=True, blank=True, related_name="contracts")
    status = models.CharField(max_length=15, choices=STATUS_CHOICES, default="ACTIVE")

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.title} - {self.employee.full_name}"


class PayrollBatch(BaseModel):
    STATUS_CHOICES = [("DRAFT", "Draft"), ("REVIEW", "Review Ongoing"), ("CONFIRMED", "Confirmed"), ("PAID", "Paid")]
    name = models.CharField(max_length=120)
    start_date = models.DateField()
    end_date = models.DateField()
    pay_date = models.DateField(default=timezone.localdate)
    status = models.CharField(max_length=15, choices=STATUS_CHOICES, default="DRAFT")

    class Meta:
        ordering = ["-start_date"]

    def __str__(self):
        return self.name


class Payslip(BaseModel):
    STATUS_CHOICES = [("DRAFT", "Draft"), ("REVIEW", "Review Ongoing"), ("CONFIRMED", "Confirmed"), ("PAID", "Paid")]

    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="payslips")
    batch = models.ForeignKey(PayrollBatch, on_delete=models.SET_NULL, null=True, blank=True, related_name="payslips")
    start_date = models.DateField()
    end_date = models.DateField()
    basic_pay = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    gross_pay = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    deductions = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    net_pay = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    pay_data = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=15, choices=STATUS_CHOICES, default="DRAFT")

    class Meta:
        ordering = ["-start_date", "employee__first_name"]

    def __str__(self):
        return f"{self.employee.full_name} ({self.start_date} to {self.end_date})"


class LoanAdvance(BaseModel):
    TYPE_CHOICES = [("LOAN", "Loan"), ("ADVANCE", "Salary Advance"), ("FINE", "Fine")]
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="loans")
    loan_type = models.CharField(max_length=15, choices=TYPE_CHOICES, default="LOAN")
    title = models.CharField(max_length=120)
    provided_date = models.DateField(default=timezone.localdate)
    installment_start_date = models.DateField(default=timezone.localdate)
    total_installments = models.PositiveIntegerField(default=6)
    paid_installments = models.PositiveIntegerField(default=0)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    description = models.TextField(blank=True)

    @property
    def installment_amount(self):
        return (self.amount / max(self.total_installments, 1)).quantize(Decimal("0.01"))

    @property
    def progress_pct(self):
        return int((self.paid_installments / max(self.total_installments, 1)) * 100)


class Reimbursement(BaseModel):
    TYPE_CHOICES = [
        ("REIMBURSEMENT", "Reimbursement"),
        ("LEAVE_ENCASHMENT", "Leave Encashment"),
        ("BONUS_ENCASHMENT", "Bonus Encashment"),
    ]
    STATUS_CHOICES = [("REQUESTED", "Requested"), ("APPROVED", "Approved"), ("REJECTED", "Rejected")]

    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="reimbursements")
    reimb_type = models.CharField(max_length=20, choices=TYPE_CHOICES, default="REIMBURSEMENT")
    title = models.CharField(max_length=120)
    allowance_on = models.DateField(default=timezone.localdate)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    status = models.CharField(max_length=15, choices=STATUS_CHOICES, default="REQUESTED")
    description = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]


class ArrearsRecovery(BaseModel):
    TYPE_CHOICES = [("ARREARS", "Arrears (Payable)"), ("RECOVERY", "Recovery (Deductible)")]
    STATUS_CHOICES = [("PENDING", "Pending"), ("APPROVED", "Approved"), ("REJECTED", "Rejected")]

    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="arrears_recoveries")
    entry_type = models.CharField(max_length=15, choices=TYPE_CHOICES, default="ARREARS")
    title = models.CharField(max_length=120)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    effective_month = models.DateField(default=timezone.localdate)
    status = models.CharField(max_length=15, choices=STATUS_CHOICES, default="PENDING")
    description = models.TextField(blank=True)


class PayslipAutoGeneration(BaseModel):
    company_name = models.CharField(max_length=150, default="My Company")
    period_runs = models.CharField(max_length=80, default="1st (calendar month)")
    pay_day = models.CharField(max_length=80, default="5 days after the period end")
    auto_generate = models.BooleanField(default=False)
