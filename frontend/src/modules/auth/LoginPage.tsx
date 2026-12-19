import { useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { AlertCircle, CheckCircle2, Loader2, Mail } from "lucide-react";
import { toast } from "sonner";
import { AuthLayout } from "@/components/layout/AuthLayout";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Separator } from "@/components/ui/separator";
import { useAuth } from "@/contexts/AuthContext";
import { GoogleIcon } from "@/modules/auth/GoogleIcon";
import type { UserRole } from "@/types/auth";

interface LoginPageProps {
  portal: UserRole;
}

export function LoginPage({ portal }: LoginPageProps) {
  const isHR = portal === "hr";
  const navigate = useNavigate();
  const location = useLocation();
  const {
    loginWithEmail,
    loginWithGoogle,
    requestPasswordReset,
    isConfigured,
    authError,
    clearAuthError,
  } = useAuth();

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [googleLoading, setGoogleLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [forgotMode, setForgotMode] = useState(false);
  const [resetSent, setResetSent] = useState(false);
  const [resetLoading, setResetLoading] = useState(false);

  const rawFrom = (location.state as { from?: { pathname?: string } } | null)?.from?.pathname;
  const portalPrefix = isHR ? "/hr/" : "/student/";
  const defaultDashboard = isHR ? "/hr/dashboard" : "/student/dashboard";
  const redirectTarget =
    rawFrom && rawFrom.startsWith(portalPrefix) ? rawFrom : defaultDashboard;

  const registerHref = isHR ? "/hr/register" : "/register";

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);

    if (!email.trim() || !password) {
      setError("Please enter both your email address and password.");
      return;
    }

    setSubmitting(true);
    try {
      await loginWithEmail(email, password, portal);
      toast.success(`Welcome back to the ${isHR ? "HR" : "Student"} portal.`);
      navigate(redirectTarget, { replace: true });
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Sign in failed.";
      setError(msg);
      toast.error(msg);
    } finally {
      setSubmitting(false);
    }
  }

  async function handleGoogleLogin() {
    setError(null);
    clearAuthError();
    setGoogleLoading(true);
    try {
      const userProfile = await loginWithGoogle(portal);
      if (!userProfile) {
        // Redirect fallback initiated; browser will navigate to Google.
        toast.info("Popup blocked. Redirecting to Google sign-in…");
        return;
      }
      toast.success(`Signed in with Google (${isHR ? "HR" : "Student"}).`);
      navigate(redirectTarget, { replace: true });
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Google sign-in failed.";
      setError(msg);
      toast.error(msg);
    } finally {
      setGoogleLoading(false);
    }
  }

  async function handleForgotSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (!email.trim()) {
      setError("Enter your account email to receive a password reset link.");
      return;
    }
    setResetLoading(true);
    try {
      await requestPasswordReset(email);
      setResetSent(true);
      toast.success("Password reset email sent.");
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Could not send reset email.";
      setError(msg);
    } finally {
      setResetLoading(false);
    }
  }

  return (
    <AuthLayout
      portal={portal}
      title={
        forgotMode
          ? "Reset your password"
          : isHR
            ? "Sign in to HR Portal"
            : "Sign in to SkillProof"
      }
      subtitle={
        forgotMode
          ? "We'll send a secure Firebase password reset link to your email."
          : isHR
            ? "Access jobs, verified candidates, and hiring pipelines."
            : "Continue your profile, CV upload, and skill assessments."
      }
    >
      <Card>
        <CardContent className="space-y-5 pt-6">
          {!isConfigured && (
            <Alert variant="destructive">
              <AlertCircle className="h-4 w-4" />
              <AlertTitle>Firebase not configured</AlertTitle>
              <AlertDescription>
                Add your <code>VITE_FIREBASE_*</code> keys to{" "}
                <code>frontend/.env</code> and restart the dev server.
              </AlertDescription>
            </Alert>
          )}

          {(error || authError) && (
            <Alert variant="destructive">
              <AlertCircle className="h-4 w-4" />
              <AlertTitle>Authentication error</AlertTitle>
              <AlertDescription>{error || authError}</AlertDescription>
            </Alert>
          )}

          {forgotMode ? (
            <form onSubmit={handleForgotSubmit} className="space-y-4">
              {resetSent ? (
                <Alert variant="success">
                  <CheckCircle2 className="h-4 w-4" />
                  <AlertTitle>Check your inbox</AlertTitle>
                  <AlertDescription>
                    If an account exists for <strong>{email}</strong>, a password
                    reset link has been sent.
                  </AlertDescription>
                </Alert>
              ) : (
                <div className="space-y-1.5">
                  <Label htmlFor="reset-email">Email address</Label>
                  <Input
                    id="reset-email"
                    type="email"
                    placeholder="you@example.com"
                    autoComplete="email"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    required
                  />
                </div>
              )}

              {!resetSent && (
                <Button
                  type="submit"
                  variant={isHR ? "hr" : "student"}
                  className="w-full"
                  disabled={resetLoading || !isConfigured}
                >
                  {resetLoading ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    <Mail className="h-4 w-4" />
                  )}
                  Send reset link
                </Button>
              )}

              <Button
                type="button"
                variant="ghost"
                className="w-full"
                onClick={() => {
                  setForgotMode(false);
                  setResetSent(false);
                  setError(null);
                }}
              >
                Back to sign in
              </Button>
            </form>
          ) : (
            <>
              <Button
                type="button"
                variant="outline"
                className="w-full"
                onClick={handleGoogleLogin}
                disabled={googleLoading || submitting || !isConfigured}
              >
                {googleLoading ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <GoogleIcon />
                )}
                Continue with Google
              </Button>

              {isHR && (
                <p className="text-center text-xs text-muted-foreground">
                  Google Sign-In only grants access to pre-verified HR accounts.
                </p>
              )}

              <div className="relative flex items-center py-1">
                <Separator className="flex-1" />
                <span className="px-3 text-xs uppercase tracking-wide text-muted-foreground">
                  or with email
                </span>
                <Separator className="flex-1" />
              </div>

              <form onSubmit={handleSubmit} className="space-y-4">
                <div className="space-y-1.5">
                  <Label htmlFor="login-email">Email address</Label>
                  <Input
                    id="login-email"
                    type="email"
                    placeholder={isHR ? "name@company.com" : "you@university.edu"}
                    autoComplete="email"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    required
                  />
                </div>

                <div className="space-y-1.5">
                  <div className="flex items-center justify-between">
                    <Label htmlFor="login-password">Password</Label>
                    <button
                      type="button"
                      className="text-xs font-medium text-muted-foreground underline-offset-4 hover:text-foreground hover:underline"
                      onClick={() => {
                        setForgotMode(true);
                        setError(null);
                      }}
                    >
                      Forgot password?
                    </button>
                  </div>
                  <Input
                    id="login-password"
                    type="password"
                    placeholder="Enter your password"
                    autoComplete="current-password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    required
                  />
                </div>

                <Button
                  type="submit"
                  variant={isHR ? "hr" : "student"}
                  className="w-full"
                  disabled={submitting || googleLoading || !isConfigured}
                >
                  {submitting && <Loader2 className="h-4 w-4 animate-spin" />}
                  Sign in as {isHR ? "HR" : "Student"}
                </Button>
              </form>
            </>
          )}
        </CardContent>
      </Card>

      <p className="text-center text-sm text-muted-foreground">
        Don&apos;t have {isHR ? "an HR" : "a Student"} account?{" "}
        <Link
          to={registerHref}
          className="font-medium text-foreground underline-offset-4 hover:underline"
        >
          Create one
        </Link>
      </p>
    </AuthLayout>
  );
}
