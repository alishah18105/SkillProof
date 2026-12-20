"""Pydantic schemas for Phase 3 HR Job-Based AI Assessments & Applicant Evaluation."""

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field, field_validator

from app.schemas.assessment import AnswerItem, AssessmentOptionPublic, DifficultyLevel

OptionKey = Literal["A", "B", "C", "D"]

JOB_ASSESSMENT_QUESTION_COUNT = 30
JOB_ASSESSMENT_DURATION_MINS = 15
JOB_ASSESSMENT_TOTAL_MARKS = 30

TemplateSource = Literal["ai_generated", "ai_replaced", "manual"]
TemplateStatusValue = Literal["draft", "approved", "locked"]
ResultBand = Literal["PASS", "BORDERLINE", "FAIL"]
IntegrityEventType = Literal[
    "tab_hidden",
    "window_blur",
    "fullscreen_exit",
    "fullscreen_entered",
]
AssessmentState = Literal["pending", "completed"]
HRRecruitmentStatus = Literal[
    "applied",
    "under_review",
    "review_completed",
    "shortlisted",
    "interview_scheduled",
    "interview_completed",
    "offer_extended",
    "hired",
    "rejected",
    "withdrawn",
    "application_closed",
]
ApplicantSortBy = Literal["applied_desc", "score_desc", "score_asc", "name_asc"]


# ---------------------------------------------------------------------------
# HR Template Review, Editing & Approval
# ---------------------------------------------------------------------------


class TemplateOptionItem(BaseModel):
    key: OptionKey
    text: str = Field(min_length=1, max_length=400)

    @field_validator("text", mode="before")
    @classmethod
    def strip_text(cls, value: object) -> object:
        return " ".join(str(value).split()).strip() if isinstance(value, str) else value


class TemplateQuestionInput(BaseModel):
    """Single MCQ submitted by HR when saving template edits or adding questions."""

    skill_name: str = Field(min_length=1, max_length=80)
    difficulty: DifficultyLevel = "Intermediate"
    question_text: str = Field(min_length=10, max_length=1200)
    options: List[TemplateOptionItem] = Field(min_length=4, max_length=4)
    correct_option: OptionKey
    explanation: str = Field(default="", max_length=1000)
    source: TemplateSource = "manual"

    @field_validator("skill_name", "question_text", "explanation", mode="before")
    @classmethod
    def strip_fields(cls, value: object) -> object:
        return str(value).strip() if isinstance(value, str) else value


class TemplateQuestionResponse(BaseModel):
    id: str
    order_index: int
    skill_name: str
    normalized_skill_key: str
    difficulty: DifficultyLevel
    question_text: str
    options: List[TemplateOptionItem]
    correct_option: OptionKey
    explanation: str = ""
    source: TemplateSource = "ai_generated"


class TemplateQuestionsReplaceRequest(BaseModel):
    questions: List[TemplateQuestionInput] = Field(min_length=1, max_length=30)


class ReplaceSingleQuestionAIRequest(BaseModel):
    order_index: int = Field(ge=0, le=29)
    skill_name: Optional[str] = Field(default=None, max_length=80)
    difficulty: Optional[DifficultyLevel] = None
    guidance: Optional[str] = Field(default=None, max_length=300)


class JobTemplateResponse(BaseModel):
    id: str
    job_id: str
    job_title: str
    required_skills: List[str]
    experience_level: Optional[str] = None
    status: TemplateStatusValue
    question_count: int = JOB_ASSESSMENT_QUESTION_COUNT
    duration_mins: int = JOB_ASSESSMENT_DURATION_MINS
    total_marks: int = JOB_ASSESSMENT_TOTAL_MARKS
    pass_threshold: float = 70.0
    borderline_threshold: float = 50.0
    model_used: Optional[str] = None
    approved_at: Optional[datetime] = None
    approved_by: Optional[str] = None
    questions: List[TemplateQuestionResponse] = Field(default_factory=list)
    validation_errors: List[str] = Field(default_factory=list)
    can_approve: bool = False
    is_editable: bool = True
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


# ---------------------------------------------------------------------------
# Student Application, Instructions, Timed Attempt & Non-Leaking Result
# ---------------------------------------------------------------------------


class ApplyForJobRequest(BaseModel):
    use_saved_cv: bool = True


class ApplyForJobResponse(BaseModel):
    applicant_id: str
    job_id: str
    status: str
    assessment_required: bool
    assessment_id: Optional[str] = None
    message: str


class JobAssessmentInstructionsResponse(BaseModel):
    job_id: str
    job_title: str
    company_name: Optional[str] = None
    experience_level: Optional[str] = None
    question_count: int = JOB_ASSESSMENT_QUESTION_COUNT
    duration_mins: int = JOB_ASSESSMENT_DURATION_MINS
    total_marks: int = JOB_ASSESSMENT_TOTAL_MARKS
    pass_threshold: float = 70.0
    borderline_threshold: float = 50.0
    applicant_id: Optional[str] = None
    applicant_status: Optional[str] = None
    assessment_id: Optional[str] = None
    assessment_status: Optional[str] = None
    assessment_ready: bool = False
    already_started: bool = False
    can_start: bool = False
    result_available: bool = False
    rules: List[str] = Field(default_factory=list)


class JobAssessmentQuestionPublic(BaseModel):
    """Strictly hides correct_option and explanation from students."""

    id: str
    order_index: int
    skill_name: str
    difficulty: DifficultyLevel
    question_text: str
    options: List[AssessmentOptionPublic]


