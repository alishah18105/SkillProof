/**
 * Student CV storage client backed by FastAPI + private Supabase Storage (`skillproof-documents`).
 *
 * Security notes:
 * - No Supabase keys exist in the browser.
 * - All uploads, signed URLs, and deletions go through FastAPI with Firebase ID tokens.
 * - Backend validates extension, MIME type, magic bytes, file size, and user ownership.
 */

import { apiClient } from "@/lib/api";

export const ALLOWED_DOCUMENT_TYPES = new Map<string, string[]>([
  ["application/pdf", [".pdf"]],
  ["application/msword", [".doc"]],
  [
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    [".docx"],
  ],
]);

export const MAX_DOCUMENT_SIZE_BYTES = 5 * 1024 * 1024; // 5 MB

export interface StudentCVMetadata {
  storage_path: string;
  filename: string;
  uploaded_at?: string | null;
  signed_url?: string | null;
  signed_url_expires_in?: number | null;
}

export interface StudentCVResponse {
  cv: StudentCVMetadata | null;
}

export interface StudentCVUploadResponse {
  cv: StudentCVMetadata;
  message: string;
}

export interface SignedUrlResponse {
  signed_url: string;
  expires_in: number;
}

export interface ValidationResult {
  valid: boolean;
  error?: string;
}

export function validateDocumentFile(file: File): ValidationResult {
  const ext = `.${(file.name.split(".").pop() || "").toLowerCase()}`;
  const allowedExtsForMime = file.type ? ALLOWED_DOCUMENT_TYPES.get(file.type) : undefined;
  const extMatchesAny = Array.from(ALLOWED_DOCUMENT_TYPES.values()).some((list) =>
    list.includes(ext)
  );

  if (file.type && !allowedExtsForMime) {
    return {
      valid: false,
      error: "Only PDF, DOC, and DOCX files are supported.",
    };
  }
  if (allowedExtsForMime && !allowedExtsForMime.includes(ext)) {
    return {
      valid: false,
      error: "File extension does not match its content type.",
    };
  }
  if (!file.type && !extMatchesAny) {
    return {
      valid: false,
      error: "Only PDF, DOC, and DOCX files are supported.",
    };
  }

  if (file.size === 0) {
    return { valid: false, error: "The selected file is empty." };
  }

  if (file.size > MAX_DOCUMENT_SIZE_BYTES) {
    return {
      valid: false,
      error: "File exceeds the 5 MB maximum upload size.",
    };
  }

  return { valid: true };
}

export async function getStudentCV(): Promise<StudentCVMetadata | null> {
  const response = await apiClient.get<StudentCVResponse>("/student/cv");
  return response.cv;
}

export async function uploadStudentCV(file: File): Promise<StudentCVUploadResponse> {
  const check = validateDocumentFile(file);
  if (!check.valid) {
    throw new Error(check.error || "Invalid document file.");
  }

  const formData = new FormData();
  formData.append("file", file);
  return apiClient.postForm<StudentCVUploadResponse>("/student/cv", formData);
}

export async function getStudentCVSignedUrl(): Promise<SignedUrlResponse> {
  return apiClient.get<SignedUrlResponse>("/student/cv/signed-url");
}

export async function deleteStudentCV(): Promise<void> {
  await apiClient.delete<{ message: string }>("/student/cv");
}
