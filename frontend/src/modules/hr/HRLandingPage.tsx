import { Link } from "react-router-dom";
import {
  ArrowRight,
  Briefcase,
  Building2,
  ShieldCheck,
  Users,
} from "lucide-react";
import { BrandLogo } from "@/components/layout/BrandLogo";
import { ThemeToggle } from "@/components/layout/ThemeToggle";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { useAuth } from "@/contexts/AuthContext";

const HR_FEATURES = [
  {
    icon: ShieldCheck,
    title: "Verified Recruiter Access",
    description:
      "HR roles are assigned only after backend verification of an invite code or approved corporate email domain.",
  },
  {
    icon: Briefcase,
    title: "Structured Job Management",
    description:
      "Publish roles with required skills and map them cleanly to automated AI skill assessments.",
  },
  {
    icon: Users,
    title: "Evidence-Based Shortlisting",
    description:
      "Compare applicants using verified capability proofs instead of keyword-stuffed resumes.",
  },
];

export function HRLandingPage() {
  const { profile } = useAuth();
  const ctaHref = profile?.role === "hr" ? "/hr/dashboard" : "/hr/register";

  return (
    <div className="min-h-screen bg-background text-foreground">
      <header className="sticky top-0 z-30 border-b bg-card/90 backdrop-blur">
        <div className="container flex h-16 items-center justify-between gap-4">
          <Link to="/hr">
            <BrandLogo portal="hr" />
          </Link>
          <div className="flex items-center gap-2 sm:gap-3">
            <Button asChild variant="ghost" size="sm" className="hidden sm:inline-flex">
              <Link to="/">Student Portal</Link>
            </Button>
            <ThemeToggle />
            {profile ? (
              <Button asChild variant="hr" size="sm">
                <Link to={profile.role === "hr" ? "/hr/dashboard" : "/student/dashboard"}>
                  Open Dashboard
                </Link>
              </Button>
            ) : (
              <>
                <Button asChild variant="outline" size="sm">
                  <Link to="/hr/login">HR Sign in</Link>
                </Button>
                <Button asChild variant="hr" size="sm" className="hidden sm:inline-flex">
                  <Link to="/hr/register">Register Team</Link>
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
              <Badge variant="hr" className="mb-5">
                <Building2 className="h-3.5 w-3.5" />
                HR Recruiter Portal
              </Badge>
              <h1 className="text-4xl font-semibold tracking-tight text-foreground sm:text-5xl">
                Hire candidates who prove their skills.
              </h1>
              <p className="mx-auto mt-5 max-w-2xl text-base leading-relaxed text-muted-foreground sm:text-lg">
                A dedicated, role-protected workspace for verified HR teams to manage
                roles, review applicants, and evaluate AI-backed skill proof.
              </p>
              <div className="mt-8 flex flex-col items-center justify-center gap-3 sm:flex-row">
                <Button asChild variant="hr" size="lg" className="w-full sm:w-auto">
                  <Link to={ctaHref}>
                    {profile?.role === "hr" ? "Go to HR Dashboard" : "Register HR Account"}
                    <ArrowRight className="h-4 w-4" />
                  </Link>
                </Button>
                <Button asChild variant="outline" size="lg" className="w-full sm:w-auto">
                  <Link to="/hr/login">Existing HR Sign In</Link>
                </Button>
              </div>
            </div>
          </div>
        </section>

        <section className="container py-16">
          <div className="grid gap-5 md:grid-cols-3">
            {HR_FEATURES.map((item) => {
              const Icon = item.icon;
              return (
                <Card key={item.title} className="transition-colors hover:border-hr/40">
                  <CardHeader>
                    <div className="mb-2 flex h-10 w-10 items-center justify-center rounded-lg bg-hr-soft text-hr">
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
          <span>© {new Date().getFullYear()} SkillProof HR Portal.</span>
          <Link to="/" className="hover:text-foreground">
            Back to Student Portal
          </Link>
        </div>
      </footer>
    </div>
  );
}
