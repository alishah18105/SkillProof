export type UserRole = "student" | "hr";

export interface UserProfile {
  id: string;
  email: string;
  role: UserRole;
  full_name: string;
  avatar_url?: string | null;
  auth_provider: string;
  is_active: boolean;
  created_at?: string | null;
  updated_at?: string | null;
}

export interface AuthResponse {
  user: UserProfile;
  message: string;
}

export interface HealthStatus {
  status: string;
  service: string;
  environment: string;
  integrations: {
    firebase_admin_ready: boolean;
    app_check_enforced: boolean;
    supabase_configured: boolean;
    supabase_key_type: "secret" | "service_role" | "none";
    supabase_reachable: boolean;
    supabase_storage_bucket: string;
    supabase_storage_reachable: boolean;
    hr_invite_code_configured: boolean;
    hr_allowed_domains_configured: boolean;
    gemini_configured: boolean;
  };
}
