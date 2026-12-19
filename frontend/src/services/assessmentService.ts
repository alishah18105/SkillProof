import { apiClient } from "@/lib/api";
import type {
  AnswerItemPayload,
  AssessmentHistoryResponse,
  AssessmentResultResponse,
  AssessmentSessionResponse,
  CreateSelfAssessmentPayload,
} from "@/types/assessment";

export async function listSelfAssessments(): Promise<AssessmentHistoryResponse> {
  return apiClient.get<AssessmentHistoryResponse>("/assessments/self");
}

export async function createSelfAssessment(
  payload: CreateSelfAssessmentPayload
): Promise<AssessmentSessionResponse> {
  return apiClient.post<AssessmentSessionResponse>("/assessments/self", payload);
}

export async function getSelfAssessmentSession(
  assessmentId: string
): Promise<AssessmentSessionResponse> {
  return apiClient.get<AssessmentSessionResponse>(
    `/assessments/self/${encodeURIComponent(assessmentId)}`
  );
}

export async function saveSelfAssessmentProgress(
  assessmentId: string,
  answers: AnswerItemPayload[]
): Promise<{ saved_count: number; status: string }> {
  return apiClient.put<{ saved_count: number; status: string }>(
    `/assessments/self/${encodeURIComponent(assessmentId)}/answers`,
    { answers }
  );
}

export async function submitSelfAssessment(
  assessmentId: string,
  answers: AnswerItemPayload[]
): Promise<AssessmentResultResponse> {
  return apiClient.post<AssessmentResultResponse>(
    `/assessments/self/${encodeURIComponent(assessmentId)}/submit`,
    { answers }
  );
}

export async function getSelfAssessmentResult(
  assessmentId: string
): Promise<AssessmentResultResponse> {
  return apiClient.get<AssessmentResultResponse>(
    `/assessments/self/${encodeURIComponent(assessmentId)}/result`
  );
}
