import { useState, type KeyboardEvent } from "react";
import { Plus, X } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

interface SkillTagInputProps {
  id: string;
  values: string[];
  onChange: (next: string[]) => void;
  placeholder?: string;
  variant?: "required" | "optional";
  disabled?: boolean;
}

export function SkillTagInput({
  id,
  values,
  onChange,
  placeholder = "Type a skill and press Enter",
  variant = "required",
  disabled = false,
}: SkillTagInputProps) {
  const [draft, setDraft] = useState("");

  function addRawSkills(raw: string) {
    const parts = raw
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    if (parts.length === 0) return;

    const existingLower = new Set(values.map((v) => v.toLowerCase()));
    const next = [...values];
    for (const part of parts) {
      const normalized = part.slice(0, 60);
      if (!existingLower.has(normalized.toLowerCase()) && next.length < 30) {
        existingLower.add(normalized.toLowerCase());
        next.push(normalized);
      }
    }
    onChange(next);
    setDraft("");
  }

  function handleKeyDown(e: KeyboardEvent<HTMLInputElement>) {
    if (e.key === "Enter" || e.key === ",") {
      e.preventDefault();
      addRawSkills(draft);
    } else if (e.key === "Backspace" && !draft && values.length > 0) {
      onChange(values.slice(0, -1));
    }
  }

  function removeSkill(target: string) {
    onChange(values.filter((v) => v !== target));
  }

  return (
    <div className="space-y-2">
      <div className="flex gap-2">
        <Input
          id={id}
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={handleKeyDown}
          onBlur={() => {
            if (draft.trim()) addRawSkills(draft);
          }}
          placeholder={placeholder}
          disabled={disabled}
        />
        <Button
          type="button"
          variant="outline"
          size="icon"
          onClick={() => addRawSkills(draft)}
          disabled={disabled || !draft.trim()}
          aria-label="Add skill"
          className="h-10 w-10 shrink-0"
        >
          <Plus className="h-4 w-4" />
        </Button>
      </div>

      {values.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {values.map((skill) => (
            <Badge
              key={skill}
              variant={variant === "required" ? "hr" : "secondary"}
              className="gap-1 py-0.5 pl-2.5 pr-1.5"
            >
              <span>{skill}</span>
              <button
                type="button"
                onClick={() => removeSkill(skill)}
                disabled={disabled}
                aria-label={`Remove ${skill}`}
                className="rounded-full p-0.5 transition-colors hover:bg-foreground/10"
              >
                <X className="h-3 w-3" />
              </button>
            </Badge>
          ))}
        </div>
      )}
    </div>
  );
}
