from functools import wraps
from django.contrib import messages
from django.shortcuts import redirect
from apps.employees.models import Employee


def get_user_employee(user):
    if not user.is_authenticated:
        return None
    emp = getattr(user, "employee_profile", None) or getattr(user, "employee", None)
    if not emp:
        emp = Employee.objects.filter(user=user, is_active=True).first()
    if not emp and getattr(user, "email", None):
        emp = Employee.objects.filter(email=user.email, is_active=True).first()
    return emp


def _get_direct_report_ids(emp):
    emp_fields = {f.name for f in Employee._meta.get_fields()}
    if "reporting_manager" in emp_fields:
        return list(
            Employee.objects.filter(reporting_manager=emp, is_active=True).values_list("id", flat=True)
        )
    wi = getattr(emp, "work_info", None)
    if wi is not None:
        wi_model = wi.__class__
        wi_fields = {f.name for f in wi_model._meta.get_fields()}
        if "reporting_manager" in wi_fields and "employee" in wi_fields:
            return list(
                wi_model.objects.filter(reporting_manager=emp, employee__is_active=True)
                .values_list("employee_id", flat=True)
            )
    return []


def get_user_role(user):
    if not user.is_authenticated:
        return "EMPLOYEE"
    if user.is_superuser:
        return "ADMIN"

    emp = get_user_employee(user)
    if emp:
        wi = getattr(emp, "work_info", None)
        if wi and getattr(wi, "job_position", None):
            jp = wi.job_position
            pos_role = (
                getattr(jp, "access_role", None)
                or getattr(jp, "role", None)
                or getattr(jp, "system_role", None)
            )
            if pos_role:
                return pos_role
            if "manager" in (getattr(jp, "name", "") or "").lower():
                return "MANAGER"
        if _get_direct_report_ids(emp):
            return "MANAGER"

    if user.is_staff or user.groups.filter(name="HR Admin").exists():
        return "ADMIN"
    return "EMPLOYEE"


def get_scoped_employees(user):
    role = get_user_role(user)
    if role == "ADMIN":
        return Employee.objects.filter(is_active=True)
    emp = get_user_employee(user)
    if not emp:
        return Employee.objects.none()
    if role == "MANAGER":
        sub_ids = _get_direct_report_ids(emp)
        sub_ids.append(emp.id)
        return Employee.objects.filter(id__in=sub_ids, is_active=True)
    return Employee.objects.filter(id=emp.id, is_active=True)


def role_required(*allowed_roles):
    def decorator(view_func):
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            if get_user_role(request.user) not in allowed_roles:
                messages.error(request, "You do not have permission to access this section.")
                return redirect("dashboard")
            return view_func(request, *args, **kwargs)
        return _wrapped
    return decorator
