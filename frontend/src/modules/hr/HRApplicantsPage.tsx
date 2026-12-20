import { useCallback, useEffect, useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  ClipboardCheck,
  ExternalLink,
  Eye,
  FileText,
  GitCompare,
  Loader2,
  RefreshCw,
  Search,
  ShieldAlert,
  Users,
  X,
  XCircle,
} from "lucide-react";
import { toast } from "sonner";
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
import { Label } from "@/components/ui/label";
import { Separator } from "@/components/ui/separator";
import {
  ASSESSMENT_STATE_BADGE,
  RECRUITMENT_STATUS_OPTIONS,
  formatRecruitmentStatus,
  getRecruitmentStatusMeta,
  normalizeRecruitmentStatus,
} from "@/lib/recruitmentStatus";
import {
  compareHRApplicants,
  getHRApplicantDetail,
  listHRApplicants,
  updateHRApplicantStatus,
} from "@/services/jobAssessmentService";
import type {
  ApplicantSortBy,
  HRApplicantDetail,
  HRApplicantJobOption,
  HRApplicantSummary,
  HRRecruitmentStatus,
  ResultBand,
} from "@/types/jobAssessment";

const BAND_BADGE: Record<ResultBand, { label: string; className: string }> = {
  PASS: {
    label: "PASS",
    className: "border-emerald-500/40 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300",
  },
  BORDERLINE: {
    label: "BORDERLINE",
    className: "border-amber-500/40 bg-amber-500/10 text-amber-700 dark:text-amber-300",
  },
  FAIL: {
    label: "FAIL",
    className: "border-rose-500/40 bg-rose-500/10 text-rose-700 dark:text-rose-300",
  },
};

