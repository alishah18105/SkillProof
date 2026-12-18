# SkillProof — Phase 1 Foundation & Setup Guide

> **"Don't just claim your skills. Prove them."**

AI-powered skill assessment and recruitment platform with separate **Student** and **HR** portals backed by **Firebase Authentication**, **FastAPI**, **Supabase PostgreSQL**, and **private Supabase Storage**.

## Current Architecture

- **Frontend:** React + Vite + Tailwind CSS + Shadcn-style UI (`@rollup/wasm-node` override for Windows compatibility)
- **Backend:** Python + FastAPI (verifies Firebase ID tokens & enforces RBAC)
- **Authentication:** Firebase Authentication (Email/Password + Google Sign-In)
- **Database:** Supabase PostgreSQL (RLS enabled, accessed strictly by FastAPI via `SUPABASE_SECRET_KEY` / legacy `service_role`)
- **File Storage:** Private Supabase Storage bucket (`skillproof-documents`) routed exclusively through FastAPI with short-lived signed URLs
- **Security:** Firebase App Check (ready, currently `APP_CHECK_ENFORCED=false` until reCAPTCHA Enterprise is configured)
- **AI (Phase 2+):** Gemini API (not yet configured)

## Repository Structure

```text
SkillProof/
├── .github/workflows/ci.yml    # Linux CI: backend tests, tsc, Vite build
├── frontend/                   # React + Vite + Tailwind CSS + Shadcn/UI
│   ├── src/
│   │   ├── components/
│   │   │   ├── layout/         # PortalShell, AuthLayout, ThemeToggle, BrandLogo
│   │   │   ├── routing/        # ProtectedRoute, GuestRoute
│   │   │   └── ui/             # Reusable UI primitives
│   │   ├── contexts/           # AuthContext, ThemeContext
│   │   ├── lib/                # firebase.ts, api.ts, utils.ts
│   │   ├── modules/
│   │   │   ├── auth/           # Login, Register (Student & HR), Forgot/Reset Password
│   │   │   ├── student/        # Student portal pages (independent team module)
│   │   │   └── hr/             # HR portal pages (independent team module)
│   │   ├── pages/              # Unauthorized & NotFound pages
│   │   └── services/           # authService.ts, studentService.ts, storage.ts
│   ├── .env.example
│   └── components.json
├── backend/                    # Python FastAPI backend
│   ├── Dockerfile              # Cloud Run container definition
│   ├── app/
│   │   ├── api/
│   │   │   ├── deps.py         # Firebase ID token, App Check & RBAC dependencies
│   │   │   └── routes/         # health, auth, student (incl. CV), hr, assessments, ai
│   │   ├── core/               # config.py, security.py, errors.py
│   │   ├── db/                 # supabase.py (backend-only privileged key client)
│   │   ├── schemas/            # Pydantic request/response models
│   │   └── services/           # auth_service.py, storage_service.py
│   ├── tests/                  # Unit & mocked CV lifecycle tests
│   ├── .env.example
│   └── requirements.txt
├── supabase/
│   ├── schema.sql              # Initial PostgreSQL schema (RLS + service_role GRANTs)
│   └── migrations/             # Incremental SQL migrations
├── firebase/
│   └── storage.rules           # LEGACY / unused (replaced by Supabase Storage)
├── firebase.json               # Firebase Hosting SPA configuration
├── .firebaserc                 # Firebase project alias (skillproof-6fbb6)
└── docs/
    └── ARCHITECTURE.md         # Team ownership & extension guide
```

## Quick Start

### 1. Supabase PostgreSQL & Storage Setup
1. Open **Supabase SQL Editor** and run [`supabase/schema.sql`](supabase/schema.sql).
2. If your project was created before `GRANT` statements were added, run [`supabase/migrations/20261219_grant_service_role.sql`](supabase/migrations/20261219_grant_service_role.sql).
3. Create a **private** Storage bucket named `skillproof-documents` (`public = false`).
4. Copy `Project URL` and your **Secret Key** (`sb_secret_...`, or legacy `service_role` key) — **backend only, never put in `frontend/.env`**.

### 2. Firebase Setup
1. In Firebase Console (`skillproof-6fbb6`), enable **Authentication → Sign-in method**: Email/Password and Google.
2. Generate a **Service Account private key JSON** under **Project settings → Service accounts**. Save it outside Git (e.g. `backend/secrets/` which is gitignored) and reference it via `FIREBASE_CREDENTIALS_PATH` (or `FIREBASE_CREDENTIALS_JSON` in Cloud Run).
3. Ensure `localhost` and any deployed Hosting domain are listed under **Authentication → Settings → Authorized domains**.

### 3. Backend Setup (FastAPI)
```powershell
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env   # fill in Firebase Admin, Supabase, and HR_INVITE_CODE
uvicorn app.main:app --reload --port 8000
```
- API Docs: `http://localhost:8000/docs`
- Health Check: `http://localhost:8000/api/v1/health`

### 4. Frontend Setup (React + Vite)
```powershell
cd frontend
npm install
copy .env.example .env   # fill in VITE_FIREBASE_* and VITE_API_BASE_URL
npm run dev
```
- Student Portal: `http://localhost:5173/`
- HR Portal: `http://localhost:5173/hr`

> **Windows note:** `frontend/package.json` includes an official `"overrides": { "rollup": "npm:@rollup/wasm-node@4.71.1" }` entry so Vite runs cleanly on Windows hosts where Application Control blocks unsigned native Rollup `.node` binaries.

## Trusted Role Assignment & Security

- **Student registration** (`POST /api/v1/auth/register/student`): assigns `student` server-side in Supabase PostgreSQL and Firebase custom claims.
- **HR registration** (`POST /api/v1/auth/register/hr`): requires a matching `HR_INVITE_CODE`, an unused SHA-256 hashed row in `public.hr_invitations`, or a **verified** email matching `HR_ALLOWED_EMAIL_DOMAINS`.
- **Google Sign-In:** never auto-grants `hr` access. Users signing into `/hr/login` must already have `role = 'hr'` verified by FastAPI.
- **Private CV Uploads:** validated by extension (`.pdf`, `.doc`, `.docx`), MIME type, magic bytes, and size (≤ 5 MB), stored under `users/{uid}/documents/{uuid}-{filename}` in private Supabase Storage, and served via short-lived signed URLs.

## Team Module Ownership

See [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) for independent workstreams:
1. **Student Module** (`frontend/src/modules/student/`, `backend/app/api/routes/student.py`)
2. **HR Module** (`frontend/src/modules/hr/`, `backend/app/api/routes/hr.py`)
3. **AI & Assessment Engine** (`backend/app/api/routes/assessments.py`, `backend/app/api/routes/ai.py`)
