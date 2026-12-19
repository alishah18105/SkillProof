import { apiClient } from "@/lib/api";

export interface StudentJobMatchSummary {
  job_id: string;
  title: string;
  company_name: string | null;
  match_percentage: number | null;
  matched_skills: string[];
  missing_skills: string[];
  has_required_skills: boolean;
}

export interface StudentDashboardSummary {
  user: {
    id: string;
    full_name: string;
    role: "student";
  };
  stats: {
    completed_assessments: number;
    pending_assessments: number;
    verified_skills: number;
    confirmed_skills: number;
    available_jobs: number;
    cv_uploaded: boolean;
  };
  cv: {
    uploaded: boolean;
    filename: string | null;
    uploaded_at: string | null;
  };
  cv_extraction: {
    status: "succeeded" | "failed" | null;
    extracted_at: string | null;
    error_message: string | null;
    extracted_skills_count: number;
  };
  skills: {
    has_confirmed_skills: boolean;
    total_confirmed: number;
    total_unconfirmed: number;
    by_category: Record<string, string[]>;
  };
  job_matches: StudentJobMatchSummary[];
  self_assessments?: {
    completed: number;
    in_progress: number;
    latest: {
      id: string;
      title: string;
      status: string;
      overall_score: number | null;
      question_count: number;
      created_at: string | null;
    } | null;
  };
  profile_completion: {
    has_full_name: boolean;
    has_cv: boolean;
    has_confirmed_skills: boolean;
    completed_steps: number;
    total_steps: number;
  };
}

export async function fetchStudentDashboardSummary(): Promise<StudentDashboardSummary> {
  return apiClient.get<StudentDashboardSummary>("/student/dashboard/summary");
}
