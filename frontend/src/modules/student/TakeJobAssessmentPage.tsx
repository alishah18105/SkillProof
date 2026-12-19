import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import {
  AlertCircle,
  ChevronLeft,
  ChevronRight,
  Clock,
  Loader2,
  Send,
  ShieldAlert,
} from "lucide-react";
import { toast } from "sonner";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ApiError } from "@/lib/api";
import {
  getJobAssessmentSession,
  recordJobAssessmentIntegrityEvent,
  saveJobAssessmentProgress,
  submitJobAssessment,
} from "@/services/jobAssessmentService";
import type { JobAssessmentSession, OptionKey } from "@/types/jobAssessment";

function formatClock(seconds: number): string {
  const s = Math.max(0, seconds);
  const mins = Math.floor(s / 60);
  const secs = s % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

export function TakeJobAssessmentPage() {
  const { assessmentId = "" } = useParams<{ assessmentId: string }>();
  const navigate = useNavigate();

  const [session, setSession] = useState<JobAssessmentSession | null>(null);
  const [answers, setAnswers] = useState<Record<string, OptionKey>>({});
  const [currentIdx, setCurrentIdx] = useState(0);
  const [remaining, setRemaining] = useState(0);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const answersRef = useRef<Record<string, OptionKey>>({});
  const currentIdxRef = useRef(0);
  const submittedRef = useRef(false);
  const saveTimerRef = useRef<number | null>(null);

  useEffect(() => {
    answersRef.current = answers;
  }, [answers]);

  useEffect(() => {
    currentIdxRef.current = currentIdx;
  }, [currentIdx]);

  useEffect(() => {
    return () => {
      if (saveTimerRef.current) window.clearTimeout(saveTimerRef.current);
    };
  }, []);

  const toAnswerArray = (map: Record<string, OptionKey>) =>
    Object.entries(map).map(([question_id, selected_option]) => ({
      question_id,
      selected_option,
    }));

  const performSubmit = useCallback(
    async (isAuto: boolean) => {
      if (!assessmentId || submittedRef.current) return;
      if (saveTimerRef.current) {
        window.clearTimeout(saveTimerRef.current);
        saveTimerRef.current = null;
      }
      submittedRef.current = true;
      setConfirmOpen(false);
      setSubmitting(true);
      try {
        await submitJobAssessment(
          assessmentId,
          isAuto ? [] : toAnswerArray(answersRef.current)
        );
        toast.success(
          isAuto
            ? "Time is up! Your saved answers were automatically submitted."
            : "Assessment submitted successfully."
        );
        navigate(`/student/job-assessments/${assessmentId}/result`, {
          replace: true,
        });
      } catch (err) {
        submittedRef.current = false;
        setSubmitting(false);
        const alreadyFinal =
          err instanceof ApiError && (err.status === 409 || err.status === 410);
        toast.error(
          err instanceof Error ? err.message : "Could not submit assessment."
        );
        if (alreadyFinal || isAuto) {
          navigate(`/student/job-assessments/${assessmentId}/result`, {
            replace: true,
          });
        }
      }
    },
    [assessmentId, navigate]
  );

  // Load session
  useEffect(() => {
    if (!assessmentId) return;
    let active = true;
    setLoading(true);
    setError(null);

    getJobAssessmentSession(assessmentId)
      .then((data) => {
        if (!active) return;
        setSession(data);
        setAnswers(data.saved_answers || {});
        setRemaining(data.remaining_seconds);
      })
      .catch((err) => {
        if (!active) return;
        if (err instanceof ApiError && err.code === "ASSESSMENT_ALREADY_COMPLETED") {
          navigate(`/student/job-assessments/${assessmentId}/result`, {
            replace: true,
          });
          return;
        }
        setError(err instanceof Error ? err.message : "Could not load assessment.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [assessmentId, navigate]);

  // Strict server-synced countdown timer (ticks against expires_at)
  useEffect(() => {
    if (!session?.expires_at || submittedRef.current) return;
    const expiresMs = new Date(session.expires_at).getTime();
    const serverOffsetMs = new Date(session.server_now).getTime() - Date.now();

    const tick = () => {
      const approxServerNow = Date.now() + serverOffsetMs;
      const secsLeft = Math.max(0, Math.floor((expiresMs - approxServerNow) / 1000));
      setRemaining(secsLeft);
      if (secsLeft <= 0 && !submittedRef.current) {
        void performSubmit(true);
      }
    };
    tick();
    const id = window.setInterval(tick, 1000);
    return () => window.clearInterval(id);
  }, [session, performSubmit]);

  // Advisory integrity event listeners (never auto-fail students!)
  useEffect(() => {
    if (!assessmentId || !session) return;
    const logEvent = (
      type: "tab_hidden" | "window_blur" | "fullscreen_exit" | "fullscreen_entered"
    ) => {
      if (submittedRef.current) return;
      void recordJobAssessmentIntegrityEvent(assessmentId, type, {
        question_index: currentIdxRef.current,
      }).catch(() => {
        // Advisory logging must never interrupt the student's attempt
      });
    };

    const onVisibility = () => {
      if (document.hidden) logEvent("tab_hidden");
    };
    const onBlur = () => logEvent("window_blur");
    const onFullscreen = () => {
      logEvent(document.fullscreenElement ? "fullscreen_entered" : "fullscreen_exit");
    };

    document.addEventListener("visibilitychange", onVisibility);
    window.addEventListener("blur", onBlur);
    document.addEventListener("fullscreenchange", onFullscreen);
    return () => {
      document.removeEventListener("visibilitychange", onVisibility);
      window.removeEventListener("blur", onBlur);
      document.removeEventListener("fullscreenchange", onFullscreen);
    };
  }, [assessmentId, session]);

  // Autosave helper
  const scheduleAutosave = (nextMap: Record<string, OptionKey>) => {
    if (!assessmentId || submittedRef.current) return;
    if (saveTimerRef.current) window.clearTimeout(saveTimerRef.current);
    saveTimerRef.current = window.setTimeout(async () => {
      setSaving(true);
      try {
        await saveJobAssessmentProgress(assessmentId, toAnswerArray(nextMap));
      } catch {
        // Errors are surfaced cleanly on explicit submit / timer expiry
      } finally {
        setSaving(false);
      }
    }, 350);
  };

  function selectAnswer(questionId: string, option: OptionKey) {
    if (submittedRef.current || remaining <= 0) return;
    setAnswers((prev) => {
      const next = { ...prev, [questionId]: option };
      scheduleAutosave(next);
      return next;
    });
  }

  if (loading) {
    return (
      <div className="flex min-h-screen flex-col items-center justify-center gap-3 bg-background text-muted-foreground">
        <Loader2 className="h-7 w-7 animate-spin text-student" />
        <p className="text-sm">Loading your timed assessment…</p>
      </div>
    );
  }

  if (error || !session) {
    return (
      <div className="mx-auto flex min-h-screen max-w-lg items-center p-6">
        <Alert variant="destructive">
          <AlertCircle className="h-4 w-4" />
          <AlertTitle>Assessment unavailable</AlertTitle>
          <AlertDescription>{error || "Could not load session."}</AlertDescription>
        </Alert>
      </div>
    );
  }

  const question = session.questions[currentIdx];
  const answeredCount = Object.keys(answers).length;
  const urgent = remaining <= 120;

  return (
    <div className="min-h-screen bg-background text-foreground">
      {/* Sticky header with countdown */}
      <header className="sticky top-0 z-30 border-b bg-card/95 backdrop-blur">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-3 px-4 py-3">
          <div className="min-w-0">
            <p className="truncate text-sm font-semibold">{session.job_title}</p>
            <p className="text-xs text-muted-foreground">
              {answeredCount}/{session.questions.length} answered
              {saving ? " · Saving…" : " · Autosaved"}
            </p>
          </div>

          <div className="flex items-center gap-3">
            <Badge
              variant={urgent ? "destructive" : "student"}
              className="gap-1.5 px-3 py-1.5 font-mono text-sm"
            >
              <Clock className="h-4 w-4" />
              {formatClock(remaining)}
            </Badge>
            <Button
              type="button"
              variant="student"
              size="sm"
              disabled={submitting}
              onClick={() => setConfirmOpen(true)}
            >
              {submitting ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Send className="h-4 w-4" />
              )}
              Submit
            </Button>
          </div>
        </div>
      </header>

      <main className="mx-auto grid max-w-5xl gap-6 p-4 md:grid-cols-12 md:p-6">
        {/* Question Card */}
        <div className="space-y-4 md:col-span-8">
          <div className="flex items-center gap-2 rounded-md border bg-muted/30 px-3 py-2 text-xs text-muted-foreground">
            <ShieldAlert className="h-4 w-4 shrink-0 text-amber-600" />
            <span>
              Advisory notice: tab switches and focus changes are logged for recruiters only. Your assessment will auto-submit at 00:00.
            </span>
          </div>

          {question && (
            <Card>
              <CardHeader className="pb-3">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge variant="student">
                    Question {currentIdx + 1} of {session.questions.length}
                  </Badge>
                  <Badge variant="secondary">{question.skill_name}</Badge>
                  <Badge variant="outline">{question.difficulty}</Badge>
                </div>
                <CardTitle className="mt-3 text-base leading-relaxed sm:text-lg">
                  {question.question_text}
                </CardTitle>
              </CardHeader>

              <CardContent className="space-y-2.5">
                {question.options.map((opt) => {
                  const selected = answers[question.id] === opt.key;
                  return (
                    <button
                      key={opt.key}
                      type="button"
                      onClick={() => selectAnswer(question.id, opt.key)}
                      className={`flex w-full items-center gap-3 rounded-lg border px-4 py-3 text-left text-sm transition-colors ${
                        selected
                          ? "border-student bg-student-soft text-foreground"
                          : "border-input bg-card hover:bg-accent"
                      }`}
                    >
                      <span
                        className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-xs font-semibold ${
                          selected
                            ? "bg-student text-white"
                            : "border bg-muted text-muted-foreground"
                        }`}
                      >
                        {opt.key}
                      </span>
                      <span>{opt.text}</span>
                    </button>
                  );
                })}
              </CardContent>
            </Card>
          )}

          <div className="flex items-center justify-between">
            <Button
              type="button"
              variant="outline"
              disabled={currentIdx === 0}
              onClick={() => setCurrentIdx((i) => Math.max(0, i - 1))}
            >
              <ChevronLeft className="h-4 w-4" />
              Previous
            </Button>
            <Button
              type="button"
              variant="outline"
              disabled={currentIdx >= session.questions.length - 1}
              onClick={() =>
                setCurrentIdx((i) => Math.min(session.questions.length - 1, i + 1))
              }
            >
              Next
              <ChevronRight className="h-4 w-4" />
            </Button>
          </div>
        </div>

        {/* Question Palette */}
        <div className="md:col-span-4">
          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="text-sm">Question Navigator</CardTitle>
            </CardHeader>
            <CardContent>
              <div className="grid grid-cols-6 gap-2 sm:grid-cols-5">
                {session.questions.map((q, idx) => {
                  const isAnswered = Boolean(answers[q.id]);
                  const isCurrent = idx === currentIdx;
                  return (
                    <button
                      key={q.id}
                      type="button"
                      onClick={() => setCurrentIdx(idx)}
                      className={`h-9 rounded-md border text-xs font-medium transition-colors ${
                        isCurrent
                          ? "border-student bg-student text-white"
                          : isAnswered
                            ? "border-student/40 bg-student-soft text-student"
                            : "border-input bg-background text-muted-foreground hover:bg-accent"
                      }`}
                    >
                      {idx + 1}
                    </button>
                  );
                })}
              </div>
            </CardContent>
          </Card>
        </div>
      </main>

      {confirmOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-background/80 p-4 backdrop-blur-sm"
          role="dialog"
          aria-modal="true"
        >
          <Card className="w-full max-w-md shadow-xl">
            <CardHeader>
              <CardTitle className="text-base">Submit Assessment?</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4 text-sm text-muted-foreground">
              <p>
                You have answered <strong>{answeredCount}</strong> of{" "}
                <strong>{session.questions.length}</strong> questions.
                {answeredCount < session.questions.length && (
                  <>
                    {" "}
                    The remaining{" "}
                    <strong>{session.questions.length - answeredCount}</strong>{" "}
                    unanswered question(s) will receive zero marks.
                  </>
                )}
              </p>
              <p className="text-xs">
                This is your only attempt for this job. Once submitted, you cannot reopen or retake it.
              </p>
              <div className="flex justify-end gap-2">
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => setConfirmOpen(false)}
                >
                  Continue Answering
                </Button>
                <Button
                  type="button"
                  variant="student"
                  disabled={submitting}
                  onClick={() => void performSubmit(false)}
                >
                  {submitting && <Loader2 className="h-4 w-4 animate-spin" />}
                  Confirm Submit
                </Button>
              </div>
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  );
}
