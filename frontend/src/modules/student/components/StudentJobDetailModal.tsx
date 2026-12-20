import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  AlertCircle,
  ArrowRight,
  Briefcase,
  Building2,
  Calendar,
  CheckCircle2,
  ClipboardCheck,
  Clock,
  DollarSign,
  Globe,
  Loader2,
  MapPin,
  X,
} from "lucide-react";
import { toast } from "sonner";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Separator } from "@/components/ui/separator";
import { formatRecruitmentStatus } from "@/lib/recruitmentStatus";
import { applyForStudentJob } from "@/services/jobAssessmentService";
import { getStudentPublishedJob } from "@/services/jobService";
import type { StudentJob } from "@/types/job";

interface StudentJobDetailModalProps {
  jobId: string | null;
  initialJob: StudentJob | null;
  onClose: () => void;
  onUnavailable?: () => void;
  onApplied?: () => void;
}

export function StudentJobDetailModal({
  jobId,
  initialJob,
  onClose,
  onUnavailable,
  onApplied,
}: StudentJobDetailModalProps) {
  const navigate = useNavigate();
  const [job, setJob] = useState<StudentJob | null>(initialJob);
  const [loading, setLoading] = useState(Boolean(jobId));
  const [applying, setApplying] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!jobId) {
      setJob(null);
      setError(null);
      setLoading(false);
      return;
    }

    let active = true;
    setJob(initialJob);
    setLoading(true);
    setError(null);

    getStudentPublishedJob(jobId)
      .then((fresh) => {
        if (active) setJob(fresh);
      })
      .catch((err) => {
        if (!active) return;
        setJob(null);
        setError(
          err instanceof Error
            ? err.message
            : "This job posting is no longer available."
        );
        onUnavailable?.();
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [jobId, initialJob, onUnavailable]);

  if (!jobId) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-background/80 p-4 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-labelledby="student-job-detail-title"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="flex max-h-[90vh] w-full max-w-2xl flex-col overflow-hidden rounded-xl border bg-card text-card-foreground shadow-xl">
        {/* Header */}
        <div className="flex items-start justify-between gap-4 border-b px-6 py-4">
          <div className="min-w-0">
            <h2
              id="student-job-detail-title"
              className="truncate text-lg font-semibold tracking-tight sm:text-xl"
            >
              {job?.title || "Job Details"}
            </h2>
            <p className="mt-1 inline-flex items-center gap-1.5 text-sm text-muted-foreground">
              <Building2 className="h-4 w-4 shrink-0 text-student" />
              <span>{job?.company_name || "Hiring Company"}</span>
            </p>
          </div>
          <Button
            type="button"
            variant="ghost"
            size="icon"
            onClick={onClose}
            aria-label="Close job details"
            className="shrink-0"
          >
            <X className="h-4 w-4" />
          </Button>
        </div>

        {/* Body */}
        <div className="flex-1 space-y-5 overflow-y-auto px-6 py-5">
          {error ? (
            <Alert variant="destructive">
              <AlertCircle className="h-4 w-4" />
              <AlertTitle>Job unavailable</AlertTitle>
              <AlertDescription>{error}</AlertDescription>
            </Alert>
          ) : loading && !job ? (
            <div className="flex flex-col items-center justify-center gap-3 py-12 text-muted-foreground">
              <Loader2 className="h-6 w-6 animate-spin text-student" />
              <p className="text-sm">Loading job details…</p>
            </div>
          ) : job ? (
            <>
              {/* Key metadata grid */}
              <div className="grid gap-3 rounded-lg border bg-muted/30 p-4 sm:grid-cols-2">
                {job.employment_type && (
                  <div className="flex items-center gap-2 text-sm">
                    <Briefcase className="h-4 w-4 shrink-0 text-student" />
                    <span className="text-muted-foreground">Type:</span>
                    <span className="font-medium text-foreground">
                      {job.employment_type}
                    </span>
                  </div>
                )}

                {job.work_arrangement && (
                  <div className="flex items-center gap-2 text-sm">
                    <Globe className="h-4 w-4 shrink-0 text-student" />
                    <span className="text-muted-foreground">Arrangement:</span>
                    <span className="font-medium text-foreground">
                      {job.work_arrangement}
                    </span>
                  </div>
                )}

                {job.location && (
                  <div className="flex items-center gap-2 text-sm">
                    <MapPin className="h-4 w-4 shrink-0 text-student" />
                    <span className="text-muted-foreground">Location:</span>
                    <span className="font-medium text-foreground">{job.location}</span>
                  </div>
                )}

                {job.working_hours && (
                  <div className="flex items-center gap-2 text-sm">
                    <Clock className="h-4 w-4 shrink-0 text-student" />
                    <span className="text-muted-foreground">Hours:</span>
                    <span className="font-medium text-foreground">
                      {job.working_hours}
                    </span>
                  </div>
                )}

                {job.salary_disclosed && job.salary_details && (
                  <div className="flex items-center gap-2 text-sm sm:col-span-2">
                    <DollarSign className="h-4 w-4 shrink-0 text-student" />
                    <span className="text-muted-foreground">Compensation:</span>
                    <span className="font-medium text-foreground">
                      {job.salary_details}
                    </span>
                  </div>
                )}

                {job.published_at && (
                  <div className="flex items-center gap-2 text-sm sm:col-span-2">
                    <Calendar className="h-4 w-4 shrink-0 text-muted-foreground" />
                    <span className="text-muted-foreground">Posted:</span>
                    <span className="text-foreground">
                      {new Date(job.published_at).toLocaleDateString()}
                    </span>
                  </div>
                )}
              </div>

              {/* Skill Match Breakdown */}
              {job.match ? (
                job.match.has_required_skills && job.match.match_percentage !== null ? (
                  <div className="space-y-3 rounded-lg border bg-card p-4">
                    <div className="flex items-center justify-between gap-2">
                      <div>
                        <p className="text-sm font-semibold text-foreground">
                          Skill Match: {job.match.match_percentage}%
                        </p>
                        <p className="text-xs text-muted-foreground">
                          Based on your confirmed skills against required skills
                          (optional skills do not affect this score).
                        </p>
                      </div>
                      <Badge
                        variant={
                          job.match.match_percentage >= 75
                            ? "hr"
                            : job.match.match_percentage >= 40
                              ? "student"
                              : "outline"
                        }
                        className="text-sm font-semibold"
                      >
                        {job.match.match_percentage}%
                      </Badge>
                    </div>
                    <div className="h-2 w-full overflow-hidden rounded-full bg-muted">
                      <div
                        className="h-full rounded-full bg-student transition-all"
                        style={{ width: `${job.match.match_percentage}%` }}
                      />
                    </div>
                    <div className="grid gap-3 sm:grid-cols-2">
                      <div className="space-y-1.5">
                        <p className="text-xs font-medium text-foreground">
                          Matched ({job.match.matched_skills.length})
                        </p>
                        <div className="flex flex-wrap gap-1.5">
                          {job.match.matched_skills.length > 0 ? (
                            job.match.matched_skills.map((skill) => (
                              <Badge key={`m-${skill}`} variant="hr">
                                {skill} ✓
                              </Badge>
                            ))
                          ) : (
                            <span className="text-xs text-muted-foreground">None yet</span>
                          )}
                        </div>
                      </div>
                      <div className="space-y-1.5">
                        <p className="text-xs font-medium text-foreground">
                          Missing ({job.match.missing_skills.length})
                        </p>
                        <div className="flex flex-wrap gap-1.5">
                          {job.match.missing_skills.length > 0 ? (
                            job.match.missing_skills.map((skill) => (
                              <Badge key={`miss-${skill}`} variant="destructive">
                                {skill} ✕
                              </Badge>
                            ))
                          ) : (
                            <span className="text-xs text-hr">All required skills matched!</span>
                          )}
                        </div>
                      </div>
                    </div>
                  </div>
                ) : (
                  <div className="rounded-lg border bg-muted/30 p-4 text-xs text-muted-foreground">
                    This role does not list mandatory required skills, so no match
                    percentage is calculated.
                  </div>
                )
              ) : (
                <div className="rounded-lg border border-dashed bg-muted/30 p-4 text-xs text-muted-foreground">
                  Complete your CV skill review to see your job match.
                </div>
              )}

              {/* Assessment requirement */}
              <div className="flex items-start gap-3 rounded-lg border bg-student-soft/60 p-4">
                <ClipboardCheck className="mt-0.5 h-5 w-5 shrink-0 text-student" />
                <div>
                  <p className="text-sm font-medium text-foreground">
                    {job.assessment_required
                      ? job.assessment_ready
                        ? "Skill assessment required (30 MCQs · 15 minutes · 1 attempt)"
                        : "Assessment being prepared"
                      : "No skill assessment required"}
                  </p>
                  <p className="mt-0.5 text-xs text-muted-foreground">
                    {job.assessment_required
                      ? job.assessment_ready
                        ? "Apply now to reserve your application. You will review instructions before starting the 15-minute timer."
                        : "Applications will open once the hiring team approves the required 30-MCQ assessment."
                      : "This role does not require a timed assessment to apply."}
                  </p>
                </div>
              </div>

              <Separator />

              {/* Description & Responsibilities */}
              <div className="space-y-2">
                <h3 className="text-sm font-semibold text-foreground">
                  Job Description &amp; Responsibilities
                </h3>
                <p className="whitespace-pre-line text-sm leading-relaxed text-foreground/90">
                  {job.description}
                </p>
              </div>

              <Separator />

              {/* Skills */}
              <div className="space-y-3">
                <div className="space-y-2">
                  <h3 className="text-sm font-semibold text-foreground">
                    Required Skills
                  </h3>
                  <div className="flex flex-wrap gap-1.5">
                    {job.required_skills.map((skill) => (
                      <Badge key={`req-${skill}`} variant="student">
                        {skill}
                      </Badge>
                    ))}
                  </div>
                </div>

                {job.optional_skills.length > 0 && (
                  <div className="space-y-2">
                    <h3 className="text-sm font-semibold text-foreground">
                      Optional Skills
                    </h3>
                    <div className="flex flex-wrap gap-1.5">
                      {job.optional_skills.map((skill) => (
                        <Badge key={`opt-${skill}`} variant="secondary">
                          {skill}
                        </Badge>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            </>
          ) : null}
        </div>

        {/* Footer */}
        <div className="flex flex-col-reverse gap-2 border-t bg-muted/20 px-6 py-4 sm:flex-row sm:items-center sm:justify-between">
          <p className="text-xs text-muted-foreground">
            {job?.has_applied
              ? `Application status: ${formatRecruitmentStatus(job.applicant_status)}`
              : loading && job
                ? "Refreshing availability…"
                : "Your saved CV from Profile & CV will be attached automatically."}
          </p>
          <div className="flex flex-wrap items-center justify-end gap-2">
            <Button type="button" variant="outline" onClick={onClose}>
              Close
            </Button>

            {job && !job.has_applied && (
              <Button
                type="button"
                variant="student"
                disabled={applying || (job.assessment_required && !job.assessment_ready)}
                title={
                  job.assessment_required && !job.assessment_ready
                    ? "Applications are paused until the assessment is approved"
                    : undefined
                }
                onClick={async () => {
                  setApplying(true);
                  try {
                    const res = await applyForStudentJob(job.id, true);
                    toast.success(res.message);
                    onApplied?.();
                    if (res.assessment_required) {
                      onClose();
                      navigate(`/student/jobs/${job.id}/assessment`);
                    } else {
                      const refreshed = await getStudentPublishedJob(job.id);
                      setJob(refreshed);
                    }
                  } catch (err) {
                    toast.error(
                      err instanceof Error ? err.message : "Could not submit application."
                    );
                  } finally {
                    setApplying(false);
                  }
                }}
              >
                {applying ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <ArrowRight className="h-4 w-4" />
                )}
                {job.assessment_required && !job.assessment_ready
                  ? "Applications Paused"
                  : "Apply Now"}
              </Button>
            )}

            {job?.has_applied && job.assessment_required && (
              <>
                {job.assessment_status === "evaluated" ||
                job.assessment_status === "submitted" ? (
                  <Button
                    type="button"
                    variant="student"
                    onClick={() => {
                      if (job.assessment_id) {
                        onClose();
                        navigate(`/student/job-assessments/${job.assessment_id}/result`);
                      }
                    }}
                  >
                    <CheckCircle2 className="h-4 w-4" />
                    View Result
                  </Button>
                ) : (
                  <Button
                    type="button"
                    variant="student"
                    onClick={() => {
                      onClose();
                      if (job.assessment_status === "in_progress" && job.assessment_id) {
                        navigate(`/student/job-assessments/${job.assessment_id}/take`);
                      } else {
                        navigate(`/student/jobs/${job.id}/assessment`);
                      }
                    }}
                  >
                    <ClipboardCheck className="h-4 w-4" />
                    {job.assessment_status === "in_progress"
                      ? "Resume Assessment"
                      : "Start Assessment"}
                  </Button>
                )}
              </>
            )}

            {job?.has_applied && !job.assessment_required && (
              <Badge variant="hr" className="gap-1 px-3 py-1.5">
                <CheckCircle2 className="h-3.5 w-3.5" />
                Applied
              </Badge>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
