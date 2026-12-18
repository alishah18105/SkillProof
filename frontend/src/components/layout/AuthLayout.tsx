import { Link } from "react-router-dom";
import { ArrowLeft, CheckCircle2 } from "lucide-react";
import type { ReactNode } from "react";
import { BrandLogo } from "@/components/layout/BrandLogo";
import { ThemeToggle } from "@/components/layout/ThemeToggle";
import { Badge } from "@/components/ui/badge";
import type { UserRole } from "@/types/auth";

interface AuthLayoutProps {
  portal: UserRole;
  title: string;
  subtitle: string;
  children: ReactNode;
}

const PORTAL_COPY: Record<
  UserRole,
  {
    badge: string;
    heading: string;
    description: string;
    points: string[];
    backHref: string;
    backLabel: string;
    switchHref: string;
    switchLabel: string;
  }
> = {
  student: {
    badge: "Student Portal",
    heading: "Turn claimed skills into verified proof.",
    description:
      "Build your SkillProof profile, upload your CV securely, and complete AI-evaluated assessments that employers trust.",
    points: [
      "Role-isolated Firebase authentication & Google Sign-In",
      "Private, UID-scoped CV storage protected by security rules",
      "Verified assessment records ready for recruiting teams",
    ],
    backHref: "/",
    backLabel: "Back to Student Portal",
    switchHref: "/hr/login",
    switchLabel: "Recruiter / HR Sign In",
  },
  hr: {
    badge: "HR Portal",
    heading: "Hire on proven capability, not resumes alone.",
    description:
      "A dedicated workspace for verified recruiting teams to manage roles, review candidates, and evaluate AI-backed skill proof.",
    points: [
      "Trusted role verification — no self-assigned HR privileges",
      "Backend-enforced authorization via Firebase ID tokens",
      "Dedicated job & applicant management workspace",
    ],
    backHref: "/hr",
    backLabel: "Back to HR Portal",
    switchHref: "/login",
    switchLabel: "Student Sign In",
  },
};

export function AuthLayout({ portal, title, subtitle, children }: AuthLayoutProps) {
  const copy = PORTAL_COPY[portal];
  const isHR = portal === "hr";

  return (
    <div className="min-h-screen bg-background text-foreground">
      <div className="grid min-h-screen lg:grid-cols-12">
        {/* Left brand panel (desktop) */}
        <aside className="relative hidden flex-col justify-between border-r bg-card p-10 lg:col-span-5 lg:flex">
          <div className="flex items-center justify-between">
            <Link to={copy.backHref}>
              <BrandLogo portal={portal} />
            </Link>
            <Badge variant={isHR ? "hr" : "student"}>{copy.badge}</Badge>
          </div>

          <div className="max-w-md space-y-6">
            <p className="text-xs font-semibold uppercase tracking-widest text-muted-foreground">
              Don&apos;t just claim your skills. Prove them.
            </p>
            <h1 className="text-3xl font-semibold leading-tight tracking-tight text-foreground">
              {copy.heading}
            </h1>
            <p className="text-sm leading-relaxed text-muted-foreground">
              {copy.description}
            </p>
            <ul className="space-y-3 pt-2">
              {copy.points.map((point) => (
                <li
                  key={point}
                  className="flex items-start gap-2.5 text-sm text-foreground/90"
                >
                  <CheckCircle2
                    className={`mt-0.5 h-4 w-4 shrink-0 ${
                      isHR ? "text-hr" : "text-student"
                    }`}
                  />
                  <span>{point}</span>
                </li>
              ))}
            </ul>
          </div>

          <div className="flex items-center justify-between border-t pt-6 text-xs text-muted-foreground">
            <span>© {new Date().getFullYear()} SkillProof</span>
            <Link
              to={copy.switchHref}
              className="font-medium text-foreground underline-offset-4 hover:underline"
            >
              {copy.switchLabel}
            </Link>
          </div>
        </aside>

        {/* Right form panel */}
        <main className="flex flex-col lg:col-span-7">
          <header className="flex items-center justify-between border-b px-6 py-4 lg:border-b-0 lg:px-10">
            <div className="flex items-center gap-3">
              <Link
                to={copy.backHref}
                className="inline-flex items-center gap-1.5 text-sm text-muted-foreground transition-colors hover:text-foreground"
              >
                <ArrowLeft className="h-4 w-4" />
                <span className="hidden sm:inline">{copy.backLabel}</span>
              </Link>
            </div>
            <div className="flex items-center gap-3">
              <Badge variant={isHR ? "hr" : "student"} className="lg:hidden">
                {copy.badge}
              </Badge>
              <ThemeToggle />
            </div>
          </header>

          <div className="flex flex-1 items-center justify-center px-6 py-10 sm:px-10">
            <div className="w-full max-w-[440px] space-y-6">
              <div className="space-y-1.5">
                <div className="mb-3 lg:hidden">
                  <BrandLogo portal={portal} />
                </div>
                <h2 className="text-2xl font-semibold tracking-tight text-foreground">
                  {title}
                </h2>
                <p className="text-sm text-muted-foreground">{subtitle}</p>
              </div>
              {children}
              <p className="text-center text-xs text-muted-foreground lg:hidden">
                <Link
                  to={copy.switchHref}
                  className="font-medium text-foreground underline-offset-4 hover:underline"
                >
                  {copy.switchLabel}
                </Link>
              </p>
            </div>
          </div>
        </main>
      </div>
    </div>
  );
}
