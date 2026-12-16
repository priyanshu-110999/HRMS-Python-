from django.conf import settings
from django.db import models
from django.db.models import F, Q


class MasterBaseModel(models.Model):
    name = models.CharField(max_length=120, unique=True, default="")
    code = models.CharField(max_length=40, unique=True, null=True, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


# --- Organization & Employee Masters ---

class Department(MasterBaseModel):
    class Meta:
        db_table = "master_departments"
        ordering = ["name"]


class JobPosition(MasterBaseModel):
    department = models.ForeignKey(
        Department,
        on_delete=models.PROTECT,
        related_name="job_positions",
    )
    hierarchy_level = models.PositiveSmallIntegerField(default=1)
    is_manager_eligible = models.BooleanField(default=False)

    class Meta:
        db_table = "master_job_positions"
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(
                condition=Q(hierarchy_level__gte=1) & Q(hierarchy_level__lte=10),
                name="chk_master_pos_hierarchy_range",
            )
        ]


class EmployeeShift(MasterBaseModel):
    start_time = models.TimeField()
    end_time = models.TimeField()
    grace_minutes = models.PositiveSmallIntegerField(default=15)

    class Meta:
        db_table = "master_employee_shifts"
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(
                condition=Q(grace_minutes__lte=120),
                name="chk_master_shift_grace_max",
            )
        ]


class WorkType(MasterBaseModel):
    class Meta:
        db_table = "master_work_types"
        ordering = ["name"]


class EmployeeType(MasterBaseModel):
    class Meta:
        db_table = "master_employee_types"
        ordering = ["name"]


class QualificationLevel(MasterBaseModel):
    class Meta:
        db_table = "master_qualification_levels"
        ordering = ["name"]


class DocumentType(MasterBaseModel):
    is_mandatory = models.BooleanField(default=False)

    class Meta:
        db_table = "master_document_types"
        ordering = ["name"]


# --- Leave & Payroll Masters ---

class LeaveType(MasterBaseModel):
    is_paid = models.BooleanField(default=True)
    annual_quota = models.DecimalField(max_digits=5, decimal_places=1, default=0)
    allow_carry_forward = models.BooleanField(default=False)

    class Meta:
        db_table = "master_leave_types"
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(
                condition=Q(annual_quota__gte=0),
                name="chk_master_leave_quota_non_neg",
            )
        ]


class SalaryComponent(MasterBaseModel):
    class ComponentType(models.TextChoices):
        EARNING = "earning", "Earning"
        DEDUCTION = "deduction", "Deduction"

    class CalculationMode(models.TextChoices):
        FIXED = "fixed", "Fixed Amount"
        PCT_BASIC = "pct_basic", "Percentage of Basic"
        PCT_GROSS = "pct_gross", "Percentage of Gross"

    component_type = models.CharField(
        max_length=16,
        choices=ComponentType.choices,
        default=ComponentType.EARNING,
    )
    calculation_mode = models.CharField(
        max_length=16,
        choices=CalculationMode.choices,
        default=CalculationMode.FIXED,
    )
    default_value = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    is_taxable = models.BooleanField(default=True)

    class Meta:
        db_table = "master_salary_components"
        ordering = ["component_type", "name"]
        constraints = [
            models.CheckConstraint(
                condition=Q(default_value__gte=0),
                name="chk_master_sal_comp_non_neg",
            )
        ]


# --- Dynamic Custom Field Metadata (Frontend-Driven) ---

class EmployeeTag(MasterBaseModel):
    color = models.CharField(max_length=20, blank=True, default="#a62328")

    class Meta:
        db_table = "master_employee_tags"
        ordering = ["name"]


class CustomFieldDefinition(models.Model):
    class FieldType(models.TextChoices):
        TEXT = "text", "Text"
        NUMBER = "number", "Number"
        DATE = "date", "Date"
        BOOLEAN = "boolean", "Boolean"
        SELECT = "select", "Select"

    module = models.CharField(max_length=50, default="employee")
    key = models.SlugField(max_length=80, default="")
    label = models.CharField(max_length=120)
    field_type = models.CharField(
        max_length=20,
        choices=FieldType.choices,
        default=FieldType.TEXT,
    )
    options = models.JSONField(default=list, blank=True)
    is_required = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "cfg_custom_field_definitions"
        ordering = ["label"]
        constraints = [
            models.UniqueConstraint(
                fields=["module", "key"],
                name="uq_cfg_custom_field_module_key",
            )
        ]


