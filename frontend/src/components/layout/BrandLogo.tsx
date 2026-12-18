import { ShieldCheck } from "lucide-react";
import { cn } from "@/lib/utils";
import type { UserRole } from "@/types/auth";

interface BrandLogoProps {
  portal?: UserRole;
  showTagline?: boolean;
  className?: string;
}

export function BrandLogo({ portal, showTagline = false, className }: BrandLogoProps) {
  const iconBg =
    portal === "hr"
      ? "bg-hr text-hr-foreground"
      : portal === "student"
        ? "bg-student text-student-foreground"
        : "bg-primary text-primary-foreground";

  return (
    <div className={cn("inline-flex items-center gap-2.5", className)}>
      <div
        className={cn(
          "flex h-9 w-9 shrink-0 items-center justify-center rounded-lg shadow-sm",
          iconBg
        )}
      >
        <ShieldCheck className="h-5 w-5" />
      </div>
      <div className="flex flex-col leading-none">
        <span className="text-base font-semibold tracking-tight text-foreground">
          SkillProof
        </span>
        {showTagline && (
          <span className="mt-1 text-[11px] text-muted-foreground">
            Prove your skills.
          </span>
        )}
      </div>
    </div>
  );
}
