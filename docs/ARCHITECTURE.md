# SkillProof Architecture & Team Extension Guide

## System Overview

```text
React + Vite Frontend (Student & HR Portals)
   │  1. Sign in via Firebase Auth SDK (Email/Password or Google)
   │  2. Attach Firebase ID Token (Authorization: Bearer <token>)
   │  3. Upload/view/delete CVs through FastAPI (no Supabase keys in browser)
   ▼
FastAPI Backend (Single Trusted API Boundary)
   │  1. Verify Firebase ID token via Firebase Admin SDK (+ optional App Check)
   │  2. Load canonical user & role from Supabase PostgreSQL (public.users)
   │  3. Enforce RBAC dependencies (require_student / require_hr)
   │  4. Manage private CVs in Supabase Storage (`skillproof-documents`)
   ▼
Supabase PostgreSQL + Private Storage (`skillproof-documents`)
   (RLS enabled; accessed strictly by FastAPI via SUPABASE_SECRET_KEY / service_role)
```

## Independent Developer Workstreams

Three developers can build their modules without modifying core auth, routing shells, or database connection code:

### 1. Student Module Developer
- **Frontend**: `frontend/src/modules/student/`
  - Pages: `StudentLandingPage.tsx`, `StudentDashboardPage.tsx`, `StudentProfilePage.tsx`, `StudentAssessmentsPage.tsx`
  - Access current user via `useAuth()` from `@/contexts/AuthContext`.
  - Upload/retrieve/delete CVs via `@/services/storage` (calls FastAPI `/api/v1/student/cv*`).
  - Fetch dashboard summary via `fetchStudentDashboardSummary()` from `@/services/studentService`.
- **Backend**: `backend/app/api/routes/student.py` (prefix `/api/v1/student`)
  - Every route uses `current_user: UserProfile = Depends(require_student)`.
- **Tables**: `student_profiles`, `applicants` (read/create own), `assessments` (read own).

### 2. HR Module Developer
- **Frontend**: `frontend/src/modules/hr/`
  - Pages: `HRLandingPage.tsx`, `HRDashboardPage.tsx`, `HRJobsPage.tsx`, `HRApplicantsPage.tsx`
  - Access current user via `useAuth()`.
  - Call backend via `apiClient` from `@/lib/api`.
- **Backend**: `backend/app/api/routes/hr.py` (prefix `/api/v1/hr`)
  - Every route uses `current_user: UserProfile = Depends(require_hr)`.
- **Tables**: `hr_profiles`, `jobs`, `applicants` (for owned jobs), `hr_invitations`.

### 3. AI & Assessment Engine Developer
- **Backend**:
  - `backend/app/api/routes/assessments.py` (prefix `/api/v1/assessments`)
  - `backend/app/api/routes/ai.py` (prefix `/api/v1/ai`)
  - Add Gemini client under `backend/app/services/ai/` reading `settings.GEMINI_API_KEY`.
- **Tables**: `assessments`, `assessment_results`.

## API Namespaces

| Namespace | Purpose | Auth Rule |
| --- | --- | --- |
| `/api/v1/health` | Health & integration readiness | Public |
| `/api/v1/auth` | Token check, register student/HR, `/me` profile | Firebase token |
| `/api/v1/student` | Student dashboard summary, CV upload/signed-URL/delete | `role == 'student'` |
| `/api/v1/hr` | HR dashboard, jobs CRUD, applicants | `role == 'hr'` |
| `/api/v1/assessments` | Assessment lifecycle & results | Authenticated + ownership |
| `/api/v1/ai` | Gemini CV parsing, question generation, grading | Authenticated + RBAC |

## Adding New Database Tables
Append versioned SQL migrations under `supabase/migrations/` rather than editing `supabase/schema.sql` destructively. Always enable Row Level Security and grant required privileges to `service_role` only.
