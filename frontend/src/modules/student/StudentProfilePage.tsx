import { useEffect, useState, type ChangeEvent, type FormEvent } from "react";
import {
  CheckCircle2,
  ExternalLink,
  FileUp,
  Loader2,
  Shield,
  Trash2,
} from "lucide-react";
import { toast } from "sonner";
import { PortalShell } from "@/components/layout/PortalShell";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useAuth } from "@/contexts/AuthContext";
import { SkillReviewPanel } from "@/modules/student/components/SkillReviewPanel";
import { updateMyProfile } from "@/services/authService";
import {
  deleteStudentCV,
  getStudentCV,
  getStudentCVSignedUrl,
  uploadStudentCV,
  validateDocumentFile,
  type StudentCVMetadata,
} from "@/services/storage";

export function StudentProfilePage() {
  const { profile, firebaseUser, refreshProfile } = useAuth();
  const [fullName, setFullName] = useState(profile?.full_name || "");
  const [saving, setSaving] = useState(false);

  const [loadingCv, setLoadingCv] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [opening, setOpening] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [cv, setCv] = useState<StudentCVMetadata | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);

  useEffect(() => {
    setFullName(profile?.full_name || "");
  }, [profile?.full_name]);

  useEffect(() => {
    let active = true;
    setLoadingCv(true);
    getStudentCV()
      .then((existing) => {
        if (active) setCv(existing);
      })
      .catch((err) => {
        if (active) {
          setUploadError(
            err instanceof Error
              ? err.message
              : "Could not load saved CV metadata."
          );
        }
      })
      .finally(() => {
        if (active) setLoadingCv(false);
      });
    return () => {
      active = false;
    };
  }, []);

  async function handleSaveProfile(e: FormEvent) {
    e.preventDefault();
    if (fullName.trim().length < 2) {
      toast.error("Full name must be at least 2 characters.");
      return;
    }
    setSaving(true);
    try {
      await updateMyProfile({ full_name: fullName.trim() });
      await refreshProfile();
      toast.success("Profile updated.");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to update profile.");
    } finally {
      setSaving(false);
    }
  }

  async function handleFileSelect(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploadError(null);

    const validation = validateDocumentFile(file);
    if (!validation.valid) {
      setUploadError(validation.error || "Invalid file.");
      e.target.value = "";
      return;
    }

    if (!firebaseUser?.uid) {
      setUploadError("You must be signed in to upload documents.");
      e.target.value = "";
      return;
    }

    setUploading(true);
    try {
      const result = await uploadStudentCV(file);
      setCv(result.cv);
      toast.success(result.message || "CV uploaded securely.");
    } catch (err) {
      const msg =
        err instanceof Error
          ? err.message
          : "Upload failed. Please try again.";
      setUploadError(msg);
      toast.error(msg);
    } finally {
      setUploading(false);
      e.target.value = "";
    }
  }

  async function handleOpenCV() {
    setOpening(true);
    setUploadError(null);
    try {
      const { signed_url } = await getStudentCVSignedUrl();
      window.open(signed_url, "_blank", "noopener,noreferrer");
    } catch (err) {
      const msg =
        err instanceof Error ? err.message : "Could not generate download link.";
      setUploadError(msg);
      toast.error(msg);
    } finally {
      setOpening(false);
    }
  }

  async function handleDeleteUploaded() {
    if (!cv) return;
    setDeleting(true);
    setUploadError(null);
    try {
      await deleteStudentCV();
      setCv(null);
      toast.success("Uploaded CV removed.");
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Could not delete file.";
      setUploadError(msg);
      toast.error(msg);
    } finally {
      setDeleting(false);
    }
  }

  return (
    <PortalShell
      portal="student"
      pageTitle="Profile & CV"
      pageDescription="Manage your identity details and private CV upload."
    >
      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Account details</CardTitle>
            <CardDescription>
              Keep your name up to date for recruiters and assessments.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleSaveProfile} className="space-y-4">
              <div className="space-y-1.5">
                <Label htmlFor="profile-name">Full name</Label>
                <Input
                  id="profile-name"
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  required
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="profile-email">Email</Label>
                <Input
                  id="profile-email"
                  value={profile?.email || ""}
                  disabled
                  readOnly
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="profile-role">Assigned role</Label>
                <Input
                  id="profile-role"
                  value={profile?.role?.toUpperCase() || "STUDENT"}
                  disabled
                  readOnly
                />
              </div>
              <Button type="submit" variant="student" disabled={saving}>
                {saving && <Loader2 className="h-4 w-4 animate-spin" />}
                Save changes
              </Button>
            </form>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <div className="flex items-start justify-between gap-3">
              <div>
                <CardTitle>Your CV</CardTitle>
                <CardDescription className="mt-1">
                  Upload a PDF, DOC, or DOCX file (up to 5 MB) to keep your resume ready
                  for applications and skill assessments.
                </CardDescription>
              </div>
              <Badge
                variant={
                  uploading ? "secondary" : cv ? "hr" : "outline"
                }
                className="shrink-0"
              >
                {uploading
                  ? "Uploading"
                  : loadingCv
                    ? "Checking…"
                    : cv
                      ? "CV Uploaded"
                      : "CV Not Uploaded"}
              </Badge>
            </div>
          </CardHeader>
          <CardContent className="space-y-4">
            <Alert variant="info">
              <Shield className="h-4 w-4" />
              <AlertTitle>Private document storage</AlertTitle>
              <AlertDescription>
                Your CV is stored privately and is only accessible to you and authorized
                hiring workflows.
              </AlertDescription>
            </Alert>

            <label className="flex cursor-pointer flex-col items-center justify-center rounded-lg border border-dashed bg-muted/30 px-6 py-8 text-center transition-colors hover:border-student/50 hover:bg-muted/50">
              {uploading ? (
                <Loader2 className="h-7 w-7 animate-spin text-student" />
              ) : (
                <FileUp className="h-7 w-7 text-muted-foreground" />
              )}
              <span className="mt-3 text-sm font-medium">
                {uploading
                  ? "Uploading and validating…"
                  : cv
                    ? "Click to replace your CV (PDF, DOC, DOCX)"
                    : "Click to select your CV (PDF, DOC, DOCX)"}
              </span>
              <span className="mt-1 text-xs text-muted-foreground">
                Maximum size: 5 MB
              </span>
              <input
                type="file"
                accept=".pdf,.doc,.docx,application/pdf,application/msword,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                className="sr-only"
                onChange={handleFileSelect}
                disabled={uploading}
              />
            </label>

            {uploadError && (
              <Alert variant="destructive">
                <AlertDescription>{uploadError}</AlertDescription>
              </Alert>
            )}

            {loadingCv ? (
              <div className="flex items-center gap-2 text-xs text-muted-foreground">
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                Checking saved CV metadata…
              </div>
            ) : cv ? (
              <div className="flex items-center justify-between gap-3 rounded-md border bg-card p-3">
                <div className="flex min-w-0 items-center gap-2.5">
                  <CheckCircle2 className="h-4 w-4 shrink-0 text-hr" />
                  <div className="min-w-0">
                    <p className="truncate text-sm font-medium">{cv.filename}</p>
                    <p className="truncate text-xs text-muted-foreground">
                      {cv.uploaded_at
                        ? `Uploaded ${new Date(cv.uploaded_at).toLocaleString()}`
                        : "Stored privately"}
                    </p>
                  </div>
                </div>
                <div className="flex shrink-0 items-center gap-1">
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={handleOpenCV}
                    disabled={opening}
                  >
                    {opening ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <ExternalLink className="h-3.5 w-3.5" />
                    )}
                    View
                  </Button>
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon"
                    onClick={handleDeleteUploaded}
                    disabled={deleting}
                    aria-label="Remove uploaded file"
                  >
                    {deleting ? (
                      <Loader2 className="h-4 w-4 animate-spin" />
                    ) : (
                      <Trash2 className="h-4 w-4 text-destructive" />
                    )}
                  </Button>
                </div>
              </div>
            ) : null}
          </CardContent>
        </Card>
      </div>

      <SkillReviewPanel hasCv={Boolean(cv)} />
    </PortalShell>
  );
}
