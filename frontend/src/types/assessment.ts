export type OptionLetter = "A" | "B" | "C" | "D";
export type DifficultyLevel = "Beginner" | "Intermediate" | "Advanced";
export type DifficultyChoice = "Mixed" | DifficultyLevel;
export type AssessmentStatus =
  | "draft"
  | "assigned"
  | "in_progress"
  | "submitted"
  | "evaluated"
  | "expired";

export interface AssessmentOptionPublic {
  key: OptionLetter;
  text: string;
}

export interface AssessmentQuestionPublic {
  id: string;
  order_index: number;
  skill_name: string;
  difficulty: DifficultyLevel;
  question_text: string;
  options: AssessmentOptionPublic[];
}

export interface AssessmentSummaryItem {
  id: string;
  title: string;
  assessment_type: "self_assessment" | "job_assigned";
  evidence_label: string;
  selected_skills: string[];
  question_count: number;
  difficulty: string;
  status: AssessmentStatus;
  answered_count: number;
  overall_score: number | null;
  correct_count: number | null;
  incorrect_count: number | null;
  started_at: string | null;
  submitted_at: string | null;
  expires_at: string | null;
  created_at: string | null;
}

export interface AssessmentHistoryResponse {
  assessments: AssessmentSummaryItem[];
  total: number;
  allowed_question_counts: number[];
  default_question_count: number;
  max_selected_skills: number;
}

export interface AssessmentSessionResponse {
  assessment: AssessmentSummaryItem;
  questions: AssessmentQuestionPublic[];
  saved_answers: Record<string, OptionLetter>;
}

export interface SkillPerformanceItem {
  skill_name: string;
  normalized_key: string;
  total: number;
  correct: number;
  incorrect: number;
  percentage: number;
  level: "strength" | "developing" | "weakness";
}

export interface RecommendationItem {
  skill_name: string;
  priority: "high" | "medium" | "low";
  message: string;
  suggested_action: string;
}

export interface QuestionReviewItem {
  id: string;
  order_index: number;
  skill_name: string;
  difficulty: DifficultyLevel;
  question_text: string;
  options: AssessmentOptionPublic[];
  selected_option: OptionLetter;
  correct_option: OptionLetter;
  is_correct: boolean;
  explanation: string;
}

export interface AssessmentResultResponse {
  assessment: AssessmentSummaryItem;
  evidence_type: "self_assessment" | "job_assigned";
  evidence_notice: string;
  overall_score: number;
  total_questions: number;
  correct_count: number;
  incorrect_count: number;
  skill_breakdown: SkillPerformanceItem[];
  strengths: string[];
  weaknesses: string[];
  recommendations: RecommendationItem[];
  questions: QuestionReviewItem[];
  evaluator_model: string;
  evaluated_at: string | null;
}

export interface CreateSelfAssessmentPayload {
  selected_skills: string[];
  question_count: number;
  difficulty: DifficultyChoice;
}

export interface AnswerItemPayload {
  question_id: string;
  selected_option: OptionLetter;
}
