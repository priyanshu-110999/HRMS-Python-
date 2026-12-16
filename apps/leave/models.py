from decimal import Decimal
from django.db import models
from django.utils import timezone
from apps.core.models import BaseModel
from apps.employees.models import Department, Employee


class LeaveType(BaseModel):
    PAYMENT_CHOICES = [("PAID", "Paid"), ("UNPAID", "Unpaid")]

    name = models.CharField(max_length=100, unique=True)
    code = models.CharField(max_length=20, unique=True)
    color = models.CharField(max_length=20, default="#e5533d")
    payment_type = models.CharField(max_length=10, choices=PAYMENT_CHOICES, default="PAID")
    default_days = models.DecimalField(max_digits=5, decimal_places=1, default=Decimal("12.0"))
    require_approval = models.BooleanField(default=True)
    carry_forward = models.BooleanField(default=False)
    encashable = models.BooleanField(default=False)
    conditions = models.CharField(max_length=200, blank=True, default="None")

    def __str__(self):
        return f"{self.name} ({self.get_payment_type_display()})"


class LeaveAllocation(BaseModel):
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="leave_allocations")
    leave_type = models.ForeignKey(LeaveType, on_delete=models.CASCADE, related_name="allocations")
    year = models.PositiveIntegerField(default=2026)
    total_days = models.DecimalField(max_digits=5, decimal_places=1, default=Decimal("0.0"))
    used_days = models.DecimalField(max_digits=5, decimal_places=1, default=Decimal("0.0"))

    class Meta:
        unique_together = ("employee", "leave_type", "year")

    @property
    def available_days(self):
        return max(self.total_days - self.used_days, Decimal("0.0"))

    def __str__(self):
        return f"{self.employee.full_name} - {self.leave_type.name}: {self.available_days} left"


class LeaveAllocationRequest(BaseModel):
    STATUS_CHOICES = [("REQUESTED", "Requested"), ("APPROVED", "Approved"), ("REJECTED", "Rejected")]

    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="allocation_requests")
    leave_type = models.ForeignKey(LeaveType, on_delete=models.CASCADE, related_name="allocation_requests")
    requested_days = models.DecimalField(max_digits=5, decimal_places=1, default=Decimal("1.0"))
    description = models.TextField(blank=True)
    status = models.CharField(max_length=15, choices=STATUS_CHOICES, default="REQUESTED")

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.employee.full_name} (+{self.requested_days} {self.leave_type.code})"


class LeaveRequest(BaseModel):
    STATUS_CHOICES = [
        ("REQUESTED", "Requested"),
        ("APPROVED", "Approved"),
        ("REJECTED", "Rejected"),
        ("CANCELED", "Canceled"),
    ]
    BREAKDOWN_CHOICES = [
        ("FULL", "Full Day"),
        ("FIRST_HALF", "First Half"),
        ("SECOND_HALF", "Second Half"),
    ]

    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="leave_requests")
    leave_type = models.ForeignKey(LeaveType, on_delete=models.PROTECT, related_name="requests")
    start_date = models.DateField()
    end_date = models.DateField()
    breakdown = models.CharField(max_length=15, choices=BREAKDOWN_CHOICES, default="FULL")
    requested_days = models.DecimalField(max_digits=5, decimal_places=1, default=Decimal("1.0"))
    description = models.TextField(blank=True)
    status = models.CharField(max_length=15, choices=STATUS_CHOICES, default="REQUESTED")
    reject_reason = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.employee.full_name} | {self.leave_type.name} ({self.start_date} to {self.end_date})"


class RestrictedLeavePeriod(BaseModel):
    title = models.CharField(max_length=120)
    start_date = models.DateField()
    end_date = models.DateField()
    department = models.ForeignKey(Department, on_delete=models.SET_NULL, null=True, blank=True)
    description = models.TextField(blank=True)

    class Meta:
        ordering = ["start_date"]

    def __str__(self):
        return f"{self.title} ({self.start_date} - {self.end_date})"


class MultipleApprovalRule(BaseModel):
    CONDITION_CHOICES = [("GT", "Days Greater Than"), ("GTE", "Days Greater Than or Equal"), ("EQ", "Days Equal To")]

    department = models.ForeignKey(Department, on_delete=models.CASCADE, related_name="approval_rules")
    condition_operator = models.CharField(max_length=5, choices=CONDITION_CHOICES, default="GT")
    condition_days = models.PositiveIntegerField(default=3)
    approver_1 = models.ForeignKey(Employee, on_delete=models.SET_NULL, null=True, blank=True, related_name="rule_level1")
    approver_2 = models.ForeignKey(Employee, on_delete=models.SET_NULL, null=True, blank=True, related_name="rule_level2")

    def __str__(self):
        return f"{self.department.name}: {self.get_condition_operator_display()} {self.condition_days}d"


class Holiday(BaseModel):
    name = models.CharField(max_length=120)
    start_date = models.DateField()
    end_date = models.DateField()
    recurring = models.BooleanField(default=False)

    class Meta:
        ordering = ["start_date"]

    def __str__(self):
        return f"{self.name} ({self.start_date})"
