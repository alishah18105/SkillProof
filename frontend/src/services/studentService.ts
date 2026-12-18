import { apiClient } from "@/lib/api";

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
    cv_uploaded: boolean;
  };
  cv: {
    uploaded: boolean;
    filename: string | null;
    uploaded_at: string | null;
  };
  profile_completion: {
    has_full_name: boolean;
    has_cv: boolean;
    completed_steps: number;
    total_steps: number;
  };
}

export async function fetchStudentDashboardSummary(): Promise<StudentDashboardSummary> {
  return apiClient.get<StudentDashboardSummary>("/student/dashboard/summary");
}
