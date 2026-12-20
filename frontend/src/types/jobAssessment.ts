export type OptionKey = "A" | "B" | "C" | "D";
export type DifficultyLevel = "Beginner" | "Intermediate" | "Advanced";
export type TemplateSource = "ai_generated" | "ai_replaced" | "manual";
export type ResultBand = "PASS" | "BORDERLINE" | "FAIL";
export type IntegrityEventType =
  | "tab_hidden"
  | "window_blur"
  | "fullscreen_exit"
  | "fullscreen_entered";
export type AssessmentState = "pending" | "completed";
export type HRRecruitmentStatus =
  | "applied"
  | "under_review"
  | "review_completed"
  | "shortlisted"
  | "interview_scheduled"
  | "interview_completed"
  | "offer_extended"
  | "hired"
  | "rejected"
  | "withdrawn"
  | "application_closed";
export type ApplicantSortBy = "applied_desc" | "score_desc" | "score_asc" | "name_asc";

export interface TemplateOptionItem {
  key: OptionKey;
  text: string;
}

export interface TemplateQuestion {
  id: string;
  order_index: number;
  skill_name: string;
  normalized_skill_key: string;
  difficulty: DifficultyLevel;
  question_text: string;
  options: TemplateOptionItem[];
  correct_option: OptionKey;
  explanation: string;
  source: TemplateSource;
}

export interface TemplateQuestionInput {
  skill_name: string;
  difficulty: DifficultyLevel;
  question_text: string;
  options: TemplateOptionItem[];
  correct_option: OptionKey;
  explanation: string;
  source: TemplateSource;
}

export interface JobTemplateResponse {
  id: string;
  job_id: string;
  job_title: string;
  required_skills: string[];
  experience_level: string | null;
  status: "draft" | "approved" | "locked";
  question_count: number;
  duration_mins: number;
  total_marks: number;
  pass_threshold: number;
  borderline_threshold: number;
  model_used: string | null;
  approved_at: string | null;
  approved_by: string | null;
  questions: TemplateQuestion[];
  validation_errors: string[];
  can_approve: boolean;
  is_editable: boolean;
  created_at: string | null;
  updated_at: string | null;
}

export interface ApplyForJobResponse {
  applicant_id: string;
  job_id: string;
  status: string;
  assessment_required: boolean;
  assessment_id: string | null;
  message: string;
}

export interface JobAssessmentInstructions {
  job_id: string;
  job_title: string;
  company_name: string | null;
  experience_level: string | null;
  question_count: number;
  duration_mins: number;
  total_marks: number;
  pass_threshold: number;
  borderline_threshold: number;
  applicant_id: string | null;
  applicant_status: string | null;
  assessment_id: string | null;
  assessment_status: string | null;
  assessment_ready: boolean;
  already_started: boolean;
  can_start: boolean;
  result_available: boolean;
  rules: string[];
}

export interface JobAssessmentPublicQuestion {
  id: string;
  order_index: number;
  skill_name: string;
  difficulty: DifficultyLevel;
  question_text: string;
  options: TemplateOptionItem[];
}

export interface JobAssessmentSession {
  assessment_id: string;
  job_id: string;
  job_title: string;
  company_name: string | null;
  status: string;
  question_count: number;
  duration_mins: number;
  total_marks: number;
  started_at: string | null;
  expires_at: string | null;
  server_now: string;
  remaining_seconds: number;
  already_started: boolean;
  questions: JobAssessmentPublicQuestion[];
  saved_answers: Record<string, OptionKey>;
}

export interface JobAssessmentStudentResult {
  assessment_id: string;
  job_id: string;
  job_title: string;
  company_name: string | null;
  marks_obtained: number;
  total_marks: number;
  overall_score: number;
  result_band: ResultBand;
  auto_submitted: boolean;
  submitted_at: string | null;
  message: string;
}

export interface HRApplicantSummary {
  applicant_id: string;
  job_id: string;
  job_title: string;
  student_name: string;
  student_email: string;
  applied_at: string | null;
  cv_available: boolean;
  status: string;
  assessment_required: boolean;
  assessment_id: string | null;
  assessment_status: AssessmentState | null;
  assessment_in_progress?: boolean;
  marks_obtained: number | null;
  total_marks: number | null;
  overall_score: number | null;
  result_band: ResultBand | null;
  auto_submitted: boolean;
  submitted_at: string | null;
  integrity_event_count: number;
  updated_by_hr_at: string | null;
}

export interface HRApplicantJobOption {
  id: string;
  title: string;
  assessment_required: boolean;
}

export interface HRApplicantsListResponse {
  applicants: HRApplicantSummary[];
  total: number;
  counts_by_status: Record<string, number>;
  counts_by_assessment: Record<string, number>;
  jobs: HRApplicantJobOption[];
}

export interface StudentApplicationItem {
  applicant_id: string;
  job_id: string;
  job_title: string;
  company_name: string | null;
  applied_at: string | null;
  updated_at: string | null;
  assessment_required: boolean;
  assessment_id: string | null;
  assessment_status: AssessmentState | null;
  assessment_in_progress: boolean;
  marks_obtained: number | null;
  total_marks: number | null;
  overall_score: number | null;
  result_band: ResultBand | null;
  auto_submitted: boolean;
  submitted_at: string | null;
  application_status: HRRecruitmentStatus;
  status_label: string;
  status_description: string;
  timeline_stage: number;
  is_terminal: boolean;
}

export interface StudentApplicationsListResponse {
  applications: StudentApplicationItem[];
  total: number;
}

export interface HRIntegrityEvent {
  id: string;
  event_type: IntegrityEventType;
  occurred_at: string;
  metadata: Record<string, unknown>;
}

export interface HRQuestionReview {
  question_id: string;
  order_index: number;
  skill_name: string;
  difficulty: DifficultyLevel;
  question_text: string;
  options: TemplateOptionItem[];
  selected_option: OptionKey | null;
  correct_option: OptionKey;
  is_correct: boolean;
  explanation: string;
}

export interface HRApplicantDetail extends HRApplicantSummary {
  cv_signed_url: string | null;
  cv_signed_url_expires_in: number | null;
  skill_breakdown: Record<string, { total?: number; correct?: number; incorrect?: number; percentage?: number; level?: string }>;
  strengths: string[];
  weaknesses: string[];
  recommendations: { skill_name?: string; message?: string; priority?: string }[];
  ai_feedback: string | null;
  integrity_events: HRIntegrityEvent[];
  question_reviews: HRQuestionReview[];
}

export interface HRApplicantCompareResponse {
  candidates: HRApplicantDetail[];
}
