"""Pydantic schemas for CV Extraction, Student Skills, and Job Matching."""

from datetime import datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, Field, field_validator

from app.services.skill_normalizer import CANONICAL_CATEGORIES

SkillSource = Literal["cv_extracted", "manually_added", "student_confirmed"]


class GeminiExtractedSkill(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    category: str = Field(min_length=1, max_length=60)
    evidence: str = Field(default="", max_length=300)


class EducationItem(BaseModel):
    institution: str = ""
    degree: str = ""
    field: str = ""
    year: str = ""


class ProjectItem(BaseModel):
    name: str = ""
    description: str = ""
    technologies: List[str] = Field(default_factory=list)


class ExperienceItem(BaseModel):
    role: str = ""
    organization: str = ""
    duration: str = ""
    summary: str = ""


class GeminiCVAnalysis(BaseModel):
    """Strict structured output schema validated on Gemini responses."""

    skills: List[GeminiExtractedSkill] = Field(default_factory=list)
    education: List[EducationItem] = Field(default_factory=list)
    projects: List[ProjectItem] = Field(default_factory=list)
    certifications: List[str] = Field(default_factory=list)
    experience: List[ExperienceItem] = Field(default_factory=list)


class StudentSkillItem(BaseModel):
    id: str
    name: str
    normalized_key: str
    category: str
    source: SkillSource
    evidence: Optional[str] = None
    is_confirmed: bool = False
    confirmed_at: Optional[datetime] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class CVExtractionRecord(BaseModel):
    id: str
    cv_storage_path: str
    cv_filename: Optional[str] = None
    status: Literal["succeeded", "failed"]
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    model_used: Optional[str] = None
    extracted_payload: GeminiCVAnalysis = Field(default_factory=GeminiCVAnalysis)
    raw_char_count: int = 0
    extracted_at: Optional[datetime] = None


class StudentSkillUpsertItem(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    category: str = Field(min_length=1, max_length=60)
    source: Literal["cv_extracted", "manually_added", "student_confirmed"] = "manually_added"
    evidence: Optional[str] = Field(default=None, max_length=300)

    @field_validator("name", "category", mode="before")
    @classmethod
    def strip_text(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class ConfirmSkillsRequest(BaseModel):
    """Final skill list explicitly reviewed and confirmed by the student."""

    skills: List[StudentSkillUpsertItem] = Field(default_factory=list, max_length=100)


class StudentSkillsResponse(BaseModel):
    categories: List[str] = Field(default_factory=lambda: list(CANONICAL_CATEGORIES))
    skills: List[StudentSkillItem] = Field(default_factory=list)
    confirmed_skills: List[StudentSkillItem] = Field(default_factory=list)
    unconfirmed_skills: List[StudentSkillItem] = Field(default_factory=list)
    has_confirmed_skills: bool = False
    latest_extraction: Optional[CVExtractionRecord] = None


class CVAnalyzeResponse(BaseModel):
    extraction: CVExtractionRecord
    skills: List[StudentSkillItem]
    message: str


class JobSkillMatch(BaseModel):
    match_percentage: Optional[int] = None
    matched_skills: List[str] = Field(default_factory=list)
    missing_skills: List[str] = Field(default_factory=list)
    optional_skills: List[str] = Field(default_factory=list)
    matched_optional_skills: List[str] = Field(default_factory=list)
    has_required_skills: bool = True
