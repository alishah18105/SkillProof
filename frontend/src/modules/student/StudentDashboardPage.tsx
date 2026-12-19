import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  AlertCircle,
  ArrowRight,
  Award,
  Briefcase,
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

  const extractionStatus = summary?.cv_extraction?.status;
  const cvStatusHint = loading
    ? "Loading your saved CV"
    : error
      ? "Could not verify status"
      : !cvUploaded
        ? "Upload in Profile & CV"
        : extractionStatus === "succeeded"
          ? `Extracted ${summary?.cv_extraction.extracted_skills_count ?? 0} skill(s)`
          : extractionStatus === "failed"
            ? "Analysis failed — retry in Profile"
            : summary?.cv.filename || "Ready for skill extraction";

  const completion = summary?.profile_completion;
  const hasFullName = completion
    ? completion.has_full_name
    : Boolean(profile?.full_name && profile.full_name.trim().length >= 2);
  const hasConfirmedSkills = Boolean(summary?.skills?.has_confirmed_skills);
  const completedSteps = completion
    ? completion.completed_steps
    : Number(hasFullName);
  const totalSteps = completion ? completion.total_steps : 3;
  const profileComplete = !loading && !error && completedSteps >= totalSteps;

  const skillCategories = Object.entries(summary?.skills?.by_category ?? {});
  const jobMatches = summary?.job_matches ?? [];

  const metrics = [
    {
      label: "Confirmed Skills",
      value: loading ? "…" : String(summary?.stats.confirmed_skills ?? 0),
      hint: hasConfirmedSkills
        ? "Used for job matching"
        : "Confirm in Profile & CV",
      icon: Sparkles,
    },
    {
      label: "Available Jobs",
      value: loading ? "…" : String(summary?.stats.available_jobs ?? 0),
      hint: "Open published roles",
      icon: Briefcase,
    },
    {
      label: "Verified Skills",
      value: String(summary?.stats.verified_skills ?? 0),
      hint: "Earned from assessments",
      icon: Award,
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
      pageDescription="Track your profile readiness, confirmed skills, and job matches."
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
                ? `Signed in as ${profile.email}. Review your skills and discover matching jobs.`
                : "Review your skills and discover matching jobs."}
            </CardDescription>
          </div>
          <Button asChild variant="outline" size="sm">
            <Link to="/student/jobs">Explore Jobs</Link>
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

      {/* Skills by category & Job matches */}
      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader className="flex flex-row items-start justify-between gap-2">
            <div>
              <CardTitle>Confirmed Skills by Category</CardTitle>
              <CardDescription className="mt-1">
                {hasConfirmedSkills
                  ? "Self-confirmed from your CV review or added manually."
                  : "Complete your CV skill review to populate your skill profile."}
              </CardDescription>
            </div>
            <Button asChild variant="outline" size="sm">
              <Link to="/student/profile">Edit Skills</Link>
            </Button>
          </CardHeader>
          <CardContent>
            {loading ? (
              <div className="flex items-center gap-2 py-6 text-xs text-muted-foreground">
                <Loader2 className="h-4 w-4 animate-spin text-student" />
                Loading skills…
              </div>
            ) : skillCategories.length === 0 ? (
              <div className="rounded-md border border-dashed bg-muted/30 px-4 py-8 text-center">
                <p className="text-sm font-medium text-foreground">
                  No confirmed skills yet
                </p>
                <p className="mt-1 text-xs text-muted-foreground">
                  Upload and analyze your CV, then confirm your skills in Profile &amp; CV.
                </p>
              </div>
            ) : (
              <div className="space-y-3">
                {skillCategories.map(([cat, names]) => (
                  <div key={cat} className="space-y-1.5">
                    <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                      {cat}
                    </p>
                    <div className="flex flex-wrap gap-1.5">
                      {names.map((name) => (
                        <Badge key={`${cat}-${name}`} variant="student">
                          {name}
                        </Badge>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex flex-row items-start justify-between gap-2">
            <div>
              <CardTitle>Job Match Overview</CardTitle>
              <CardDescription className="mt-1">
                {hasConfirmedSkills
                  ? "How your confirmed skills compare against open roles."
                  : "Complete your CV skill review to see your job match."}
              </CardDescription>
            </div>
            <Button asChild variant="outline" size="sm">
              <Link to="/student/jobs">View All</Link>
            </Button>
          </CardHeader>
          <CardContent>
            {loading ? (
              <div className="flex items-center gap-2 py-6 text-xs text-muted-foreground">
                <Loader2 className="h-4 w-4 animate-spin text-student" />
                Calculating matches…
              </div>
            ) : jobMatches.length === 0 ? (
              <div className="rounded-md border border-dashed bg-muted/30 px-4 py-8 text-center text-xs text-muted-foreground">
                No published jobs available right now.
              </div>
            ) : (
              <div className="space-y-3">
                {jobMatches.map((jm) => (
                  <div
                    key={jm.job_id}
                    className="space-y-2 rounded-md border bg-card p-3"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <p className="truncate text-sm font-medium text-foreground">
                          {jm.title}
                        </p>
                        <p className="truncate text-xs text-muted-foreground">
                          {jm.company_name || "Hiring Company"}
                        </p>
                      </div>
                      {jm.match_percentage !== null ? (
                        <Badge
                          variant={
                            jm.match_percentage >= 75
                              ? "hr"
                              : jm.match_percentage >= 40
                                ? "student"
                                : "outline"
                          }
                        >
                          {jm.match_percentage}% match
                        </Badge>
                      ) : (
                        <Badge variant="outline">Review skills</Badge>
                      )}
                    </div>
                    {jm.missing_skills.length > 0 && (
                      <div className="flex flex-wrap items-center gap-1">
                        <span className="text-[11px] text-muted-foreground">
                          Missing:
                        </span>
                        {jm.missing_skills.map((ms) => (
                          <Badge
                            key={`${jm.job_id}-${ms}`}
                            variant="destructive"
                            className="px-1.5 py-0 text-[10px]"
                          >
                            {ms} ✕
                          </Badge>
                        ))}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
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
                  ? "Your account details, CV, and confirmed skills are saved."
                  : "Finish these steps to unlock accurate job matching."}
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
              <li className="flex items-center gap-2">
                {hasConfirmedSkills ? (
                  <CheckCircle2 className="h-4 w-4 shrink-0 text-hr" />
                ) : (
                  <Circle className="h-4 w-4 shrink-0 text-muted-foreground" />
                )}
                <span
                  className={
                    hasConfirmedSkills ? "text-foreground" : "text-muted-foreground"
                  }
                >
                  {hasConfirmedSkills
                    ? `${summary?.stats.confirmed_skills} skill(s) confirmed`
                    : "Review and confirm extracted skills"}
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
          <CardHeader className="flex flex-row items-start justify-between gap-2">
            <div>
              <CardTitle>Skill Self-Assessments</CardTitle>
              <CardDescription className="mt-1">
                Practice your confirmed skills and track improvement across attempts.
                Self-assessments do not mark skills as professionally verified.
              </CardDescription>
            </div>
            <Button asChild variant="outline" size="sm">
              <Link to="/student/assessments">Open</Link>
            </Button>
          </CardHeader>
          <CardContent>
            {summary?.self_assessments?.latest ? (
              <div className="space-y-3 rounded-md border bg-muted/20 p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="min-w-0">
                    <p className="truncate text-sm font-medium text-foreground">
                      {summary.self_assessments.latest.title}
                    </p>
                    <p className="text-xs text-muted-foreground">
                      {summary.self_assessments.completed} completed •{" "}
                      {summary.self_assessments.in_progress} in progress
                    </p>
                  </div>
                  {summary.self_assessments.latest.status === "in_progress" ? (
                    <Badge variant="student">In Progress</Badge>
                  ) : summary.self_assessments.latest.overall_score !== null ? (
                    <Badge variant="secondary">
                      {summary.self_assessments.latest.overall_score.toFixed(0)}% (Self-Assessed)
                    </Badge>
                  ) : (
                    <Badge variant="outline">{summary.self_assessments.latest.status}</Badge>
                  )}
                </div>
                <Button asChild variant="student" size="sm">
                  <Link
                    to={
                      summary.self_assessments.latest.status === "in_progress"
                        ? `/student/assessments/${summary.self_assessments.latest.id}/take`
                        : summary.self_assessments.latest.overall_score !== null
                          ? `/student/assessments/${summary.self_assessments.latest.id}/result`
                          : "/student/assessments"
                    }
                  >
                    {summary.self_assessments.latest.status === "in_progress"
                      ? "Resume Assessment"
                      : "View Latest Report"}
                    <ArrowRight className="h-3.5 w-3.5" />
                  </Link>
                </Button>
              </div>
            ) : (
              <div className="flex flex-col items-center justify-center rounded-md border border-dashed bg-muted/30 px-4 py-8 text-center">
                <ClipboardCheck className="mb-2 h-6 w-6 text-muted-foreground" />
                <p className="text-sm font-medium text-foreground">
                  No self-assessments taken yet
                </p>
                <p className="mt-1 max-w-sm text-xs text-muted-foreground">
                  Select up to 5 confirmed skills to practice with AI-generated MCQs.
                </p>
                <Button asChild variant="student" size="sm" className="mt-4">
                  <Link to="/student/assessments">
                    Start Self-Assessment
                    <ArrowRight className="h-3.5 w-3.5" />
                  </Link>
                </Button>
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </PortalShell>
  );
}
