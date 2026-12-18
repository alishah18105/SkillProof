import { Briefcase } from "lucide-react";
import { PortalShell } from "@/components/layout/PortalShell";
import { Badge } from "@/components/ui/badge";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";

export function HRJobsPage() {
  return (
    <PortalShell
      portal="hr"
      pageTitle="Job Management"
      pageDescription="Create, publish, and manage open roles and required skill tags."
    >
      <Card>
        <CardHeader className="flex flex-row items-center justify-between">
          <div>
            <CardTitle>Open Positions</CardTitle>
            <CardDescription>
              Extend this page inside <code>src/modules/hr/HRJobsPage.tsx</code> using{" "}
              <code>/api/v1/hr</code>.
            </CardDescription>
          </div>
          <Badge variant="hr">HR Module</Badge>
        </CardHeader>
        <CardContent>
          <div className="flex flex-col items-center justify-center rounded-lg border border-dashed bg-muted/30 px-6 py-14 text-center">
            <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-full bg-hr-soft text-hr">
              <Briefcase className="h-6 w-6" />
            </div>
            <h3 className="text-sm font-semibold">No job postings yet</h3>
            <p className="mt-1 max-w-md text-xs text-muted-foreground">
              Job CRUD operations and skill-assessment bindings will connect to the{" "}
              <code>public.jobs</code> table prepared in Supabase PostgreSQL.
            </p>
          </div>
        </CardContent>
      </Card>
    </PortalShell>
  );
}
