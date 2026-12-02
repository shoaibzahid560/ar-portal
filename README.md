# AR Operations Portal

Internal portal for AR sheet uploads, claim work, assignment, follow-ups, review, notifications and an
append-only audit trail. See `AR_Portal_Technical_Build_Guideline` for the full plan.

## Project layout

```
ar-portal/                Open this folder in VS Code; Git lives here
├── .github/workflows/    CI: API lint and tests (with a throwaway PostgreSQL), web lint, types, build
├── .vscode/              Shared settings, debug configurations, recommended extensions
└── apps/
    ├── web/              Next.js app (npm commands run here)
    └── api/              FastAPI app (Python commands run here)
        ├── app/          The API, one folder per module
        ├── migrations/   Database changes (Alembic): 0001 foundation ... 0010 client reporting
        └── tests/        Unit tests, and database tests that run in CI
```

## What's built

| Area | Status |
|---|---|
| M0 foundation: sign-in, sessions, users, roles and permissions, practices, teams, audit log | Done |
| M1 uploads and claims: AR sheet upload and validation, claims with the sheet's work fields and dropdowns, notes, EOB, history | Done |
| Bulk assignment and the review queue (same claim / separate claim) | Done |
| M5 notifications | Done |
| Roles & Access specification, phase A: the specification's roles and default access, additional roles per person and per practice, team scope, Portal Owner protection, practice-scoped audit log | Done |
| Phase B: additional grants (reason, approver, expiry, second-person approval and 90-day review for elevated grants) | Done |
| Phase E: refused actions and error-report downloads in the audit log | Done |
| Phase C: import preview and approval (preview, line decisions, second-person commit, turn down, discard, reverse, file-name check) | Done |
| Phase D: claim lifecycle (mark complete, approve and close, return for correction, continue follow-up, close and reopen, priority) | Done |
| M6: reports and exports (dashboard, 7 reports, CSV/Excel/PDF downloads with logging, report targets) | Done |
| Client reporting (client organisations, Client Reporting Admin and User, approved client catalogue, client sign-in, delegation, patient detail switch) | Done |
| Online on Vercel and Supabase (see DEPLOY.md) | Done |
| Separate follow-up date and worked date; faster local database connections | Done |
| Deleted Claims: delete a committed upload's claims, restore them, or delete the upload and its claims permanently (Portal Owner) | Done |
| Email and password sign-in (temporary password from an administrator, forced change, lockout); Google sign-in switched off | Done |
| Staging and production deploy (Vercel, Supabase) | Needs a company Google account and Vercel Pro |

## Prerequisites

Git, Node.js 20.9 or newer, Python 3.14, and access to the Supabase dev project.

## First-time setup

```powershell
# API
cd apps\api
py -3.14 -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
copy .env.example .env          # then fill in DATABASE_URL
.venv\Scripts\alembic upgrade head
.venv\Scripts\python -m app.cli create-admin you@company.com "Your Name"
.venv\Scripts\python -m app.cli set-password you@company.com

# Web
cd ..\web
npm install
copy .env.example .env.local    # API_ORIGIN=http://localhost:8000
```

## Run

From VS Code: **Run and Debug**, choose **Web + API**, press F5. Or in two terminals:

```powershell
cd apps\api; .venv\Scripts\python -m uvicorn app.main:app --reload --port 8000
cd apps\web; npm run dev
```

Then open http://localhost:3000 (always port 3000; 8000 is the API behind it).

After extracting an update that includes a new migration, always run `.venv\Scripts\alembic upgrade head`
in `apps\api` before restarting. If you forget, the dashboard badge says "Database needs updating".

## Data safety

The portal is an internal tool for the AR team. Access is limited to registered people, every action is in
the audit log, and report files with patient details are marked confidential. HIPAA-specific rules are
switched off and kept ready behind one setting: see COMPLIANCE.md.
`.env`, `.env.local` and uploaded files (`apps/api/.storage/`) are never committed.
