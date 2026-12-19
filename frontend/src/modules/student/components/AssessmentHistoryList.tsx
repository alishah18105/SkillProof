import { Link } from "react-router-dom";
import {
  CheckCircle2,
  ClipboardList,
  Clock,
  Loader2,
  PlayCircle,
  XCircle,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import type { AssessmentSummaryItem } from "@/types/assessment";

function formatDate(iso: string | null): string {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleString(undefined, {
      month: "short",
      day: "numeric",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return iso;
  }
}

function formatExpiry(iso: string | null): string {
  if (!iso) return "";
  try {
    const diffMs = new Date(iso).getTime() - Date.now();
    if (diffMs <= 0) return "Expired";
    const hours = Math.floor(diffMs / 3_600_000);
    const mins = Math.floor((diffMs % 3_600_000) / 60_000);
    if (hours > 0) return `Expires in ${hours}h ${mins}m`;
    return `Expires in ${mins}m`;
  } catch {
    return "";
  }
}

interface AssessmentHistoryListProps {
  items: AssessmentSummaryItem[];
  loading: boolean;
}

export function AssessmentHistoryList({ items, loading }: AssessmentHistoryListProps) {
  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between gap-2">
        <div>
          <CardTitle>Assessment History</CardTitle>
          <CardDescription className="mt-1">
            Resume unfinished self-assessments or compare scores across past attempts.
          </CardDescription>
        </div>
        {!loading && items.length > 0 && (
          <Badge variant="outline">{items.length} attempt(s)</Badge>
        )}
      </CardHeader>
      <CardContent>
        {loading ? (
          <div className="flex items-center gap-2 py-8 text-sm text-muted-foreground">
            <Loader2 className="h-4 w-4 animate-spin text-student" />
            Loading your assessment history…
          </div>
        ) : items.length === 0 ? (
          <div className="flex flex-col items-center justify-center rounded-lg border border-dashed bg-muted/20 px-6 py-10 text-center">
            <ClipboardList className="mb-2 h-7 w-7 text-muted-foreground" />
            <p className="text-sm font-medium text-foreground">
              No self-assessments taken yet
            </p>
            <p className="mt-1 max-w-md text-xs text-muted-foreground">
              Select confirmed skills above and start your first untimed practice
              assessment. All attempts and scores will be saved here.
            </p>
          </div>
        ) : (
          <div className="space-y-3">
            {items.map((item) => {
              const isInProgress = item.status === "in_progress";
              const isCompleted =
                item.status === "submitted" || item.status === "evaluated";
              const isExpired = item.status === "expired";

              return (
                <div
                  key={item.id}
                  className="flex flex-col gap-3 rounded-lg border bg-card p-4 transition-colors hover:bg-muted/20 sm:flex-row sm:items-center sm:justify-between"
                >
                  <div className="min-w-0 space-y-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <p className="truncate text-sm font-semibold text-foreground">
                        {item.title}
                      </p>
                      <Badge variant="outline" className="text-[10px]">
                        Self-Assessment
                      </Badge>
                      {isInProgress && (
                        <Badge variant="student">
                          <Clock className="h-3 w-3" />
                          In Progress ({item.answered_count}/{item.question_count})
                        </Badge>
                      )}
                      {isCompleted && item.overall_score !== null && (
                        <Badge
                          variant={
                            item.overall_score >= 80
                              ? "hr"
                              : item.overall_score >= 50
                                ? "student"
                                : "destructive"
                          }
                        >
                          <CheckCircle2 className="h-3 w-3" />
                          {item.overall_score.toFixed(0)}% ({item.correct_count}/
                          {item.question_count})
                        </Badge>
                      )}
                      {isExpired && (
                        <Badge variant="outline" className="text-muted-foreground">
                          <XCircle className="h-3 w-3" />
                          Expired
                        </Badge>
                      )}
                    </div>

                    <div className="flex flex-wrap gap-1.5">
                      {item.selected_skills.map((skill) => (
                        <Badge
                          key={`${item.id}-${skill}`}
                          variant="secondary"
                          className="px-2 py-0 text-[10px]"
                        >
                          {skill}
                        </Badge>
                      ))}
                    </div>

                    <p className="text-xs text-muted-foreground">
                      {item.question_count} questions • {item.difficulty} • Started{" "}
                      {formatDate(item.started_at || item.created_at)}
                      {isInProgress && item.expires_at
                        ? ` • ${formatExpiry(item.expires_at)}`
                        : ""}
                      {isCompleted && item.submitted_at
                        ? ` • Submitted ${formatDate(item.submitted_at)}`
                        : ""}
                    </p>
                  </div>

                  <div className="shrink-0">
                    {isInProgress ? (
                      <Button asChild variant="student" size="sm">
                        <Link to={`/student/assessments/${item.id}/take`}>
                          <PlayCircle className="h-4 w-4" />
                          Resume
                        </Link>
                      </Button>
                    ) : isCompleted ? (
                      <Button asChild variant="outline" size="sm">
                        <Link to={`/student/assessments/${item.id}/result`}>
                          View Report
                        </Link>
                      </Button>
                    ) : (
                      <span className="text-xs text-muted-foreground">Unavailable</span>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
