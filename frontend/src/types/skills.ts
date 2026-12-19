export type SkillSource = "cv_extracted" | "manually_added" | "student_confirmed";

export interface StudentSkillItem {
  id: string;
  name: string;
  normalized_key: string;
  category: string;
  source: SkillSource;
  evidence?: string | null;
  is_confirmed: boolean;
  confirmed_at?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
}

export interface StudentSkillDraft {
  localId: string;
  name: string;
  category: string;
  source: SkillSource;
  evidence?: string | null;
  is_confirmed: boolean;
}

export interface CVExtractionPayload {
  skills: { name: string; category: string; evidence: string }[];
  education: { institution: string; degree: string; field: string; year: string }[];
  projects: { name: string; description: string; technologies: string[] }[];
  certifications: string[];
  experience: { role: string; organization: string; duration: string; summary: string }[];
}

export interface CVExtractionRecord {
  id: string;
  cv_storage_path: string;
  cv_filename?: string | null;
  status: "succeeded" | "failed";
  error_code?: string | null;
  error_message?: string | null;
  model_used?: string | null;
  extracted_payload: CVExtractionPayload;
  raw_char_count: number;
  extracted_at?: string | null;
}

export interface StudentSkillsResponse {
  categories: string[];
  skills: StudentSkillItem[];
  confirmed_skills: StudentSkillItem[];
  unconfirmed_skills: StudentSkillItem[];
  has_confirmed_skills: boolean;
  latest_extraction: CVExtractionRecord | null;
}

export interface CVAnalyzeResponse {
  extraction: CVExtractionRecord;
  skills: StudentSkillItem[];
  message: string;
}

export interface JobSkillMatch {
  match_percentage: number | null;
  matched_skills: string[];
  missing_skills: string[];
  optional_skills: string[];
  matched_optional_skills: string[];
  has_required_skills: boolean;
}