class JobAssessmentSessionResponse(BaseModel):
    assessment_id: str
    job_id: str
    job_title: str
    company_name: Optional[str] = None
    status: str
    question_count: int = JOB_ASSESSMENT_QUESTION_COUNT
    duration_mins: int = JOB_ASSESSMENT_DURATION_MINS
    total_marks: int = JOB_ASSESSMENT_TOTAL_MARKS
    started_at: Optional[datetime] = None
    expires_at: Optional[datetime] = None
    server_now: datetime
    remaining_seconds: int = 0
    already_started: bool = False
    questions: List[JobAssessmentQuestionPublic] = Field(default_factory=list)
    saved_answers: Dict[str, OptionKey] = Field(default_factory=dict)


class JobAssessmentProgressRequest(BaseModel):
    answers: List[AnswerItem] = Field(min_length=1, max_length=30)


class JobAssessmentSubmitRequest(BaseModel):
    answers: List[AnswerItem] = Field(default_factory=list, max_length=30)


class JobAssessmentStudentResultResponse(BaseModel):
    """Student-facing job assessment result.

    SECURITY: Never includes correct answers, explanations, or question-level reviews.
    """

    assessment_id: str
    job_id: str
    job_title: str
    company_name: Optional[str] = None
    marks_obtained: int
    total_marks: int
    overall_score: float
    result_band: ResultBand
    auto_submitted: bool = False
    submitted_at: Optional[datetime] = None
    message: str


class IntegrityEventRequest(BaseModel):
    event_type: IntegrityEventType
    metadata: Dict[str, Any] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# HR Applicants Dashboard, Candidate Comparison & Detailed Evaluation
# ---------------------------------------------------------------------------


class ApplicantStatusUpdateRequest(BaseModel):
    status: HRRecruitmentStatus


class HRApplicantSummaryItem(BaseModel):
    applicant_id: str
    job_id: str
    job_title: str
    student_name: str
    student_email: str
    applied_at: Optional[datetime] = None
    cv_available: bool = False
    status: str
    assessment_required: bool = False
    assessment_id: Optional[str] = None
    assessment_status: Optional[AssessmentState] = None
    assessment_in_progress: bool = False
    marks_obtained: Optional[int] = None
    total_marks: Optional[int] = None
    overall_score: Optional[float] = None
    result_band: Optional[ResultBand] = None
    auto_submitted: bool = False
    submitted_at: Optional[datetime] = None
    integrity_event_count: int = 0
    updated_by_hr_at: Optional[datetime] = None


class HRApplicantJobOption(BaseModel):
    id: str
    title: str
    assessment_required: bool = False


class HRApplicantsListResponse(BaseModel):
    applicants: List[HRApplicantSummaryItem]
    total: int
    counts_by_status: Dict[str, int] = Field(default_factory=dict)
    counts_by_assessment: Dict[str, int] = Field(default_factory=dict)
    jobs: List[HRApplicantJobOption] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Phase 4: Student "My Applications" Tracking (Strictly Student-Safe)
# ---------------------------------------------------------------------------


class StudentApplicationItem(BaseModel):
    """Student-facing application tracking summary.

    SECURITY: Never includes HR-only evaluation notes, answer keys,
    question reviews, integrity events, or recruiter user IDs.
    """

    applicant_id: str
    job_id: str
    job_title: str
    company_name: Optional[str] = None
    applied_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    assessment_required: bool = False
    assessment_id: Optional[str] = None
    assessment_status: Optional[AssessmentState] = None
    assessment_in_progress: bool = False
    marks_obtained: Optional[int] = None
    total_marks: Optional[int] = None
    overall_score: Optional[float] = None
    result_band: Optional[ResultBand] = None
    auto_submitted: bool = False
    submitted_at: Optional[datetime] = None
    application_status: HRRecruitmentStatus
    status_label: str
    status_description: str
    timeline_stage: int = 0
    is_terminal: bool = False


class StudentApplicationsListResponse(BaseModel):
    applications: List[StudentApplicationItem] = Field(default_factory=list)
    total: int = 0


class HRIntegrityEventItem(BaseModel):
    id: str
    event_type: IntegrityEventType
    occurred_at: datetime
    metadata: Dict[str, Any] = Field(default_factory=dict)


class HRQuestionReviewItem(BaseModel):
    """HR-only review of a candidate's question attempt (never exposed to students)."""

    question_id: str
    order_index: int
    skill_name: str
    difficulty: DifficultyLevel
    question_text: str
    options: List[TemplateOptionItem]
    selected_option: Optional[OptionKey] = None
    correct_option: OptionKey
    is_correct: bool
    explanation: str = ""


class HRApplicantDetailResponse(HRApplicantSummaryItem):
    cv_signed_url: Optional[str] = None
    cv_signed_url_expires_in: Optional[int] = None
    skill_breakdown: Dict[str, Any] = Field(default_factory=dict)
    strengths: List[str] = Field(default_factory=list)
    weaknesses: List[str] = Field(default_factory=list)
    recommendations: List[Dict[str, Any]] = Field(default_factory=list)
    ai_feedback: Optional[str] = None
    integrity_events: List[HRIntegrityEventItem] = Field(default_factory=list)
    question_reviews: List[HRQuestionReviewItem] = Field(default_factory=list)


class HRApplicantCompareResponse(BaseModel):
    candidates: List[HRApplicantDetailResponse]
