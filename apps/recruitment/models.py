from django.db import models
from django.utils import timezone
from apps.core.models import BaseModel
from apps.employees.models import Department, Employee


class Skill(BaseModel):
    title = models.CharField(max_length=100, unique=True)

    def __str__(self):
        return self.title


class RejectReason(BaseModel):
    title = models.CharField(max_length=120, unique=True)
    description = models.TextField(blank=True)

    def __str__(self):
        return self.title


class Recruitment(BaseModel):
    title = models.CharField(max_length=150)
    department = models.ForeignKey(Department, on_delete=models.SET_NULL, null=True, blank=True, related_name="recruitments")
    vacancy = models.PositiveIntegerField(default=1)
    start_date = models.DateField(default=timezone.localdate)
    end_date = models.DateField(null=True, blank=True)
    recruitment_managers = models.ManyToManyField(Employee, blank=True, related_name="managed_recruitments")
    description = models.TextField(blank=True)
    closed = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.title


class Stage(BaseModel):
    STAGE_TYPES = [
        ("initial", "Initial"),
        ("applied", "Applied"),
        ("test", "Test"),
        ("interview", "Interview"),
        ("shortlisted", "Shortlisted"),
        ("hired", "Hired"),
        ("cancelled", "Rejected / Cancelled"),
    ]
    recruitment = models.ForeignKey(Recruitment, on_delete=models.CASCADE, related_name="stages", null=True, blank=True)
    stage = models.CharField(max_length=100)
    stage_type = models.CharField(max_length=20, choices=STAGE_TYPES, default="initial")
    sequence = models.PositiveIntegerField(default=1)
    stage_managers = models.ManyToManyField(Employee, blank=True, related_name="managed_stages")

    class Meta:
        ordering = ["sequence", "id"]

    def __str__(self):
        return f"{self.stage} ({self.get_stage_type_display()})"


class Candidate(BaseModel):
    SOURCE_CHOICES = [
        ("application", "Direct Application"),
        ("referral", "Employee Referral"),
        ("linkedin", "LinkedIn"),
        ("naukri", "Naukri / Job Portal"),
        ("other", "Other"),
    ]
    name = models.CharField(max_length=150)
    email = models.EmailField()
    mobile = models.CharField(max_length=20, blank=True)
    recruitment = models.ForeignKey(Recruitment, on_delete=models.CASCADE, related_name="candidates")
    stage = models.ForeignKey(Stage, on_delete=models.SET_NULL, null=True, blank=True, related_name="candidates")
    resume = models.FileField(upload_to="recruitment/resumes/", null=True, blank=True)
    referral_source = models.CharField(max_length=20, choices=SOURCE_CHOICES, default="application")
    rating = models.PositiveSmallIntegerField(default=0)
    hired = models.BooleanField(default=False)
    canceled = models.BooleanField(default=False)
    reject_reason = models.ForeignKey(RejectReason, on_delete=models.SET_NULL, null=True, blank=True)
    converted_employee = models.ForeignKey(Employee, on_delete=models.SET_NULL, null=True, blank=True, related_name="candidate_origin")
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.name} - {self.recruitment.title}"


class InterviewSchedule(BaseModel):
    STATUS_CHOICES = [("SCHEDULED", "Scheduled"), ("COMPLETED", "Completed"), ("CANCELLED", "Cancelled")]
    candidate = models.ForeignKey(Candidate, on_delete=models.CASCADE, related_name="interviews")
    interviewers = models.ManyToManyField(Employee, blank=True, related_name="scheduled_interviews")
    interview_date = models.DateField()
    interview_time = models.TimeField()
    description = models.TextField(blank=True)
    status = models.CharField(max_length=15, choices=STATUS_CHOICES, default="SCHEDULED")

    class Meta:
        ordering = ["-interview_date", "-interview_time"]

    def __str__(self):
        return f"{self.candidate.name} on {self.interview_date}"


class SkillZone(BaseModel):
    title = models.CharField(max_length=120, unique=True)
    description = models.TextField(blank=True)
    candidates = models.ManyToManyField(Candidate, blank=True, related_name="skill_zones")

    def __str__(self):
        return self.title


class RecruitmentSurvey(BaseModel):
    QUESTION_TYPES = [
        ("text", "Text"),
        ("number", "Number"),
        ("percentage", "Percentage"),
        ("date", "Date"),
        ("textarea", "Textarea"),
        ("options", "Choices (Dropdown)"),
    ]
    question = models.CharField(max_length=255)
    question_type = models.CharField(max_length=20, choices=QUESTION_TYPES, default="text")
    options = models.CharField(max_length=255, blank=True, help_text="Comma-separated choices if type is Choices")
    is_mandatory = models.BooleanField(default=False)
    recruitments = models.ManyToManyField(Recruitment, blank=True, related_name="surveys")

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.question
