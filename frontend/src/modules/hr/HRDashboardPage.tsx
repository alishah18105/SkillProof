import { Link } from "react-router-dom";
import {
  ArrowRight,
  Briefcase,
  CheckCircle2,
  ClipboardList,
  ShieldCheck,
  Users,
} from "lucide-react";
import { PortalShell } from "@/components/layout/PortalShell";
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

const METRICS = [
  { label: "Active Jobs", value: "0", hint: "No postings created", icon: Briefcase },
  { label: "Total Applicants", value: "0", hint: "Awaiting applications", icon: Users },
  { label: "Assessments Completed", value: "0", hint: "AI grading pending", icon: ClipboardList },
  { label: "Shortlisted", value: "0", hint: "No decisions yet", icon: CheckCircle2 },
];

export function HRDashboardPage() {
  const { profile } = useAuth();

  return (
    <PortalShell
      portal="hr"
      pageTitle="HR Dashboard"
      pageDescription="Overview of your job postings, applicants, and verified assessments."
      headerAction={
        <Button asChild variant="hr" size="sm" className="hidden sm:inline-flex">
          <Link to="/hr/jobs">
            Manage Jobs
            <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </Button>
      }
    >
      <Card>
        <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <Badge variant="hr" className="mb-2">
              <ShieldCheck className="h-3 w-3" />
              Verified HR Session
            </Badge>
            <CardTitle className="text-xl">
              Welcome, {profile?.full_name || "Recruiter"}
            </CardTitle>
            <CardDescription className="mt-1">
              Authorized for HR API namespaces via FastAPI role-based access control (
              {profile?.email}).
            </CardDescription>
          </div>
          <Button asChild variant="outline" size="sm">
            <Link to="/hr/applicants">View Applicants</Link>
          </Button>
        </CardHeader>
      </Card>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {METRICS.map((item) => {
          const Icon = item.icon;
          return (
            <Card key={item.label}>
              <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
                <CardDescription className="font-medium">{item.label}</CardDescription>
                <div className="flex h-8 w-8 items-center justify-center rounded-md bg-hr-soft text-hr">
                  <Icon className="h-4 w-4" />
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
              Ready for the HR Module developer to implement posting creation, skill
              requirements, and status controls.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <Button asChild variant="hr" size="sm">
              <Link to="/hr/jobs">
                Open Jobs Module
                <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            </Button>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Applicant Pipeline</CardTitle>
            <CardDescription>
              Candidate submissions and AI-verified skill scores will appear here once
              the recruitment workflow is connected.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <div className="rounded-md border border-dashed bg-muted/30 px-4 py-6 text-center text-xs text-muted-foreground">
              Empty state — ready for HR Module integration
            </div>
          </CardContent>
        </Card>
      </div>
    </PortalShell>
  );
}
