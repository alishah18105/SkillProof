import type { AssessmentState, HRRecruitmentStatus } from "@/types/jobAssessment";

export interface RecruitmentStatusMeta {
  value: HRRecruitmentStatus;
  label: string;
  description: string;
  stageIndex: number;
  isTerminal: boolean;
  badgeClassName: string;
}

export const RECRUITMENT_STATUS_OPTIONS: RecruitmentStatusMeta[] = [
  {
    value: "applied",
    label: "Applied",
    description: "Your application has been received.",
    stageIndex: 0,
    isTerminal: false,
    badgeClassName: "border-slate-500/30 bg-slate-500/10 text-slate-700 dark:text-slate-300",
  },
  {
    value: "under_review",
    label: "Under Review",
    description: "HR is reviewing your application.",
    stageIndex: 1,
    isTerminal: false,
    badgeClassName: "border-sky-500/35 bg-sky-500/10 text-sky-700 dark:text-sky-300",
  },
  {
    value: "review_completed",
    label: "Review Completed",
    description: "The hiring team has completed the initial review of your application.",
    stageIndex: 2,
    isTerminal: false,
    badgeClassName: "border-cyan-500/35 bg-cyan-500/10 text-cyan-700 dark:text-cyan-300",
  },
  {
    value: "shortlisted",
    label: "Shortlisted",
    description: "You have been selected for the next recruitment stage.",
    stageIndex: 3,
    isTerminal: false,
    badgeClassName: "border-indigo-500/35 bg-indigo-500/10 text-indigo-700 dark:text-indigo-300",
  },
  {
    value: "interview_scheduled",
    label: "Interview Scheduled",
    description: "Your interview has been arranged.",
    stageIndex: 4,
    isTerminal: false,
    badgeClassName: "border-violet-500/35 bg-violet-500/10 text-violet-700 dark:text-violet-300",
  },
  {
    value: "interview_completed",
    label: "Interview Completed",
    description: "Your interview has been completed and is awaiting final evaluation.",
    stageIndex: 5,
    isTerminal: false,
    badgeClassName: "border-purple-500/35 bg-purple-500/10 text-purple-700 dark:text-purple-300",
  },
  {
    value: "offer_extended",
    label: "Offer Extended",
    description: "The company has extended an employment offer.",
    stageIndex: 6,
    isTerminal: false,
    badgeClassName: "border-teal-500/40 bg-teal-500/10 text-teal-700 dark:text-teal-300",
  },
  {
    value: "hired",
    label: "Hired",
    description: "Congratulations! You have been selected for this position.",
    stageIndex: 7,
    isTerminal: true,
    badgeClassName: "border-emerald-500/40 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300",
  },
  {
    value: "rejected",
    label: "Rejected",
    description: "Thank you for applying. The hiring team has decided not to move forward.",
    stageIndex: -1,
    isTerminal: true,
    badgeClassName: "border-rose-500/40 bg-rose-500/10 text-rose-700 dark:text-rose-300",
  },
  {
    value: "withdrawn",
    label: "Withdrawn",
    description: "This application has been withdrawn from the hiring process.",
    stageIndex: -1,
    isTerminal: true,
    badgeClassName: "border-amber-500/40 bg-amber-500/10 text-amber-700 dark:text-amber-300",
  },
  {
    value: "application_closed",
    label: "Application Closed",
    description: "This application is now closed for this position.",
    stageIndex: -1,
    isTerminal: true,
    badgeClassName: "border-zinc-500/35 bg-zinc-500/10 text-zinc-700 dark:text-zinc-300",
  },
];

export const RECRUITMENT_STATUS_MAP: Record<HRRecruitmentStatus, RecruitmentStatusMeta> =
  RECRUITMENT_STATUS_OPTIONS.reduce(
    (acc, item) => {
      acc[item.value] = item;
      return acc;
    },
    {} as Record<HRRecruitmentStatus, RecruitmentStatusMeta>
  );

export const PROGRESS_STAGES: { status: HRRecruitmentStatus; shortLabel: string }[] = [
  { status: "applied", shortLabel: "Applied" },
  { status: "under_review", shortLabel: "Under Review" },
  { status: "review_completed", shortLabel: "Reviewed" },
  { status: "shortlisted", shortLabel: "Shortlisted" },
  { status: "interview_scheduled", shortLabel: "Interview" },
  { status: "interview_completed", shortLabel: "Interviewed" },
  { status: "offer_extended", shortLabel: "Offer" },
  { status: "hired", shortLabel: "Hired" },
];

const LEGACY_ALIASES: Record<string, HRRecruitmentStatus> = {
  assessment_invited: "applied",
  assessment_completed: "applied",
  interview_invited: "interview_scheduled",
  screening: "under_review",
};

export function normalizeRecruitmentStatus(raw?: string | null): HRRecruitmentStatus {
  const key = String(raw || "applied").trim().toLowerCase();
  if (key in RECRUITMENT_STATUS_MAP) {
    return key as HRRecruitmentStatus;
  }
  return LEGACY_ALIASES[key] ?? "applied";
}

export function getRecruitmentStatusMeta(raw?: string | null): RecruitmentStatusMeta {
  return RECRUITMENT_STATUS_MAP[normalizeRecruitmentStatus(raw)];
}

export function formatRecruitmentStatus(raw?: string | null): string {
  return getRecruitmentStatusMeta(raw).label;
}

export const ASSESSMENT_STATE_BADGE: Record<
  AssessmentState,
  { label: string; className: string }
> = {
  pending: {
    label: "Pending",
    className: "border-amber-500/40 bg-amber-500/10 text-amber-700 dark:text-amber-300",
  },
  completed: {
    label: "Completed",
    className: "border-emerald-500/40 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300",
  },
};
