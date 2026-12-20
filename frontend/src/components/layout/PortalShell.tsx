import { useState, type ReactNode } from "react";
import { Link, NavLink, useNavigate } from "react-router-dom";
import {
  Briefcase,
  ClipboardCheck,
  FileText,
  LayoutDashboard,
  LogOut,
  Menu,
  UserCircle,
  Users,
  X,
  type LucideIcon,
} from "lucide-react";
import { toast } from "sonner";
import { BrandLogo } from "@/components/layout/BrandLogo";
import { ThemeToggle } from "@/components/layout/ThemeToggle";
import { Avatar, AvatarFallback, AvatarImage } from "@/components/ui/avatar";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { useAuth } from "@/contexts/AuthContext";
import { cn, getInitials } from "@/lib/utils";
import type { UserRole } from "@/types/auth";

interface NavItem {
  label: string;
  to: string;
  icon: LucideIcon;
}

const PORTAL_NAV: Record<UserRole, NavItem[]> = {
  student: [
    { label: "Dashboard", to: "/student/dashboard", icon: LayoutDashboard },
    { label: "Explore Jobs", to: "/student/jobs", icon: Briefcase },
    { label: "My Applications", to: "/student/applications", icon: FileText },
    { label: "Skill Assessment", to: "/student/assessments", icon: ClipboardCheck },
    { label: "Profile & CV", to: "/student/profile", icon: UserCircle },
  ],
  hr: [
    { label: "Dashboard", to: "/hr/dashboard", icon: LayoutDashboard },
    { label: "Jobs", to: "/hr/jobs", icon: Briefcase },
    { label: "Applicants", to: "/hr/applicants", icon: Users },
  ],
};

interface PortalShellProps {
  portal: UserRole;
  pageTitle: string;
  pageDescription?: string;
  headerAction?: ReactNode;
  children: ReactNode;
}

export function PortalShell({
  portal,
  pageTitle,
  pageDescription,
  headerAction,
  children,
}: PortalShellProps) {
  const { profile, logout } = useAuth();
  const navigate = useNavigate();
  const [mobileOpen, setMobileOpen] = useState(false);

  const isHR = portal === "hr";
  const navItems = PORTAL_NAV[portal];
  const homePath = isHR ? "/hr/dashboard" : "/student/dashboard";
  const loginPath = isHR ? "/hr/login" : "/login";

  async function handleLogout() {
    try {
      await logout();
      toast.success("Signed out successfully.");
      navigate(loginPath, { replace: true });
    } catch {
      toast.error("Could not sign out. Please try again.");
    }
  }

  const sidebarContent = (
    <div className="flex h-full flex-col">
      <div className="flex h-16 items-center justify-between border-b px-5">
        <Link to={homePath} onClick={() => setMobileOpen(false)}>
          <BrandLogo portal={portal} />
        </Link>
        <Button
          variant="ghost"
          size="icon"
          className="lg:hidden"
          onClick={() => setMobileOpen(false)}
          aria-label="Close navigation"
        >
          <X className="h-4 w-4" />
        </Button>
      </div>

      <div className="px-4 pt-5 pb-2">
        <Badge variant={isHR ? "hr" : "student"} className="w-full justify-center py-1">
          {isHR ? "HR Recruiter Workspace" : "Student Workspace"}
        </Badge>
      </div>

      <nav className="flex-1 space-y-1 px-3 py-3" aria-label="Portal Navigation">
        {navItems.map((item) => {
          const Icon = item.icon;
          return (
            <NavLink
              key={item.to}
              to={item.to}
              onClick={() => setMobileOpen(false)}
              className={({ isActive }) =>
                cn(
                  "flex items-center gap-3 rounded-md px-3 py-2.5 text-sm font-medium transition-colors",
                  isActive
                    ? isHR
                      ? "bg-hr-soft text-hr"
                      : "bg-student-soft text-student"
                    : "text-muted-foreground hover:bg-accent hover:text-foreground"
                )
              }
            >
              <Icon className="h-4 w-4 shrink-0" />
              <span>{item.label}</span>
            </NavLink>
          );
        })}
      </nav>

      <div className="border-t p-4">
        <div className="rounded-md border bg-muted/40 p-3">
          <p className="text-xs font-medium text-foreground">
            Don&apos;t just claim your skills.
          </p>
          <p className="mt-0.5 text-xs text-muted-foreground">Prove them.</p>
        </div>
        <Button
          variant="ghost"
          onClick={handleLogout}
          className="mt-3 w-full justify-start text-muted-foreground hover:text-destructive"
        >
          <LogOut className="h-4 w-4" />
          Sign out
        </Button>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen bg-background text-foreground">
      {/* Desktop sidebar */}
      <aside className="hidden w-64 shrink-0 border-r bg-card lg:block">
        <div className="sticky top-0 h-screen">{sidebarContent}</div>
      </aside>

      {/* Mobile drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div
            className="fixed inset-0 bg-background/80 backdrop-blur-sm"
            onClick={() => setMobileOpen(false)}
          />
          <aside className="relative z-10 h-full w-72 border-r bg-card shadow-xl">
            {sidebarContent}
          </aside>
        </div>
      )}

      {/* Main area */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-16 items-center justify-between gap-4 border-b bg-card/95 px-4 backdrop-blur sm:px-6 lg:px-8">
          <div className="flex min-w-0 items-center gap-3">
            <Button
              variant="outline"
              size="icon"
              className="shrink-0 lg:hidden"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation"
            >
              <Menu className="h-4 w-4" />
            </Button>
            <div className="min-w-0">
              <h1 className="truncate text-base font-semibold tracking-tight sm:text-lg">
                {pageTitle}
              </h1>
              {pageDescription && (
                <p className="hidden truncate text-xs text-muted-foreground sm:block">
                  {pageDescription}
                </p>
              )}
            </div>
          </div>

          <div className="flex shrink-0 items-center gap-2.5">
            {headerAction}
            <ThemeToggle />
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <button
                  type="button"
                  className="flex items-center gap-2 rounded-full border bg-background p-0.5 pr-3 text-left transition-colors hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  <Avatar className="h-8 w-8 border-0">
                    <AvatarImage src={profile?.avatar_url || undefined} />
                    <AvatarFallback>
                      {getInitials(profile?.full_name, profile?.email)}
                    </AvatarFallback>
                  </Avatar>
                  <span className="hidden max-w-[130px] truncate text-xs font-medium sm:block">
                    {profile?.full_name || profile?.email || "Account"}
                  </span>
                </button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end" className="w-56">
                <DropdownMenuLabel className="font-normal">
                  <div className="flex flex-col space-y-1">
                    <p className="truncate text-sm font-medium text-foreground">
                      {profile?.full_name || "Authenticated User"}
                    </p>
                    <p className="truncate text-xs text-muted-foreground">
                      {profile?.email}
                    </p>
                  </div>
                </DropdownMenuLabel>
                <DropdownMenuSeparator />
                {!isHR && (
                  <DropdownMenuItem onClick={() => navigate("/student/profile")}>
                    <UserCircle className="h-4 w-4" />
                    Profile &amp; CV
                  </DropdownMenuItem>
                )}
                <DropdownMenuItem
                  onClick={handleLogout}
                  className="text-destructive focus:text-destructive"
                >
                  <LogOut className="h-4 w-4" />
                  Sign out
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          </div>
        </header>

        <main className="flex-1 p-4 sm:p-6 lg:p-8">
          <div className="mx-auto max-w-6xl space-y-6">{children}</div>
        </main>
      </div>
    </div>
  );
}
