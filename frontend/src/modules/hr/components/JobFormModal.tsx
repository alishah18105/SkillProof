import { useEffect, useState, type FormEvent } from "react";
import { AlertCircle, Loader2, X } from "lucide-react";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Separator } from "@/components/ui/separator";
import { SkillTagInput } from "@/modules/hr/components/SkillTagInput";
import type {
  EmploymentType,
  ExperienceLevel,
  Job,
  JobCreateStatus,
  JobPayload,
  JobUpdatePayload,
  WorkArrangement,
} from "@/types/job";

const EMPLOYMENT_TYPES: EmploymentType[] = ["Full-time", "Part-time", "Internship"];
const WORK_ARRANGEMENTS: WorkArrangement[] = ["Remote", "On-site", "Hybrid"];
const EXPERIENCE_LEVELS: ExperienceLevel[] = [
  "Entry / Intern",
  "Junior",
  "Mid-Level",
  "Senior",
];

interface JobFormModalProps {
  open: boolean;
  editingJob: Job | null;
  onClose: () => void;
  onCreate: (payload: JobPayload) => Promise<void>;
  onUpdate: (jobId: string, payload: JobUpdatePayload) => Promise<void>;
}

export function JobFormModal({
  open,
  editingJob,
  onClose,
  onCreate,
  onUpdate,
}: JobFormModalProps) {
  const isEditing = Boolean(editingJob);

  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [requiredSkills, setRequiredSkills] = useState<string[]>([]);
  const [optionalSkills, setOptionalSkills] = useState<string[]>([]);
  const [employmentType, setEmploymentType] = useState<EmploymentType>("Full-time");
  const [workArrangement, setWorkArrangement] = useState<WorkArrangement>("Remote");
  const [experienceLevel, setExperienceLevel] = useState<ExperienceLevel | "">("");
  const [location, setLocation] = useState("");
  const [workingHours, setWorkingHours] = useState("");
  const [salaryDisclosed, setSalaryDisclosed] = useState(false);
  const [salaryDetails, setSalaryDetails] = useState("");
  const [assessmentRequired, setAssessmentRequired] = useState(false);
  const [status, setStatus] = useState<JobCreateStatus>("draft");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setError(null);
    if (editingJob) {
      setTitle(editingJob.title);
      setDescription(editingJob.description);
      setRequiredSkills(editingJob.required_skills);
      setOptionalSkills(editingJob.optional_skills);
      setEmploymentType(editingJob.employment_type || "Full-time");
      setWorkArrangement(editingJob.work_arrangement || "Remote");
      setExperienceLevel(editingJob.experience_level || "");
      setLocation(editingJob.location || "");
      setWorkingHours(editingJob.working_hours || "");
      setSalaryDisclosed(editingJob.salary_disclosed);
      setSalaryDetails(editingJob.salary_details || "");
      setAssessmentRequired(editingJob.assessment_required);
      setStatus(editingJob.status === "published" ? "published" : "draft");
    } else {
      setTitle("");
      setDescription("");
      setRequiredSkills([]);
      setOptionalSkills([]);
      setEmploymentType("Full-time");
      setWorkArrangement("Remote");
      setExperienceLevel("");
      setLocation("");
      setWorkingHours("");
      setSalaryDisclosed(false);
      setSalaryDetails("");
      setAssessmentRequired(false);
      setStatus("draft");
    }
  }, [open, editingJob]);

  if (!open) return null;

  async function submitWithStatus(targetStatus?: JobCreateStatus) {
    setError(null);

    if (title.trim().length < 3) {
      setError("Job title must be at least 3 characters.");
      return;
    }
    if (description.trim().length < 10) {
      setError("Job description must be at least 10 characters.");
      return;
    }
    if (requiredSkills.length === 0) {
      setError("Add at least one required skill.");
      return;
    }

    let durationNum: number | null = null;
    if (assessmentRequired) {
      durationNum = 15;
    }

    const basePayload = {
      title: title.trim(),
      description: description.trim(),
      required_skills: requiredSkills,
      optional_skills: optionalSkills,
      employment_type: employmentType,
      work_arrangement: workArrangement,
      experience_level: experienceLevel || null,
      location: location.trim() || null,
      working_hours: workingHours.trim() || null,
      salary_disclosed: salaryDisclosed,
      salary_details: salaryDisclosed ? salaryDetails.trim() || null : null,
      assessment_required: assessmentRequired,
      assessment_duration_mins: assessmentRequired ? durationNum : null,
    };

    setSubmitting(true);
    try {
      if (isEditing && editingJob) {
        const updatePayload: JobUpdatePayload = {
          ...basePayload,
          ...(targetStatus ? { status: targetStatus } : {}),
        };
        await onUpdate(editingJob.id, updatePayload);
      } else {
        await onCreate({
          ...basePayload,
          status: targetStatus || status,
        });
      }
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save job posting.");
    } finally {
      setSubmitting(false);
    }
  }

  function handleFormSubmit(e: FormEvent) {
    e.preventDefault();
    void submitWithStatus(isEditing ? undefined : status);
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-background/80 p-4 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-labelledby="job-form-title"
    >
      <div className="flex max-h-[90vh] w-full max-w-2xl flex-col overflow-hidden rounded-xl border bg-card text-card-foreground shadow-xl">
        {/* Header */}
        <div className="flex items-center justify-between border-b px-6 py-4">
          <div>
            <h2 id="job-form-title" className="text-lg font-semibold tracking-tight">
              {isEditing ? "Edit Job Posting" : "Create Job Posting"}
            </h2>
            <p className="text-xs text-muted-foreground">
              {isEditing
                ? "Update role requirements, compensation, or assessment settings."
                : "Save as a draft or publish immediately for students."}
            </p>
          </div>
          <Button
            type="button"
            variant="ghost"
            size="icon"
            onClick={onClose}
            disabled={submitting}
            aria-label="Close form"
          >
            <X className="h-4 w-4" />
          </Button>
        </div>

        {/* Scrollable body */}
        <form
          onSubmit={handleFormSubmit}
          className="flex min-h-0 flex-1 flex-col overflow-hidden"
        >
          <div className="flex-1 space-y-5 overflow-y-auto px-6 py-5">
            {error && (
              <Alert variant="destructive">
                <AlertCircle className="h-4 w-4" />
                <AlertDescription>{error}</AlertDescription>
              </Alert>
            )}

            <div className="space-y-1.5">
              <Label htmlFor="job-title">Job title *</Label>
              <Input
                id="job-title"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="e.g., Junior Full-Stack Developer"
                maxLength={160}
                required
              />
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="job-description">Job description *</Label>
              <textarea
                id="job-description"
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder="Describe responsibilities, expectations, and what success looks like in this role…"
                rows={4}
                maxLength={5000}
                required
                className="flex w-full rounded-md border border-input bg-background px-3 py-2 text-sm ring-offset-background placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-1 disabled:cursor-not-allowed disabled:opacity-50"
              />
            </div>

            <div className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-1.5">
                <Label htmlFor="job-required-skills">Required skills *</Label>
                <SkillTagInput
                  id="job-required-skills"
                  values={requiredSkills}
                  onChange={setRequiredSkills}
                  placeholder="e.g., React, Python"
                  variant="required"
                  disabled={submitting}
                />
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="job-optional-skills">Optional skills</Label>
                <SkillTagInput
                  id="job-optional-skills"
                  values={optionalSkills}
                  onChange={setOptionalSkills}
                  placeholder="e.g., Docker, AWS"
                  variant="optional"
                  disabled={submitting}
                />
              </div>
            </div>

            <Separator />

            <div className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-1.5">
                <Label htmlFor="job-employment-type">Employment type *</Label>
                <select
                  id="job-employment-type"
                  value={employmentType}
                  onChange={(e) => setEmploymentType(e.target.value as EmploymentType)}
                  className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  {EMPLOYMENT_TYPES.map((type) => (
                    <option key={type} value={type}>
                      {type}
                    </option>
                  ))}
                </select>
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="job-work-arrangement">Work arrangement *</Label>
                <select
                  id="job-work-arrangement"
                  value={workArrangement}
                  onChange={(e) => setWorkArrangement(e.target.value as WorkArrangement)}
                  className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  {WORK_ARRANGEMENTS.map((mode) => (
                    <option key={mode} value={mode}>
                      {mode}
                    </option>
                  ))}
                </select>
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="job-experience-level">Experience level (optional)</Label>
                <select
                  id="job-experience-level"
                  value={experienceLevel}
                  onChange={(e) => setExperienceLevel(e.target.value as ExperienceLevel | "")}
                  className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  <option value="">Not specified</option>
                  {EXPERIENCE_LEVELS.map((lvl) => (
                    <option key={lvl} value={lvl}>
                      {lvl}
                    </option>
                  ))}
                </select>
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="job-location">Location (optional)</Label>
                <Input
                  id="job-location"
                  value={location}
                  onChange={(e) => setLocation(e.target.value)}
                  placeholder="e.g., Lahore, Pakistan"
                  maxLength={160}
                />
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="job-working-hours">Working hours / timing (optional)</Label>
                <Input
                  id="job-working-hours"
                  value={workingHours}
                  onChange={(e) => setWorkingHours(e.target.value)}
                  placeholder="e.g., Mon–Fri, 9 AM – 5 PM PKT"
                  maxLength={160}
                />
              </div>
            </div>

            <Separator />

            {/* Salary disclosure toggle */}
            <div className="space-y-3 rounded-lg border bg-muted/30 p-4">
              <div className="flex items-center justify-between gap-4">
                <div>
                  <Label htmlFor="job-salary-toggle" className="cursor-pointer font-medium">
                    Disclose salary details
                  </Label>
                  <p className="text-xs text-muted-foreground">
                    Show compensation details to candidates viewing this role.
                  </p>
                </div>
                <button
                  id="job-salary-toggle"
                  type="button"
                  role="switch"
                  aria-checked={salaryDisclosed}
                  onClick={() => setSalaryDisclosed((prev) => !prev)}
                  className={`relative inline-flex h-6 w-11 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                    salaryDisclosed ? "bg-hr" : "bg-input"
                  }`}
                >
                  <span
                    className={`pointer-events-none inline-block h-5 w-5 transform rounded-full bg-background shadow transition-transform ${
                      salaryDisclosed ? "translate-x-5" : "translate-x-0"
                    }`}
                  />
                </button>
              </div>
              {salaryDisclosed && (
                <div className="space-y-1.5">
                  <Label htmlFor="job-salary-details">Salary details</Label>
                  <Input
                    id="job-salary-details"
                    value={salaryDetails}
                    onChange={(e) => setSalaryDetails(e.target.value)}
                    placeholder="e.g., PKR 120,000 – 180,000 / month"
                    maxLength={200}
                  />
                </div>
              )}
            </div>

            {/* Assessment required toggle */}
            <div className="space-y-3 rounded-lg border bg-muted/30 p-4">
              <div className="flex items-center justify-between gap-4">
                <div>
                  <Label
                    htmlFor="job-assessment-toggle"
                    className="cursor-pointer font-medium"
                  >
                    Require skill assessment
                  </Label>
                  <p className="text-xs text-muted-foreground">
                    Applicants complete a timed assessment to prove required skills.
                  </p>
                </div>
                <button
                  id="job-assessment-toggle"
                  type="button"
                  role="switch"
                  aria-checked={assessmentRequired}
                  onClick={() => setAssessmentRequired((prev) => !prev)}
                  className={`relative inline-flex h-6 w-11 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                    assessmentRequired ? "bg-hr" : "bg-input"
                  }`}
                >
                  <span
                    className={`pointer-events-none inline-block h-5 w-5 transform rounded-full bg-background shadow transition-transform ${
                      assessmentRequired ? "translate-x-5" : "translate-x-0"
                    }`}
                  />
                </button>
              </div>
              {assessmentRequired && (
                <div className="space-y-2 rounded-md border bg-background p-3 text-xs text-muted-foreground">
                  <p className="font-medium text-foreground">
                    Standard Job Assessment Format
                  </p>
                  <ul className="list-disc space-y-1 pl-4">
                    <li>Exactly <strong>30 MCQs</strong> (1 mark each, 30 total marks)</li>
                    <li>Fixed <strong>15-minute</strong> timed attempt (1 attempt per applicant)</li>
                    <li>You must generate, review, and approve the assessment before publishing this job</li>
                  </ul>
                </div>
              )}
            </div>

            {!isEditing && (
              <div className="space-y-1.5">
                <Label htmlFor="job-status">Initial status</Label>
                <select
                  id="job-status"
                  value={assessmentRequired ? "draft" : status}
                  disabled={assessmentRequired}
                  onChange={(e) => setStatus(e.target.value as JobCreateStatus)}
                  className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-60"
                >
                  <option value="draft">Draft (hidden from students)</option>
                  {!assessmentRequired && (
                    <option value="published">Published (visible to students)</option>
                  )}
                </select>
                {assessmentRequired && (
                  <p className="text-xs text-muted-foreground">
                    Saved as Draft first so you can generate and approve the 30-MCQ assessment.
                  </p>
                )}
              </div>
            )}
          </div>

          {/* Footer actions */}
          <div className="flex flex-col-reverse gap-2 border-t bg-muted/20 px-6 py-4 sm:flex-row sm:justify-end">
            <Button
              type="button"
              variant="outline"
              onClick={onClose}
              disabled={submitting}
            >
              Cancel
            </Button>
            {isEditing ? (
              <Button type="submit" variant="hr" disabled={submitting}>
                {submitting && <Loader2 className="h-4 w-4 animate-spin" />}
                Save Changes
              </Button>
            ) : (
              <>
                <Button
                  type="button"
                  variant="secondary"
                  disabled={submitting}
                  onClick={() => void submitWithStatus("draft")}
                >
                  {submitting && <Loader2 className="h-4 w-4 animate-spin" />}
                  Save Draft
                </Button>
                <Button
                  type="button"
                  variant="hr"
                  disabled={submitting || assessmentRequired}
                  title={
                    assessmentRequired
                      ? "Save as draft first and approve the 30-MCQ assessment before publishing"
                      : undefined
                  }
                  onClick={() => void submitWithStatus("published")}
                >
                  {submitting && <Loader2 className="h-4 w-4 animate-spin" />}
                  Publish Job
                </Button>
              </>
            )}
          </div>
        </form>
      </div>
    </div>
  );
}
