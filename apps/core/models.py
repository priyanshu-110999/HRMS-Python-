from django.conf import settings
from django.db import models


class BaseModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        abstract = True


class CompanySettings(models.Model):
    name = models.CharField(max_length=150, default="My Company")
    logo = models.ImageField(upload_to="company/", blank=True, null=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=20, blank=True)
    address = models.TextField(blank=True)

    @classmethod
    def get_solo(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    def __str__(self):
        return self.name


class ModuleConfig(models.Model):
    """Backend toggle switch to enable or disable any module (A through K)."""
    code = models.CharField(max_length=30, unique=True)
    name = models.CharField(max_length=100)
    icon = models.CharField(max_length=50, default="bi-grid")
    url_prefix = models.CharField(max_length=50)
    is_enabled = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["sort_order"]

    def __str__(self):
        return f"{self.name} ({'ON' if self.is_enabled else 'OFF'})"

class Announcement(BaseModel):
    title = models.CharField(max_length=200)
    content = models.TextField()
    expires_at = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.title

class EmployeeModuleAccess(models.Model):
    employee = models.ForeignKey(
        "employees.Employee",
        on_delete=models.CASCADE,
        related_name="module_access_rules",
    )
    module_code = models.CharField(max_length=40)
    is_allowed = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "cfg_employee_module_access"
        constraints = [
            models.UniqueConstraint(
                fields=["employee", "module_code"],
                name="uq_cfg_emp_module_access",
            )
        ]
