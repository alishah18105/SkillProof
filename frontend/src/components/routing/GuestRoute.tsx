import { Navigate, Outlet } from "react-router-dom";
import { Loader2 } from "lucide-react";
import { useAuth } from "@/contexts/AuthContext";

/**
 * Redirects already-authenticated users (with a verified SkillProof profile)
 * straight to their own role dashboard.
 */
export function GuestRoute() {
  const { firebaseUser, profile, loading } = useAuth();

  if (loading) {
    return (
      <div className="flex min-h-screen flex-col items-center justify-center gap-3 bg-background text-muted-foreground">
        <Loader2 className="h-6 w-6 animate-spin" />
        <p className="text-sm">Loading SkillProof…</p>
      </div>
    );
  }

  if (firebaseUser && profile) {
    return (
      <Navigate
        to={profile.role === "hr" ? "/hr/dashboard" : "/student/dashboard"}
        replace
      />
    );
  }

  return <Outlet />;
}
