import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  AlertCircle,
  ArrowRight,
  Briefcase,
  Building2,
  Calendar,
  CheckCircle2,
  ClipboardCheck,
  Clock,
  FileText,
  Loader2,
  RefreshCw,
  Search,
  XCircle,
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
import { Input } from "@/components/ui/input";
import {
  ASSESSMENT_STATE_BADGE,
  PROGRESS_STAGES,
  RECRUITMENT_STATUS_OPTIONS,
  getRecruitmentStatusMeta,
} from "@/lib/recruitmentStatus";
import { listStudentApplications } from "@/services/jobAssessmentService";
import type { ResultBand, StudentApplicationItem } from "@/types/jobAssessment";

const BAND_BADGE: Record<ResultBand, string> = {
  PASS: "border-emerald-500/40 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300",
  BORDERLINE: "border-amber-500/40 bg-amber-500/10 text-amber-700 dark:text-amber-300",
  FAIL: "border-rose-500/40 bg-rose-500/10 text-rose-700 dark:text-rose-300",
};

function formatDate(iso: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

function ApplicationTimeline({ app }: { app: StudentApplicationItem }) {
  const meta = getRecruitmentStatusMeta(app.application_status);
  const isNegativeTerminal =
    app.application_status === "rejected" ||
    app.application_status === "withdrawn" ||
    app.application_status === "application_closed";

  if (isNegativeTerminal) {
    return (
      <div className="flex items-center gap-2 rounded-lg border border-dashed bg-muted/30 px-3 py-2 text-xs text-muted-foreground">
        <XCircle className="h-4 w-4 shrink-0 text-muted-foreground" />
        <span>
          Recruitment workflow ended at{" "}
          <strong className="text-foreground">{meta.label}</strong>.
        </span>
      </div>
    );
  }

  const currentStage = meta.stageIndex;
  return (
    <div className="overflow-x-auto pb-1">
      <div className="flex min-w-[540px] items-center justify-between gap-1">
        {PROGRESS_STAGES.map((step, idx) => {
          const completed = idx < currentStage || (app.application_status === "hired" && idx === currentStage);
          const active = idx === currentStage && app.application_status !== "hired";
          return (
            <div key={step.status} className="flex flex-1 flex-col items-center gap-1.5">
              <div className="flex w-full items-center">
                <div
                  className={`h-0.5 flex-1 ${
                    idx === 0
                      ? "bg-transparent"
                      : idx <= currentStage
                        ? "bg-student"
                        : "bg-border"
                  }`}
                />
                <div
                  className={`flex h-5 w-5 shrink-0 items-center justify-center rounded-full border text-[10px] font-semibold transition-colors ${
                    completed
                      ? "border-student bg-student text-white"
                      : active
                        ? "border-student bg-student/15 text-student ring-2 ring-student/25"
                        : "border-border bg-background text-muted-foreground"
                  }`}
                  aria-current={active ? "step" : undefined}
                >
                  {completed ? <CheckCircle2 className="h-3 w-3" /> : idx + 1}
                </div>
                <div
                  className={`h-0.5 flex-1 ${
                    idx === PROGRESS_STAGES.length - 1
                      ? "bg-transparent"
                      : idx < currentStage
                        ? "bg-student"
                        : "bg-border"
                  }`}
                />
              </div>
              <span
                className={`text-center text-[10px] leading-tight ${
                  completed || active
                    ? "font-medium text-foreground"
                    : "text-muted-foreground"
                }`}
              >
                {step.shortLabel}
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
}

export function StudentApplicationsPage() {
  const navigate = useNavigate();
  const [applications, setApplications] = useState<StudentApplicationItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [assessmentFilter, setAssessmentFilter] = useState("all");

  const loadApplications = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await listStudentApplications();
      setApplications(data.applications);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Unable to load your applications right now."
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadApplications();
  }, [loadApplications]);

  const counts = useMemo(() => {
    const pendingAssessment = applications.filter(
      (a) => a.assessment_status === "pending"
    ).length;
    const completedAssessment = applications.filter(
      (a) => a.assessment_status === "completed"
    ).length;
    const active = applications.filter((a) => !a.is_terminal).length;
    return {
      total: applications.length,
      pendingAssessment,
      completedAssessment,
      active,
    };
  }, [applications]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return applications.filter((a) => {
      if (statusFilter !== "all" && a.application_status !== statusFilter) {
        return false;
      }
      if (assessmentFilter === "pending" && a.assessment_status !== "pending") {
        return false;
      }
      if (assessmentFilter === "completed" && a.assessment_status !== "completed") {
        return false;
      }
      if (assessmentFilter === "not_required" && a.assessment_required) {
        return false;
      }
      if (!q) return true;
      return (
        a.job_title.toLowerCase().includes(q) ||
        (a.company_name || "").toLowerCase().includes(q)
      );
    });
  }, [applications, search, statusFilter, assessmentFilter]);

  const canStartOrResume = (app: StudentApplicationItem) =>
    app.assessment_required &&
    app.assessment_status === "pending" &&
    app.application_status === "applied";

  return (
    <PortalShell
      portal="student"
      pageTitle="My Applications"
      pageDescription="Track your submitted job applications, assessment progress, and recruitment updates."
      headerAction={
        <div className="flex items-center gap-2">
          <Button asChild variant="student" size="sm">
            <Link to="/student/jobs">
              <Briefcase className="h-3.5 w-3.5" />
              Explore Jobs
            </Link>
          </Button>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => void loadApplications()}
            disabled={loading}
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            <span className="hidden sm:inline">Refresh</span>
          </Button>
        </div>
      }
    >
      {/* Summary Strip */}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Total Applications</CardDescription>
            <CardTitle className="text-2xl">{counts.total}</CardTitle>
          </CardHeader>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Active Applications</CardDescription>
            <CardTitle className="text-2xl">{counts.active}</CardTitle>
          </CardHeader>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Assessments Pending</CardDescription>
            <CardTitle className="text-2xl">{counts.pendingAssessment}</CardTitle>
          </CardHeader>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Assessments Completed</CardDescription>
            <CardTitle className="text-2xl">{counts.completedAssessment}</CardTitle>
          </CardHeader>
        </Card>
      </div>

      {/* Filters */}
      <Card>
        <CardContent className="pt-6">
          <div className="grid gap-3 md:grid-cols-12">
            <div className="relative md:col-span-6">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
              <Input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search by job title or company…"
                className="pl-9"
              />
            </div>
            <div className="md:col-span-3">
              <select
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                aria-label="Filter by application status"
                className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm"
              >
                <option value="all">All Application Statuses</option>
                {RECRUITMENT_STATUS_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>
            <div className="md:col-span-3">
              <select
                value={assessmentFilter}
                onChange={(e) => setAssessmentFilter(e.target.value)}
                aria-label="Filter by assessment status"
                className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm"
              >
                <option value="all">All Assessment States</option>
                <option value="pending">Pending</option>
                <option value="completed">Completed</option>
                <option value="not_required">Not Required</option>
              </select>
            </div>
          </div>
        </CardContent>
      </Card>

      {error && (
        <Alert variant="destructive">
          <AlertCircle className="h-4 w-4" />
          <AlertTitle>Could not load applications</AlertTitle>
          <AlertDescription className="mt-1 flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
            <span>{error}</span>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => void loadApplications()}
            >
              Try Again
            </Button>
          </AlertDescription>
        </Alert>
      )}

      {loading ? (
        <div className="flex flex-col items-center justify-center gap-3 rounded-lg border bg-card py-16 text-muted-foreground">
          <Loader2 className="h-6 w-6 animate-spin text-student" />
          <p className="text-sm">Loading your applications…</p>
        </div>
      ) : applications.length === 0 ? (
        <Card>
          <CardContent className="flex flex-col items-center justify-center px-6 py-16 text-center">
            <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-full bg-student-soft text-student">
              <FileText className="h-6 w-6" />
            </div>
            <h3 className="text-sm font-semibold">No applications yet</h3>
            <p className="mt-1 max-w-md text-xs text-muted-foreground">
              Browse open jobs and apply to start tracking your recruitment progress here.
            </p>
            <Button asChild variant="student" size="sm" className="mt-4">
              <Link to="/student/jobs">
                Explore Jobs
                <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            </Button>
          </CardContent>
        </Card>
      ) : filtered.length === 0 ? (
        <Card>
          <CardContent className="flex flex-col items-center justify-center px-6 py-12 text-center">
            <h3 className="text-sm font-semibold">No matching applications</h3>
            <p className="mt-1 text-xs text-muted-foreground">
              Try adjusting your search or filter selections.
            </p>
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="mt-3"
              onClick={() => {
                setSearch("");
                setStatusFilter("all");
                setAssessmentFilter("all");
              }}
            >
              Clear Filters
            </Button>
          </CardContent>
        </Card>
      ) : (
        <div className="space-y-4">
          {filtered.map((app) => {
            const statusMeta = getRecruitmentStatusMeta(app.application_status);
            const assessmentBadge = app.assessment_status
              ? ASSESSMENT_STATE_BADGE[app.assessment_status]
              : null;

            return (
              <Card key={app.applicant_id} className="overflow-hidden">
                <CardHeader className="gap-3 pb-3">
                  <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-start">
                    <div className="min-w-0 space-y-1">
                      <CardTitle className="text-lg">{app.job_title}</CardTitle>
                      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
                        <span className="inline-flex items-center gap-1.5">
                          <Building2 className="h-3.5 w-3.5 text-student" />
                          {app.company_name || "Hiring Company"}
                        </span>
                        <span className="inline-flex items-center gap-1.5">
                          <Calendar className="h-3.5 w-3.5" />
                          Applied {formatDate(app.applied_at)}
                        </span>
                        {app.updated_at && (
                          <span className="inline-flex items-center gap-1.5">
                            <Clock className="h-3.5 w-3.5" />
                            Updated {formatDate(app.updated_at)}
                          </span>
                        )}
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center gap-2">
                      <Badge variant="outline" className={statusMeta.badgeClassName}>
                        {app.status_label || statusMeta.label}
                      </Badge>
                      {assessmentBadge ? (
                        <Badge variant="outline" className={assessmentBadge.className}>
                          <ClipboardCheck className="mr-1 h-3 w-3" />
                          Assessment: {assessmentBadge.label}
                        </Badge>
                      ) : (
                        <Badge variant="secondary" className="text-xs">
                          No Assessment Required
                        </Badge>
                      )}
                    </div>
                  </div>
                </CardHeader>

                <CardContent className="space-y-4">
                  {/* Recruitment Status Description */}
                  <div className="rounded-lg border bg-muted/25 px-3.5 py-2.5 text-xs">
                    <span className="font-medium text-foreground">
                      {app.status_label || statusMeta.label}:
                    </span>{" "}
                    <span className="text-muted-foreground">
                      {app.status_description || statusMeta.description}
                    </span>
                  </div>

                  {/* Progress Timeline */}
                  <ApplicationTimeline app={app} />

                  {/* Assessment Summary & Action Row */}
                  <div className="flex flex-col justify-between gap-3 border-t pt-3 sm:flex-row sm:items-center">
                    <div className="flex flex-wrap items-center gap-2 text-xs">
                      {app.assessment_status === "completed" &&
                      app.overall_score !== null &&
                      app.marks_obtained !== null ? (
                        <>
                          <span className="text-muted-foreground">Assessment Score:</span>
                          <span className="font-semibold text-foreground">
                            {app.marks_obtained}/{app.total_marks || 30} (
                            {Math.round(app.overall_score)}%)
                          </span>
                          {app.result_band && (
                            <Badge variant="outline" className={BAND_BADGE[app.result_band]}>
                              {app.result_band}
                            </Badge>
                          )}
                          {app.auto_submitted && (
                            <Badge variant="secondary" className="text-[10px]">
                              Auto-submitted
                            </Badge>
                          )}
                        </>
                      ) : app.assessment_status === "pending" ? (
                        <span className="text-muted-foreground">
                          {app.assessment_in_progress
                            ? "Your timed assessment is currently in progress."
                            : "Assessment pending — complete it when you are ready (15 mins, 30 MCQs)."}
                        </span>
                      ) : (
                        <span className="text-muted-foreground">
                          No skill assessment is required for this position.
                        </span>
                      )}
                    </div>

                    <div className="flex flex-wrap items-center gap-2">
                      {app.assessment_status === "completed" && app.assessment_id && (
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          onClick={() =>
                            navigate(`/student/job-assessments/${app.assessment_id}/result`)
                          }
                        >
                          <CheckCircle2 className="h-3.5 w-3.5" />
                          View Result
                        </Button>
                      )}
                      {canStartOrResume(app) && (
                        <Button
                          type="button"
                          variant="student"
                          size="sm"
                          onClick={() => {
                            if (app.assessment_in_progress && app.assessment_id) {
                              navigate(`/student/job-assessments/${app.assessment_id}/take`);
                            } else {
                              navigate(`/student/jobs/${app.job_id}/assessment`);
                            }
                          }}
                        >
                          <ClipboardCheck className="h-3.5 w-3.5" />
                          {app.assessment_in_progress
                            ? "Resume Assessment"
                            : "Start Assessment"}
                        </Button>
                      )}
                    </div>
                  </div>
                </CardContent>
              </Card>
            );
          })}
        </div>
      )}
    </PortalShell>
  );
}
