from decimal import Decimal
from django.db import models
from django.utils import timezone
from apps.core.models import BaseModel
from apps.employees.models import Employee, EmployeeShift


class AttendanceRecord(BaseModel):
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="attendances")
    attendance_date = models.DateField(default=timezone.localdate)
    shift = models.ForeignKey(EmployeeShift, on_delete=models.SET_NULL, null=True, blank=True)
    clock_in = models.DateTimeField(null=True, blank=True)
    clock_out = models.DateTimeField(null=True, blank=True)
    worked_hours = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0.00"))
    overtime_hours = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0.00"))
    is_late = models.BooleanField(default=False)
    is_early_out = models.BooleanField(default=False)
    is_validated = models.BooleanField(default=False)
    is_overtime_approved = models.BooleanField(default=False)
    notes = models.TextField(blank=True)

    class Meta:
        unique_together = ("employee", "attendance_date")
        ordering = ["-attendance_date", "-clock_in"]

    def recalculate_hours(self):
        if self.clock_in and self.clock_out and self.clock_out > self.clock_in:
            diff = self.clock_out - self.clock_in
            hours = Decimal(diff.total_seconds() / 3600).quantize(Decimal("0.01"))
            self.worked_hours = hours
            min_hours = self.shift.minimum_work_hours if self.shift else Decimal("8.00")
            self.overtime_hours = max(hours - min_hours, Decimal("0.00"))
        self.save()

    def __str__(self):
        return f"{self.employee.full_name} - {self.attendance_date}"


class AttendanceActivity(BaseModel):
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="attendance_activities")
    attendance_date = models.DateField(default=timezone.localdate)
    clock_in = models.DateTimeField()
    clock_out = models.DateTimeField(null=True, blank=True)
    duration_minutes = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-clock_in"]


class AttendanceRequest(BaseModel):
    STATUS_CHOICES = [("PENDING", "Pending"), ("APPROVED", "Approved"), ("REJECTED", "Rejected")]
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="attendance_requests")
    attendance_date = models.DateField()
    requested_clock_in = models.TimeField()
    requested_clock_out = models.TimeField()
    reason = models.TextField()
    status = models.CharField(max_length=15, choices=STATUS_CHOICES, default="PENDING")

    class Meta:
        ordering = ["-attendance_date"]


class LateComeEarlyOut(BaseModel):
    TYPE_CHOICES = [("LATE_COME", "Late Arrival"), ("EARLY_OUT", "Early Departure")]
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="late_early_records")
    attendance = models.ForeignKey(AttendanceRecord, on_delete=models.CASCADE, related_name="late_early_flags")
    record_type = models.CharField(max_length=15, choices=TYPE_CHOICES)
    minutes = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-created_at"]


class GraceTime(BaseModel):
    allowed_time_minutes = models.PositiveIntegerField(default=15)
    apply_clock_in = models.BooleanField(default=True)
    apply_clock_out = models.BooleanField(default=False)
    is_default = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.allowed_time_minutes} mins"


class ValidationCondition(BaseModel):
    validation_at_work_hours = models.DecimalField(max_digits=4, decimal_places=2, default=Decimal("8.00"))
    minimum_overtime_minutes = models.PositiveIntegerField(default=30)
    overtime_cutoff_hours = models.DecimalField(max_digits=4, decimal_places=2, default=Decimal("4.00"))

    def __str__(self):
        return f"Min Work: {self.validation_at_work_hours}h | Min OT: {self.minimum_overtime_minutes}m"
