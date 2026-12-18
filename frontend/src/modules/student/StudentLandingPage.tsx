import { Link } from "react-router-dom";
import {
  ArrowRight,
  Award,
  ClipboardCheck,
  FileUp,
  ShieldCheck,
} from "lucide-react";
import { BrandLogo } from "@/components/layout/BrandLogo";
import { ThemeToggle } from "@/components/layout/ThemeToggle";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useAuth } from "@/contexts/AuthContext";

const FEATURES = [
  {
    icon: FileUp,
    title: "Private CV Locker",
    description:
      "Upload PDF, DOC, or DOCX resumes into UID-isolated Firebase Storage protected by security rules.",
  },
  {
    icon: ClipboardCheck,
    title: "Verified Skill Assessments",
    description:
      "Complete structured technical challenges designed to validate real capability beyond resume bullet points.",
  },
  {
    icon: Award,
    title: "Trusted Proof Profile",
    description:
      "Share verified evaluation records directly with HR teams inside SkillProof.",
  },
];

export function StudentLandingPage() {
  const { profile } = useAuth();
  const ctaHref = profile?.role === "student" ? "/student/dashboard" : "/register";

  return (
    <div className="min-h-screen bg-background text-foreground">
      <header className="sticky top-0 z-30 border-b bg-card/90 backdrop-blur">
        <div className="container flex h-16 items-center justify-between gap-4">
          <Link to="/">
            <BrandLogo portal="student" />
          </Link>
          <div className="flex items-center gap-2 sm:gap-3">
            <Button asChild variant="ghost" size="sm" className="hidden sm:inline-flex">
              <Link to="/hr">For HR Teams</Link>
            </Button>
            <ThemeToggle />
            {profile ? (
              <Button asChild variant="student" size="sm">
                <Link to={profile.role === "hr" ? "/hr/dashboard" : "/student/dashboard"}>
                  Open Dashboard
                </Link>
              </Button>
            ) : (
              <>
                <Button asChild variant="outline" size="sm">
                  <Link to="/login">Sign in</Link>
                </Button>
                <Button asChild variant="student" size="sm" className="hidden sm:inline-flex">
                  <Link to="/register">Get started</Link>
                </Button>
              </>
            )}
          </div>
        </div>
      </header>

      <main>
        <section className="border-b bg-card">
          <div className="container py-16 sm:py-24">
            <div className="mx-auto max-w-3xl text-center">
              <Badge variant="student" className="mb-5">
                <ShieldCheck className="h-3.5 w-3.5" />
                Student Portal
              </Badge>
              <h1 className="text-4xl font-semibold tracking-tight text-foreground sm:text-5xl">
                Don&apos;t just claim your skills. Prove them.
              </h1>
              <p className="mx-auto mt-5 max-w-2xl text-base leading-relaxed text-muted-foreground sm:text-lg">
                SkillProof helps students turn resumes into verified, AI-assessed skill
                profiles trusted by modern recruiting teams.
              </p>
              <div className="mt-8 flex flex-col items-center justify-center gap-3 sm:flex-row">
                <Button asChild variant="student" size="lg" className="w-full sm:w-auto">
                  <Link to={ctaHref}>
                    {profile?.role === "student" ? "Go to Dashboard" : "Create Student Account"}
                    <ArrowRight className="h-4 w-4" />
                  </Link>
                </Button>
                <Button asChild variant="outline" size="lg" className="w-full sm:w-auto">
                  <Link to="/hr">Switch to HR Portal</Link>
                </Button>
              </div>
            </div>
          </div>
        </section>

        <section className="container py-16">
          <div className="mb-10 text-center">
            <h2 className="text-2xl font-semibold tracking-tight">
              Built for verifiable talent
            </h2>
            <p className="mt-2 text-sm text-muted-foreground">
              Phase 1 foundation is live with modular architecture for upcoming AI workflows.
            </p>
          </div>
          <div className="grid gap-5 md:grid-cols-3">
            {FEATURES.map((item) => {
              const Icon = item.icon;
              return (
                <Card key={item.title} className="transition-colors hover:border-student/40">
                  <CardHeader>
                    <div className="mb-2 flex h-10 w-10 items-center justify-center rounded-lg bg-student-soft text-student">
                      <Icon className="h-5 w-5" />
                    </div>
                    <CardTitle>{item.title}</CardTitle>
                    <CardDescription>{item.description}</CardDescription>
                  </CardHeader>
                </Card>
              );
            })}
          </div>
        </section>
      </main>

      <footer className="border-t bg-card py-8">
        <div className="container flex flex-col items-center justify-between gap-3 text-xs text-muted-foreground sm:flex-row">
          <span>© {new Date().getFullYear()} SkillProof. All rights reserved.</span>
          <div className="flex items-center gap-4">
            <Link to="/login" className="hover:text-foreground">
              Student Login
            </Link>
            <Link to="/hr/login" className="hover:text-foreground">
              HR Login
            </Link>
          </div>
        </div>
      </footer>
    </div>
  );
}
