from django.contrib import admin
from .models import (
    Holiday,
    LeaveAllocation,
    LeaveAllocationRequest,
    LeaveRequest,
    LeaveType,
    MultipleApprovalRule,
    RestrictedLeavePeriod,
)

admin.site.register([
    LeaveType,
    LeaveAllocation,
    LeaveAllocationRequest,
    LeaveRequest,
    RestrictedLeavePeriod,
    MultipleApprovalRule,
    Holiday,
])
