import { Link } from "react-router-dom";
import { ThemeToggle } from "@/components/layout/ThemeToggle";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

export function NotFoundPage() {
  return (
    <div className="flex min-h-screen flex-col bg-background text-foreground">
      <header className="flex justify-end p-6">
        <ThemeToggle />
      </header>
      <div className="flex flex-1 items-center justify-center p-6">
        <Card className="w-full max-w-md text-center">
          <CardHeader>
            <p className="text-4xl font-bold tracking-tight text-muted-foreground">404</p>
            <CardTitle>Page not found</CardTitle>
            <CardDescription>
              The SkillProof page you are looking for does not exist or has moved.
            </CardDescription>
          </CardHeader>
          <CardContent className="flex flex-col gap-2 sm:flex-row">
            <Button asChild variant="student" className="flex-1">
              <Link to="/">Student Portal</Link>
            </Button>
            <Button asChild variant="outline" className="flex-1">
              <Link to="/hr">HR Portal</Link>
            </Button>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
