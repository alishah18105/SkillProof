import type { JobSkillMatch } from "@/types/skills";

export type EmploymentType = "Full-time" | "Part-time" | "Internship";
export type WorkArrangement = "Remote" | "On-site" | "Hybrid";
export type ExperienceLevel = "Entry / Intern" | "Junior" | "Mid-Level" | "Senior";
export type TemplateStatus = "none" | "draft" | "approved" | "locked";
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
  experience_level: ExperienceLevel | null;
  location: string | null;
  working_hours: string | null;
  salary_disclosed: boolean;
  salary_details: string | null;
  assessment_required: boolean;
  assessment_duration_mins: number | null;
  assessment_template_status: TemplateStatus;
  assessment_question_count: number;
  assessment_ready: boolean;
  status: JobStatus;
  applicants_count: number;
  assessments_count: number;
  can_delete: boolean;
  delete_blocked_reason: string | null;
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
  archived: number;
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
  experience_level?: ExperienceLevel | null;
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
  experience_level?: ExperienceLevel | null;
  location: string | null;
  working_hours: string | null;
  salary_disclosed: boolean;
  salary_details: string | null;
  assessment_required: boolean;
  assessment_duration_mins: number | null;
  assessment_ready: boolean;
  has_applied: boolean;
  applicant_status: string | null;
  assessment_id: string | null;
  assessment_status: string | null;
  published_at: string | null;
  match?: JobSkillMatch | null;
}

export interface StudentJobListResponse {
  jobs: StudentJob[];
  has_confirmed_skills: boolean;
}
