from django.contrib import admin
from .models import Candidate, InterviewSchedule, Recruitment, RejectReason, Skill, RecruitmentSurvey, SkillZone, Stage

admin.site.register([Skill, RejectReason, Recruitment, Stage, Candidate, InterviewSchedule, SkillZone, RecruitmentSurvey])

