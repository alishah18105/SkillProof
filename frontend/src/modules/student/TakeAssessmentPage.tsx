import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  Loader2,
  Send,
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
  getSelfAssessmentSession,
  saveSelfAssessmentProgress,
  submitSelfAssessment,
} from "@/services/assessmentService";
import { cn } from "@/lib/utils";
import type {
  AssessmentSessionResponse,
  OptionLetter,
} from "@/types/assessment";

export function TakeAssessmentPage() {
  const { assessmentId } = useParams<{ assessmentId: string }>();
  const navigate = useNavigate();

  const [session, setSession] = useState<AssessmentSessionResponse | null>(null);
  const [answers, setAnswers] = useState<Record<string, OptionLetter>>({});
  const [currentIndex, setCurrentIndex] = useState(0);
  const [loading, setLoading] = useState(true);
  const [savingDraft, setSavingDraft] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const saveTimerRef = useRef<number | null>(null);
  const pendingSavesRef = useRef<Record<string, OptionLetter>>({});
  const inFlightSaveRef = useRef<Promise<void> | null>(null);
  const submittingRef = useRef(false);

  const loadSession = useCallback(async () => {
    if (!assessmentId) return;
    setLoading(true);
    setError(null);
    try {
      const data = await getSelfAssessmentSession(assessmentId);
      if (
        data.assessment.status === "submitted" ||
        data.assessment.status === "evaluated"
      ) {
        navigate(`/student/assessments/${assessmentId}/result`, { replace: true });
        return;
      }
      setSession(data);
      setAnswers(data.saved_answers || {});
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Could not load this assessment session."
      );
    } finally {
      setLoading(false);
    }
  }, [assessmentId, navigate]);

  useEffect(() => {
    void loadSession();
  }, [loadSession]);

  useEffect(() => {
    return () => {
      if (saveTimerRef.current) window.clearTimeout(saveTimerRef.current);
    };
  }, []);

  const flushDraftSave = useCallback(async () => {
    if (!assessmentId || submittingRef.current) return;
    if (inFlightSaveRef.current) {
      await inFlightSaveRef.current;
    }
    if (submittingRef.current) return;
    const pending = pendingSavesRef.current;
    const entries = Object.entries(pending);
    if (entries.length === 0) return;

    pendingSavesRef.current = {};
    setSavingDraft(true);
    const task = (async () => {
      try {
        await saveSelfAssessmentProgress(
          assessmentId,
          entries.map(([question_id, selected_option]) => ({
            question_id,
            selected_option,
          }))
        );
      } catch {
        if (!submittingRef.current) {
          pendingSavesRef.current = { ...pending, ...pendingSavesRef.current };
        }
      } finally {
        setSavingDraft(false);
        inFlightSaveRef.current = null;
      }
    })();
    inFlightSaveRef.current = task;
    await task;
  }, [assessmentId]);

  async function handleSaveAndExit() {
    if (saveTimerRef.current) window.clearTimeout(saveTimerRef.current);
    await flushDraftSave();
    navigate("/student/assessments");
  }

  function handleSelectOption(questionId: string, letter: OptionLetter) {
    setAnswers((prev) => ({ ...prev, [questionId]: letter }));
    pendingSavesRef.current[questionId] = letter;

    if (saveTimerRef.current) window.clearTimeout(saveTimerRef.current);
    saveTimerRef.current = window.setTimeout(() => {
      void flushDraftSave();
    }, 350);
  }

  const questions = session?.questions ?? [];
  const totalQuestions = questions.length;
  const currentQuestion = questions[currentIndex];
  const answeredCount = useMemo(
    () => questions.filter((q) => Boolean(answers[q.id])).length,
    [questions, answers]
  );
  const unansweredCount = totalQuestions - answeredCount;
  const progressPct =
    totalQuestions > 0 ? Math.round((answeredCount / totalQuestions) * 100) : 0;

  async function handleConfirmSubmit() {
    if (!assessmentId || submitting) return;
    if (unansweredCount > 0) {
      toast.error(`Please answer all remaining ${unansweredCount} question(s).`);
      setConfirmOpen(false);
      return;
    }

    if (saveTimerRef.current) window.clearTimeout(saveTimerRef.current);
    submittingRef.current = true;
    pendingSavesRef.current = {};
    setSubmitting(true);
    setError(null);
    try {
      if (inFlightSaveRef.current) {
        await inFlightSaveRef.current;
      }
      await submitSelfAssessment(
        assessmentId,
        questions.map((q) => ({
          question_id: q.id,
          selected_option: answers[q.id],
        }))
      );
      toast.success("Assessment submitted! Here is your result report.");
      navigate(`/student/assessments/${assessmentId}/result`, { replace: true });
    } catch (err) {
      submittingRef.current = false;
      const msg =
        err instanceof Error ? err.message : "Could not submit assessment.";
      setError(msg);
      toast.error(msg);
      setConfirmOpen(false);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <PortalShell
      portal="student"
      pageTitle={session?.assessment.title || "Self-Assessment"}
      pageDescription="Untimed practice assessment. Your answers save automatically."
      headerAction={
        <Button
          type="button"
          variant="outline"
          size="sm"
          onClick={() => void handleSaveAndExit()}
          disabled={submitting}
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          Save &amp; Exit
        </Button>
      }
    >
      {loading ? (
        <Card>
          <CardContent className="flex items-center justify-center gap-2 py-16 text-sm text-muted-foreground">
            <Loader2 className="h-5 w-5 animate-spin text-student" />
            Loading your assessment…
          </CardContent>
        </Card>
      ) : error && !session ? (
        <Alert variant="destructive">
          <AlertCircle className="h-4 w-4" />
          <AlertTitle>Unable to open assessment</AlertTitle>
          <AlertDescription className="mt-1 space-y-3">
            <p>{error}</p>
            <Button asChild variant="outline" size="sm">
              <Link to="/student/assessments">Back to Assessments</Link>
            </Button>
          </AlertDescription>
        </Alert>
      ) : session?.assessment.status === "expired" ? (
        <Alert variant="destructive">
          <AlertCircle className="h-4 w-4" />
          <AlertTitle>Assessment expired</AlertTitle>
          <AlertDescription className="mt-1 space-y-3">
            <p>
              This unfinished self-assessment exceeded the 24-hour window and can no
              longer be resumed or submitted.
            </p>
            <Button asChild variant="student" size="sm">
              <Link to="/student/assessments">Start a New Assessment</Link>
            </Button>
          </AlertDescription>
        </Alert>
      ) : (
        <div className="space-y-5">
          {error && (
            <Alert variant="destructive">
              <AlertCircle className="h-4 w-4" />
              <AlertTitle>Submission error</AlertTitle>
              <AlertDescription>{error}</AlertDescription>
            </Alert>
          )}

          {/* Progress bar card */}
          <Card>
            <CardContent className="space-y-3 pt-5">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge variant="student">Self-Assessment</Badge>
                  <span className="font-medium text-foreground">
                    {answeredCount} of {totalQuestions} answered ({progressPct}%)
                  </span>
                </div>
                <span className="text-muted-foreground">
                  {savingDraft ? "Saving progress…" : "Progress saved automatically"}
                </span>
              </div>
              <div className="h-2 w-full overflow-hidden rounded-full bg-muted">
                <div
                  className="h-full rounded-full bg-student transition-all duration-300"
                  style={{ width: `${progressPct}%` }}
                />
              </div>

              {/* Question navigator pills */}
              <div className="flex flex-wrap gap-1.5 pt-1">
                {questions.map((q, idx) => {
                  const isCurrent = idx === currentIndex;
                  const isAnswered = Boolean(answers[q.id]);
                  return (
                    <button
                      key={q.id}
                      type="button"
                      onClick={() => setCurrentIndex(idx)}
                      aria-label={`Go to question ${idx + 1}`}
                      className={cn(
                        "flex h-8 w-8 items-center justify-center rounded-md border text-xs font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                        isCurrent
                          ? "border-student bg-student text-white"
                          : isAnswered
                            ? "border-student/40 bg-student-soft text-student"
                            : "border-border bg-background text-muted-foreground hover:bg-accent"
                      )}
                    >
                      {idx + 1}
                    </button>
                  );
                })}
              </div>
            </CardContent>
          </Card>

          {/* Active question card */}
          {currentQuestion && (
            <Card>
              <CardHeader>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <CardDescription className="font-medium text-foreground">
                    Question {currentIndex + 1} of {totalQuestions}
                  </CardDescription>
                  <div className="flex flex-wrap items-center gap-1.5">
                    <Badge variant="secondary">{currentQuestion.skill_name}</Badge>
                    <Badge variant="outline">{currentQuestion.difficulty}</Badge>
                  </div>
                </div>
                <CardTitle className="mt-2 text-base font-medium leading-relaxed sm:text-lg">
                  {currentQuestion.question_text}
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-3">
                {currentQuestion.options.map((opt) => {
                  const selected = answers[currentQuestion.id] === opt.key;
                  return (
                    <button
                      key={opt.key}
                      type="button"
                      onClick={() => handleSelectOption(currentQuestion.id, opt.key)}
                      disabled={submitting}
                      className={cn(
                        "flex w-full items-start gap-3 rounded-lg border p-4 text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                        selected
                          ? "border-student bg-student-soft"
                          : "border-border bg-card hover:bg-accent"
                      )}
                    >
                      <span
                        className={cn(
                          "mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full border text-xs font-semibold",
                          selected
                            ? "border-student bg-student text-white"
                            : "border-border bg-background text-muted-foreground"
                        )}
                      >
                        {opt.key}
                      </span>
                      <span className="text-sm leading-relaxed text-foreground">
                        {opt.text}
                      </span>
                    </button>
                  );
                })}

                <div className="flex flex-col-reverse gap-3 border-t pt-5 sm:flex-row sm:items-center sm:justify-between">
                  <Button
                    type="button"
                    variant="outline"
                    onClick={() => setCurrentIndex((i) => Math.max(0, i - 1))}
                    disabled={currentIndex === 0 || submitting}
                  >
                    <ArrowLeft className="h-4 w-4" />
                    Previous
                  </Button>

                  <div className="flex flex-wrap items-center justify-end gap-2">
                    {currentIndex < totalQuestions - 1 ? (
                      <Button
                        type="button"
                        variant="student"
                        onClick={() =>
                          setCurrentIndex((i) =>
                            Math.min(totalQuestions - 1, i + 1)
                          )
                        }
                        disabled={submitting}
                      >
                        Next Question
                        <ArrowRight className="h-4 w-4" />
                      </Button>
                    ) : null}

                    <Button
                      type="button"
                      variant={currentIndex === totalQuestions - 1 ? "student" : "outline"}
                      onClick={() => {
                        void flushDraftSave();
                        setConfirmOpen(true);
                      }}
                      disabled={submitting}
                    >
                      <Send className="h-4 w-4" />
                      Submit Assessment
                    </Button>
                  </div>
                </div>
              </CardContent>
            </Card>
          )}

          {/* Inline submission confirmation panel */}
          {confirmOpen && (
            <Card className="border-student/40 bg-student-soft/20">
              <CardHeader>
                <CardTitle className="text-base">Confirm Submission</CardTitle>
                <CardDescription>
                  {unansweredCount > 0
                    ? `You still have ${unansweredCount} unanswered question(s). Please answer every question before submitting.`
                    : `All ${totalQuestions} questions are answered. Once submitted, your answers are locked and graded immediately.`}
                </CardDescription>
              </CardHeader>
              <CardContent className="flex flex-wrap items-center justify-end gap-2">
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => setConfirmOpen(false)}
                  disabled={submitting}
                >
                  Review Answers
                </Button>
                <Button
                  type="button"
                  variant="student"
                  onClick={() => void handleConfirmSubmit()}
                  disabled={unansweredCount > 0 || submitting}
                >
                  {submitting ? (
                    <>
                      <Loader2 className="h-4 w-4 animate-spin" />
                      Grading…
                    </>
                  ) : (
                    <>
                      <CheckCircle2 className="h-4 w-4" />
                      Confirm &amp; Submit
                    </>
                  )}
                </Button>
              </CardContent>
            </Card>
          )}
        </div>
      )}
    </PortalShell>
  );
}
