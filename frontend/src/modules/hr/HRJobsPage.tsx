import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  AlertCircle,
  Archive,
  Briefcase,
  CheckCircle2,
  ClipboardCheck,
  Clock,
  DollarSign,
  Globe,
  Loader2,
  Lock,
  MapPin,
  Pencil,
  Plus,
  RotateCcw,
  Trash2,
  Users,
  XCircle,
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
import { JobFormModal } from "@/modules/hr/components/JobFormModal";
import {
  archiveHRJob,
  closeHRJob,
  createHRJob,
  deleteHRJob,
  listHRJobs,
  publishHRJob,
  reopenHRJob,
  updateHRJob,
} from "@/services/jobService";
import type {
  Job,
  JobCounts,
  JobPayload,
  JobUpdatePayload,
} from "@/types/job";

type FilterTab = "all" | "published" | "draft" | "closed" | "archived";
type ConfirmActionType = "close" | "reopen" | "archive" | "delete";

interface PendingConfirm {
  type: ConfirmActionType;
  job: Job;
}

const STATUS_BADGE_MAP: Record<
  Job["status"],
  { label: string; variant: "hr" | "secondary" | "outline" }
> = {
  published: { label: "Published", variant: "hr" },
  draft: { label: "Draft", variant: "secondary" },
  closed: { label: "Closed", variant: "outline" },
  archived: { label: "Archived", variant: "outline" },
};

const EMPTY_COUNTS: JobCounts = {
  all: 0,
  published: 0,
  draft: 0,
  closed: 0,
  archived: 0,
};

