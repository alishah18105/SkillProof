import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { AlertCircle, Loader2, ShieldAlert } from "lucide-react";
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

export function HRRegisterPage() {
  const navigate = useNavigate();
  const {
    registerHRWithEmail,
    registerHRWithGoogle,
    isConfigured,
    authError,
    clearAuthError,
  } = useAuth();

  const [fullName, setFullName] = useState("");
  const [companyName, setCompanyName] = useState("");
  const [jobTitle, setJobTitle] = useState("");
  const [inviteCode, setInviteCode] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [googleLoading, setGoogleLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);

    if (fullName.trim().length < 2) {
      setError("Please enter your full name.");
      return;
    }
    if (companyName.trim().length < 2) {
      setError("Please enter your organization / company name.");
      return;
    }
    if (password.length < 6) {
      setError("Password must be at least 6 characters.");
      return;
    }
    if (password !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }

    setSubmitting(true);
    try {
      await registerHRWithEmail(email, password, {
        fullName,
        companyName,
        jobTitle,
        inviteCode,
      });
      toast.success("HR account verified and created!");
      navigate("/hr/dashboard", { replace: true });
    } catch (err) {
      const msg = err instanceof Error ? err.message : "HR registration failed.";
      setError(msg);
      toast.error(msg);
    } finally {
      setSubmitting(false);
    }
  }

  async function handleGoogleRegister() {
    setError(null);
    clearAuthError();
    if (companyName.trim().length < 2) {
      setError("Enter your company name before continuing with Google.");
      return;
    }
    setGoogleLoading(true);
    try {
      const userProfile = await registerHRWithGoogle({
        companyName,
        jobTitle,
        inviteCode,
      });
      if (!userProfile) {
        toast.info("Popup blocked. Redirecting to Google sign-in…");
        return;
      }
      toast.success("HR account verified with Google!");
      navigate("/hr/dashboard", { replace: true });
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Google HR sign-up failed.";
      setError(msg);
      toast.error(msg);
    } finally {
      setGoogleLoading(false);
    }
  }

  return (
    <AuthLayout
      portal="hr"
      title="Register HR organization account"
      subtitle="HR roles are strictly verified on the backend via invite code or approved corporate email domain."
    >
      <Card>
        <CardContent className="space-y-5 pt-6">
          <Alert variant="info">
            <ShieldAlert className="h-4 w-4" />
            <AlertTitle>Trusted Role Verification</AlertTitle>
            <AlertDescription>
              The backend verifies your <strong>HR invite code</strong> or approved
              corporate email domain before assigning HR access.
            </AlertDescription>
          </Alert>

          {(error || authError) && (
            <Alert variant="destructive">
              <AlertCircle className="h-4 w-4" />
              <AlertTitle>Verification failed</AlertTitle>
              <AlertDescription>{error || authError}</AlertDescription>
            </Alert>
          )}

          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="hr-company">Company name *</Label>
              <Input
                id="hr-company"
                type="text"
                placeholder="Acme Technologies"
                value={companyName}
                onChange={(e) => setCompanyName(e.target.value)}
                required
              />
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="hr-title">Job title</Label>
              <Input
                id="hr-title"
                type="text"
                placeholder="Technical Recruiter"
                value={jobTitle}
                onChange={(e) => setJobTitle(e.target.value)}
              />
            </div>
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="hr-invite">HR invite code</Label>
            <Input
              id="hr-invite"
              type="text"
              placeholder="Required unless using an approved corporate domain"
              value={inviteCode}
              onChange={(e) => setInviteCode(e.target.value)}
            />
          </div>

          <Button
            type="button"
            variant="outline"
            className="w-full"
            onClick={handleGoogleRegister}
            disabled={googleLoading || submitting || !isConfigured}
          >
            {googleLoading ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <GoogleIcon />
            )}
            Verify &amp; register with Google
          </Button>

          <div className="relative flex items-center py-1">
            <Separator className="flex-1" />
            <span className="px-3 text-xs uppercase tracking-wide text-muted-foreground">
              or with work email
            </span>
            <Separator className="flex-1" />
          </div>

          <form onSubmit={handleSubmit} className="space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="hr-name">Full name</Label>
              <Input
                id="hr-name"
                type="text"
                placeholder="Tariq Mahmood"
                autoComplete="name"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                required
              />
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="hr-email">Work email address</Label>
              <Input
                id="hr-email"
                type="email"
                placeholder="you@company.com"
                autoComplete="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
              />
            </div>

            <div className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-1.5">
                <Label htmlFor="hr-password">Password</Label>
                <Input
                  id="hr-password"
                  type="password"
                  placeholder="Min. 6 characters"
                  autoComplete="new-password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                />
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="hr-confirm">Confirm password</Label>
                <Input
                  id="hr-confirm"
                  type="password"
                  placeholder="Repeat password"
                  autoComplete="new-password"
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  required
                />
              </div>
            </div>

            <Button
              type="submit"
              variant="hr"
              className="w-full"
              disabled={submitting || googleLoading || !isConfigured}
            >
              {submitting && <Loader2 className="h-4 w-4 animate-spin" />}
              Register HR Account
            </Button>
          </form>
        </CardContent>
      </Card>

      <p className="text-center text-sm text-muted-foreground">
        Already verified as HR?{" "}
        <Link
          to="/hr/login"
          className="font-medium text-foreground underline-offset-4 hover:underline"
        >
          Sign in
        </Link>
      </p>
    </AuthLayout>
  );
}