export function HRApplicantsPage() {
  const [applicants, setApplicants] = useState<HRApplicantSummary[]>([]);
  const [jobs, setJobs] = useState<HRApplicantJobOption[]>([]);
  const [countsByStatus, setCountsByStatus] = useState<Record<string, number>>({});
  const [countsByAssessment, setCountsByAssessment] = useState<Record<string, number>>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [jobFilter, setJobFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [bandFilter, setBandFilter] = useState("all");
  const [search, setSearch] = useState("");
  const [sortBy, setSortBy] = useState<ApplicantSortBy>("applied_desc");

  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [comparing, setComparing] = useState(false);
  const [compareData, setCompareData] = useState<HRApplicantDetail[] | null>(null);

  const [detailLoading, setDetailLoading] = useState(false);
  const [detail, setDetail] = useState<HRApplicantDetail | null>(null);
  const [updatingIds, setUpdatingIds] = useState<Set<string>>(() => new Set());

  const loadApplicants = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await listHRApplicants({
        job_id: jobFilter || undefined,
        status: statusFilter,
        result_band: bandFilter,
        search,
        sort_by: sortBy,
      });
      setApplicants(data.applicants);
      setJobs(data.jobs);
      setCountsByStatus(data.counts_by_status);
      setCountsByAssessment(data.counts_by_assessment || {});
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load applicants.");
    } finally {
      setLoading(false);
    }
  }, [jobFilter, statusFilter, bandFilter, search, sortBy]);

  useEffect(() => {
    void loadApplicants();
  }, [loadApplicants]);

  function toggleSelected(id: string) {
    setSelectedIds((prev) => {
      if (prev.includes(id)) return prev.filter((x) => x !== id);
      if (prev.length >= 4) {
        toast.info("You can compare up to 4 candidates at a time.");
        return prev;
      }
      return [...prev, id];
    });
  }

  async function openDetail(applicantId: string) {
    setDetailLoading(true);
    setDetail(null);
    try {
      const data = await getHRApplicantDetail(applicantId);
      setDetail(data);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not load candidate details.");
    } finally {
      setDetailLoading(false);
    }
  }

  async function handleCompare() {
    if (selectedIds.length < 2) return;
    setComparing(true);
    try {
      const data = await compareHRApplicants(selectedIds);
      setCompareData(data.candidates);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not compare candidates.");
    } finally {
      setComparing(false);
    }
  }

  async function handleStatusChange(applicantId: string, newStatus: HRRecruitmentStatus) {
    if (updatingIds.has(applicantId)) return;
    setUpdatingIds((prev) => {
      const next = new Set(prev);
      next.add(applicantId);
      return next;
    });
    try {
      const res = await updateHRApplicantStatus(applicantId, newStatus);
      toast.success(`Application status updated to ${formatRecruitmentStatus(newStatus)}.`);
      setApplicants((prev) =>
        prev.map((row) =>
          row.applicant_id === applicantId
            ? { ...row, status: res.status, updated_by_hr_at: res.updated_by_hr_at }
            : row
        )
      );
      setDetail((prev) =>
        prev && prev.applicant_id === applicantId
          ? { ...prev, status: res.status, updated_by_hr_at: res.updated_by_hr_at }
          : prev
      );
      await loadApplicants();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not update candidate status.");
    } finally {
      setUpdatingIds((prev) => {
        const next = new Set(prev);
        next.delete(applicantId);
        return next;
      });
    }
  }

  const totalAll = Object.values(countsByStatus).reduce((a, b) => a + b, 0);

  return (
    <PortalShell
      portal="hr"
      pageTitle="Applicant Management"
      pageDescription="Review candidates, timed 30-MCQ assessment results, and hiring decisions."
      headerAction={
        <div className="flex items-center gap-2">
          {selectedIds.length >= 2 && (
            <Button
              type="button"
              variant="hr"
              size="sm"
              disabled={comparing}
              onClick={() => void handleCompare()}
            >
              {comparing ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <GitCompare className="h-3.5 w-3.5" />
              )}
              Compare ({selectedIds.length})
            </Button>
          )}
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => void loadApplicants()}
            disabled={loading}
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            <span className="hidden sm:inline">Refresh</span>
          </Button>
        </div>
      }
    >
      {/* Summary KPIs */}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Total Applicants</CardDescription>
            <CardTitle className="text-2xl">{totalAll}</CardTitle>
          </CardHeader>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Assessment Completed</CardDescription>
            <CardTitle className="text-2xl">
              {countsByAssessment["completed"] || 0}
            </CardTitle>
          </CardHeader>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Shortlisted</CardDescription>
            <CardTitle className="text-2xl">{countsByStatus["shortlisted"] || 0}</CardTitle>
          </CardHeader>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Interview Scheduled</CardDescription>
            <CardTitle className="text-2xl">
              {countsByStatus["interview_scheduled"] || 0}
            </CardTitle>
          </CardHeader>
        </Card>
      </div>

      {/* Filters */}
      <Card>
        <CardContent className="pt-6">
          <div className="grid gap-3 md:grid-cols-12">
            <div className="relative md:col-span-4">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
              <Input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search name, email, or job…"
                className="pl-9"
              />
            </div>

            <div className="md:col-span-2">
              <select
                value={jobFilter}
                onChange={(e) => setJobFilter(e.target.value)}
                aria-label="Filter by job"
                className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm"
              >
                <option value="">All Jobs</option>
                {jobs.map((j) => (
                  <option key={j.id} value={j.id}>
                    {j.title}
                  </option>
                ))}
              </select>
            </div>

            <div className="md:col-span-2">
              <select
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                aria-label="Filter by application or assessment status"
                className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm"
              >
                <option value="all">All Statuses</option>
                <optgroup label="Application Status">
                  {RECRUITMENT_STATUS_OPTIONS.map((o) => (
                    <option key={o.value} value={o.value}>
                      {o.label}
                    </option>
                  ))}
                </optgroup>
                <optgroup label="Assessment Status">
                  <option value="assessment_pending">Assessment Pending</option>
                  <option value="assessment_completed">Assessment Completed</option>
                </optgroup>
              </select>
            </div>

            <div className="md:col-span-2">
              <select
                value={bandFilter}
                onChange={(e) => setBandFilter(e.target.value)}
                aria-label="Filter by result band"
                className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm"
              >
                <option value="all">All Results</option>
                <option value="PASS">PASS (≥70%)</option>
                <option value="BORDERLINE">BORDERLINE (50–69%)</option>
                <option value="FAIL">FAIL (&lt;50%)</option>
              </select>
            </div>

            <div className="md:col-span-2">
              <select
                value={sortBy}
                onChange={(e) => setSortBy(e.target.value as ApplicantSortBy)}
                aria-label="Sort applicants"
                className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm"
              >
                <option value="applied_desc">Newest Applied</option>
                <option value="score_desc">Highest Score</option>
                <option value="score_asc">Lowest Score</option>
                <option value="name_asc">Name (A–Z)</option>
              </select>
            </div>
          </div>
        </CardContent>
      </Card>

      {error && (
        <Alert variant="destructive">
          <AlertCircle className="h-4 w-4" />
          <AlertTitle>Could not load applicants</AlertTitle>
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}

      {loading ? (
        <div className="flex flex-col items-center justify-center gap-3 rounded-lg border bg-card py-16 text-muted-foreground">
          <Loader2 className="h-6 w-6 animate-spin text-hr" />
          <p className="text-sm">Loading applicants…</p>
        </div>
      ) : applicants.length === 0 ? (
        <Card>
          <CardContent className="flex flex-col items-center justify-center px-6 py-16 text-center">
            <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-full bg-hr-soft text-hr">
              <Users className="h-6 w-6" />
            </div>
            <h3 className="text-sm font-semibold">No matching applicants</h3>
            <p className="mt-1 max-w-md text-xs text-muted-foreground">
              Once students apply to your published jobs, they will appear here with their assessment scores and review details.
            </p>
          </CardContent>
        </Card>
      ) : (
        <Card>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b bg-muted/40 text-xs uppercase text-muted-foreground">
                <tr>
                  <th className="w-10 px-4 py-3">
                    <span className="sr-only">Compare</span>
                  </th>
                  <th className="px-4 py-3">Candidate</th>
                  <th className="px-4 py-3">Job</th>
                  <th className="px-4 py-3">Assessment</th>
                  <th className="px-4 py-3">Application Status</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {applicants.map((a) => {
                  const band = a.result_band ? BAND_BADGE[a.result_band] : null;
                  const checked = selectedIds.includes(a.applicant_id);
                  const rowStatus = normalizeRecruitmentStatus(a.status);
                  const isRowUpdating = updatingIds.has(a.applicant_id);
                  const statusMeta = getRecruitmentStatusMeta(rowStatus);
                  return (
                    <tr key={a.applicant_id} className="hover:bg-muted/30">
                      <td className="px-4 py-3">
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={() => toggleSelected(a.applicant_id)}
                          aria-label={`Select ${a.student_name} for comparison`}
                          className="h-4 w-4 rounded border-input accent-current"
                        />
                      </td>
                      <td className="px-4 py-3">
                        <div className="font-medium text-foreground">{a.student_name}</div>
                        <div className="text-xs text-muted-foreground">{a.student_email}</div>
                      </td>
                      <td className="px-4 py-3 text-xs">{a.job_title}</td>
                      <td className="px-4 py-3">
                        {a.assessment_status === "completed" &&
                        a.overall_score !== null &&
                        a.marks_obtained !== null ? (
                          <div className="flex flex-wrap items-center gap-1.5">
                            <Badge variant="outline" className={ASSESSMENT_STATE_BADGE.completed.className}>
                              Completed
                            </Badge>
                            <span className="font-semibold">
                              {a.marks_obtained}/{a.total_marks || 30} ({Math.round(a.overall_score)}%)
                            </span>
                            {band && (
                              <Badge variant="outline" className={band.className}>
                                {band.label}
                              </Badge>
                            )}
                            {a.auto_submitted && (
                              <Badge variant="secondary" className="text-[10px]">
                                Auto-submitted
                              </Badge>
                            )}
                          </div>
                        ) : a.assessment_status === "pending" ? (
                          <div className="flex flex-wrap items-center gap-1.5">
                            <Badge variant="outline" className={ASSESSMENT_STATE_BADGE.pending.className}>
                              Pending
                            </Badge>
                            {a.assessment_in_progress && (
                              <Badge variant="secondary" className="text-[10px]">
                                In Progress
                              </Badge>
                            )}
                          </div>
                        ) : (
                          <span className="text-xs text-muted-foreground">Not required</span>
                        )}
                      </td>
                      <td className="px-4 py-3">
                        <div className="flex items-center gap-2">
                          <select
                            value={rowStatus}
                            disabled={isRowUpdating}
                            aria-label={`Application status for ${a.student_name}`}
                            onChange={(e) => {
                              const nextVal = e.target.value as HRRecruitmentStatus;
                              if (nextVal && nextVal !== rowStatus) {
                                void handleStatusChange(a.applicant_id, nextVal);
                              }
                            }}
                            className={`flex h-9 min-w-[180px] rounded-md border bg-background px-2.5 py-1 text-xs font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-60 ${statusMeta.badgeClassName}`}
                          >
                            {RECRUITMENT_STATUS_OPTIONS.map((o) => (
                              <option
                                key={o.value}
                                value={o.value}
                                className="bg-background text-foreground"
                              >
                                {o.label}
                              </option>
                            ))}
                          </select>
                          {isRowUpdating && (
                            <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin text-muted-foreground" />
                          )}
                        </div>
                      </td>
                      <td className="px-4 py-3 text-right">
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          onClick={() => void openDetail(a.applicant_id)}
                        >
                          <Eye className="h-3.5 w-3.5" />
                          View Details
                        </Button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {/* Candidate Detail Modal */}
      {(detailLoading || detail) && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-background/80 p-4 backdrop-blur-sm"
          role="dialog"
          aria-modal="true"
          onClick={(e) => {
            if (e.target === e.currentTarget) {
              setDetail(null);
              setDetailLoading(false);
            }
          }}
        >
          <div className="flex max-h-[90vh] w-full max-w-3xl flex-col overflow-hidden rounded-xl border bg-card shadow-xl">
            <div className="flex items-start justify-between gap-4 border-b px-6 py-4">
              <div>
                <h2 className="text-lg font-semibold">
                  {detail ? detail.student_name : "Loading Candidate…"}
                </h2>
                {detail && (
                  <p className="text-xs text-muted-foreground">
                    {detail.student_email} · {detail.job_title}
                  </p>
                )}
              </div>
              <Button
                variant="ghost"
                size="icon"
                onClick={() => {
                  setDetail(null);
                  setDetailLoading(false);
                }}
                aria-label="Close candidate details"
              >
                <X className="h-4 w-4" />
              </Button>
            </div>

            <div className="flex-1 space-y-5 overflow-y-auto px-6 py-5">
              {detailLoading || !detail ? (
                <div className="flex justify-center py-12">
                  <Loader2 className="h-6 w-6 animate-spin text-hr" />
                </div>
              ) : (
                <>
                  {/* Decision + CV bar */}
                  <div className="grid gap-3 rounded-lg border bg-muted/30 p-4 sm:grid-cols-2">
                    <div className="space-y-1.5">
                      <Label className="text-xs">Application Status (HR Controlled)</Label>
                      <select
                        value={normalizeRecruitmentStatus(detail.status)}
                        disabled={updatingIds.has(detail.applicant_id)}
                        onChange={(e) => {
                          const nextVal = e.target.value as HRRecruitmentStatus;
                          if (nextVal && nextVal !== normalizeRecruitmentStatus(detail.status)) {
                            void handleStatusChange(detail.applicant_id, nextVal);
                          }
                        }}
                        className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm disabled:cursor-not-allowed disabled:opacity-60"
                      >
                        {RECRUITMENT_STATUS_OPTIONS.map((o) => (
                          <option key={o.value} value={o.value}>
                            {o.label}
                          </option>
                        ))}
                      </select>
                      <p className="text-[11px] text-muted-foreground">
                        Assessment completion and scores never automatically change application status.
                      </p>
                    </div>
                    <div className="flex flex-col justify-between gap-2">
                      <span className="text-xs font-medium text-muted-foreground">Resume / CV</span>
                      {detail.cv_signed_url ? (
                        <Button asChild variant="outline" size="sm" className="w-fit">
                          <a href={detail.cv_signed_url} target="_blank" rel="noreferrer">
                            <FileText className="h-3.5 w-3.5" />
                            View Candidate CV
                            <ExternalLink className="h-3 w-3" />
                          </a>
                        </Button>
                      ) : (
                        <span className="text-xs text-muted-foreground">No CV attached.</span>
                      )}
                    </div>
                  </div>

                  {/* Assessment Summary */}
                  {detail.overall_score !== null && (
                    <div className="space-y-3 rounded-lg border p-4">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <ClipboardCheck className="h-4 w-4 text-hr" />
                          <h3 className="text-sm font-semibold">Assessment Score</h3>
                        </div>
                        <div className="flex items-center gap-2">
                          <span className="text-base font-bold">
                            {detail.marks_obtained}/{detail.total_marks || 30} (
                            {Math.round(detail.overall_score)}%)
                          </span>
                          {detail.result_band && (
                            <Badge variant="outline" className={BAND_BADGE[detail.result_band].className}>
                              {detail.result_band}
                            </Badge>
                          )}
                        </div>
                      </div>
                      {detail.ai_feedback && (
                        <p className="text-xs text-muted-foreground">{detail.ai_feedback}</p>
                      )}
                      {Object.keys(detail.skill_breakdown).length > 0 && (
                        <div className="grid gap-2 sm:grid-cols-2">
                          {Object.entries(detail.skill_breakdown).map(([skill, stats]) => (
                            <div
                              key={skill}
                              className="flex items-center justify-between rounded-md border bg-muted/20 px-3 py-2 text-xs"
                            >
                              <span className="font-medium">{skill}</span>
                              <span>
                                {stats.correct ?? 0}/{stats.total ?? 0} (
                                {Math.round(Number(stats.percentage ?? 0))}%)
                              </span>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  )}

                  {/* Advisory Integrity Timeline */}
                  <div className="space-y-2 rounded-lg border p-4">
                    <div className="flex items-center gap-2">
                      <ShieldAlert className="h-4 w-4 text-amber-600" />
                      <h3 className="text-sm font-semibold">
                        Integrity Events (Advisory Only)
                      </h3>
                    </div>
                    <p className="text-[11px] text-muted-foreground">
                      These browser focus signals are informational only and do not automatically penalize or fail candidates.
                    </p>
                    {detail.integrity_events.length === 0 ? (
                      <p className="text-xs text-muted-foreground">No advisory events recorded.</p>
                    ) : (
                      <ul className="space-y-1 text-xs">
                        {detail.integrity_events.map((ev) => (
                          <li
                            key={ev.id}
                            className="flex items-center justify-between rounded border bg-muted/20 px-3 py-1.5"
                          >
                            <span className="font-medium capitalize">
                              {ev.event_type.replace(/_/g, " ")}
                            </span>
                            <span className="text-muted-foreground">
                              {new Date(ev.occurred_at).toLocaleTimeString()}
                            </span>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>

                  {/* HR-only Question Review */}
                  {detail.question_reviews.length > 0 && (
                    <div className="space-y-2">
                      <Separator />
                      <h3 className="text-sm font-semibold">
                        Question-by-Question Review (Recruiter Only)
                      </h3>
                      <div className="space-y-2">
                        {detail.question_reviews.map((qr) => (
                          <div key={qr.question_id} className="rounded-lg border p-3 text-xs">
                            <div className="flex items-start justify-between gap-2">
                              <span className="font-medium">
                                Q{qr.order_index + 1}. {qr.question_text}
                              </span>
                              {qr.is_correct ? (
                                <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" />
                              ) : (
                                <XCircle className="h-4 w-4 shrink-0 text-rose-600" />
                              )}
                            </div>
                            <p className="mt-1 text-muted-foreground">
                              Candidate: <strong>{qr.selected_option || "Unanswered"}</strong> ·
                              Correct: <strong>{qr.correct_option}</strong> · Skill: {qr.skill_name}
                            </p>
                            {qr.explanation && (
                              <p className="mt-1 rounded bg-muted/40 px-2 py-1 text-[11px] text-muted-foreground">
                                {qr.explanation}
                              </p>
                            )}
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                </>
              )}
            </div>
          </div>
        </div>
      )}

      {/* Candidate Comparison Modal */}
      {compareData && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-background/80 p-4 backdrop-blur-sm"
          role="dialog"
          aria-modal="true"
          onClick={(e) => {
            if (e.target === e.currentTarget) setCompareData(null);
          }}
        >
          <div className="flex max-h-[90vh] w-full max-w-5xl flex-col overflow-hidden rounded-xl border bg-card shadow-xl">
            <div className="flex items-center justify-between border-b px-6 py-4">
              <h2 className="text-lg font-semibold">Candidate Comparison</h2>
              <Button variant="ghost" size="icon" onClick={() => setCompareData(null)}>
                <X className="h-4 w-4" />
              </Button>
            </div>
            <div className="flex-1 overflow-auto p-6">
              <div
                className="grid gap-4"
                style={{ gridTemplateColumns: `repeat(${compareData.length}, minmax(220px, 1fr))` }}
              >
                {compareData.map((c) => (
                  <Card key={c.applicant_id}>
                    <CardHeader className="pb-3">
                      <CardTitle className="text-base">{c.student_name}</CardTitle>
                      <CardDescription className="text-xs">{c.job_title}</CardDescription>
                    </CardHeader>
                    <CardContent className="space-y-3 text-xs">
                      <div className="flex justify-between">
                        <span className="text-muted-foreground">Application Status</span>
                        <Badge variant="outline" className={getRecruitmentStatusMeta(c.status).badgeClassName}>
                          {formatRecruitmentStatus(c.status)}
                        </Badge>
                      </div>
                      <div className="flex justify-between">
                        <span className="text-muted-foreground">Assessment</span>
                        {c.assessment_status ? (
                          <Badge variant="outline" className={ASSESSMENT_STATE_BADGE[c.assessment_status].className}>
                            {ASSESSMENT_STATE_BADGE[c.assessment_status].label}
                          </Badge>
                        ) : (
                          <span>Not required</span>
                        )}
                      </div>
                      <div className="flex justify-between">
                        <span className="text-muted-foreground">Score</span>
                        <span className="font-semibold">
                          {c.marks_obtained !== null
                            ? `${c.marks_obtained}/30 (${Math.round(c.overall_score || 0)}%)`
                            : "Pending"}
                        </span>
                      </div>
                      <div className="flex justify-between">
                        <span className="text-muted-foreground">Result</span>
                        {c.result_band ? (
                          <Badge variant="outline" className={BAND_BADGE[c.result_band].className}>
                            {c.result_band}
                          </Badge>
                        ) : (
                          <span>—</span>
                        )}
                      </div>
                      <div className="flex justify-between">
                        <span className="text-muted-foreground">Advisory Events</span>
                        <span>{c.integrity_event_count}</span>
                      </div>
                      {c.strengths.length > 0 && (
                        <div>
                          <span className="font-medium text-emerald-700 dark:text-emerald-300">
                            Strengths:
                          </span>{" "}
                          {c.strengths.join(", ")}
                        </div>
                      )}
                      {c.weaknesses.length > 0 && (
                        <div>
                          <span className="font-medium text-rose-700 dark:text-rose-300">
                            Weaknesses:
                          </span>{" "}
                          {c.weaknesses.join(", ")}
                        </div>
                      )}
                    </CardContent>
                  </Card>
                ))}
              </div>
            </div>
          </div>
        </div>
      )}
    </PortalShell>
  );
}
