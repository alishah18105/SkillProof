"""Pydantic schemas for HR Job Management and Student Job Visibility."""

from datetime import datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.skills import JobSkillMatch

EmploymentType = Literal["Full-time", "Part-time", "Internship"]
WorkArrangement = Literal["Remote", "On-site", "Hybrid"]
ExperienceLevel = Literal["Entry / Intern", "Junior", "Mid-Level", "Senior"]
JobCreateStatus = Literal["draft", "published"]
JobStatus = Literal["draft", "published", "closed", "archived"]
TemplateStatus = Literal["none", "draft", "approved", "locked"]


def _normalize_skills(skills: List[str]) -> List[str]:
    seen = set()
    cleaned: List[str] = []
    for raw in skills:
        skill = " ".join(str(raw).split()).strip()
        if not skill:
            continue
        if len(skill) > 60:
            raise ValueError(f"Skill '{skill[:20]}...' exceeds 60 characters.")
        key = skill.lower()
        if key not in seen:
            seen.add(key)
            cleaned.append(skill)
    return cleaned


class JobCreateRequest(BaseModel):
    """Payload for creating a new job posting (hr_user_id is always server-assigned)."""

    title: str = Field(min_length=3, max_length=160)
    description: str = Field(min_length=10, max_length=5000)
    required_skills: List[str] = Field(min_length=1, max_length=30)
    optional_skills: List[str] = Field(default_factory=list, max_length=30)
    employment_type: EmploymentType
    work_arrangement: WorkArrangement
    experience_level: Optional[ExperienceLevel] = None
    location: Optional[str] = Field(default=None, max_length=160)
    working_hours: Optional[str] = Field(default=None, max_length=160)
    salary_disclosed: bool = False
    salary_details: Optional[str] = Field(default=None, max_length=200)
    assessment_required: bool = False
    assessment_duration_mins: Optional[int] = Field(default=None, ge=15, le=300)
    status: JobCreateStatus = "draft"

    @field_validator("title", "description", mode="before")
    @classmethod
    def strip_required_text(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator("location", "working_hours", "salary_details", mode="before")
    @classmethod
    def normalize_optional_text(cls, value: object) -> Optional[str]:
        if value is None:
            return None
        if isinstance(value, str):
            stripped = value.strip()
            return stripped or None
        return str(value)

    @field_validator("required_skills", "optional_skills")
    @classmethod
    def validate_skills(cls, value: List[str]) -> List[str]:
        return _normalize_skills(value)

    @model_validator(mode="after")
    def validate_business_rules(self) -> "JobCreateRequest":
        if not self.required_skills:
            raise ValueError("At least one required skill is needed.")
        if not self.salary_disclosed:
            self.salary_details = None
        if self.assessment_required:
            if self.assessment_duration_mins is None:
                raise ValueError(
                    "Assessment duration (15–300 minutes) is required when assessment is enabled."
                )
        else:
            self.assessment_duration_mins = None
        return self


class JobUpdateRequest(BaseModel):
    """Partial update payload for an existing job owned by the authenticated HR user."""

    title: Optional[str] = Field(default=None, min_length=3, max_length=160)
    description: Optional[str] = Field(default=None, min_length=10, max_length=5000)
    required_skills: Optional[List[str]] = Field(default=None, min_length=1, max_length=30)
    optional_skills: Optional[List[str]] = Field(default=None, max_length=30)
    employment_type: Optional[EmploymentType] = None
    work_arrangement: Optional[WorkArrangement] = None
    experience_level: Optional[ExperienceLevel] = None
    location: Optional[str] = Field(default=None, max_length=160)
    working_hours: Optional[str] = Field(default=None, max_length=160)
    salary_disclosed: Optional[bool] = None
    salary_details: Optional[str] = Field(default=None, max_length=200)
    assessment_required: Optional[bool] = None
    assessment_duration_mins: Optional[int] = Field(default=None, ge=15, le=300)
    status: Optional[Literal["draft", "published", "closed"]] = None

    @field_validator("title", "description", mode="before")
    @classmethod
    def strip_text(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator("location", "working_hours", "salary_details", mode="before")
    @classmethod
    def normalize_optional_text(cls, value: object) -> Optional[str]:
        if value is None:
            return None
        if isinstance(value, str):
            stripped = value.strip()
            return stripped or None
        return str(value)

    @field_validator("required_skills", "optional_skills")
    @classmethod
    def validate_skills(cls, value: Optional[List[str]]) -> Optional[List[str]]:
        if value is None:
            return None
        return _normalize_skills(value)


class JobResponse(BaseModel):
    """HR-facing job representation with real application count."""

    id: str
    hr_user_id: str
    title: str
    description: str
    required_skills: List[str] = Field(default_factory=list)
    optional_skills: List[str] = Field(default_factory=list)
    employment_type: Optional[str] = None
    work_arrangement: Optional[str] = None
    experience_level: Optional[ExperienceLevel] = None
    location: Optional[str] = None
    working_hours: Optional[str] = None
    salary_disclosed: bool = False
    salary_details: Optional[str] = None
    assessment_required: bool = False
    assessment_duration_mins: Optional[int] = None
    assessment_template_status: TemplateStatus = "none"
    assessment_question_count: int = 0
    assessment_ready: bool = True
    status: JobStatus
    applicants_count: int = 0
    assessments_count: int = 0
    can_delete: bool = True
    delete_blocked_reason: Optional[str] = None
    published_at: Optional[datetime] = None
    closed_at: Optional[datetime] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class JobListResponse(BaseModel):
    jobs: List[JobResponse]
    counts: dict


class StudentJobResponse(BaseModel):
    """Student-facing representation of a published job (hides internal HR IDs)."""

    id: str
    title: str
    description: str
    company_name: Optional[str] = None
    required_skills: List[str] = Field(default_factory=list)
    optional_skills: List[str] = Field(default_factory=list)
    employment_type: Optional[str] = None
    work_arrangement: Optional[str] = None
    experience_level: Optional[ExperienceLevel] = None
    location: Optional[str] = None
    working_hours: Optional[str] = None
    salary_disclosed: bool = False
    salary_details: Optional[str] = None
    assessment_required: bool = False
    assessment_duration_mins: Optional[int] = None
    assessment_ready: bool = True
    has_applied: bool = False
    applicant_status: Optional[str] = None
    assessment_id: Optional[str] = None
    assessment_status: Optional[str] = None
    published_at: Optional[datetime] = None
    match: Optional[JobSkillMatch] = None


class StudentJobListResponse(BaseModel):
    jobs: List[StudentJobResponse]
    has_confirmed_skills: bool = False
