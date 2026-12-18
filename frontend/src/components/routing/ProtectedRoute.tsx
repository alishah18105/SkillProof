import { Navigate, Outlet, useLocation } from "react-router-dom";
import { Loader2 } from "lucide-react";
import { useAuth } from "@/contexts/AuthContext";
import type { UserRole } from "@/types/auth";

interface ProtectedRouteProps {
  allowedRole: UserRole;
}

export function ProtectedRoute({ allowedRole }: ProtectedRouteProps) {
  const { firebaseUser, profile, loading } = useAuth();
  const location = useLocation();

  if (loading) {
    return (
      <div className="flex min-h-screen flex-col items-center justify-center gap-3 bg-background text-muted-foreground">
        <Loader2 className="h-6 w-6 animate-spin" />
        <p className="text-sm">Verifying session…</p>
      </div>
    );
  }

  const loginPath = allowedRole === "hr" ? "/hr/login" : "/login";

  if (!firebaseUser || !profile) {
    return <Navigate to={loginPath} state={{ from: location }} replace />;
  }

  if (profile.role !== allowedRole) {
    return <Navigate to="/unauthorized" state={{ required: allowedRole }} replace />;
  }

  return <Outlet />;
}
