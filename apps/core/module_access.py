from django.contrib.auth import get_user_model
from django.db import models
from django.conf import settings

MODULE_CATALOG = [
    {"code": "employees", "name": "Employees", "url_name": "employees:list", "icon": "bi-people-fill", "roles": {"ADMIN", "MANAGER"}},
    {"code": "attendance", "name": "Attendance", "url_name": "attendance:my_attendances", "icon": "bi-calendar-check-fill", "roles": {"ADMIN", "MANAGER", "EMPLOYEE"}},
    {"code": "leave", "name": "Leave", "url_name": "leave:my_requests", "icon": "bi-calendar-x-fill", "roles": {"ADMIN", "MANAGER", "EMPLOYEE"}},
    {"code": "payroll", "name": "Payroll", "url_name": "payroll:payslips", "icon": "bi-cash-stack", "roles": {"ADMIN", "EMPLOYEE"}},
    {"code": "recruitment", "name": "Recruitment", "url_name": "employees:dashboard", "icon": "bi-person-plus-fill", "roles": {"ADMIN"}},
]

def get_user_role_code(user) -> str:
    if not getattr(user, "is_authenticated", False):
        return "EMPLOYEE"
    if getattr(user, "is_superuser", False):
        return "ADMIN"
    role_attr = getattr(user, "role", None)
    if role_attr:
        return str(role_attr).upper()
    groups = set(user.groups.values_list("name", flat=True))
    if "ADMIN" in groups or "Admin" in groups:
        return "ADMIN"
    if "MANAGER" in groups or "Manager" in groups:
        return "MANAGER"
    return "EMPLOYEE"

def get_employee_for_user(user):
    if not getattr(user, "is_authenticated", False):
        return None
    profile = getattr(user, "employee_profile", None)
    if profile is not None:
        return profile
    from apps.employees.models import Employee
    return Employee.objects.filter(user=user).first()

def get_accessible_modules(user, selected_module: str = ""):
    role = get_user_role_code(user)
    emp = get_employee_for_user(user)
    overrides = {}
    if emp is not None:
        from apps.core.models import EmployeeModuleAccess
        overrides = dict(
            EmployeeModuleAccess.objects.filter(employee=emp).values_list("module_code", "is_allowed")
        )

    allowed = []
    for mod in MODULE_CATALOG:
        code = mod["code"]
        if code in overrides:
            is_unlocked = bool(overrides[code])
        else:
            is_unlocked = (role == "ADMIN") or (role in mod["roles"])
        if is_unlocked:
            item = dict(mod)
            item["unlocked_via"] = "employee_override" if code in overrides else "role"
            allowed.append(item)

    if selected_module and selected_module != "all":
        return [m for m in allowed if m["code"] == selected_module]
    return allowed

def user_has_module_access(user, module_code: str) -> bool:
    return any(m["code"] == module_code for m in get_accessible_modules(user))