class ActionType(MasterBaseModel):
    class ActionKind(models.TextChoices):
        WARNING = "warning", "Warning"
        SUSPENSION = "suspension", "Suspension"
        TERMINATION = "termination", "Termination"

    action_type = models.CharField(
        max_length=30,
        choices=ActionKind.choices,
        blank=True,
        default=ActionKind.WARNING,
    )
    block_option = models.BooleanField(default=False)
    severity = models.CharField(max_length=30, blank=True, default="warning")

    class Meta:
        db_table = "master_action_types"
        ordering = ["name"]


class Employee(models.Model):
    class Gender(models.TextChoices):
        MALE = "M", "Male"
        FEMALE = "F", "Female"
        OTHER = "O", "Other"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="employee_profile",
    )
    employee_id = models.CharField(max_length=40, unique=True)
    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100, blank=True, default="")
    email = models.EmailField(unique=True)
    phone = models.CharField(max_length=25, blank=True, default="")
    gender = models.CharField(max_length=1, choices=Gender.choices, blank=True, default="")
    date_of_birth = models.DateField(null=True, blank=True)
    address = models.TextField(blank=True, default="")
    emergency_contact_name = models.CharField(max_length=120, blank=True, default="")
    emergency_contact_phone = models.CharField(max_length=25, blank=True, default="")
    avatar = models.ImageField(upload_to="employees/avatars/", null=True, blank=True)
    custom_data = models.JSONField(default=dict, blank=True)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_employees",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "emp_employees"
        ordering = ["employee_id", "id"]
        indexes = [
            models.Index(fields=["is_active", "employee_id"], name="idx_emp_active_emp_id"),
            models.Index(fields=["first_name", "last_name"], name="idx_emp_full_name"),
        ]


class EmployeeWorkInfo(models.Model):
    employee = models.OneToOneField(
        Employee,
        on_delete=models.CASCADE,
        related_name="work_info",
    )
    department = models.ForeignKey(
        Department,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="work_infos",
    )
    job_position = models.ForeignKey(
        JobPosition,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="work_infos",
    )
    shift = models.ForeignKey(
        EmployeeShift,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="work_infos",
    )
    work_type = models.ForeignKey(
        WorkType,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="work_infos",
    )
    employee_type = models.ForeignKey(
        EmployeeType,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="work_infos",
    )
    reporting_manager = models.ForeignKey(
        Employee,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="direct_reports",
    )
    date_joined = models.DateField(null=True, blank=True)
    probation_end_date = models.DateField(null=True, blank=True)
    work_location = models.CharField(max_length=150, blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "emp_work_info"
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(probation_end_date__isnull=True)
                    | Q(date_joined__isnull=True)
                    | Q(probation_end_date__gte=F("date_joined"))
                ),
                name="chk_emp_wi_probation_range",
            )
        ]


class EmployeeEducation(models.Model):
    employee = models.ForeignKey(
        Employee,
        on_delete=models.CASCADE,
        related_name="educations",
    )
    qualification = models.ForeignKey(
        QualificationLevel,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="employee_educations",
    )
    institute = models.CharField(max_length=200)
    year_completed = models.CharField(max_length=20, blank=True, default="")
    score = models.CharField(max_length=40, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "emp_educations"
        ordering = ["-id"]


class EmployeeWorkHistory(models.Model):
    employee = models.ForeignKey(
        Employee,
        on_delete=models.CASCADE,
        related_name="work_histories",
    )
    company_name = models.CharField(max_length=200)
    designation = models.CharField(max_length=150)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    reason_for_leaving = models.TextField(blank=True, default="")
    prev_hr_name = models.CharField(max_length=120, blank=True, default="")
    prev_hr_phone = models.CharField(max_length=25, blank=True, default="")
    prev_manager_name = models.CharField(max_length=120, blank=True, default="")
    prev_manager_phone = models.CharField(max_length=25, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "emp_work_histories"
        ordering = ["-id"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(end_date__isnull=True)
                    | Q(start_date__isnull=True)
                    | Q(end_date__gte=F("start_date"))
                ),
                name="chk_emp_wh_date_range",
            )
        ]


