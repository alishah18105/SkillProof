import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  AlertCircle,
  ArrowRight,
  Check,
  Info,
  Loader2,
  Sparkles,
} from "lucide-react";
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
import { Label } from "@/components/ui/label";
import { cn } from "@/lib/utils";
import type {
  CreateSelfAssessmentPayload,
  DifficultyChoice,
} from "@/types/assessment";
import type { StudentSkillItem } from "@/types/skills";

const DIFFICULTY_OPTIONS: { value: DifficultyChoice; label: string; desc: string }[] = [
  { value: "Mixed", label: "Mixed", desc: "Balanced Beginner, Intermediate & Advanced" },
  { value: "Beginner", label: "Beginner", desc: "Core concepts & fundamentals" },
  { value: "Intermediate", label: "Intermediate", desc: "Applied patterns & practical usage" },
  { value: "Advanced", label: "Advanced", desc: "Architecture, edge cases & optimization" },
];

interface SelfAssessmentSetupCardProps {
  confirmedSkills: StudentSkillItem[];
  allowedQuestionCounts: number[];
  defaultQuestionCount: number;
  maxSelectedSkills: number;
  loadingSkills: boolean;
  creating: boolean;
  error: string | null;
  onStart: (payload: CreateSelfAssessmentPayload) => Promise<void>;
}

