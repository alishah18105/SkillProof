import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  AlertCircle,
  ArrowRight,
  Briefcase,
  CheckCircle2,
  FileEdit,
  Loader2,
  Plus,
  Users,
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
import { useAuth } from "@/contexts/AuthContext";
import { fetchHRDashboardSummary } from "@/services/jobService";
import type { HRDashboardSummary } from "@/types/job";

export function HRDashboardPage() {
  const { profile } = useAuth();
  const [summary, setSummary] = useState<HRDashboardSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadSummary = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchHRDashboardSummary();
      setSummary(data);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Unable to load dashboard summary."
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadSummary();
  }, [loadSummary]);

  const stats = summary?.stats;
  const metrics = [
    {
      label: "Active Jobs",
      value: loading ? "…" : String(stats?.active_jobs ?? 0),
      hint: "Published and visible to students",
      icon: Briefcase,
    },
    {
      label: "Draft Jobs",
      value: loading ? "…" : String(stats?.draft_jobs ?? 0),
      hint: "Saved drafts awaiting publication",
      icon: FileEdit,
    },
    {
      label: "Total Applicants",
      value: loading ? "…" : String(stats?.total_applicants ?? 0),
      hint: "Across your job postings",
      icon: Users,
    },
    {
      label: "Shortlisted",
      value: loading ? "…" : String(stats?.shortlisted_candidates ?? 0),
      hint: "Candidates moved forward",
      icon: CheckCircle2,
    },
  ];

  return (
    <PortalShell
      portal="hr"
      pageTitle="HR Dashboard"
      pageDescription="Overview of your job postings, applicants, and hiring activity."
      headerAction={
        <Button asChild variant="hr" size="sm" className="hidden sm:inline-flex">
          <Link to="/hr/jobs">
            <Plus className="h-3.5 w-3.5" />
            Manage Jobs
          </Link>
        </Button>
      }
    >
      <Card>
        <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <Badge variant="hr" className="mb-2">
              Recruiter Account
            </Badge>
            <CardTitle className="text-xl">
              Welcome, {profile?.full_name || "Recruiter"}
            </CardTitle>
            <CardDescription className="mt-1">
              {profile?.email
                ? `Signed in as ${profile.email}. Manage open roles and review applicants.`
                : "Manage your open roles and review applicants."}
            </CardDescription>
          </div>
          <Button asChild variant="outline" size="sm">
            <Link to="/hr/applicants">View Applicants</Link>
          </Button>
        </CardHeader>
      </Card>

      {error && (
        <Alert variant="destructive">
          <AlertCircle className="h-4 w-4" />
          <AlertTitle>Could not load dashboard metrics</AlertTitle>
          <AlertDescription className="mt-1 flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
            <span>{error}</span>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => void loadSummary()}
            >
              Try again
            </Button>
          </AlertDescription>
        </Alert>
      )}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {metrics.map((item) => {
          const Icon = item.icon;
          return (
            <Card key={item.label}>
              <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
                <CardDescription className="font-medium">{item.label}</CardDescription>
                <div className="flex h-8 w-8 items-center justify-center rounded-md bg-hr-soft text-hr">
                  {loading ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    <Icon className="h-4 w-4" />
                  )}
                </div>
              </CardHeader>
              <CardContent>
                <p className="text-2xl font-semibold tracking-tight">{item.value}</p>
                <p className="mt-1 text-xs text-muted-foreground">{item.hint}</p>
              </CardContent>
            </Card>
          );
        })}
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Job Management</CardTitle>
            <CardDescription>
              Create new postings, save drafts, publish roles for students, and close
              filled positions.
            </CardDescription>
          </CardHeader>
          <CardContent className="flex flex-wrap gap-2">
            <Button asChild variant="hr" size="sm">
              <Link to="/hr/jobs">
                Open Job Management
                <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            </Button>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Applicant Pipeline</CardTitle>
            <CardDescription>
              {stats && stats.total_applicants > 0
                ? `${stats.total_applicants} applicant(s) across your postings.`
                : "No applications received yet. Published roles will collect candidates here."}
            </CardDescription>
          </CardHeader>
          <CardContent>
            <div className="rounded-md border border-dashed bg-muted/30 px-4 py-6 text-center text-xs text-muted-foreground">
              {stats && stats.total_applicants > 0
                ? "Review candidates in Applicants."
                : "No applicants yet"}
            </div>
          </CardContent>
        </Card>
      </div>
    </PortalShell>
  );
}