class EmployeeBankDetails(models.Model):
    employee = models.OneToOneField(
        Employee,
        on_delete=models.CASCADE,
        related_name="bank_details",
    )
    bank_name = models.CharField(max_length=150)
    account_number = models.CharField(max_length=50)
    ifsc_code = models.CharField(max_length=20, blank=True, default="")
    branch_name = models.CharField(max_length=150, blank=True, default="")
    pan_number = models.CharField(max_length=20, blank=True, default="")
    uan_number = models.CharField(max_length=25, blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "emp_bank_details"


class EmployeeDocument(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    employee = models.ForeignKey(
        Employee,
        on_delete=models.CASCADE,
        related_name="documents",
    )
    document_type = models.ForeignKey(
        DocumentType,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="employee_documents",
    )
    title = models.CharField(max_length=150)
    file = models.FileField(upload_to="employees/documents/")
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )
    remarks = models.TextField(blank=True, default="")
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "emp_documents"
        ordering = ["-uploaded_at"]


class BonusPoint(models.Model):
    employee = models.ForeignKey(
        "Employee",
        on_delete=models.CASCADE,
        related_name="bonus_points",
    )
    points = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    reason = models.CharField(max_length=255, blank=True, default="")
    awarded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="awarded_bonus_points",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "emp_bonus_points"
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(points__gte=0),
                name="chk_emp_bonus_points_non_neg",
            )
        ]


class DisciplinaryAction(models.Model):
    class UnitIn(models.TextChoices):
        DAYS = "days", "Days"
        HOURS = "hours", "Hours"

    employee = models.ForeignKey(
        "Employee",
        on_delete=models.CASCADE,
        related_name="disciplinary_actions",
    )
    action_type = models.ForeignKey(
        "ActionType",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="disciplinary_actions",
    )
    action = models.CharField(max_length=150, blank=True, default="")
    title = models.CharField(max_length=150, blank=True, default="")
    description = models.TextField(blank=True, default="")
    action_date = models.DateField(null=True, blank=True)
    start_date = models.DateField(null=True, blank=True)
    days = models.PositiveIntegerField(null=True, blank=True)
    unit_in = models.CharField(
        max_length=16,
        choices=UnitIn.choices,
        blank=True,
        default=UnitIn.DAYS,
    )
    attachment = models.FileField(upload_to="employees/disciplinary/", null=True, blank=True)
    issued_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="issued_disciplinary_actions",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "emp_disciplinary_actions"
        ordering = ["-created_at"]


class DocumentRequest(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    class AllowedFormat(models.TextChoices):
        ANY = "any", "Any Format"
        PDF = "pdf", "PDF"
        IMAGE = "image", "Image (JPG/PNG)"
        DOCX = "docx", "Word (DOCX)"

    employee = models.ForeignKey(
        "Employee",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="document_requests",
    )
    employees = models.ManyToManyField(
        "Employee",
        blank=True,
        related_name="targeted_document_requests",
    )
    document_type = models.ForeignKey(
        "DocumentType",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="document_requests",
    )
    title = models.CharField(max_length=150)
    format = models.CharField(
        max_length=20,
        choices=AllowedFormat.choices,
        blank=True,
        default=AllowedFormat.ANY,
    )
    max_size_mb = models.PositiveIntegerField(default=10)
    description = models.TextField(blank=True, default="")
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_document_requests",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "emp_document_requests"
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(max_size_mb__gt=0) & Q(max_size_mb__lte=100),
                name="chk_emp_doc_req_max_size_mb",
            )
        ]


