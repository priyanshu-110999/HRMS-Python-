from django.contrib import admin
from .models import (
    AttendanceActivity,
    AttendanceRecord,
    AttendanceRequest,
    GraceTime,
    LateComeEarlyOut,
    ValidationCondition,
)

admin.site.register([
    AttendanceRecord,
    AttendanceActivity,
    AttendanceRequest,
    LateComeEarlyOut,
    GraceTime,
    ValidationCondition,
])
