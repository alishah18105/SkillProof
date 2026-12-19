import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  AlertCircle,
  ArrowLeft,
  CheckCircle2,
  ClipboardCheck,
  Clock,
  Loader2,
  Play,
  ShieldAlert,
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
import {
  getJobAssessmentInstructions,
  startJobAssessment,
} from "@/services/jobAssessmentService";
import type { JobAssessmentInstructions } from "@/types/jobAssessment";

export function JobAssessmentInstructionsPage() {
  const { jobId = "" } = useParams<{ jobId: string }>();
  const navigate = useNavigate();
  const [info, setInfo] = useState<JobAssessmentInstructions | null>(null);
  const [loading, setLoading] = useState(true);
  const [starting, setStarting] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!jobId) return;
    setLoading(true);
    setError(null);
    try {
      const data = await getJobAssessmentInstructions(jobId);
      setInfo(data);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Could not load assessment instructions."
      );
    } finally {
      setLoading(false);
    }
  }, [jobId]);

  useEffect(() => {
    void load();
  }, [load]);

  async function handleStart() {
    if (!jobId) return;
    setStarting(true);
    try {
      const session = await startJobAssessment(jobId);
      navigate(`/student/job-assessments/${session.assessment_id}/take`, {
        replace: true,
      });
    } catch (err) {
      toast.error(
        err instanceof Error ? err.message : "Could not start assessment."
      );
      await load();
    } finally {
      setStarting(false);
    }
  }

  return (
    <PortalShell
      portal="student"
      pageTitle="Job Assessment Instructions"
      pageDescription="Review the rules carefully before starting your single timed attempt."
      headerAction={
        <Button asChild variant="outline" size="sm">
          <Link to="/student/jobs">
            <ArrowLeft className="h-3.5 w-3.5" />
            Back to Jobs
          </Link>
        </Button>
      }
    >
      {error && (
        <Alert variant="destructive">
          <AlertCircle className="h-4 w-4" />
          <AlertTitle>Unable to load assessment</AlertTitle>
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}

      {loading ? (
        <div className="flex flex-col items-center justify-center gap-3 rounded-lg border bg-card py-16 text-muted-foreground">
          <Loader2 className="h-6 w-6 animate-spin text-student" />
          <p className="text-sm">Loading instructions…</p>
        </div>
      ) : info ? (
        <Card className="mx-auto max-w-2xl">
          <CardHeader>
            <div className="flex flex-wrap items-center gap-2">
              <Badge variant="student">Job Assessment</Badge>
              {info.experience_level && (
                <Badge variant="outline">{info.experience_level}</Badge>
              )}
            </div>
            <CardTitle className="mt-2 text-xl">{info.job_title}</CardTitle>
            <CardDescription>{info.company_name || "Hiring Company"}</CardDescription>
          </CardHeader>

          <CardContent className="space-y-5">
            <div className="grid gap-3 sm:grid-cols-3">
              <div className="rounded-lg border bg-muted/30 p-3 text-center">
                <ClipboardCheck className="mx-auto h-5 w-5 text-student" />
                <p className="mt-1 text-lg font-bold">{info.question_count} MCQs</p>
                <p className="text-[11px] text-muted-foreground">1 mark each</p>
              </div>
              <div className="rounded-lg border bg-muted/30 p-3 text-center">
                <Clock className="mx-auto h-5 w-5 text-student" />
                <p className="mt-1 text-lg font-bold">{info.duration_mins} min</p>
                <p className="text-[11px] text-muted-foreground">Strict timer</p>
              </div>
              <div className="rounded-lg border bg-muted/30 p-3 text-center">
                <ShieldAlert className="mx-auto h-5 w-5 text-student" />
                <p className="mt-1 text-lg font-bold">1 Attempt</p>
                <p className="text-[11px] text-muted-foreground">No reattempts</p>
              </div>
            </div>

            <div className="space-y-2">
              <h3 className="text-sm font-semibold">Rules &amp; Integrity Notice</h3>
              <ul className="list-disc space-y-1.5 pl-5 text-sm text-muted-foreground">
                {info.rules.map((rule, idx) => (
                  <li key={idx}>{rule}</li>
                ))}
              </ul>
            </div>

            {info.result_available && info.assessment_id ? (
              <Alert>
                <CheckCircle2 className="h-4 w-4 text-emerald-600" />
                <AlertTitle>Assessment Completed</AlertTitle>
                <AlertDescription className="mt-2 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                  <span>You have already completed your single attempt for this role.</span>
                  <Button
                    type="button"
                    variant="student"
                    size="sm"
                    onClick={() =>
                      navigate(`/student/job-assessments/${info.assessment_id}/result`)
                    }
                  >
                    View Result
                  </Button>
                </AlertDescription>
              </Alert>
            ) : !info.applicant_id ? (
              <Alert>
                <AlertCircle className="h-4 w-4" />
                <AlertDescription>
                  Please apply for this job from Explore Jobs before starting its assessment.
                </AlertDescription>
              </Alert>
            ) : !info.assessment_ready ? (
              <Alert>
                <AlertCircle className="h-4 w-4" />
                <AlertDescription>
                  This assessment is not ready yet. Please check back once the hiring team approves it.
                </AlertDescription>
              </Alert>
            ) : info.can_start ? (
              <div className="space-y-4 border-t pt-4">
                {!info.already_started && (
                  <label className="flex cursor-pointer items-start gap-2.5 text-sm">
                    <input
                      type="checkbox"
                      checked={confirmed}
                      onChange={(e) => setConfirmed(e.target.checked)}
                      className="mt-1 h-4 w-4 rounded accent-current"
                    />
                    <span>
                      I understand that the 15-minute countdown begins immediately and I only have one attempt.
                    </span>
                  </label>
                )}

                <Button
                  type="button"
                  variant="student"
                  className="w-full"
                  disabled={starting || (!info.already_started && !confirmed)}
                  onClick={() => void handleStart()}
                >
                  {starting ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    <Play className="h-4 w-4" />
                  )}
                  {info.already_started
                    ? "Resume Timed Assessment"
                    : "Start 15-Minute Assessment"}
                </Button>
              </div>
            ) : (
              <Alert variant="destructive">
                <AlertCircle className="h-4 w-4" />
                <AlertDescription>
                  Your application is no longer eligible to start or resume this assessment.
                </AlertDescription>
              </Alert>
            )}
          </CardContent>
        </Card>
      ) : null}
    </PortalShell>
  );
}
