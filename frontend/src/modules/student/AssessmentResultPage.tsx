import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  AlertCircle,
  ArrowLeft,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Info,
  Lightbulb,
  Loader2,
  RotateCcw,
  Target,
  TrendingDown,
  TrendingUp,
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
import { getSelfAssessmentResult } from "@/services/assessmentService";
import { cn } from "@/lib/utils";
import type { AssessmentResultResponse } from "@/types/assessment";

export function AssessmentResultPage() {
  const { assessmentId } = useParams<{ assessmentId: string }>();
  const [result, setResult] = useState<AssessmentResultResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [expandedAll, setExpandedAll] = useState(true);
  const [filterMode, setFilterMode] = useState<"all" | "incorrect" | "correct">("all");

  const loadResult = useCallback(async () => {
    if (!assessmentId) return;
    setLoading(true);
    setError(null);
    try {
      const data = await getSelfAssessmentResult(assessmentId);
      setResult(data);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Could not load your assessment result report."
      );
    } finally {
      setLoading(false);
    }
  }, [assessmentId]);

  useEffect(() => {
    void loadResult();
  }, [loadResult]);

  const filteredQuestions = (result?.questions ?? []).filter((q) => {
    if (filterMode === "incorrect") return !q.is_correct;
    if (filterMode === "correct") return q.is_correct;
    return true;
  });

  return (
    <PortalShell
      portal="student"
      pageTitle="Assessment Result Report"
      pageDescription="Detailed self-assessment performance, skill breakdown, and recommendations."
      headerAction={
        <div className="flex items-center gap-2">
          <Button asChild variant="outline" size="sm">
            <Link to="/student/assessments">
              <ArrowLeft className="h-3.5 w-3.5" />
              All Assessments
            </Link>
          </Button>
        </div>
      }
    >
      {loading ? (
        <Card>
          <CardContent className="flex items-center justify-center gap-2 py-16 text-sm text-muted-foreground">
            <Loader2 className="h-5 w-5 animate-spin text-student" />
            Loading your result report…
          </CardContent>
        </Card>
      ) : error || !result ? (
        <Alert variant="destructive">
          <AlertCircle className="h-4 w-4" />
          <AlertTitle>Could not load result</AlertTitle>
          <AlertDescription className="mt-1 space-y-3">
            <p>{error || "Assessment result is unavailable."}</p>
            <Button asChild variant="outline" size="sm">
              <Link to="/student/assessments">Back to Assessments</Link>
            </Button>
          </AlertDescription>
        </Alert>
      ) : (
        <div className="space-y-6">
          {/* Evidence distinction notice */}
          <Alert variant="info">
            <Info className="h-4 w-4" />
            <AlertTitle>Self-Assessment Report (Not Professionally Verified)</AlertTitle>
            <AlertDescription>{result.evidence_notice}</AlertDescription>
          </Alert>

          {/* Header & Score KPIs */}
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Card>
              <CardHeader className="pb-2">
                <CardDescription>Overall Score</CardDescription>
              </CardHeader>
              <CardContent>
                <div className="flex items-baseline gap-2">
                  <span className="text-3xl font-bold tracking-tight text-foreground">
                    {result.overall_score.toFixed(1)}%
                  </span>
                  <Badge
                    variant={
                      result.overall_score >= 80
                        ? "hr"
                        : result.overall_score >= 50
                          ? "student"
                          : "destructive"
                    }
                  >
                    {result.overall_score >= 80
                      ? "Strong"
                      : result.overall_score >= 50
                        ? "Developing"
                        : "Needs Work"}
                  </Badge>
                </div>
                <p className="mt-1 text-xs text-muted-foreground">
                  {result.assessment.difficulty} • Self-Assessment
                </p>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="pb-2">
                <CardDescription>Total Questions</CardDescription>
              </CardHeader>
              <CardContent>
                <p className="text-3xl font-bold tracking-tight text-foreground">
                  {result.total_questions}
                </p>
                <p className="mt-1 text-xs text-muted-foreground">
                  Across {result.skill_breakdown.length} skill(s)
                </p>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="pb-2">
                <CardDescription>Correct Answers</CardDescription>
              </CardHeader>
              <CardContent>
                <p className="flex items-center gap-2 text-3xl font-bold tracking-tight text-hr">
                  <CheckCircle2 className="h-6 w-6" />
                  {result.correct_count}
                </p>
                <p className="mt-1 text-xs text-muted-foreground">
                  Verified deterministically
                </p>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="pb-2">
                <CardDescription>Incorrect Answers</CardDescription>
              </CardHeader>
              <CardContent>
                <p className="flex items-center gap-2 text-3xl font-bold tracking-tight text-destructive">
                  <XCircle className="h-6 w-6" />
                  {result.incorrect_count}
                </p>
                <p className="mt-1 text-xs text-muted-foreground">
                  Review explanations below
                </p>
              </CardContent>
            </Card>
          </div>

          {/* Skill breakdown + Strengths / Weaknesses */}
          <div className="grid gap-4 lg:grid-cols-2">
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <Target className="h-4 w-4 text-student" />
                  Performance by Skill
                </CardTitle>
                <CardDescription>
                  Breakdown of correct answers for each skill tested.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                {result.skill_breakdown.map((sk) => (
                  <div key={sk.normalized_key} className="space-y-1.5">
                    <div className="flex items-center justify-between gap-2 text-sm">
                      <span className="font-medium text-foreground">{sk.skill_name}</span>
                      <div className="flex items-center gap-2">
                        <span className="text-xs text-muted-foreground">
                          {sk.correct}/{sk.total}
                        </span>
                        <Badge
                          variant={
                            sk.level === "strength"
                              ? "hr"
                              : sk.level === "developing"
                                ? "student"
                                : "destructive"
                          }
                          className="text-[10px]"
                        >
                          {sk.percentage.toFixed(0)}%
                        </Badge>
                      </div>
                    </div>
                    <div className="h-2 w-full overflow-hidden rounded-full bg-muted">
                      <div
                        className={cn(
                          "h-full rounded-full transition-all",
                          sk.level === "strength"
                            ? "bg-hr"
                            : sk.level === "developing"
                              ? "bg-student"
                              : "bg-destructive"
                        )}
                        style={{ width: `${Math.min(100, Math.max(0, sk.percentage))}%` }}
                      />
                    </div>
                  </div>
                ))}
              </CardContent>
            </Card>

            <div className="space-y-4">
              <Card>
                <CardHeader className="pb-3">
                  <CardTitle className="flex items-center gap-2 text-base">
                    <TrendingUp className="h-4 w-4 text-hr" />
                    Strengths (80%+)
                  </CardTitle>
                </CardHeader>
                <CardContent>
                  {result.strengths.length === 0 ? (
                    <p className="text-xs text-muted-foreground">
                      No skills reached 80% in this attempt yet. Keep practicing!
                    </p>
                  ) : (
                    <div className="flex flex-wrap gap-2">
                      {result.strengths.map((s) => (
                        <Badge key={s} variant="hr">
                          {s}
                        </Badge>
                      ))}
                    </div>
                  )}
                </CardContent>
              </Card>

              <Card>
                <CardHeader className="pb-3">
                  <CardTitle className="flex items-center gap-2 text-base">
                    <TrendingDown className="h-4 w-4 text-destructive" />
                    Areas to Improve (&lt;50%)
                  </CardTitle>
                </CardHeader>
                <CardContent>
                  {result.weaknesses.length === 0 ? (
                    <p className="text-xs text-muted-foreground">
                      Great job — no skill scored below 50% in this attempt.
                    </p>
                  ) : (
                    <div className="flex flex-wrap gap-2">
                      {result.weaknesses.map((w) => (
                        <Badge key={w} variant="destructive">
                          {w}
                        </Badge>
                      ))}
                    </div>
                  )}
                </CardContent>
              </Card>
            </div>
          </div>

          {/* Recommendations */}
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <Lightbulb className="h-4 w-4 text-student" />
                Improvement Recommendations
              </CardTitle>
              <CardDescription>
                Actionable next steps based on your skill-level performance.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              {result.recommendations.map((rec) => (
                <div
                  key={rec.skill_name}
                  className="rounded-lg border bg-muted/20 p-4 space-y-1.5"
                >
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-sm font-semibold text-foreground">
                      {rec.skill_name}
                    </span>
                    <Badge
                      variant={
                        rec.priority === "high"
                          ? "destructive"
                          : rec.priority === "medium"
                            ? "student"
                            : "hr"
                      }
                      className="text-[10px] uppercase"
                    >
                      {rec.priority} priority
                    </Badge>
                  </div>
                  <p className="text-xs text-foreground">{rec.message}</p>
                  <p className="text-xs text-muted-foreground">
                    <strong>Next step:</strong> {rec.suggested_action}
                  </p>
                </div>
              ))}
            </CardContent>
          </Card>

          {/* Question-by-question review */}
          <Card>
            <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <CardTitle>Question-by-Question Review</CardTitle>
                <CardDescription>
                  Compare your selected answer with the correct option and explanation.
                </CardDescription>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <div className="flex rounded-md border bg-muted/30 p-0.5 text-xs">
                  {(["all", "incorrect", "correct"] as const).map((mode) => (
                    <button
                      key={mode}
                      type="button"
                      onClick={() => setFilterMode(mode)}
                      className={cn(
                        "rounded px-2.5 py-1 font-medium capitalize transition-colors",
                        filterMode === mode
                          ? "bg-background text-foreground shadow-sm"
                          : "text-muted-foreground hover:text-foreground"
                      )}
                    >
                      {mode}
                    </button>
                  ))}
                </div>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => setExpandedAll((v) => !v)}
                >
                  {expandedAll ? (
                    <>
                      <ChevronUp className="h-4 w-4" />
                      Collapse
                    </>
                  ) : (
                    <>
                      <ChevronDown className="h-4 w-4" />
                      Expand
                    </>
                  )}
                </Button>
              </div>
            </CardHeader>

            {expandedAll && (
              <CardContent className="space-y-4">
                {filteredQuestions.length === 0 ? (
                  <p className="py-6 text-center text-xs text-muted-foreground">
                    No questions match this filter.
                  </p>
                ) : (
                  filteredQuestions.map((q) => (
                    <div
                      key={q.id}
                      className="rounded-lg border bg-card p-4 space-y-3"
                    >
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-xs font-semibold text-muted-foreground">
                            Q{q.order_index + 1}
                          </span>
                          <Badge variant="secondary">{q.skill_name}</Badge>
                          <Badge variant="outline">{q.difficulty}</Badge>
                        </div>
                        <Badge variant={q.is_correct ? "hr" : "destructive"}>
                          {q.is_correct ? (
                            <>
                              <CheckCircle2 className="h-3 w-3" />
                              Correct
                            </>
                          ) : (
                            <>
                              <XCircle className="h-3 w-3" />
                              Incorrect
                            </>
                          )}
                        </Badge>
                      </div>

                      <p className="text-sm font-medium text-foreground">
                        {q.question_text}
                      </p>

                      <div className="grid gap-2 sm:grid-cols-2">
                        {q.options.map((opt) => {
                          const isCorrectOpt = opt.key === q.correct_option;
                          const isSelectedOpt = opt.key === q.selected_option;
                          return (
                            <div
                              key={opt.key}
                              className={cn(
                                "flex items-start gap-2 rounded-md border px-3 py-2 text-xs",
                                isCorrectOpt
                                  ? "border-hr/60 bg-hr-soft text-foreground"
                                  : isSelectedOpt && !q.is_correct
                                    ? "border-destructive/60 bg-destructive/10 text-foreground"
                                    : "border-border bg-muted/20 text-muted-foreground"
                              )}
                            >
                              <span className="font-semibold">{opt.key}.</span>
                              <span className="flex-1">{opt.text}</span>
                              {isCorrectOpt && (
                                <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-hr" />
                              )}
                              {isSelectedOpt && !q.is_correct && (
                                <XCircle className="h-3.5 w-3.5 shrink-0 text-destructive" />
                              )}
                            </div>
                          );
                        })}
                      </div>

                      {q.explanation && (
                        <div className="rounded-md border bg-muted/30 px-3 py-2 text-xs text-muted-foreground">
                          <span className="font-semibold text-foreground">
                            Explanation:{" "}
                          </span>
                          {q.explanation}
                        </div>
                      )}
                    </div>
                  ))
                )}
              </CardContent>
            )}
          </Card>

          <div className="flex justify-end">
            <Button asChild variant="student">
              <Link to="/student/assessments">
                <RotateCcw className="h-4 w-4" />
                Take Another Self-Assessment
              </Link>
            </Button>
          </div>
        </div>
      )}
    </PortalShell>
  );
}
