import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  AlertCircle,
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
  closeHRJob,
  createHRJob,
  listHRJobs,
  publishHRJob,
  updateHRJob,
} from "@/services/jobService";
import type {
  Job,
  JobCounts,
  JobPayload,
  JobUpdatePayload,
} from "@/types/job";

type FilterTab = "all" | "published" | "draft" | "closed";

const STATUS_BADGE_MAP: Record<
  Job["status"],
  { label: string; variant: "hr" | "secondary" | "outline" }
> = {
  published: { label: "Published", variant: "hr" },
  draft: { label: "Draft", variant: "secondary" },
  closed: { label: "Closed", variant: "outline" },
  archived: { label: "Archived", variant: "outline" },
};

const EMPTY_COUNTS: JobCounts = { all: 0, published: 0, draft: 0, closed: 0 };

export function HRJobsPage() {
  const [activeTab, setActiveTab] = useState<FilterTab>("all");
  const [jobs, setJobs] = useState<Job[]>([]);
  const [counts, setCounts] = useState<JobCounts>(EMPTY_COUNTS);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busyJobId, setBusyJobId] = useState<string | null>(null);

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

  async function handleClose(job: Job) {
    setBusyJobId(job.id);
    try {
      await closeHRJob(job.id);
      toast.success(`"${job.title}" has been closed.`);
      await loadJobs(activeTab);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not close job.");
    } finally {
      setBusyJobId(null);
    }
  }

  const tabs: { key: FilterTab; label: string; count: number }[] = [
    { key: "all", label: "All", count: counts.all },
    { key: "published", label: "Published", count: counts.published },
    { key: "draft", label: "Drafts", count: counts.draft },
    { key: "closed", label: "Closed", count: counts.closed },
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

                      {(job.status === "draft" || job.status === "closed") && (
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

                      {job.status === "published" && (
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          onClick={() => void handleClose(job)}
                          disabled={isBusy}
                          className="text-destructive hover:text-destructive"
                        >
                          {isBusy ? (
                            <Loader2 className="h-3.5 w-3.5 animate-spin" />
                          ) : (
                            <XCircle className="h-3.5 w-3.5" />
                          )}
                          Close
                        </Button>
                      )}
                    </div>
                  </div>
                </CardContent>
              </Card>
            );
          })}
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
