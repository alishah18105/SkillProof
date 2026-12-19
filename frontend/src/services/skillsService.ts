import { apiClient } from "@/lib/api";
import type {
  CVAnalyzeResponse,
  SkillSource,
  StudentSkillsResponse,
} from "@/types/skills";

export async function getStudentSkills(): Promise<StudentSkillsResponse> {
  return apiClient.get<StudentSkillsResponse>("/student/skills");
}

export async function analyzeStudentCV(): Promise<CVAnalyzeResponse> {
  return apiClient.post<CVAnalyzeResponse>("/student/cv/analyze");
}

export async function confirmStudentSkills(
  skills: {
    name: string;
    category: string;
    source: SkillSource;
    evidence?: string | null;
  }[]
): Promise<StudentSkillsResponse> {
  return apiClient.put<StudentSkillsResponse>("/student/skills/confirm", {
    skills,
  });
}