class EmployeeNote(models.Model):
    employee = models.ForeignKey(
        "Employee",
        on_delete=models.CASCADE,
        related_name="notes",
    )
    title = models.CharField(max_length=150, blank=True, default="")
    note = models.TextField()
    is_private = models.BooleanField(default=False)
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="employee_notes",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "emp_notes"
        ordering = ["-created_at"]


class Policy(MasterBaseModel):
    body = models.TextField(blank=True, default="")
    description = models.TextField(blank=True, default="")
    is_visible_to_all = models.BooleanField(default=True)
    department = models.ForeignKey(
        Department,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="policies",
    )
    specific_departments = models.ManyToManyField(
        Department,
        blank=True,
        related_name="targeted_policies",
    )
    effective_from = models.DateField(null=True, blank=True)

    class Meta:
        db_table = "master_policies"
        ordering = ["name"]


class FAQCategory(MasterBaseModel):
    description = models.TextField(blank=True, default="")

    class Meta:
        db_table = "master_faq_categories"
        ordering = ["name"]


class FAQItem(models.Model):
    category = models.ForeignKey(
        FAQCategory,
        on_delete=models.PROTECT,
        related_name="items",
    )
    question = models.CharField(max_length=255)
    answer = models.TextField()
    is_active = models.BooleanField(default=True)
    sort_order = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "cfg_faq_items"
        ordering = ["sort_order", "id"]


class PenaltyRecord(models.Model):
    class Status(models.TextChoices):
        OPEN = "open", "Open"
        RESOLVED = "resolved", "Resolved"
        WAIVED = "waived", "Waived"

    employee = models.ForeignKey(
        "Employee",
        on_delete=models.CASCADE,
        related_name="penalty_records",
    )
    action_type = models.ForeignKey(
        "ActionType",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="penalty_records",
    )
    title = models.CharField(max_length=150)
    amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    reason = models.TextField(blank=True, default="")
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.OPEN,
    )
    penalty_date = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "emp_penalty_records"
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gte=0),
                name="chk_emp_penalty_amount_non_neg",
            )
        ]


class ShiftSchedule(models.Model):
    employee = models.ForeignKey(
        "Employee",
        on_delete=models.CASCADE,
        related_name="shift_schedules",
    )
    shift = models.ForeignKey(
        "EmployeeShift",
        on_delete=models.PROTECT,
        related_name="schedules",
    )
    schedule_date = models.DateField()
    is_working_day = models.BooleanField(default=True)

    class Meta:
        db_table = "emp_shift_schedules"
        ordering = ["-schedule_date", "employee_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["employee", "schedule_date"],
                name="uq_emp_shift_sched_emp_date",
            )
        ]


class RotatingShift(MasterBaseModel):
    description = models.TextField(blank=True, default="")

    class Meta:
        db_table = "master_rotating_shifts"
        ordering = ["name"]


class RotatingShiftAssign(models.Model):
    employee = models.ForeignKey(
        "Employee",
        on_delete=models.CASCADE,
        related_name="rotating_shift_assignments",
    )
    rotating_shift = models.ForeignKey(
        RotatingShift,
        on_delete=models.PROTECT,
        related_name="assignments",
    )
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "emp_rotating_shift_assigns"
        ordering = ["-start_date"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(end_date__isnull=True)
                    | Q(end_date__gte=F("start_date"))
                ),
                name="chk_emp_rot_shift_date_range",
            )
        ]


class RotatingWorkType(MasterBaseModel):
    description = models.TextField(blank=True, default="")

    class Meta:
        db_table = "master_rotating_work_types"
        ordering = ["name"]


class RotatingWorkTypeAssign(models.Model):
    employee = models.ForeignKey(
        "Employee",
        on_delete=models.CASCADE,
        related_name="rotating_work_type_assignments",
    )
    rotating_work_type = models.ForeignKey(
        RotatingWorkType,
        on_delete=models.PROTECT,
        related_name="assignments",
    )
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "emp_rotating_work_type_assigns"
        ordering = ["-start_date"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(end_date__isnull=True)
                    | Q(end_date__gte=F("start_date"))
                ),
                name="chk_emp_rot_work_type_date_range",
            )
        ]


