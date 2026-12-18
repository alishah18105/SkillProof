import { Link, useLocation } from "react-router-dom";
import { ShieldX } from "lucide-react";
import { ThemeToggle } from "@/components/layout/ThemeToggle";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useAuth } from "@/contexts/AuthContext";

export function UnauthorizedPage() {
  const { role } = useAuth();
  const location = useLocation();
  const required = (location.state as { required?: string } | null)?.required;

  const homePath = role === "hr" ? "/hr/dashboard" : role === "student" ? "/student/dashboard" : "/";

  return (
    <div className="flex min-h-screen flex-col bg-background text-foreground">
      <header className="flex justify-end p-6">
        <ThemeToggle />
      </header>
      <div className="flex flex-1 items-center justify-center p-6">
        <Card className="w-full max-w-md text-center">
          <CardHeader className="items-center space-y-3">
            <div className="flex h-12 w-12 items-center justify-center rounded-full bg-destructive/10 text-destructive">
              <ShieldX className="h-6 w-6" />
            </div>
            <CardTitle>Access restricted</CardTitle>
            <CardDescription>
              {required
                ? `This section requires the ${required.toUpperCase()} role. Your account is currently signed in as ${role?.toUpperCase() || "guest"}.`
                : "You do not have permission to access this portal."}
            </CardDescription>
          </CardHeader>
          <CardContent className="flex flex-col gap-2 sm:flex-row">
            <Button asChild className="flex-1">
              <Link to={homePath}>Go to my dashboard</Link>
            </Button>
            <Button asChild variant="outline" className="flex-1">
              <Link to="/">Home</Link>
            </Button>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