export function HRJobsPage() {
  const [activeTab, setActiveTab] = useState<FilterTab>("all");
  const [jobs, setJobs] = useState<Job[]>([]);
  const [counts, setCounts] = useState<JobCounts>(EMPTY_COUNTS);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busyJobId, setBusyJobId] = useState<string | null>(null);
  const [pendingConfirm, setPendingConfirm] = useState<PendingConfirm | null>(null);

  const [modalOpen, setModalOpen] = useState(false);
  const [editingJob, setEditingJob] = useState<Job | null>(null);

  const loadJobs = useCallback(async (tab: FilterTab) => {
    setLoading(true);
    setError(null);
    try {
      const data = await listHRJobs(tab);
      setJobs(data.jobs);
      setCounts(data.counts);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to load job postings."
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadJobs(activeTab);
  }, [activeTab, loadJobs]);

  function openCreateModal() {
    setEditingJob(null);
    setModalOpen(true);
  }

  function openEditModal(job: Job) {
    setEditingJob(job);
    setModalOpen(true);
  }

  async function handleCreate(payload: JobPayload) {
    const created = await createHRJob(payload);
    toast.success(
      created.status === "published"
        ? "Job published and now visible to students."
        : "Job saved as a draft."
    );
    await loadJobs(activeTab);
  }

  async function handleUpdate(jobId: string, payload: JobUpdatePayload) {
    await updateHRJob(jobId, payload);
    toast.success("Job posting updated.");
    await loadJobs(activeTab);
  }

  async function handlePublish(job: Job) {
    setBusyJobId(job.id);
    try {
      await publishHRJob(job.id);
      toast.success(`"${job.title}" is now published.`);
      await loadJobs(activeTab);
    } catch (err) {
      toast.error(
        err instanceof Error ? err.message : "Could not publish job."
      );
    } finally {
      setBusyJobId(null);
    }
  }

  async function executeConfirmedAction(action: ConfirmActionType, job: Job) {
    setBusyJobId(job.id);
    try {
      if (action === "close") {
        await closeHRJob(job.id);
        toast.success(`"${job.title}" has been closed.`);
      } else if (action === "reopen") {
        await reopenHRJob(job.id);
        toast.success(`"${job.title}" is now reopened and visible to students.`);
      } else if (action === "archive") {
        await archiveHRJob(job.id);
        toast.success(`"${job.title}" has been archived. All history is preserved.`);
      } else if (action === "delete") {
        await deleteHRJob(job.id);
        toast.success(`"${job.title}" has been permanently deleted.`);
      }
      setPendingConfirm(null);
      await loadJobs(activeTab);
    } catch (err) {
      toast.error(
        err instanceof Error ? err.message : `Could not ${action} job.`
      );
      if (action === "delete") {
        await loadJobs(activeTab);
      }
    } finally {
      setBusyJobId(null);
    }
  }

  const tabs: { key: FilterTab; label: string; count: number }[] = [
    { key: "all", label: "All", count: counts.all },
    { key: "published", label: "Published", count: counts.published },
    { key: "draft", label: "Drafts", count: counts.draft },
    { key: "closed", label: "Closed", count: counts.closed },
    { key: "archived", label: "Archived", count: counts.archived },
  ];

  return (
    <PortalShell
      portal="hr"
      pageTitle="Job Management"
      pageDescription="Create, edit, publish, and close open roles."
      headerAction={
        <Button type="button" variant="hr" size="sm" onClick={openCreateModal}>
          <Plus className="h-4 w-4" />
          <span className="hidden sm:inline">Create Job</span>
        </Button>
      }
    >
      {/* Status filter tabs */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div
          className="inline-flex flex-wrap gap-1 rounded-lg border bg-card p-1"
          role="tablist"
          aria-label="Filter jobs by status"
        >
          {tabs.map((tab) => {
            const active = activeTab === tab.key;
            return (
              <button
                key={tab.key}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => setActiveTab(tab.key)}
                className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-sm font-medium transition-colors ${
                  active
                    ? "bg-hr-soft text-hr"
                    : "text-muted-foreground hover:bg-accent hover:text-foreground"
                }`}
              >
                <span>{tab.label}</span>
                <span className="rounded-full bg-background/80 px-1.5 py-0.5 text-[11px] leading-none text-foreground">
                  {tab.count}
                </span>
              </button>
            );
          })}
        </div>

        <Button
          type="button"
          variant="hr"
          size="sm"
          onClick={openCreateModal}
          className="sm:hidden"
        >
          <Plus className="h-4 w-4" />
          Create Job
        </Button>
      </div>

      {/* Error state */}
      {error && (
        <Alert variant="destructive">
          <AlertCircle className="h-4 w-4" />
          <AlertTitle>Could not load jobs</AlertTitle>
          <AlertDescription className="mt-1 flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
            <span>{error}</span>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => void loadJobs(activeTab)}
            >
              Try again
            </Button>
          </AlertDescription>
        </Alert>
      )}

      {/* Loading state */}
      {loading ? (
        <div className="flex flex-col items-center justify-center gap-3 rounded-lg border bg-card py-16 text-muted-foreground">
          <Loader2 className="h-6 w-6 animate-spin text-hr" />
          <p className="text-sm">Loading job postings…</p>
        </div>
      ) : jobs.length === 0 ? (
        /* Empty state */
        <Card>
          <CardContent className="flex flex-col items-center justify-center px-6 py-16 text-center">
            <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-full bg-hr-soft text-hr">
              <Briefcase className="h-6 w-6" />
            </div>
            <h3 className="text-sm font-semibold">
              {activeTab === "all"
                ? "No job postings yet"
                : `No ${activeTab} jobs`}
            </h3>
            <p className="mt-1 max-w-md text-xs text-muted-foreground">
              {activeTab === "all"
                ? "Create your first job posting to save it as a draft or publish it for students."
                : `Switch tabs or create a new job posting to see items under ${activeTab}.`}
            </p>
            <Button
              type="button"
              variant="hr"
              size="sm"
              className="mt-4"
              onClick={openCreateModal}
            >
              <Plus className="h-4 w-4" />
              Create Job
            </Button>
          </CardContent>
        </Card>
      ) : (
        /* Job cards list */
        <div className="grid gap-4">
          {jobs.map((job) => {
            const badge = STATUS_BADGE_MAP[job.status] || STATUS_BADGE_MAP.draft;
            const isBusy = busyJobId === job.id;

            return (
              <Card key={job.id} className="transition-colors hover:border-hr/40">
                <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                  <div className="min-w-0 space-y-1.5">
                    <div className="flex flex-wrap items-center gap-2">
                      <CardTitle className="text-lg">{job.title}</CardTitle>
                      <Badge variant={badge.variant}>{badge.label}</Badge>
                      {job.experience_level && (
                        <Badge variant="outline">{job.experience_level}</Badge>
                      )}
                      {job.assessment_required && (
                        <Badge
                          variant={job.assessment_ready ? "hr" : "secondary"}
                          className="gap-1"
                        >
                          {job.assessment_template_status === "locked" ? (
                            <Lock className="h-3 w-3" />
                          ) : (
                            <ClipboardCheck className="h-3 w-3" />
                          )}
                          {job.assessment_template_status === "locked"
                            ? "Assessment Locked (30/30)"
                            : job.assessment_template_status === "approved"
                              ? "Assessment Approved (30/30)"
                              : job.assessment_template_status === "draft"
                                ? `Assessment Draft (${job.assessment_question_count}/30)`
                                : "Assessment Setup Required"}
                        </Badge>
                      )}
                    </div>

                    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
                      {job.employment_type && (
                        <span className="inline-flex items-center gap-1">
                          <Briefcase className="h-3.5 w-3.5" />
                          {job.employment_type}
                        </span>
                      )}
                      {job.work_arrangement && (
                        <span className="inline-flex items-center gap-1">
                          <Globe className="h-3.5 w-3.5" />
                          {job.work_arrangement}
                        </span>
                      )}
                      {job.location && (
                        <span className="inline-flex items-center gap-1">
                          <MapPin className="h-3.5 w-3.5" />
                          {job.location}
                        </span>
                      )}
                      {job.working_hours && (
                        <span className="inline-flex items-center gap-1">
                          <Clock className="h-3.5 w-3.5" />
                          {job.working_hours}
                        </span>
                      )}
                      {job.salary_disclosed && job.salary_details && (
                        <span className="inline-flex items-center gap-1 font-medium text-foreground">
                          <DollarSign className="h-3.5 w-3.5 text-hr" />
                          {job.salary_details}
                        </span>
                      )}
                    </div>
                  </div>

                  {/* Real applicant count pill */}
                  <div className="inline-flex shrink-0 items-center gap-1.5 rounded-md border bg-muted/40 px-3 py-1.5 text-xs font-medium">
                    <Users className="h-3.5 w-3.5 text-hr" />
                    <span>
                      {job.applicants_count}{" "}
                      {job.applicants_count === 1 ? "applicant" : "applicants"}
                    </span>
                  </div>
                </CardHeader>

                <CardContent className="space-y-4">
                  <CardDescription className="line-clamp-3 whitespace-pre-line text-sm text-foreground/80">
                    {job.description}
                  </CardDescription>

                  {/* Skills */}
                  <div className="flex flex-wrap gap-1.5">
                    {job.required_skills.map((skill) => (
                      <Badge key={`req-${skill}`} variant="hr">
                        {skill}
                      </Badge>
                    ))}
                    {job.optional_skills.map((skill) => (
                      <Badge key={`opt-${skill}`} variant="secondary">
                        {skill} (optional)
                      </Badge>
                    ))}
                  </div>

                  {/* Footer actions */}
                  <div className="flex flex-wrap items-center justify-between gap-3 border-t pt-3">
                    <span className="text-xs text-muted-foreground">
                      {job.status === "published" && job.published_at
                        ? `Published ${new Date(job.published_at).toLocaleDateString()}`
                        : job.status === "closed" && job.closed_at
                          ? `Closed ${new Date(job.closed_at).toLocaleDateString()}`
                          : job.updated_at
                            ? `Updated ${new Date(job.updated_at).toLocaleDateString()}`
                            : ""}
                    </span>

                    <div className="flex flex-wrap items-center gap-2">
                      {job.assessment_required && (
                        <Button asChild variant="outline" size="sm">
                          <Link to={`/hr/jobs/${job.id}/assessment`}>
                            <ClipboardCheck className="h-3.5 w-3.5 text-hr" />
                            {job.assessment_template_status === "locked"
                              ? "View Assessment"
                              : job.assessment_ready
                                ? "Review Assessment"
                                : "Manage Assessment"}
                          </Link>
                        </Button>
                      )}

                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        onClick={() => openEditModal(job)}
                        disabled={isBusy}
                      >
                        <Pencil className="h-3.5 w-3.5" />
                        Edit
                      </Button>

                      {job.status === "draft" && (
                        <Button
                          type="button"
                          variant="hr"
                          size="sm"
                          onClick={() => void handlePublish(job)}
                          disabled={isBusy || !job.assessment_ready}
                          title={
                            !job.assessment_ready
                              ? "Approve the 30-MCQ assessment before publishing"
                              : undefined
                          }
                        >
                          {isBusy ? (
                            <Loader2 className="h-3.5 w-3.5 animate-spin" />
                          ) : (
                            <CheckCircle2 className="h-3.5 w-3.5" />
                          )}
                          Publish
                        </Button>
                      )}

                      {(job.status === "closed" || job.status === "archived") && (
                        <Button
                          type="button"
                          variant="hr"
                          size="sm"
                          onClick={() => setPendingConfirm({ type: "reopen", job })}
                          disabled={isBusy || !job.assessment_ready}
                          title={
                            !job.assessment_ready
                              ? "Approve the 30-MCQ assessment before reopening"
                              : undefined
                          }
                        >
                          <RotateCcw className="h-3.5 w-3.5" />
                          Reopen Job
                        </Button>
                      )}

                      {job.status === "published" && (
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          onClick={() => setPendingConfirm({ type: "close", job })}
                          disabled={isBusy}
                        >
                          <XCircle className="h-3.5 w-3.5" />
                          Close
                        </Button>
                      )}

                      {job.status !== "archived" && !job.can_delete && (
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          onClick={() => setPendingConfirm({ type: "archive", job })}
                          disabled={isBusy}
                        >
                          <Archive className="h-3.5 w-3.5" />
                          Archive
                        </Button>
                      )}

                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        onClick={() => setPendingConfirm({ type: "delete", job })}
                        disabled={isBusy}
                        className="text-destructive hover:text-destructive"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                        Delete
                      </Button>
                    </div>
                  </div>
                </CardContent>
              </Card>
            );
          })}
        </div>
      )}

      {/* Confirmation dialog for Close, Reopen, Archive, and Delete */}
      {pendingConfirm && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-background/80 p-4 backdrop-blur-sm"
          role="dialog"
          aria-modal="true"
          onClick={(e) => {
            if (e.target === e.currentTarget && !busyJobId) {
              setPendingConfirm(null);
            }
          }}
        >
          <Card className="w-full max-w-md shadow-xl">
            <CardHeader>
              <CardTitle className="text-base">
                {pendingConfirm.type === "close"
                  ? "Close Job Posting?"
                  : pendingConfirm.type === "reopen"
                    ? "Reopen Job Posting?"
                    : pendingConfirm.type === "archive"
                      ? "Archive Job Posting?"
                      : pendingConfirm.job.can_delete
                        ? "Delete Job Permanently?"
                        : "Cannot Permanently Delete Job"}
              </CardTitle>
              <CardDescription className="text-xs font-medium text-foreground">
                {pendingConfirm.job.title}
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4 text-sm text-muted-foreground">
              {pendingConfirm.type === "close" && (
                <p>
                  Closing this role removes it from student listings and pauses new applications. Existing applicants, assessment scores, and recruitment statuses remain preserved, and you can reopen it later.
                </p>
              )}

              {pendingConfirm.type === "reopen" && (
                <p>
                  Reopening makes this role visible to students again and accepts new applications. All existing applicants, assessment attempts, scores, and recruitment statuses remain unchanged.
                </p>
              )}

              {pendingConfirm.type === "archive" && (
                <p>
                  Archiving hides this job from active listings and prevents new applications while permanently preserving all applicant records, assessment attempts, and scores.
                </p>
              )}

              {pendingConfirm.type === "delete" && pendingConfirm.job.can_delete && (
                <Alert variant="destructive">
                  <AlertCircle className="h-4 w-4" />
                  <AlertDescription className="text-xs">
                    This action cannot be undone. Deleting this job will also remove any unused draft or approved assessment template attached to it. (Jobs with applicants, assessment attempts, or locked templates are always protected.)
                  </AlertDescription>
                </Alert>
              )}

              {pendingConfirm.type === "delete" && !pendingConfirm.job.can_delete && (
                <Alert>
                  <Lock className="h-4 w-4" />
                  <AlertDescription className="text-xs">
                    {pendingConfirm.job.delete_blocked_reason ||
                      "This job contains protected recruitment or assessment history and cannot be permanently deleted."}{" "}
                    You can safely <strong>Archive</strong> this job instead.
                  </AlertDescription>
                </Alert>
              )}

              <div className="flex flex-wrap justify-end gap-2">
                <Button
                  type="button"
                  variant="outline"
                  disabled={Boolean(busyJobId)}
                  onClick={() => setPendingConfirm(null)}
                >
                  Cancel
                </Button>

                {pendingConfirm.type === "delete" && !pendingConfirm.job.can_delete ? (
                  pendingConfirm.job.status !== "archived" ? (
                    <Button
                      type="button"
                      variant="hr"
                      disabled={Boolean(busyJobId)}
                      onClick={() =>
                        void executeConfirmedAction("archive", pendingConfirm.job)
                      }
                    >
                      {busyJobId === pendingConfirm.job.id && (
                        <Loader2 className="h-4 w-4 animate-spin" />
                      )}
                      Archive Instead
                    </Button>
                  ) : null
                ) : (
                  <Button
                    type="button"
                    variant={pendingConfirm.type === "delete" ? "destructive" : "hr"}
                    disabled={Boolean(busyJobId)}
                    onClick={() =>
                      void executeConfirmedAction(
                        pendingConfirm.type,
                        pendingConfirm.job
                      )
                    }
                  >
                    {busyJobId === pendingConfirm.job.id && (
                      <Loader2 className="h-4 w-4 animate-spin" />
                    )}
                    {pendingConfirm.type === "close"
                      ? "Confirm Close"
                      : pendingConfirm.type === "reopen"
                        ? "Confirm Reopen"
                        : pendingConfirm.type === "archive"
                          ? "Confirm Archive"
                          : "Delete Permanently"}
                  </Button>
                )}
              </div>
            </CardContent>
          </Card>
        </div>
      )}

      <JobFormModal
        open={modalOpen}
        editingJob={editingJob}
        onClose={() => setModalOpen(false)}
        onCreate={handleCreate}
        onUpdate={handleUpdate}
      />
    </PortalShell>
  );
}