class ShiftRequest(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    employee = models.ForeignKey(
        "Employee",
        on_delete=models.CASCADE,
        related_name="shift_requests",
    )
    requested_shift = models.ForeignKey(
        "EmployeeShift",
        on_delete=models.PROTECT,
        related_name="shift_requests",
    )
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    reason = models.TextField(blank=True, default="")
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.PENDING,
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_shift_requests",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "emp_shift_requests"
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(end_date__isnull=True)
                    | Q(end_date__gte=F("start_date"))
                ),
                name="chk_emp_shift_req_date_range",
            )
        ]


class WorkTypeRequest(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    employee = models.ForeignKey(
        "Employee",
        on_delete=models.CASCADE,
        related_name="work_type_requests",
    )
    requested_work_type = models.ForeignKey(
        "WorkType",
        on_delete=models.PROTECT,
        related_name="work_type_requests",
    )
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    reason = models.TextField(blank=True, default="")
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.PENDING,
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_work_type_requests",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "emp_work_type_requests"
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(end_date__isnull=True)
                    | Q(end_date__gte=F("start_date"))
                ),
                name="chk_emp_work_type_req_date_range",
            )
        ]


class AttendanceLog(models.Model):
    class Status(models.TextChoices):
        PRESENT = "present", "Present"
        ABSENT = "absent", "Absent"
        HALF_DAY = "half_day", "Half Day"
        ON_LEAVE = "on_leave", "On Leave"

    employee = models.ForeignKey(
        Employee,
        on_delete=models.CASCADE,
        related_name="attendance_logs",
    )
    shift = models.ForeignKey(
        EmployeeShift,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="attendance_logs",
    )
    attendance_date = models.DateField()
    check_in = models.DateTimeField(null=True, blank=True)
    check_out = models.DateTimeField(null=True, blank=True)
    worked_hours = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.PRESENT,
    )

    class Meta:
        db_table = "att_logs"
        ordering = ["-attendance_date", "employee_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["employee", "attendance_date"],
                name="uq_att_log_emp_date",
            ),
            models.CheckConstraint(
                condition=Q(worked_hours__gte=0) & Q(worked_hours__lte=24),
                name="chk_att_worked_hours_range",
            ),
        ]


class LeaveRequest(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        CANCELLED = "cancelled", "Cancelled"

    employee = models.ForeignKey(
        Employee,
        on_delete=models.CASCADE,
        related_name="emp_module_leave_requests",
    )
    leave_type = models.ForeignKey(
        LeaveType,
        on_delete=models.PROTECT,
        related_name="emp_module_leave_requests",
    )
    start_date = models.DateField()
    end_date = models.DateField()
    total_days = models.DecimalField(max_digits=5, decimal_places=1)
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.PENDING,
    )
    reason = models.TextField(blank=True, default="")
    approved_by = models.ForeignKey(
        Employee,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="emp_module_approved_leave_requests",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "lev_requests"
        ordering = ["-start_date"]
        constraints = [
            models.CheckConstraint(
                condition=Q(end_date__gte=F("start_date")),
                name="chk_lev_req_date_range",
            ),
            models.CheckConstraint(
                condition=Q(total_days__gt=0),
                name="chk_lev_req_days_positive",
            ),
        ]


class EmployeeSalaryLine(models.Model):
    employee = models.ForeignKey(
        Employee,
        on_delete=models.CASCADE,
        related_name="salary_lines",
    )
    component = models.ForeignKey(
        SalaryComponent,
        on_delete=models.PROTECT,
        related_name="employee_salary_lines",
    )
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    effective_from = models.DateField()
    effective_to = models.DateField(null=True, blank=True)

    class Meta:
        db_table = "pay_employee_salary_lines"
        ordering = ["-effective_from"]
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gte=0),
                name="chk_pay_sal_line_amount_non_neg",
            ),
            models.CheckConstraint(
                condition=(
                    Q(effective_to__isnull=True)
                    | Q(effective_to__gte=F("effective_from"))
                ),
                name="chk_pay_sal_line_effective_range",
            ),
        ]
