import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  AlertCircle,
  ArrowLeft,
  CheckCircle2,
  ClipboardCheck,
  Loader2,
  Lock,
  Plus,
  RefreshCw,
  Save,
  Sparkles,
  Trash2,
  Unlock,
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
import {
  approveHRJobTemplate,
  generateHRJobTemplate,
  getHRJobTemplate,
  replaceTemplateQuestionAI,
  revertHRJobTemplateToDraft,
  saveHRJobTemplateQuestions,
} from "@/services/jobAssessmentService";
import { publishHRJob } from "@/services/jobService";
import type {
  DifficultyLevel,
  JobTemplateResponse,
  OptionKey,
  TemplateQuestionInput,
} from "@/types/jobAssessment";

const OPTION_KEYS: OptionKey[] = ["A", "B", "C", "D"];
const DIFFICULTIES: DifficultyLevel[] = ["Beginner", "Intermediate", "Advanced"];

export function HRJobAssessmentPage() {
  const { jobId = "" } = useParams<{ jobId: string }>();

  const [template, setTemplate] = useState<JobTemplateResponse | null>(null);
  const [draftQuestions, setDraftQuestions] = useState<TemplateQuestionInput[]>([]);
  const [dirty, setDirty] = useState(false);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [replacingIndex, setReplacingIndex] = useState<number | null>(null);
  const [jobPublished, setJobPublished] = useState(false);

  const syncFromResponse = useCallback((data: JobTemplateResponse) => {
    setTemplate(data);
    setDraftQuestions(
      data.questions.map((q) => ({
        skill_name: q.skill_name,
        difficulty: q.difficulty,
        question_text: q.question_text,
        options: OPTION_KEYS.map((k) => {
          const found = q.options.find((o) => o.key === k);
          return { key: k, text: found?.text || "" };
        }),
        correct_option: q.correct_option,
        explanation: q.explanation,
        source: q.source,
      }))
    );
    setDirty(false);
  }, []);

  const loadTemplate = useCallback(async () => {
    if (!jobId) return;
    setLoading(true);
    setError(null);
    try {
      const data = await getHRJobTemplate(jobId);
      syncFromResponse(data);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Could not load assessment template."
      );
    } finally {
      setLoading(false);
    }
  }, [jobId, syncFromResponse]);

  useEffect(() => {
    void loadTemplate();
  }, [loadTemplate]);

  const isLocked = template?.status === "locked";
  const isApproved = template?.status === "approved";
  const canEdit = Boolean(template && template.status === "draft");

  async function handleGenerateAll() {
    if (!jobId) return;
    setBusyAction("generate");
    setError(null);
    try {
      const data = await generateHRJobTemplate(jobId);
      syncFromResponse(data);
      toast.success("Generated 30 job-tailored MCQs. Review them before approval.");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to generate MCQs.");
    } finally {
      setBusyAction(null);
    }
  }

  async function handleSaveDraft() {
    if (!jobId || draftQuestions.length === 0) return;
    setBusyAction("save");
    try {
      const data = await saveHRJobTemplateQuestions(jobId, draftQuestions);
      syncFromResponse(data);
      toast.success("Assessment questions saved as draft.");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not save changes.");
    } finally {
      setBusyAction(null);
    }
  }

  async function handleApprove() {
    if (!jobId) return;
    if (dirty) {
      toast.error("Please save your pending edits before approving.");
      return;
    }
    setBusyAction("approve");
    try {
      const data = await approveHRJobTemplate(jobId);
      syncFromResponse(data);
      toast.success("Assessment approved! You can now publish this job.");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not approve template.");
    } finally {
      setBusyAction(null);
    }
  }

  async function handleRevertToDraft() {
    if (!jobId) return;
    setBusyAction("draft");
    try {
      const data = await revertHRJobTemplateToDraft(jobId);
      syncFromResponse(data);
      toast.success("Template moved back to draft for editing.");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not move to draft.");
    } finally {
      setBusyAction(null);
    }
  }

  async function handlePublishJob() {
    if (!jobId) return;
    setBusyAction("publish");
    try {
      await publishHRJob(jobId);
      setJobPublished(true);
      toast.success("Job published! Candidates can now apply and take the assessment.");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not publish job.");
    } finally {
      setBusyAction(null);
    }
  }

  async function handleReplaceWithAI(idx: number) {
    if (!jobId) return;
    if (dirty) {
      toast.error("Save your current edits before replacing a question with AI.");
      return;
    }
    const target = draftQuestions[idx];
    setReplacingIndex(idx);
    try {
      const data = await replaceTemplateQuestionAI(jobId, {
        order_index: idx,
        skill_name: target?.skill_name,
        difficulty: target?.difficulty,
      });
      syncFromResponse(data);
      toast.success(`Question #${idx + 1} replaced using AI.`);
    } catch (err) {
      toast.error(
        err instanceof Error ? err.message : "Could not replace question."
      );
    } finally {
      setReplacingIndex(null);
    }
  }

  function updateQuestion(idx: number, patch: Partial<TemplateQuestionInput>) {
    setDraftQuestions((prev) =>
      prev.map((q, i) => (i === idx ? { ...q, ...patch } : q))
    );
    setDirty(true);
  }

  function updateOption(idx: number, optKey: OptionKey, text: string) {
    setDraftQuestions((prev) =>
      prev.map((q, i) => {
        if (i !== idx) return q;
        return {
          ...q,
          options: q.options.map((o) => (o.key === optKey ? { ...o, text } : o)),
        };
      })
    );
    setDirty(true);
  }

  function handleDeleteQuestion(idx: number) {
    setDraftQuestions((prev) => prev.filter((_, i) => i !== idx));
    setDirty(true);
  }

  function handleAddManual() {
    if (draftQuestions.length >= 30) return;
    const defaultSkill = template?.required_skills[0] || "General";
    setDraftQuestions((prev) => [
      ...prev,
      {
        skill_name: defaultSkill,
        difficulty: "Intermediate",
        question_text: "",
        options: OPTION_KEYS.map((k) => ({ key: k, text: "" })),
        correct_option: "A",
        explanation: "",
        source: "manual",
      },
    ]);
    setDirty(true);
  }

  return (
    <PortalShell
      portal="hr"
      pageTitle="Job Assessment Builder"
      pageDescription={
        template
          ? `${template.job_title} · 30 MCQs · 15 minutes · 30 marks`
          : "Generate, review, edit, and approve the 30-MCQ job assessment."
      }
      headerAction={
        <Button asChild variant="outline" size="sm">
          <Link to="/hr/jobs">
            <ArrowLeft className="h-3.5 w-3.5" />
            Back to Jobs
          </Link>
        </Button>
      }
    >
      {error && (
        <Alert variant="destructive">
          <AlertCircle className="h-4 w-4" />
          <AlertTitle>Could not load assessment</AlertTitle>
          <AlertDescription className="mt-1 flex items-center justify-between gap-2">
            <span>{error}</span>
            <Button variant="outline" size="sm" onClick={() => void loadTemplate()}>
              Retry
            </Button>
          </AlertDescription>
        </Alert>
      )}

      {loading ? (
        <div className="flex flex-col items-center justify-center gap-3 rounded-lg border bg-card py-16 text-muted-foreground">
          <Loader2 className="h-6 w-6 animate-spin text-hr" />
          <p className="text-sm">Loading assessment template…</p>
        </div>
      ) : template ? (
        <>
          {/* Status & controls bar */}
          <Card>
            <CardHeader className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
              <div className="space-y-1.5">
                <div className="flex flex-wrap items-center gap-2">
                  <CardTitle className="text-lg">{template.job_title}</CardTitle>
                  <Badge
                    variant={
                      isApproved || isLocked ? "hr" : "secondary"
                    }
                    className="gap-1"
                  >
                    {isLocked ? (
                      <Lock className="h-3 w-3" />
                    ) : (
                      <ClipboardCheck className="h-3 w-3" />
                    )}
                    {isLocked
                      ? "Locked (Attempts Started)"
                      : isApproved
                        ? "Approved (Ready)"
                        : "Draft"}
                  </Badge>
                  <Badge variant="outline">
                    {draftQuestions.length} / 30 questions
                  </Badge>
                  {template.experience_level && (
                    <Badge variant="outline">{template.experience_level}</Badge>
                  )}
                </div>
                <CardDescription>
                  Pass ≥ {template.pass_threshold}% · Borderline{" "}
                  {template.borderline_threshold}%–&lt;{template.pass_threshold}% · Fail &lt;{" "}
                  {template.borderline_threshold}%
                  {template.model_used ? ` · Generated with ${template.model_used}` : ""}
                </CardDescription>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                {!isLocked && !isApproved && (
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    disabled={Boolean(busyAction)}
                    onClick={() => void handleGenerateAll()}
                  >
                    {busyAction === "generate" ? (
                      <Loader2 className="h-4 w-4 animate-spin" />
                    ) : (
                      <Sparkles className="h-4 w-4 text-hr" />
                    )}
                    {draftQuestions.length > 0 ? "Regenerate 30 MCQs" : "Generate 30 MCQs"}
                  </Button>
                )}

                {canEdit && draftQuestions.length > 0 && (
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    disabled={Boolean(busyAction) || !dirty}
                    onClick={() => void handleSaveDraft()}
                  >
                    {busyAction === "save" ? (
                      <Loader2 className="h-4 w-4 animate-spin" />
                    ) : (
                      <Save className="h-4 w-4" />
                    )}
                    Save Draft
                  </Button>
                )}

                {canEdit && (
                  <Button
                    type="button"
                    variant="hr"
                    size="sm"
                    disabled={Boolean(busyAction) || !template.can_approve || dirty}
                    onClick={() => void handleApprove()}
                  >
                    {busyAction === "approve" ? (
                      <Loader2 className="h-4 w-4 animate-spin" />
                    ) : (
                      <CheckCircle2 className="h-4 w-4" />
                    )}
                    Approve Template
                  </Button>
                )}

                {isApproved && (
                  <>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      disabled={Boolean(busyAction)}
                      onClick={() => void handleRevertToDraft()}
                    >
                      {busyAction === "draft" ? (
                        <Loader2 className="h-4 w-4 animate-spin" />
                      ) : (
                        <Unlock className="h-4 w-4" />
                      )}
                      Edit (Move to Draft)
                    </Button>
                    <Button
                      type="button"
                      variant="hr"
                      size="sm"
                      disabled={Boolean(busyAction) || jobPublished}
                      onClick={() => void handlePublishJob()}
                    >
                      {busyAction === "publish" ? (
                        <Loader2 className="h-4 w-4 animate-spin" />
                      ) : (
                        <CheckCircle2 className="h-4 w-4" />
                      )}
                      {jobPublished ? "Published" : "Publish Job"}
                    </Button>
                  </>
                )}
              </div>
            </CardHeader>

            {(isLocked || isApproved || dirty || template.validation_errors.length > 0) && (
              <CardContent className="space-y-2 pt-0">
                {isLocked && (
                  <Alert>
                    <Lock className="h-4 w-4" />
                    <AlertDescription>
                      This assessment is permanently locked because at least one candidate has already started an attempt. Questions are read-only to preserve scoring fairness.
                    </AlertDescription>
                  </Alert>
                )}
                {isApproved && (
                  <Alert>
                    <CheckCircle2 className="h-4 w-4 text-hr" />
                    <AlertDescription>
                      Approved templates are read-only. Click <strong>Edit (Move to Draft)</strong> to make changes (re-approval will be required before new applications).
                    </AlertDescription>
                  </Alert>
                )}
                {dirty && canEdit && (
                  <Alert>
                    <AlertDescription>
                      You have unsaved edits. Click <strong>Save Draft</strong> before approving or using AI replacement.
                    </AlertDescription>
                  </Alert>
                )}
                {canEdit && template.validation_errors.length > 0 && (
                  <Alert variant="destructive">
                    <AlertCircle className="h-4 w-4" />
                    <AlertTitle>Requirements before approval</AlertTitle>
                    <AlertDescription>
                      <ul className="mt-1 list-disc space-y-0.5 pl-4 text-xs">
                        {template.validation_errors.slice(0, 5).map((e, i) => (
                          <li key={i}>{e}</li>
                        ))}
                      </ul>
                    </AlertDescription>
                  </Alert>
                )}
              </CardContent>
            )}
          </Card>

          {/* Empty state */}
          {draftQuestions.length === 0 ? (
            <Card>
              <CardContent className="flex flex-col items-center justify-center px-6 py-16 text-center">
                <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-full bg-hr-soft text-hr">
                  <Sparkles className="h-6 w-6" />
                </div>
                <h3 className="text-sm font-semibold">No questions generated yet</h3>
                <p className="mt-1 max-w-md text-xs text-muted-foreground">
                  Use Gemini AI to generate 30 balanced MCQs across:{" "}
                  <strong>{template.required_skills.join(", ")}</strong>.
                </p>
                <div className="mt-4 flex flex-wrap justify-center gap-2">
                  <Button
                    type="button"
                    variant="hr"
                    size="sm"
                    disabled={Boolean(busyAction)}
                    onClick={() => void handleGenerateAll()}
                  >
                    {busyAction === "generate" ? (
                      <Loader2 className="h-4 w-4 animate-spin" />
                    ) : (
                      <Sparkles className="h-4 w-4" />
                    )}
                    Generate 30 MCQs with AI
                  </Button>
                  {canEdit && (
                    <Button type="button" variant="outline" size="sm" onClick={handleAddManual}>
                      <Plus className="h-4 w-4" />
                      Add Manual Question
                    </Button>
                  )}
                </div>
              </CardContent>
            </Card>
          ) : (
            <div className="space-y-4">
              {draftQuestions.map((q, idx) => (
                <Card key={`${idx}-${q.source}`}>
                  <CardHeader className="flex flex-col gap-3 pb-3 sm:flex-row sm:items-center sm:justify-between">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge variant="hr">Q{idx + 1}</Badge>
                      <Badge variant="secondary">{q.skill_name || "Skill"}</Badge>
                      <Badge variant="outline">{q.difficulty}</Badge>
                      <Badge variant="outline" className="text-[11px] capitalize">
                        {q.source.replace("_", " ")}
                      </Badge>
                    </div>
                    {canEdit && (
                      <div className="flex flex-wrap gap-2">
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          disabled={Boolean(busyAction) || replacingIndex !== null || dirty}
                          onClick={() => void handleReplaceWithAI(idx)}
                        >
                          {replacingIndex === idx ? (
                            <Loader2 className="h-3.5 w-3.5 animate-spin" />
                          ) : (
                            <RefreshCw className="h-3.5 w-3.5 text-hr" />
                          )}
                          Replace with AI
                        </Button>
                        <Button
                          type="button"
                          variant="ghost"
                          size="sm"
                          className="text-destructive hover:text-destructive"
                          onClick={() => handleDeleteQuestion(idx)}
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                          Delete
                        </Button>
                      </div>
                    )}
                  </CardHeader>

                  <CardContent className="space-y-3">
                    <div className="grid gap-3 sm:grid-cols-3">
                      <div className="space-y-1">
                        <Label className="text-xs">Skill</Label>
                        <Input
                          value={q.skill_name}
                          disabled={!canEdit}
                          onChange={(e) => updateQuestion(idx, { skill_name: e.target.value })}
                        />
                      </div>
                      <div className="space-y-1">
                        <Label className="text-xs">Difficulty</Label>
                        <select
                          value={q.difficulty}
                          disabled={!canEdit}
                          onChange={(e) =>
                            updateQuestion(idx, {
                              difficulty: e.target.value as DifficultyLevel,
                            })
                          }
                          className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm disabled:opacity-60"
                        >
                          {DIFFICULTIES.map((d) => (
                            <option key={d} value={d}>
                              {d}
                            </option>
                          ))}
                        </select>
                      </div>
                      <div className="space-y-1">
                        <Label className="text-xs">Correct Answer</Label>
                        <select
                          value={q.correct_option}
                          disabled={!canEdit}
                          onChange={(e) =>
                            updateQuestion(idx, {
                              correct_option: e.target.value as OptionKey,
                            })
                          }
                          className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm disabled:opacity-60"
                        >
                          {OPTION_KEYS.map((k) => (
                            <option key={k} value={k}>
                              Option {k}
                            </option>
                          ))}
                        </select>
                      </div>
                    </div>

                    <div className="space-y-1">
                      <Label className="text-xs">Question statement</Label>
                      <textarea
                        rows={2}
                        disabled={!canEdit}
                        value={q.question_text}
                        onChange={(e) =>
                          updateQuestion(idx, { question_text: e.target.value })
                        }
                        className="flex w-full rounded-md border border-input bg-background px-3 py-2 text-sm disabled:opacity-60"
                      />
                    </div>

                    <div className="grid gap-2 sm:grid-cols-2">
                      {q.options.map((opt) => {
                        const isCorrect = opt.key === q.correct_option;
                        return (
                          <div key={opt.key} className="flex items-center gap-2">
                            <span
                              className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-xs font-semibold ${
                                isCorrect
                                  ? "bg-hr text-white"
                                  : "border bg-muted text-muted-foreground"
                              }`}
                            >
                              {opt.key}
                            </span>
                            <Input
                              value={opt.text}
                              disabled={!canEdit}
                              onChange={(e) => updateOption(idx, opt.key, e.target.value)}
                              className={isCorrect ? "border-hr/60" : ""}
                            />
                          </div>
                        );
                      })}
                    </div>

                    <div className="space-y-1">
                      <Label className="text-xs">Explanation (HR-only — never shown to applicants)</Label>
                      <Input
                        value={q.explanation}
                        disabled={!canEdit}
                        onChange={(e) => updateQuestion(idx, { explanation: e.target.value })}
                        placeholder="Why is the correct option right?"
                      />
                    </div>
                  </CardContent>
                </Card>
              ))}

              {canEdit && draftQuestions.length < 30 && (
                <Button type="button" variant="outline" onClick={handleAddManual}>
                  <Plus className="h-4 w-4" />
                  Add Manual Question ({draftQuestions.length}/30)
                </Button>
              )}
            </div>
          )}
        </>
      ) : null}
    </PortalShell>
  );
}
