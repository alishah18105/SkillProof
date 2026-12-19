import { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertCircle,
  Briefcase,
  Building2,
  ClipboardCheck,
  DollarSign,
  Globe,
  Loader2,
  MapPin,
  RefreshCw,
  Search,
  X,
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
import { Input } from "@/components/ui/input";
import { StudentJobDetailModal } from "@/modules/student/components/StudentJobDetailModal";
import { listStudentPublishedJobs } from "@/services/jobService";
import type {
  EmploymentType,
  StudentJob,
  WorkArrangement,
} from "@/types/job";

const EMPLOYMENT_OPTIONS: ("All" | EmploymentType)[] = [
  "All",
  "Full-time",
  "Part-time",
  "Internship",
];

const ARRANGEMENT_OPTIONS: ("All" | WorkArrangement)[] = [
  "All",
  "Remote",
  "On-site",
  "Hybrid",
];

export function StudentJobsPage() {
  const [jobs, setJobs] = useState<StudentJob[]>([]);
  const [hasConfirmedSkills, setHasConfirmedSkills] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [searchQuery, setSearchQuery] = useState("");
  const [employmentFilter, setEmploymentFilter] = useState<"All" | EmploymentType>("All");
  const [arrangementFilter, setArrangementFilter] = useState<"All" | WorkArrangement>("All");

  const [selectedJob, setSelectedJob] = useState<StudentJob | null>(null);

  const loadJobs = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await listStudentPublishedJobs();
      setJobs(data.jobs);
      setHasConfirmedSkills(data.has_confirmed_skills);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Unable to load open job opportunities right now."
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadJobs();
  }, [loadJobs]);

  const filteredJobs = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return jobs.filter((job) => {
      if (employmentFilter !== "All" && job.employment_type !== employmentFilter) {
        return false;
      }
      if (arrangementFilter !== "All" && job.work_arrangement !== arrangementFilter) {
        return false;
      }
      if (!q) return true;
      const titleMatch = job.title.toLowerCase().includes(q);
      const companyMatch = (job.company_name || "").toLowerCase().includes(q);
      return titleMatch || companyMatch;
    });
  }, [jobs, searchQuery, employmentFilter, arrangementFilter]);

  const hasActiveFilters =
    Boolean(searchQuery.trim()) ||
    employmentFilter !== "All" ||
    arrangementFilter !== "All";

  function clearFilters() {
    setSearchQuery("");
    setEmploymentFilter("All");
    setArrangementFilter("All");
  }

  return (
    <PortalShell
      portal="student"
      pageTitle="Explore Jobs"
      pageDescription="Browse open opportunities from verified hiring teams."
      headerAction={
        <Button
          type="button"
          variant="outline"
          size="sm"
          onClick={() => void loadJobs()}
          disabled={loading}
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
          <span className="hidden sm:inline">Refresh</span>
        </Button>
      }
    >
      {/* Search & filters */}
      <Card>
        <CardContent className="pt-6">
          <div className="grid gap-3 md:grid-cols-12">
            <div className="relative md:col-span-6">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
              <Input
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Search by job title or company…"
                aria-label="Search jobs by title or company"
                className="pl-9 pr-9"
              />
              {searchQuery && (
                <button
                  type="button"
                  onClick={() => setSearchQuery("")}
                  aria-label="Clear search"
                  className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
                >
                  <X className="h-4 w-4" />
                </button>
              )}
            </div>

            <div className="md:col-span-3">
              <select
                value={employmentFilter}
                onChange={(e) =>
                  setEmploymentFilter(e.target.value as "All" | EmploymentType)
                }
                aria-label="Filter by employment type"
                className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                {EMPLOYMENT_OPTIONS.map((opt) => (
                  <option key={opt} value={opt}>
                    {opt === "All" ? "All employment types" : opt}
                  </option>
                ))}
              </select>
            </div>

            <div className="md:col-span-3">
              <select
                value={arrangementFilter}
                onChange={(e) =>
                  setArrangementFilter(e.target.value as "All" | WorkArrangement)
                }
                aria-label="Filter by work arrangement"
                className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                {ARRANGEMENT_OPTIONS.map((opt) => (
                  <option key={opt} value={opt}>
                    {opt === "All" ? "All arrangements" : opt}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
            <span>
              {loading
                ? "Loading open roles…"
                : `${filteredJobs.length} ${
                    filteredJobs.length === 1 ? "job" : "jobs"
                  } found`}
            </span>
            {hasActiveFilters && (
              <button
                type="button"
                onClick={clearFilters}
                className="font-medium text-student hover:underline"
              >
                Clear filters
              </button>
            )}
          </div>
        </CardContent>
      </Card>

      {/* Prompt to review CV skills if not yet confirmed */}
      {!loading && !error && !hasConfirmedSkills && jobs.length > 0 && (
        <Alert variant="info">
          <AlertCircle className="h-4 w-4" />
          <AlertTitle>Complete your CV skill review to see your job match.</AlertTitle>
          <AlertDescription>
            Go to <strong>Profile &amp; CV</strong> to analyze your resume and confirm
            your skills. Match percentages appear once you confirm them.
          </AlertDescription>
        </Alert>
      )}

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
              onClick={() => void loadJobs()}
            >
              Try again
            </Button>
          </AlertDescription>
        </Alert>
      )}

      {/* Content states */}
      {loading ? (
        <div className="flex flex-col items-center justify-center gap-3 rounded-lg border bg-card py-16 text-muted-foreground">
          <Loader2 className="h-6 w-6 animate-spin text-student" />
          <p className="text-sm">Loading open opportunities…</p>
        </div>
      ) : filteredJobs.length === 0 ? (
        <Card>
          <CardContent className="flex flex-col items-center justify-center px-6 py-16 text-center">
            <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-full bg-student-soft text-student">
              <Briefcase className="h-6 w-6" />
            </div>
            <h3 className="text-sm font-semibold">
              {jobs.length === 0
                ? "No open jobs right now"
                : "No jobs match your filters"}
            </h3>
            <p className="mt-1 max-w-md text-xs text-muted-foreground">
              {jobs.length === 0
                ? "New opportunities will appear here as soon as recruiters publish them."
                : "Try adjusting your search query or clearing your active filters."}
            </p>
            {hasActiveFilters && (
              <Button
                type="button"
                variant="outline"
                size="sm"
                className="mt-4"
                onClick={clearFilters}
              >
                Clear filters
              </Button>
            )}
          </CardContent>
        </Card>
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {filteredJobs.map((job) => (
            <Card
              key={job.id}
              role="button"
              tabIndex={0}
              onClick={() => setSelectedJob(job)}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  setSelectedJob(job);
                }
              }}
              className="flex cursor-pointer flex-col transition-all hover:border-student/50 hover:shadow-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              <CardHeader className="space-y-2 pb-3">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <CardTitle className="line-clamp-1 text-base sm:text-lg">
                      {job.title}
                    </CardTitle>
                    <CardDescription className="mt-1 inline-flex items-center gap-1.5 text-xs">
                      <Building2 className="h-3.5 w-3.5 shrink-0 text-student" />
                      <span className="truncate">
                        {job.company_name || "Hiring Company"}
                      </span>
                    </CardDescription>
                  </div>

                  {job.assessment_required ? (
                    <Badge variant="student" className="shrink-0 gap-1">
                      <ClipboardCheck className="h-3 w-3" />
                      {job.assessment_duration_mins
                        ? `${job.assessment_duration_mins} min`
                        : "Assessment"}
                    </Badge>
                  ) : (
                    <Badge variant="outline" className="shrink-0">
                      No assessment
                    </Badge>
                  )}
                </div>

                <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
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
                  {job.salary_disclosed && job.salary_details && (
                    <span className="inline-flex items-center gap-1 font-medium text-foreground">
                      <DollarSign className="h-3.5 w-3.5 text-student" />
                      {job.salary_details}
                    </span>
                  )}
                </div>
              </CardHeader>

              <CardContent className="flex flex-1 flex-col justify-between gap-4 pt-0">
                <p className="line-clamp-2 text-sm text-foreground/80">
                  {job.description}
                </p>

                <div className="space-y-3">
                  {job.match && job.match.has_required_skills && job.match.match_percentage !== null ? (
                    <>
                      <div className="flex items-center justify-between text-xs">
                        <span className="font-semibold text-foreground">
                          Skill Match: {job.match.match_percentage}%
                        </span>
                        <span className="text-muted-foreground">
                          {job.match.matched_skills.length}/
                          {job.match.matched_skills.length + job.match.missing_skills.length}{" "}
                          required
                        </span>
                      </div>
                      <div className="flex flex-wrap gap-1.5">
                        {job.match.matched_skills.map((skill) => (
                          <Badge key={`m-${skill}`} variant="hr">
                            {skill} ✓
                          </Badge>
                        ))}
                        {job.match.missing_skills.map((skill) => (
                          <Badge key={`miss-${skill}`} variant="destructive">
                            {skill} ✕
                          </Badge>
                        ))}
                        {job.optional_skills.map((skill) => (
                          <Badge key={`opt-${skill}`} variant="secondary">
                            {skill} (optional)
                          </Badge>
                        ))}
                      </div>
                    </>
                  ) : (
                    <>
                      <div className="flex flex-wrap gap-1.5">
                        {job.required_skills.map((skill) => (
                          <Badge key={`req-${skill}`} variant="student">
                            {skill}
                          </Badge>
                        ))}
                        {job.optional_skills.map((skill) => (
                          <Badge key={`opt-${skill}`} variant="secondary">
                            {skill} (optional)
                          </Badge>
                        ))}
                      </div>
                      {!hasConfirmedSkills && (
                        <p className="text-[11px] text-muted-foreground">
                          Complete your CV skill review to see your job match.
                        </p>
                      )}
                    </>
                  )}

                  <div className="flex items-center justify-between border-t pt-2.5 text-xs">
                    <span className="flex flex-wrap items-center gap-2 text-muted-foreground">
                      <span>
                        {job.published_at
                          ? `Posted ${new Date(job.published_at).toLocaleDateString()}`
                          : "Open"}
                      </span>
                      {job.has_applied && (
                        <Badge variant="hr" className="text-[10px]">
                          {job.assessment_required &&
                          job.assessment_status !== "evaluated" &&
                          job.assessment_status !== "submitted"
                            ? job.assessment_status === "in_progress"
                              ? "Assessment In Progress"
                              : "Assessment Pending"
                            : "Applied"}
                        </Badge>
                      )}
                      {!job.has_applied && job.assessment_required && !job.assessment_ready && (
                        <Badge variant="secondary" className="text-[10px]">
                          Assessment Preparing
                        </Badge>
                      )}
                    </span>
                    <span className="font-medium text-student">View details →</span>
                  </div>
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      )}

      <StudentJobDetailModal
        jobId={selectedJob?.id || null}
        initialJob={selectedJob}
        onClose={() => setSelectedJob(null)}
        onUnavailable={() => void loadJobs()}
        onApplied={() => void loadJobs()}
      />
    </PortalShell>
  );
}
