from django import forms
from .models import (
    ActionType,
    BonusPoint,
    Department,
    DisciplinaryAction,
    DocumentRequest,
    Employee,
    EmployeeBankDetails,
    EmployeeDocument,
    EmployeeEducation,
    EmployeeWorkHistory,
    EmployeeNote,
    EmployeeShift,
    EmployeeTag,
    EmployeeWorkInfo,
    JobPosition,
    Policy,
    WorkType,
)


class BootstrapFormMixin:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            if isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs.setdefault("class", "form-check-input")
            elif isinstance(field.widget, (forms.Select, forms.SelectMultiple)):
                field.widget.attrs.setdefault("class", "form-select")
            else:
                field.widget.attrs.setdefault("class", "form-control")


class EmployeeForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Employee
        fields = [
            "employee_id", "first_name", "last_name", "email", "phone",
            "date_of_birth", "gender", "avatar", "address",
            "emergency_contact_name", "emergency_contact_phone",
        ]
        widgets = {
            "date_of_birth": forms.DateInput(attrs={"type": "date"}),
            "address": forms.Textarea(attrs={"rows": 2}),
        }


class EmployeeWorkInfoForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = EmployeeWorkInfo
        fields = [
            "department", "job_position", "shift", "work_type",
            "reporting_manager", "date_joined", "probation_end_date", "work_location",
        ]
        widgets = {
            "date_joined": forms.DateInput(attrs={"type": "text"}),
            "probation_end_date": forms.DateInput(attrs={"type": "text"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if "reporting_manager" in self.fields:
            from django.db.models import Q
            mgr_keywords = Q(work_info__job_position__title__icontains="manager") | (
                Q(work_info__job_position__title__icontains="director")
                | Q(work_info__job_position__title__icontains="vp")
                | Q(work_info__job_position__title__icontains="vice president")
                | Q(work_info__job_position__title__icontains="head")
                | Q(work_info__job_position__title__icontains="ceo")
                | Q(work_info__job_position__title__icontains="cto")
                | Q(work_info__job_position__title__icontains="cfo")
                | Q(work_info__job_position__title__icontains="coo")
                | Q(user__role__iexact="ADMIN")
            )
            qs = Employee.objects.filter(is_active=True).filter(mgr_keywords).distinct()
            if qs.exists():
                self.fields["reporting_manager"].queryset = qs


class EmployeeBankForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = EmployeeBankDetails
        fields = ["bank_name", "account_number", "ifsc_code", "branch_name", "pan_number", "uan_number"]


DOCUMENT_TITLE_CHOICES = [
    ("", "Select Document"),
    ("Matriculation", "Matriculation"),
    ("Intermediate", "Intermediate"),
    ("Diploma", "Diploma"),
    ("Graduation", "Graduation"),
    ("Masters", "Masters"),
    ("Doctorate", "Doctorate"),
    ("ID Proof", "ID Proof"),
    ("Address Proof", "Address Proof"),
    ("Resume / CV", "Resume / CV"),
    ("Relieving Letter", "Relieving Letter"),
    ("Experience Letter", "Experience Letter"),
    ("Last Employment", "Last Employment"),
]


class EmployeeDocumentForm(BootstrapFormMixin, forms.ModelForm):
    title = forms.ChoiceField(choices=DOCUMENT_TITLE_CHOICES, required=True)

    class Meta:
        model = EmployeeDocument
        fields = ["title", "status", "file", "remarks"]
        widgets = {
            "remarks": forms.TextInput(attrs={"placeholder": "Enter remarks"}),
        }


class EmployeeNoteForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = EmployeeNote
        fields = ["title", "note"]
        widgets = {"note": forms.Textarea(attrs={"rows": 2})}


class BonusPointForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = BonusPoint
        fields = ["points", "reason"]


class DisciplinaryActionForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = DisciplinaryAction
        fields = ["employee", "action", "start_date", "days", "unit_in", "description"]
        widgets = {
            "start_date": forms.DateInput(attrs={"type": "date"}),
            "description": forms.Textarea(attrs={"rows": 2}),
        }


class ActionTypeForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = ActionType
        fields = ["name", "action_type", "block_option"]


class PolicyForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Policy
        fields = ["name", "body", "is_visible_to_all", "specific_departments"]
        widgets = {"body": forms.Textarea(attrs={"rows": 3})}


class DocumentRequestForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = DocumentRequest
        fields = ["title", "employees", "format", "max_size_mb", "description"]
        widgets = {"description": forms.Textarea(attrs={"rows": 2})}


class DepartmentForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Department
        fields = ["name", "code"]


class JobPositionForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = JobPosition
        fields = ["name", "department"]


class ShiftForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = EmployeeShift
        fields = ["name", "start_time", "end_time", "grace_minutes"]
        widgets = {
            "start_time": forms.TimeInput(attrs={"type": "time"}),
            "end_time": forms.TimeInput(attrs={"type": "time"}),
        }


class WorkTypeForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = WorkType
        fields = ["name"]




QUALIFICATION_CHOICES = [
    ("", "Select Qualification"),
    ("Matriculation", "Matriculation"),
    ("Intermediate", "Intermediate"),
    ("Diploma", "Diploma"),
    ("Graduation", "Graduation"),
    ("Masters", "Masters"),
    ("Doctorate", "Doctorate"),
]


class EmployeeEducationForm(BootstrapFormMixin, forms.ModelForm):
    qualification = forms.ChoiceField(choices=QUALIFICATION_CHOICES, required=True)

    class Meta:
        model = EmployeeEducation
        fields = ["qualification", "institute", "year_completed", "score"]


class EmployeeWorkHistoryForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = EmployeeWorkHistory
        fields = [
            "company_name",
            "designation",
            "start_date",
            "end_date",
            "prev_hr_name",
            "prev_hr_phone",
            "prev_manager_name",
            "prev_manager_phone",
            "reason_for_leaving",
        ]
        labels = {
            "prev_hr_name": "Previous HR Name",
            "prev_hr_phone": "Previous HR Number",
            "prev_manager_name": "Reporting Manager Name",
            "prev_manager_phone": "Reporting Manager Number",
        }
        widgets = {
            "start_date": forms.DateInput(attrs={"type": "text"}),
            "end_date": forms.DateInput(attrs={"type": "text"}),
            "reason_for_leaving": forms.TextInput(attrs={"placeholder": "Reason for leaving / notes"}),
        }
