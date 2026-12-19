"""Pydantic schemas for Phase 2 AI-Powered Skill Self-Assessments."""

from datetime import datetime
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, Field, field_validator

ALLOWED_QUESTION_COUNTS = (10, 15, 25, 30)
DEFAULT_QUESTION_COUNT = 15
MAX_SELECTED_SKILLS = 5
SELF_ASSESSMENT_EXPIRY_HOURS = 24

DifficultyLevel = Literal["Beginner", "Intermediate", "Advanced"]
DifficultyChoice = Literal["Mixed", "Beginner", "Intermediate", "Advanced"]
OptionLetter = Literal["A", "B", "C", "D"]
AssessmentStatus = Literal[
    "draft", "assigned", "in_progress", "submitted", "evaluated", "expired"
]
EvidenceType = Literal["self_assessment", "job_assigned"]


# ----------------------------------------------------------------------------
# Internal Gemini structured-output schemas (NEVER returned pre-submission!)
# ----------------------------------------------------------------------------
class GeminiMCQOption(BaseModel):
    key: OptionLetter
    text: str = Field(min_length=1, max_length=400)


class GeminiMCQItem(BaseModel):
    skill: str = Field(min_length=1, max_length=80)
    difficulty: DifficultyLevel
    question: str = Field(min_length=10, max_length=800)
    options: List[GeminiMCQOption] = Field(min_length=4, max_length=4)
    correct_option: OptionLetter
    explanation: str = Field(min_length=5, max_length=600)


class GeminiMCQBatch(BaseModel):
    questions: List[GeminiMCQItem] = Field(min_length=1, max_length=30)


# ----------------------------------------------------------------------------
# Student API request schemas
# ----------------------------------------------------------------------------
class CreateSelfAssessmentRequest(BaseModel):
    selected_skills: List[str] = Field(min_length=1, max_length=MAX_SELECTED_SKILLS)
    question_count: int = Field(default=DEFAULT_QUESTION_COUNT)
    difficulty: DifficultyChoice = Field(default="Mixed")

    @field_validator("selected_skills")
    @classmethod
    def validate_skills(cls, value: List[str]) -> List[str]:
        cleaned = [s.strip() for s in value if isinstance(s, str) and s.strip()]
        if not cleaned:
            raise ValueError("Please select at least 1 confirmed skill.")
        if len(cleaned) > MAX_SELECTED_SKILLS:
            raise ValueError(f"You can select at most {MAX_SELECTED_SKILLS} skills.")
        return cleaned

    @field_validator("question_count")
    @classmethod
    def validate_question_count(cls, value: int) -> int:
        if value not in ALLOWED_QUESTION_COUNTS:
            allowed_str = ", ".join(str(x) for x in ALLOWED_QUESTION_COUNTS)
            raise ValueError(f"Question count must be one of: {allowed_str}.")
        return value


class AnswerItem(BaseModel):
    question_id: str = Field(min_length=1, max_length=64)
    selected_option: OptionLetter

    @field_validator("selected_option", mode="before")
    @classmethod
    def normalize_letter(cls, value: object) -> object:
        return value.strip().upper() if isinstance(value, str) else value


class SaveProgressRequest(BaseModel):
    answers: List[AnswerItem] = Field(min_length=1, max_length=30)


class SubmitAssessmentRequest(BaseModel):
    answers: List[AnswerItem] = Field(min_length=1, max_length=30)


# ----------------------------------------------------------------------------
# Safe pre-submission schemas (strictly omit correct_option & explanation)
# ----------------------------------------------------------------------------
class AssessmentOptionPublic(BaseModel):
    key: OptionLetter
    text: str


class AssessmentQuestionPublic(BaseModel):
    """Sanitized question sent to the frontend BEFORE submission."""

    id: str
    order_index: int
    skill_name: str
    difficulty: DifficultyLevel
    question_text: str
    options: List[AssessmentOptionPublic]


class AssessmentSummaryItem(BaseModel):
    id: str
    title: str
    assessment_type: EvidenceType = "self_assessment"
    evidence_label: str = "Self-Assessment (not professionally verified)"
    selected_skills: List[str] = Field(default_factory=list)
    question_count: int
    difficulty: str
    status: AssessmentStatus
    answered_count: int = 0
    overall_score: Optional[float] = None
    correct_count: Optional[int] = None
    incorrect_count: Optional[int] = None
    started_at: Optional[datetime] = None
    submitted_at: Optional[datetime] = None
    expires_at: Optional[datetime] = None
    created_at: Optional[datetime] = None


class AssessmentHistoryResponse(BaseModel):
    assessments: List[AssessmentSummaryItem] = Field(default_factory=list)
    total: int = 0
    allowed_question_counts: List[int] = Field(
        default_factory=lambda: list(ALLOWED_QUESTION_COUNTS)
    )
    default_question_count: int = DEFAULT_QUESTION_COUNT
    max_selected_skills: int = MAX_SELECTED_SKILLS


class AssessmentSessionResponse(BaseModel):
    assessment: AssessmentSummaryItem
    questions: List[AssessmentQuestionPublic] = Field(default_factory=list)
    saved_answers: Dict[str, OptionLetter] = Field(default_factory=dict)


# ----------------------------------------------------------------------------
# Post-submission report schemas (revealed ONLY after submission)
# ----------------------------------------------------------------------------
class SkillPerformanceItem(BaseModel):
    skill_name: str
    normalized_key: str
    total: int
    correct: int
    incorrect: int
    percentage: float
    level: Literal["strength", "developing", "weakness"]


class RecommendationItem(BaseModel):
    skill_name: str
    priority: Literal["high", "medium", "low"]
    message: str
    suggested_action: str


class QuestionReviewItem(BaseModel):
    id: str
    order_index: int
    skill_name: str
    difficulty: DifficultyLevel
    question_text: str
    options: List[AssessmentOptionPublic]
    selected_option: OptionLetter
    correct_option: OptionLetter
    is_correct: bool
    explanation: str


class AssessmentResultResponse(BaseModel):
    assessment: AssessmentSummaryItem
    evidence_type: EvidenceType = "self_assessment"
    evidence_notice: str = (
        "This result comes from a student self-assessment for practice and skill "
        "awareness. It is NOT a professional certification or verified proficiency."
    )
    overall_score: float
    total_questions: int
    correct_count: int
    incorrect_count: int
    skill_breakdown: List[SkillPerformanceItem] = Field(default_factory=list)
    strengths: List[str] = Field(default_factory=list)
    weaknesses: List[str] = Field(default_factory=list)
    recommendations: List[RecommendationItem] = Field(default_factory=list)
    questions: List[QuestionReviewItem] = Field(default_factory=list)
    evaluator_model: str = "deterministic-mcq-scorer-v1"
    evaluated_at: Optional[datetime] = None
