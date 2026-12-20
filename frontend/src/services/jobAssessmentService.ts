import { apiClient } from "@/lib/api";
import type {
  ApplicantSortBy,
  ApplyForJobResponse,
  DifficultyLevel,
  HRApplicantCompareResponse,
  HRApplicantDetail,
  HRApplicantsListResponse,
  HRRecruitmentStatus,
  IntegrityEventType,
  JobAssessmentInstructions,
  JobAssessmentSession,
  JobAssessmentStudentResult,
  JobTemplateResponse,
  OptionKey,
  StudentApplicationsListResponse,
  TemplateQuestionInput,
} from "@/types/jobAssessment";

// ---------------------------------------------------------------------------
// HR Assessment Template Management
// ---------------------------------------------------------------------------

export async function getHRJobTemplate(jobId: string): Promise<JobTemplateResponse> {
  return apiClient.get<JobTemplateResponse>(
    `/hr/jobs/${encodeURIComponent(jobId)}/assessment-template`
  );
}

export async function generateHRJobTemplate(jobId: string): Promise<JobTemplateResponse> {
  return apiClient.post<JobTemplateResponse>(
    `/hr/jobs/${encodeURIComponent(jobId)}/assessment-template/generate`
  );
}

export async function saveHRJobTemplateQuestions(
  jobId: string,
  questions: TemplateQuestionInput[]
): Promise<JobTemplateResponse> {
  return apiClient.put<JobTemplateResponse>(
    `/hr/jobs/${encodeURIComponent(jobId)}/assessment-template/questions`,
    { questions }
  );
}

export async function replaceTemplateQuestionAI(
  jobId: string,
  payload: {
    order_index: number;
    skill_name?: string;
    difficulty?: DifficultyLevel;
    guidance?: string;
  }
): Promise<JobTemplateResponse> {
  return apiClient.post<JobTemplateResponse>(
    `/hr/jobs/${encodeURIComponent(jobId)}/assessment-template/replace-question-ai`,
    payload
  );
}

export async function approveHRJobTemplate(jobId: string): Promise<JobTemplateResponse> {
  return apiClient.post<JobTemplateResponse>(
    `/hr/jobs/${encodeURIComponent(jobId)}/assessment-template/approve`
  );
}

export async function revertHRJobTemplateToDraft(jobId: string): Promise<JobTemplateResponse> {
  return apiClient.post<JobTemplateResponse>(
    `/hr/jobs/${encodeURIComponent(jobId)}/assessment-template/draft`
  );
}

// ---------------------------------------------------------------------------
// HR Applicants Dashboard, Comparison & Evaluation
// ---------------------------------------------------------------------------

export async function listHRApplicants(params?: {
  job_id?: string;
  status?: string;
  result_band?: string;
  search?: string;
  sort_by?: ApplicantSortBy;
}): Promise<HRApplicantsListResponse> {
  const qs = new URLSearchParams();
  if (params?.job_id) qs.set("job_id", params.job_id);
  if (params?.status && params.status !== "all") qs.set("status", params.status);
  if (params?.result_band && params.result_band !== "all") qs.set("result_band", params.result_band);
  if (params?.search?.trim()) qs.set("search", params.search.trim());
  if (params?.sort_by) qs.set("sort_by", params.sort_by);
  const query = qs.toString();
  return apiClient.get<HRApplicantsListResponse>(`/hr/applicants${query ? `?${query}` : ""}`);
}

export async function getHRApplicantDetail(applicantId: string): Promise<HRApplicantDetail> {
  return apiClient.get<HRApplicantDetail>(`/hr/applicants/${encodeURIComponent(applicantId)}`);
}

export async function updateHRApplicantStatus(
  applicantId: string,
  status: HRRecruitmentStatus
): Promise<{ applicant_id: string; status: HRRecruitmentStatus; updated_by_hr_at: string }> {
  return apiClient.patch(`/hr/applicants/${encodeURIComponent(applicantId)}/status`, { status });
}

export async function compareHRApplicants(
  applicantIds: string[]
): Promise<HRApplicantCompareResponse> {
  const qs = encodeURIComponent(applicantIds.join(","));
  return apiClient.get<HRApplicantCompareResponse>(`/hr/applicants/compare?ids=${qs}`);
}

// ---------------------------------------------------------------------------
// Student "My Applications", Job Application & Timed Job Assessment
// ---------------------------------------------------------------------------

export async function listStudentApplications(): Promise<StudentApplicationsListResponse> {
  return apiClient.get<StudentApplicationsListResponse>("/student/applications");
}

export async function applyForStudentJob(
  jobId: string,
  useSavedCv = true
): Promise<ApplyForJobResponse> {
  return apiClient.post<ApplyForJobResponse>(
    `/student/jobs/${encodeURIComponent(jobId)}/apply`,
    { use_saved_cv: useSavedCv }
  );
}

export async function getJobAssessmentInstructions(
  jobId: string
): Promise<JobAssessmentInstructions> {
  return apiClient.get<JobAssessmentInstructions>(
    `/student/jobs/${encodeURIComponent(jobId)}/assessment/instructions`
  );
}

export async function startJobAssessment(jobId: string): Promise<JobAssessmentSession> {
  return apiClient.post<JobAssessmentSession>(
    `/student/jobs/${encodeURIComponent(jobId)}/assessment/start`
  );
}

export async function getJobAssessmentSession(
  assessmentId: string
): Promise<JobAssessmentSession> {
  return apiClient.get<JobAssessmentSession>(
    `/student/job-assessments/${encodeURIComponent(assessmentId)}`
  );
}

export async function saveJobAssessmentProgress(
  assessmentId: string,
  answers: { question_id: string; selected_option: OptionKey }[]
): Promise<{ saved_count: number; status: string }> {
  return apiClient.patch(
    `/student/job-assessments/${encodeURIComponent(assessmentId)}/progress`,
    { answers }
  );
}

export async function submitJobAssessment(
  assessmentId: string,
  answers: { question_id: string; selected_option: OptionKey }[]
): Promise<JobAssessmentStudentResult> {
  return apiClient.post<JobAssessmentStudentResult>(
    `/student/job-assessments/${encodeURIComponent(assessmentId)}/submit`,
    { answers }
  );
}

export async function getJobAssessmentResult(
  assessmentId: string
): Promise<JobAssessmentStudentResult> {
  return apiClient.get<JobAssessmentStudentResult>(
    `/student/job-assessments/${encodeURIComponent(assessmentId)}/result`
  );
}

export async function recordJobAssessmentIntegrityEvent(
  assessmentId: string,
  eventType: IntegrityEventType,
  metadata?: Record<string, unknown>
): Promise<{ recorded: boolean }> {
  return apiClient.post(
    `/student/job-assessments/${encodeURIComponent(assessmentId)}/integrity-events`,
    { event_type: eventType, metadata: metadata || {} }
  );
}
