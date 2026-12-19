import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import {
  AlertCircle,
  Check,
  CheckCircle2,
  Loader2,
  Pencil,
  Plus,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import { toast } from "sonner";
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
  analyzeStudentCV,
  confirmStudentSkills,
  getStudentSkills,
} from "@/services/skillsService";
import type {
  CVExtractionRecord,
  StudentSkillDraft,
  StudentSkillItem,
} from "@/types/skills";

const DEFAULT_CATEGORIES = [
  "Programming Languages",
  "Frontend Development",
  "Backend Development",
  "Frameworks & Libraries",
  "Databases",
  "Tools & Technologies",
  "Cloud Technologies",
  "AI & Machine Learning",
  "Soft Skills",
];

function toDraft(item: StudentSkillItem): StudentSkillDraft {
  return {
    localId: item.id || `${item.normalized_key}-${Math.random().toString(36).slice(2)}`,
    name: item.name,
    category: item.category,
    source: item.source,
    evidence: item.evidence,
    is_confirmed: item.is_confirmed,
  };
}

interface SkillReviewPanelProps {
  hasCv: boolean;
}

export function SkillReviewPanel({ hasCv }: SkillReviewPanelProps) {
  const [categories, setCategories] = useState<string[]>(DEFAULT_CATEGORIES);
  const [drafts, setDrafts] = useState<StudentSkillDraft[]>([]);
  const [latestExtraction, setLatestExtraction] =
    useState<CVExtractionRecord | null>(null);
  const [hasConfirmedOnServer, setHasConfirmedOnServer] = useState(false);

  const [loading, setLoading] = useState(true);
  const [analyzing, setAnalyzing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Add skill form state
  const [newName, setNewName] = useState("");
  const [newCategory, setNewCategory] = useState(DEFAULT_CATEGORIES[0]);

  // Inline edit state
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editName, setEditName] = useState("");
  const [editCategory, setEditCategory] = useState("");

  const loadSkills = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await getStudentSkills();
      if (data.categories.length > 0) setCategories(data.categories);
      setDrafts(data.skills.map(toDraft));
      setHasConfirmedOnServer(data.has_confirmed_skills);
      setLatestExtraction(data.latest_extraction);
      setDirty(false);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Could not load your saved skills right now."
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadSkills();
  }, [loadSkills]);

  const unconfirmedCount = useMemo(
    () => drafts.filter((d) => !d.is_confirmed).length,
    [drafts]
  );

  const grouped = useMemo(() => {
    const map = new Map<string, StudentSkillDraft[]>();
    for (const cat of categories) {
      const list = drafts.filter((d) => d.category === cat);
      if (list.length > 0) map.set(cat, list);
    }
    const others = drafts.filter((d) => !categories.includes(d.category));
    if (others.length > 0) map.set("Tools & Technologies", [
      ...(map.get("Tools & Technologies") || []),
      ...others,
    ]);
    return Array.from(map.entries());
  }, [categories, drafts]);

  async function handleAnalyzeCV() {
    if (!hasCv) {
      toast.error("Please upload your CV first.");
      return;
    }
    setAnalyzing(true);
    setError(null);
    try {
      const res = await analyzeStudentCV();
      setLatestExtraction(res.extraction);
      setDrafts(res.skills.map(toDraft));
      setDirty(true);
      toast.success(
        "CV analyzed! Review the extracted skills below and click Confirm & Save."
      );
    } catch (err) {
      const msg =
        err instanceof Error ? err.message : "Could not analyze your CV right now.";
      setError(msg);
      toast.error(msg);
    } finally {
      setAnalyzing(false);
    }
  }

  function handleAddSkill(e: FormEvent) {
    e.preventDefault();
    const cleaned = newName.trim();
    if (!cleaned) return;
    const exists = drafts.some(
      (d) => d.name.trim().toLowerCase() === cleaned.toLowerCase()
    );
    if (exists) {
      toast.error(`"${cleaned}" is already in your skill list.`);
      return;
    }
    setDrafts((prev) => [
      ...prev,
      {
        localId: `manual-${Date.now()}-${Math.random().toString(36).slice(2)}`,
        name: cleaned.slice(0, 80),
        category: newCategory,
        source: "manually_added",
        evidence: "Added manually",
        is_confirmed: false,
      },
    ]);
    setNewName("");
    setDirty(true);
  }

  function startEdit(skill: StudentSkillDraft) {
    setEditingId(skill.localId);
    setEditName(skill.name);
    setEditCategory(skill.category);
  }

  function commitEdit(localId: string) {
    const cleaned = editName.trim();
    if (!cleaned) {
      toast.error("Skill name cannot be empty.");
      return;
    }
    const duplicate = drafts.some(
      (d) =>
        d.localId !== localId &&
        d.name.trim().toLowerCase() === cleaned.toLowerCase()
    );
    if (duplicate) {
      toast.error(`"${cleaned}" already exists in your list.`);
      return;
    }
    setDrafts((prev) =>
      prev.map((d) =>
        d.localId === localId
          ? { ...d, name: cleaned.slice(0, 80), category: editCategory }
          : d
      )
    );
    setEditingId(null);
    setDirty(true);
  }

  function handleRemove(localId: string) {
    setDrafts((prev) => prev.filter((d) => d.localId !== localId));
    setDirty(true);
  }

  async function handleConfirmAndSave() {
    setSaving(true);
    setError(null);
    try {
      const saved = await confirmStudentSkills(
        drafts.map((d) => ({
          name: d.name.trim(),
          category: d.category,
          source: d.source,
          evidence: d.evidence,
        }))
      );
      setDrafts(saved.skills.map(toDraft));
      setHasConfirmedOnServer(saved.has_confirmed_skills);
      setLatestExtraction(saved.latest_extraction);
      setDirty(false);
      toast.success(
        saved.confirmed_skills.length > 0
          ? `Confirmed and saved ${saved.confirmed_skills.length} skill(s) for job matching.`
          : "Skill list updated."
      );
    } catch (err) {
      const msg =
        err instanceof Error ? err.message : "Could not save confirmed skills.";
      setError(msg);
      toast.error(msg);
    } finally {
      setSaving(false);
    }
  }

  return (
    <Card>
      <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <CardTitle>Skill Review &amp; Confirmation</CardTitle>
            {hasConfirmedOnServer && !dirty && unconfirmedCount === 0 ? (
              <Badge variant="hr">
                <CheckCircle2 className="h-3 w-3" />
                Confirmed ({drafts.length})
              </Badge>
            ) : unconfirmedCount > 0 ? (
              <Badge variant="student">Needs Review ({unconfirmedCount})</Badge>
            ) : (
              <Badge variant="outline">Not confirmed</Badge>
            )}
          </div>
          <CardDescription className="mt-1">
            Extract skills from your CV, then add, edit, or remove items before
            confirming. Only confirmed skills are used for job matching.
          </CardDescription>
        </div>

        <Button
          type="button"
          variant="student"
          size="sm"
          onClick={() => void handleAnalyzeCV()}
          disabled={analyzing || !hasCv}
          className="shrink-0"
        >
          {analyzing ? (
            <Loader2 className="h-4 w-4 animate-spin" />
          ) : (
            <Sparkles className="h-4 w-4" />
          )}
          {analyzing
            ? "Analyzing CV…"
            : latestExtraction?.status === "succeeded"
              ? "Re-analyze CV"
              : "Analyze CV"}
        </Button>
      </CardHeader>

      <CardContent className="space-y-5">
        {error && (
          <Alert variant="destructive">
            <AlertCircle className="h-4 w-4" />
            <AlertTitle>Action could not be completed</AlertTitle>
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        )}

        {latestExtraction?.status === "failed" && !error && (
          <Alert variant="destructive">
            <AlertCircle className="h-4 w-4" />
            <AlertTitle>Last CV analysis failed</AlertTitle>
            <AlertDescription>
              {latestExtraction.error_message ||
                "Please upload a readable PDF or DOCX and try again."}
            </AlertDescription>
          </Alert>
        )}

        {unconfirmedCount > 0 && (
          <Alert variant="info">
            <Sparkles className="h-4 w-4" />
            <AlertTitle>Review required before matching</AlertTitle>
            <AlertDescription>
              Extracted skills are suggestions only and are <strong>not</strong> counted
              toward job match scores until you click <strong>Confirm &amp; Save</strong>.
              Confirmed skills represent self-confirmed profile skills, not
              assessment-verified proficiency.
            </AlertDescription>
          </Alert>
        )}

        {/* Add Skill form */}
        <form
          onSubmit={handleAddSkill}
          className="grid gap-3 rounded-lg border bg-muted/30 p-4 sm:grid-cols-12"
        >
          <div className="space-y-1 sm:col-span-5">
            <Label htmlFor="add-skill-name">Add a skill manually</Label>
            <Input
              id="add-skill-name"
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              placeholder="e.g., PostgreSQL, Docker, TypeScript"
              maxLength={80}
            />
          </div>
          <div className="space-y-1 sm:col-span-4">
            <Label htmlFor="add-skill-category">Category</Label>
            <select
              id="add-skill-category"
              value={newCategory}
              onChange={(e) => setNewCategory(e.target.value)}
              className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              {categories.map((cat) => (
                <option key={cat} value={cat}>
                  {cat}
                </option>
              ))}
            </select>
          </div>
          <div className="flex items-end sm:col-span-3">
            <Button
              type="submit"
              variant="outline"
              className="w-full"
              disabled={!newName.trim()}
            >
              <Plus className="h-4 w-4" />
              Add Skill
            </Button>
          </div>
        </form>

        {/* Skills list grouped by category */}
        {loading ? (
          <div className="flex items-center justify-center gap-2 py-10 text-sm text-muted-foreground">
            <Loader2 className="h-4 w-4 animate-spin text-student" />
            Loading your skills…
          </div>
        ) : drafts.length === 0 ? (
          <div className="rounded-lg border border-dashed bg-muted/20 px-6 py-10 text-center">
            <p className="text-sm font-medium text-foreground">No skills added yet</p>
            <p className="mt-1 text-xs text-muted-foreground">
              {hasCv
                ? 'Click "Analyze CV" to extract skills automatically, or add them manually above.'
                : "Upload a PDF or DOCX CV above to extract skills automatically, or add them manually."}
            </p>
          </div>
        ) : (
          <div className="space-y-4">
            {grouped.map(([category, items]) => (
              <div key={category} className="space-y-2">
                <div className="flex items-center justify-between">
                  <h4 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                    {category}
                  </h4>
                  <span className="text-xs text-muted-foreground">{items.length}</span>
                </div>
                <div className="grid gap-2 sm:grid-cols-2">
                  {items.map((skill) => {
                    const isEditing = editingId === skill.localId;
                    return (
                      <div
                        key={skill.localId}
                        className="flex flex-col justify-between gap-2 rounded-md border bg-card p-3"
                      >
                        {isEditing ? (
                          <div className="space-y-2">
                            <Input
                              value={editName}
                              onChange={(e) => setEditName(e.target.value)}
                              maxLength={80}
                              aria-label="Edit skill name"
                            />
                            <select
                              value={editCategory}
                              onChange={(e) => setEditCategory(e.target.value)}
                              aria-label="Edit skill category"
                              className="flex h-9 w-full rounded-md border border-input bg-background px-2.5 text-xs"
                            >
                              {categories.map((cat) => (
                                <option key={cat} value={cat}>
                                  {cat}
                                </option>
                              ))}
                            </select>
                            <div className="flex gap-1.5">
                              <Button
                                type="button"
                                size="sm"
                                variant="student"
                                onClick={() => commitEdit(skill.localId)}
                              >
                                <Check className="h-3.5 w-3.5" />
                                Apply
                              </Button>
                              <Button
                                type="button"
                                size="sm"
                                variant="ghost"
                                onClick={() => setEditingId(null)}
                              >
                                <X className="h-3.5 w-3.5" />
                                Cancel
                              </Button>
                            </div>
                          </div>
                        ) : (
                          <>
                            <div className="flex items-start justify-between gap-2">
                              <div className="min-w-0">
                                <p className="truncate text-sm font-medium text-foreground">
                                  {skill.name}
                                </p>
                                <div className="mt-1 flex flex-wrap items-center gap-1.5">
                                  <Badge
                                    variant={
                                      skill.source === "manually_added"
                                        ? "secondary"
                                        : "student"
                                    }
                                    className="px-1.5 py-0 text-[10px]"
                                  >
                                    {skill.source === "manually_added"
                                      ? "Manually added"
                                      : "Extracted"}
                                  </Badge>
                                  {skill.is_confirmed && (
                                    <Badge
                                      variant="hr"
                                      className="px-1.5 py-0 text-[10px]"
                                    >
                                      Confirmed
                                    </Badge>
                                  )}
                                </div>
                              </div>
                              <div className="flex shrink-0 items-center gap-0.5">
                                <Button
                                  type="button"
                                  variant="ghost"
                                  size="icon"
                                  className="h-7 w-7"
                                  onClick={() => startEdit(skill)}
                                  aria-label={`Edit ${skill.name}`}
                                >
                                  <Pencil className="h-3.5 w-3.5" />
                                </Button>
                                <Button
                                  type="button"
                                  variant="ghost"
                                  size="icon"
                                  className="h-7 w-7 text-destructive hover:text-destructive"
                                  onClick={() => handleRemove(skill.localId)}
                                  aria-label={`Remove ${skill.name}`}
                                >
                                  <Trash2 className="h-3.5 w-3.5" />
                                </Button>
                              </div>
                            </div>
                            {skill.evidence && (
                              <p className="line-clamp-2 text-[11px] text-muted-foreground">
                                {skill.evidence}
                              </p>
                            )}
                          </>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>
            ))}
          </div>
        )}

        {/* Explicit Confirm & Save footer */}
        <div className="flex flex-col-reverse gap-3 border-t pt-4 sm:flex-row sm:items-center sm:justify-between">
          <p className="text-xs text-muted-foreground">
            {dirty || unconfirmedCount > 0
              ? "You have unconfirmed changes. Click Confirm & Save to apply them to job matching."
              : hasConfirmedOnServer
                ? "Your confirmed skills are active for Explore Jobs matching."
                : "Add or extract skills, then confirm them to unlock job match percentages."}
          </p>
          <Button
            type="button"
            variant="student"
            onClick={() => void handleConfirmAndSave()}
            disabled={saving || loading || (!dirty && unconfirmedCount === 0 && drafts.length === 0)}
            className="shrink-0"
          >
            {saving ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <CheckCircle2 className="h-4 w-4" />
            )}
            Confirm &amp; Save
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}
