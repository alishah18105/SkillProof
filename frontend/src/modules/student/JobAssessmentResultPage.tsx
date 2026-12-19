import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  AlertCircle,
  ArrowLeft,
  CheckCircle2,
  Loader2,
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
import { getJobAssessmentResult } from "@/services/jobAssessmentService";
import type { JobAssessmentStudentResult, ResultBand } from "@/types/jobAssessment";

const BAND_STYLE: Record<ResultBand, string> = {
  PASS: "border-emerald-500/40 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300",
  BORDERLINE:
    "border-amber-500/40 bg-amber-500/10 text-amber-700 dark:text-amber-300",
  FAIL: "border-rose-500/40 bg-rose-500/10 text-rose-700 dark:text-rose-300",
};

/**
 * Student-facing job assessment result screen.
 * SECURITY: Displays marks/30, percentage, PASS/BORDERLINE/FAIL band, and
 * completion message ONLY. Correct answers and explanations are never shown.
 */
export function JobAssessmentResultPage() {
  const { assessmentId = "" } = useParams<{ assessmentId: string }>();
  const [result, setResult] = useState<JobAssessmentStudentResult | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!assessmentId) return;
    let active = true;
    setLoading(true);
    setError(null);
    getJobAssessmentResult(assessmentId)
      .then((data) => {
        if (active) setResult(data);
      })
      .catch((err) => {
        if (active) {
          setError(
            err instanceof Error ? err.message : "Could not load your result."
          );
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [assessmentId]);

  return (
    <PortalShell
      portal="student"
      pageTitle="Assessment Result"
      pageDescription="Your submitted job assessment outcome."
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
          <AlertTitle>Result unavailable</AlertTitle>
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}

      {loading ? (
        <div className="flex flex-col items-center justify-center gap-3 rounded-lg border bg-card py-16 text-muted-foreground">
          <Loader2 className="h-6 w-6 animate-spin text-student" />
          <p className="text-sm">Loading result…</p>
        </div>
      ) : result ? (
        <Card className="mx-auto max-w-xl text-center">
          <CardHeader className="items-center space-y-3">
            <div className="flex h-14 w-14 items-center justify-center rounded-full bg-student-soft text-student">
              <CheckCircle2 className="h-7 w-7" />
            </div>
            <div className="space-y-1">
              <CardTitle className="text-2xl">{result.job_title}</CardTitle>
              <CardDescription>{result.company_name || "Hiring Company"}</CardDescription>
            </div>
            <Badge
              variant="outline"
              className={`px-4 py-1 text-sm font-semibold ${BAND_STYLE[result.result_band]}`}
            >
              {result.result_band}
            </Badge>
          </CardHeader>

          <CardContent className="space-y-6">
            <div className="grid grid-cols-2 gap-4">
              <div className="rounded-lg border bg-muted/30 p-4">
                <p className="text-xs text-muted-foreground">Marks Obtained</p>
                <p className="mt-1 text-3xl font-bold">
                  {result.marks_obtained}
                  <span className="text-base font-medium text-muted-foreground">
                    {" "}/ {result.total_marks}
                  </span>
                </p>
              </div>
              <div className="rounded-lg border bg-muted/30 p-4">
                <p className="text-xs text-muted-foreground">Score Percentage</p>
                <p className="mt-1 text-3xl font-bold">
                  {result.overall_score.toFixed(0)}%
                </p>
              </div>
            </div>

            <div className="rounded-lg border bg-muted/20 p-4 text-sm text-muted-foreground">
              <p>{result.message}</p>
              {result.auto_submitted && (
                <p className="mt-2 text-xs font-medium text-foreground">
                  This attempt was automatically submitted when the 15-minute timer ended.
                </p>
              )}
            </div>

            <div className="flex flex-wrap justify-center gap-3">
              <Button asChild variant="student">
                <Link to="/student/jobs">Explore More Jobs</Link>
              </Button>
              <Button asChild variant="outline">
                <Link to="/student/dashboard">Go to Dashboard</Link>
              </Button>
            </div>
          </CardContent>
        </Card>
      ) : null}
    </PortalShell>
  );
}
