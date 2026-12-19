import type { JobSkillMatch } from "@/types/skills";

export type EmploymentType = "Full-time" | "Part-time" | "Internship";
export type WorkArrangement = "Remote" | "On-site" | "Hybrid";
export type JobCreateStatus = "draft" | "published";
export type JobStatus = "draft" | "published" | "closed" | "archived";

export interface Job {
  id: string;
  hr_user_id: string;
  title: string;
  description: string;
  required_skills: string[];
  optional_skills: string[];
  employment_type: EmploymentType | null;
  work_arrangement: WorkArrangement | null;
  location: string | null;
  working_hours: string | null;
  salary_disclosed: boolean;
  salary_details: string | null;
  assessment_required: boolean;
  assessment_duration_mins: number | null;
  status: JobStatus;
  applicants_count: number;
  published_at: string | null;
  closed_at: string | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface JobCounts {
  all: number;
  published: number;
  draft: number;
  closed: number;
}

export interface JobListResponse {
  jobs: Job[];
  counts: JobCounts;
}

export interface JobPayload {
  title: string;
  description: string;
  required_skills: string[];
  optional_skills: string[];
  employment_type: EmploymentType;
  work_arrangement: WorkArrangement;
  location?: string | null;
  working_hours?: string | null;
  salary_disclosed: boolean;
  salary_details?: string | null;
  assessment_required: boolean;
  assessment_duration_mins?: number | null;
  status: JobCreateStatus;
}

export interface JobUpdatePayload extends Partial<Omit<JobPayload, "status">> {
  status?: "draft" | "published" | "closed";
}

export interface HRDashboardSummary {
  user: {
    id: string;
    full_name: string;
    role: "hr";
  };
  stats: {
    active_jobs: number;
    draft_jobs: number;
    closed_jobs: number;
    total_applicants: number;
    assessments_completed: number;
    shortlisted_candidates: number;
  };
}

export interface StudentJob {
  id: string;
  title: string;
  description: string;
  company_name: string | null;
  required_skills: string[];
  optional_skills: string[];
  employment_type: EmploymentType | null;
  work_arrangement: WorkArrangement | null;
  location: string | null;
  working_hours: string | null;
  salary_disclosed: boolean;
  salary_details: string | null;
  assessment_required: boolean;
  assessment_duration_mins: number | null;
  published_at: string | null;
  match?: JobSkillMatch | null;
}

export interface StudentJobListResponse {
  jobs: StudentJob[];
  has_confirmed_skills: boolean;
}
