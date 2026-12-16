from django.utils import timezone
from apps.core import models as core_models
from apps.core.models import ModuleConfig
from apps.core.permissions import get_user_employee, get_user_role


def active_modules(request):
    company_model = getattr(core_models, "Company", None) or getattr(core_models, "CompanySetting", None)
    company = company_model.objects.first() if company_model else None
    _MODULE_ORDER = {"employees": 1, "attendance": 2, "leave": 3, "payroll": 4, "recruitment": 5}
    sidebar_modules = sorted(
        ModuleConfig.objects.filter(is_enabled=True),
        key=lambda m: (_MODULE_ORDER.get(m.code, 99), m.name),
    )

    user_role = "EMPLOYEE"
    current_employee = None
    is_clocked_in = False
    worked_seconds_today = 0

    if request.user.is_authenticated:
        user_role = get_user_role(request.user)
        current_employee = get_user_employee(request.user)

        try:
            from apps.attendance.models import AttendanceActivity
            from apps.employees.models import Employee

            emp = current_employee or (Employee.objects.filter(is_active=True).first() if user_role == "ADMIN" else None)
            if emp:
                now = timezone.localtime()
                today = now.date()
                activities = AttendanceActivity.objects.filter(employee=emp, attendance_date=today)
                total_secs = 0
                for act in activities:
                    if act.clock_out:
                        total_secs += int((act.clock_out - act.clock_in).total_seconds())
                    else:
                        is_clocked_in = True
                        total_secs += max(int((now - act.clock_in).total_seconds()), 0)
                worked_seconds_today = total_secs
        except Exception:
            pass

    return {
        "company": company or {"name": "My Company"},
        "sidebar_modules": sidebar_modules,
        "user_role": user_role,
        "is_admin": user_role == "ADMIN",
        "is_admin_or_manager": user_role in ("ADMIN", "MANAGER"),
        "current_employee": current_employee,
        "is_clocked_in": is_clocked_in,
        "worked_seconds_today": worked_seconds_today,
    }


global_context = active_modules




