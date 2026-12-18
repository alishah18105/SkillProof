import { ClipboardCheck } from "lucide-react";
import { PortalShell } from "@/components/layout/PortalShell";
import { Badge } from "@/components/ui/badge";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";

export function StudentAssessmentsPage() {
  return (
    <PortalShell
      portal="student"
      pageTitle="Assessments"
      pageDescription="View assigned skill assessments, active sessions, and verified results."
    >
      <Card>
        <CardHeader className="flex flex-row items-center justify-between">
          <div>
            <CardTitle>Skill Assessments</CardTitle>
            <CardDescription>
              Powered by the AI &amp; Assessment Engine module (upcoming phase).
            </CardDescription>
          </div>
          <Badge variant="student">Phase 2 Module</Badge>
        </CardHeader>
        <CardContent>
          <div className="flex flex-col items-center justify-center rounded-lg border border-dashed bg-muted/30 px-6 py-14 text-center">
            <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-full bg-student-soft text-student">
              <ClipboardCheck className="h-6 w-6" />
            </div>
            <h3 className="text-sm font-semibold">No assessments assigned yet</h3>
            <p className="mt-1 max-w-md text-xs text-muted-foreground">
              Once HR teams publish roles and the Gemini assessment engine is
              integrated, your skill challenges and verified score reports will appear
              here.
            </p>
          </div>
        </CardContent>
      </Card>
    </PortalShell>
  );
}
