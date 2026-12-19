import { apiClient } from "@/lib/api";
import type {
  HRDashboardSummary,
  Job,
  JobListResponse,
  JobPayload,
  JobUpdatePayload,
  StudentJob,
  StudentJobListResponse,
} from "@/types/job";

export async function fetchHRDashboardSummary(): Promise<HRDashboardSummary> {
  return apiClient.get<HRDashboardSummary>("/hr/dashboard/summary");
}

export async function listHRJobs(statusFilter?: string): Promise<JobListResponse> {
  const qs =
    statusFilter && statusFilter !== "all"
      ? `?status=${encodeURIComponent(statusFilter)}`
      : "";
  return apiClient.get<JobListResponse>(`/hr/jobs${qs}`);
}

export async function createHRJob(payload: JobPayload): Promise<Job> {
  return apiClient.post<Job>("/hr/jobs", payload);
}

export async function updateHRJob(
  jobId: string,
  payload: JobUpdatePayload
): Promise<Job> {
  return apiClient.patch<Job>(`/hr/jobs/${encodeURIComponent(jobId)}`, payload);
}

export async function publishHRJob(jobId: string): Promise<Job> {
  return apiClient.post<Job>(`/hr/jobs/${encodeURIComponent(jobId)}/publish`);
}

export async function closeHRJob(jobId: string): Promise<Job> {
  return apiClient.post<Job>(`/hr/jobs/${encodeURIComponent(jobId)}/close`);
}

export async function reopenHRJob(jobId: string): Promise<Job> {
  return apiClient.post<Job>(`/hr/jobs/${encodeURIComponent(jobId)}/reopen`);
}

export async function archiveHRJob(jobId: string): Promise<Job> {
  return apiClient.post<Job>(`/hr/jobs/${encodeURIComponent(jobId)}/archive`);
}

export async function deleteHRJob(
  jobId: string
): Promise<{ deleted: boolean; job_id: string; message: string }> {
  return apiClient.delete(`/hr/jobs/${encodeURIComponent(jobId)}`);
}

export async function listStudentPublishedJobs(): Promise<StudentJobListResponse> {
  return apiClient.get<StudentJobListResponse>("/student/jobs");
}

export async function getStudentPublishedJob(jobId: string): Promise<StudentJob> {
  return apiClient.get<StudentJob>(`/student/jobs/${encodeURIComponent(jobId)}`);
}
