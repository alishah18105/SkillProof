import { apiClient } from "@/lib/api";
import type { AuthResponse, HealthStatus, UserProfile } from "@/types/auth";

export async function fetchBackendHealth(): Promise<HealthStatus> {
  return apiClient.get<HealthStatus>("/health", { requireAuth: false });
}

export async function fetchMyProfile(idToken?: string): Promise<UserProfile> {
  return apiClient.get<UserProfile>("/auth/me", { token: idToken });
}

export async function registerStudentOnBackend(
  fullName: string,
  idToken?: string
): Promise<AuthResponse> {
  return apiClient.post<AuthResponse>(
    "/auth/register/student",
    { full_name: fullName },
    { token: idToken }
  );
}

export async function registerHROnBackend(
  payload: {
    fullName: string;
    companyName: string;
    jobTitle?: string;
    inviteCode?: string;
  },
  idToken?: string
): Promise<AuthResponse> {
  return apiClient.post<AuthResponse>(
    "/auth/register/hr",
    {
      full_name: payload.fullName,
      company_name: payload.companyName,
      job_title: payload.jobTitle || undefined,
      invite_code: payload.inviteCode || undefined,
    },
    { token: idToken }
  );
}

export async function updateMyProfile(payload: {
  full_name?: string;
  avatar_url?: string;
}): Promise<UserProfile> {
  return apiClient.patch<UserProfile>("/auth/me", payload);
}
