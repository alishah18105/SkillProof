import { useEffect, useState } from "react";
import {
  AlertCircle,
  Briefcase,
  Building2,
  Calendar,
  ClipboardCheck,
  Clock,
  DollarSign,
  Globe,
  Loader2,
  MapPin,
  X,
} from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Separator } from "@/components/ui/separator";
import { getStudentPublishedJob } from "@/services/jobService";
import type { StudentJob } from "@/types/job";

interface StudentJobDetailModalProps {
  jobId: string | null;
  initialJob: StudentJob | null;
  onClose: () => void;
  onUnavailable?: () => void;
}

export function StudentJobDetailModal({
  jobId,
  initialJob,
  onClose,
  onUnavailable,
}: StudentJobDetailModalProps) {
  const [job, setJob] = useState<StudentJob | null>(initialJob);
  const [loading, setLoading] = useState(Boolean(jobId));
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
                      ? `Skill assessment required${
                          job.assessment_duration_mins
                            ? ` (${job.assessment_duration_mins} minutes)`
                            : ""
                        }`
                      : "No skill assessment required"}
                  </p>
                  <p className="mt-0.5 text-xs text-muted-foreground">
                    {job.assessment_required
                      ? "Applicants for this role complete a timed skill verification assessment."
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
            {loading && job ? "Refreshing availability…" : "Keep your CV updated in Profile & CV."}
          </p>
          <Button type="button" variant="outline" onClick={onClose}>
            Close
          </Button>
        </div>
      </div>
    </div>
  );
}