export function SelfAssessmentSetupCard({
  confirmedSkills,
  allowedQuestionCounts,
  defaultQuestionCount,
  maxSelectedSkills,
  loadingSkills,
  creating,
  error,
  onStart,
}: SelfAssessmentSetupCardProps) {
  const [selectedSkills, setSelectedSkills] = useState<string[]>([]);
  const [questionCount, setQuestionCount] = useState<number>(defaultQuestionCount);
  const [difficulty, setDifficulty] = useState<DifficultyChoice>("Mixed");

  const maxReached = selectedSkills.length >= maxSelectedSkills;

  const groupedSkills = useMemo(() => {
    const map = new Map<string, StudentSkillItem[]>();
    for (const sk of confirmedSkills) {
      const arr = map.get(sk.category) ?? [];
      arr.push(sk);
      map.set(sk.category, arr);
    }
    return Array.from(map.entries());
  }, [confirmedSkills]);

  function toggleSkill(name: string) {
    setSelectedSkills((prev) => {
      if (prev.includes(name)) return prev.filter((item) => item !== name);
      if (prev.length >= maxSelectedSkills) return prev;
      return [...prev, name];
    });
  }

  async function handleSubmit() {
    if (selectedSkills.length === 0 || creating) return;
    await onStart({
      selected_skills: selectedSkills,
      question_count: questionCount,
      difficulty,
    });
  }

  const perSkillEstimate = useMemo(() => {
    if (selectedSkills.length === 0) return "";
    const base = Math.floor(questionCount / selectedSkills.length);
    const rem = questionCount % selectedSkills.length;
    return rem === 0
      ? `~${base} question(s) per skill`
      : `${base}–${base + 1} question(s) per skill`;
  }, [questionCount, selectedSkills.length]);

  return (
    <Card>
      <CardHeader className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <CardTitle>Start a Self-Assessment</CardTitle>
            <Badge variant="student">Untimed • Practice</Badge>
          </div>
          <CardDescription className="mt-1">
            Choose up to {maxSelectedSkills} of your confirmed skills and test your
            knowledge with AI-generated multiple-choice questions.
          </CardDescription>
        </div>
      </CardHeader>

      <CardContent className="space-y-6">
        <Alert variant="info">
          <Info className="h-4 w-4" />
          <AlertTitle>Self-assessment notice</AlertTitle>
          <AlertDescription>
            Self-assessments are for personal practice and skill discovery. They are{" "}
            <strong>kept separate</strong> from professionally verified skills and do not
            count as certification. Unfinished sessions stay resumable for 24 hours.
          </AlertDescription>
        </Alert>

        {error && (
          <Alert variant="destructive">
            <AlertCircle className="h-4 w-4" />
            <AlertTitle>Could not create assessment</AlertTitle>
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        )}

        {loadingSkills ? (
          <div className="flex items-center gap-2 py-8 text-sm text-muted-foreground">
            <Loader2 className="h-4 w-4 animate-spin text-student" />
            Loading your confirmed skills…
          </div>
        ) : confirmedSkills.length === 0 ? (
          <div className="flex flex-col items-center justify-center rounded-lg border border-dashed bg-muted/30 px-6 py-10 text-center">
            <Sparkles className="mb-2 h-7 w-7 text-student" />
            <h3 className="text-sm font-semibold text-foreground">
              Confirm your skills first
            </h3>
            <p className="mt-1 max-w-md text-xs text-muted-foreground">
              Self-assessments can only be generated from skills you have reviewed and
              confirmed in Profile &amp; CV.
            </p>
            <Button asChild variant="student" size="sm" className="mt-4">
              <Link to="/student/profile">
                Go to Profile &amp; CV
                <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            </Button>
          </div>
        ) : (
          <>
            {/* 1. Skill selection */}
            <div className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <Label className="text-sm font-semibold">
                  1. Select confirmed skills ({selectedSkills.length}/{maxSelectedSkills})
                </Label>
                {selectedSkills.length > 0 && (
                  <button
                    type="button"
                    onClick={() => setSelectedSkills([])}
                    className="text-xs font-medium text-muted-foreground underline-offset-4 hover:text-foreground hover:underline"
                  >
                    Clear selection
                  </button>
                )}
              </div>

              <div className="space-y-3 rounded-lg border bg-muted/20 p-4">
                {groupedSkills.map(([category, items]) => (
                  <div key={category} className="space-y-1.5">
                    <p className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
                      {category}
                    </p>
                    <div className="flex flex-wrap gap-2">
                      {items.map((skill) => {
                        const isSelected = selectedSkills.includes(skill.name);
                        const disabled = !isSelected && maxReached;
                        return (
                          <button
                            key={skill.id}
                            type="button"
                            onClick={() => toggleSkill(skill.name)}
                            disabled={disabled || creating}
                            className={cn(
                              "inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                              isSelected
                                ? "border-student bg-student text-white"
                                : disabled
                                  ? "cursor-not-allowed border-border bg-muted/50 text-muted-foreground opacity-50"
                                  : "border-border bg-background text-foreground hover:border-student/60 hover:bg-student-soft"
                            )}
                          >
                            {isSelected && <Check className="h-3 w-3" />}
                            {skill.name}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                ))}
              </div>
              {maxReached && (
                <p className="text-xs text-muted-foreground">
                  Maximum of {maxSelectedSkills} skills selected. Deselect one to pick another.
                </p>
              )}
            </div>

            {/* 2. Question count */}
            <div className="space-y-2.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <Label className="text-sm font-semibold">2. Number of questions</Label>
                {perSkillEstimate && (
                  <span className="text-xs text-muted-foreground">{perSkillEstimate}</span>
                )}
              </div>
              <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
                {allowedQuestionCounts.map((count) => {
                  const active = questionCount === count;
                  return (
                    <button
                      key={count}
                      type="button"
                      onClick={() => setQuestionCount(count)}
                      disabled={creating}
                      className={cn(
                        "flex flex-col items-center justify-center rounded-lg border px-4 py-3 text-center transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                        active
                          ? "border-student bg-student-soft text-student"
                          : "border-border bg-card text-foreground hover:bg-accent"
                      )}
                    >
                      <span className="text-lg font-semibold">{count}</span>
                      <span className="text-[11px] text-muted-foreground">
                        {count === defaultQuestionCount ? "Default" : "Questions"}
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>

            {/* 3. Difficulty */}
            <div className="space-y-2.5">
              <Label className="text-sm font-semibold">3. Difficulty level</Label>
              <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
                {DIFFICULTY_OPTIONS.map((opt) => {
                  const active = difficulty === opt.value;
                  return (
                    <button
                      key={opt.value}
                      type="button"
                      onClick={() => setDifficulty(opt.value)}
                      disabled={creating}
                      className={cn(
                        "rounded-lg border p-3 text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                        active
                          ? "border-student bg-student-soft"
                          : "border-border bg-card hover:bg-accent"
                      )}
                    >
                      <p
                        className={cn(
                          "text-sm font-medium",
                          active ? "text-student" : "text-foreground"
                        )}
                      >
                        {opt.label}
                      </p>
                      <p className="mt-0.5 text-[11px] text-muted-foreground">{opt.desc}</p>
                    </button>
                  );
                })}
              </div>
            </div>

            {/* Action footer */}
            <div className="flex flex-col-reverse gap-3 border-t pt-4 sm:flex-row sm:items-center sm:justify-between">
              <p className="text-xs text-muted-foreground">
                {selectedSkills.length === 0
                  ? "Select at least 1 confirmed skill to generate questions."
                  : `Ready: ${questionCount} ${difficulty.toLowerCase()} question(s) covering ${selectedSkills.join(", ")}.`}
              </p>
              <Button
                type="button"
                variant="student"
                onClick={() => void handleSubmit()}
                disabled={selectedSkills.length === 0 || creating}
                className="shrink-0"
              >
                {creating ? (
                  <>
                    <Loader2 className="h-4 w-4 animate-spin" />
                    Generating questions…
                  </>
                ) : (
                  <>
                    <Sparkles className="h-4 w-4" />
                    Start Assessment
                  </>
                )}
              </Button>
            </div>
          </>
        )}
      </CardContent>
    </Card>
  );
}
