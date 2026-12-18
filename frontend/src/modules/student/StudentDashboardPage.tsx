import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  AlertCircle,
  ArrowRight,
  Award,
  CheckCircle2,
  Circle,
  ClipboardCheck,
  FileText,
  Loader2,
  Sparkles,
} from "lucide-react";
import { PortalShell } from "@/components/layout/PortalShell";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { useAuth } from "@/contexts/AuthContext";
import {
  fetchStudentDashboardSummary,
  type StudentDashboardSummary,
} from "@/services/studentService";

export function StudentDashboardPage() {
  const { profile } = useAuth();
  const [summary, setSummary] = useState<StudentDashboardSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadSummary = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchStudentDashboardSummary();
      setSummary(data);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Unable to load your dashboard details right now."
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadSummary();
  }, [loadSummary]);

  const cvUploaded = Boolean(summary?.stats.cv_uploaded);
  const cvStatusLabel = loading
    ? "Checking…"
    : error
      ? "Unavailable"
      : cvUploaded
        ? "CV Uploaded"
        : "CV Not Uploaded";

  const cvStatusHint = loading
    ? "Loading your saved CV"
    : error
      ? "Could not verify status"
      : cvUploaded
        ? summary?.cv.filename || "Saved in your profile"
        : "Upload in Profile & CV";

  const completion = summary?.profile_completion;
  const hasFullName = completion
    ? completion.has_full_name
    : Boolean(profile?.full_name && profile.full_name.trim().length >= 2);
  const completedSteps = completion
    ? completion.completed_steps
    : Number(hasFullName);
  const totalSteps = completion ? completion.total_steps : 2;
  const profileComplete = !loading && !error && completedSteps >= totalSteps;

  const metrics = [
    {
      label: "Verified Skills",
      value: String(summary?.stats.verified_skills ?? 0),
      hint: "Earned from completed assessments",
      icon: Award,
    },
    {
      label: "Completed Assessments",
      value: String(summary?.stats.completed_assessments ?? 0),
      hint: "No attempts yet",
      icon: ClipboardCheck,
    },
    {
      label: "Pending Invites",
      value: String(summary?.stats.pending_assessments ?? 0),
      hint: "No pending invitations",
      icon: Sparkles,
    },
    {
      label: "CV Status",
      value: cvStatusLabel,
      hint: cvStatusHint,
      icon: FileText,
    },
  ];

  return (
    <PortalShell
      portal="student"
      pageTitle="Student Dashboard"
      pageDescription="Track your profile readiness, CV, and upcoming assessments."
      headerAction={
        <Button asChild variant="student" size="sm" className="hidden sm:inline-flex">
          <Link to="/student/profile">
            Manage Profile
            <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </Button>
      }
    >
      {/* Welcome card */}
      <Card>
        <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <Badge variant="student" className="mb-2">
              Student Account
            </Badge>
            <CardTitle className="text-xl">
              Welcome, {profile?.full_name || "Student"}
            </CardTitle>
            <CardDescription className="mt-1">
              {profile?.email
                ? `Signed in as ${profile.email}. Manage your CV and stay ready for new assessments.`
                : "Manage your profile, upload your CV, and stay ready for new assessments."}
            </CardDescription>
          </div>
          <Button asChild variant="outline" size="sm">
            <Link to="/student/assessments">View Assessments</Link>
          </Button>
        </CardHeader>
      </Card>

      {error && (
        <Alert variant="destructive">
          <AlertCircle className="h-4 w-4" />
          <AlertTitle>Could not load dashboard status</AlertTitle>
          <AlertDescription className="mt-1 flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
            <span>{error}</span>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => void loadSummary()}
            >
              Try again
            </Button>
          </AlertDescription>
        </Alert>
      )}

      {/* Metrics grid */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {metrics.map((item) => {
          const Icon = item.icon;
          return (
            <Card key={item.label}>
              <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
                <CardDescription className="font-medium">{item.label}</CardDescription>
                <div className="flex h-8 w-8 items-center justify-center rounded-md bg-student-soft text-student">
                  {item.label === "CV Status" && loading ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    <Icon className="h-4 w-4" />
                  )}
                </div>
              </CardHeader>
              <CardContent>
                <p
                  className={
                    item.label === "CV Status"
                      ? "text-lg font-semibold tracking-tight"
                      : "text-2xl font-semibold tracking-tight"
                  }
                >
                  {item.value}
                </p>
                <p className="mt-1 truncate text-xs text-muted-foreground" title={item.hint}>
                  {item.hint}
                </p>
              </CardContent>
            </Card>
          );
        })}
      </div>

      {/* Profile readiness & upcoming assessments */}
      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader className="flex flex-row items-start justify-between gap-3">
            <div>
              <CardTitle>
                {profileComplete ? "Profile ready" : "Complete your profile"}
              </CardTitle>
              <CardDescription className="mt-1">
                {profileComplete
                  ? "Your account details and CV are saved and ready for applications."
                  : "Finish these steps so employers can review your profile."}
              </CardDescription>
            </div>
            {!loading && !error && (
              <Badge variant={profileComplete ? "hr" : "secondary"}>
                {completedSteps}/{totalSteps} done
              </Badge>
            )}
          </CardHeader>
          <CardContent className="space-y-4">
            <ul className="space-y-2 text-sm">
              <li className="flex items-center gap-2">
                {hasFullName ? (
                  <CheckCircle2 className="h-4 w-4 shrink-0 text-hr" />
                ) : (
                  <Circle className="h-4 w-4 shrink-0 text-muted-foreground" />
                )}
                <span className={hasFullName ? "text-foreground" : "text-muted-foreground"}>
                  Add your full name
                </span>
              </li>
              <li className="flex items-center gap-2">
                {cvUploaded ? (
                  <CheckCircle2 className="h-4 w-4 shrink-0 text-hr" />
                ) : (
                  <Circle className="h-4 w-4 shrink-0 text-muted-foreground" />
                )}
                <span className={cvUploaded ? "text-foreground" : "text-muted-foreground"}>
                  {cvUploaded
                    ? `CV Uploaded${summary?.cv.filename ? ` (${summary.cv.filename})` : ""}`
                    : "CV Not Uploaded"}
                </span>
              </li>
            </ul>
            <Button asChild variant={profileComplete ? "outline" : "student"} size="sm">
              <Link to="/student/profile">
                {profileComplete ? "Manage Profile & CV" : "Open Profile & CV"}
                <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            </Button>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Upcoming Assessments</CardTitle>
            <CardDescription>
              Assessments assigned to you will appear here along with deadlines and
              completed results.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <div className="flex flex-col items-center justify-center rounded-md border border-dashed bg-muted/30 px-4 py-8 text-center">
              <ClipboardCheck className="mb-2 h-6 w-6 text-muted-foreground" />
              <p className="text-sm font-medium text-foreground">
                No assessments assigned yet
              </p>
              <p className="mt-1 max-w-sm text-xs text-muted-foreground">
                Keep your CV up to date in Profile &amp; CV so you&apos;re ready when an
                assessment arrives.
              </p>
            </div>
          </CardContent>
        </Card>
      </div>
    </PortalShell>
  );
}
