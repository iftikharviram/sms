# School Management System (SMS)

A full-stack School Management System with a **FastAPI** backend, **Next.js** frontend, and **PostgreSQL** database.

---

## Table of Contents

- [Prerequisites](#prerequisites)
- [Project Structure](#project-structure)
- [Setup & Installation](#setup--installation)
- [Running the Application](#running-the-application)
- [Docker & CI/CD](#docker--cicd)
- [Default Login Credentials](#default-login-credentials)
- [Modules & Features](#modules--features)
- [API Documentation](#api-documentation)
- [Role-Based Access Control](#role-based-access-control)

---

## Prerequisites

- **Python 3.12+**
- **Node.js 18+** and npm
- **PostgreSQL** (running locally on port 5432)
- **Git**
- **Docker** with Compose — optional; see [Docker & CI/CD](#docker--cicd) to run
  the whole stack in containers instead of installing Postgres yourself

---

## Project Structure

```
sms/
  backend/               # FastAPI backend
    app/
      core/              # Config, database, security, dependencies
      models/            # 116 SQLAlchemy ORM models (117 classes)
      schemas/           # 71 Pydantic schema modules
      crud/              # 55 CRUD modules
      api/v1/            # 77 API route files
      services/          # 25 business-logic modules (attendance, award sheets, PDF, etc.)
    alembic/             # Database migrations
    seed.py              # Demo data seeder
    main.py              # Uvicorn entrypoint
    .env                 # Environment variables
  frontend/              # Next.js 16 + React 19 frontend
    src/
      app/               # App Router pages
      components/        # Reusable UI components
      lib/               # API client, auth context, types, utils
```

---

## Setup & Installation

### 1. Database

Create a PostgreSQL database:

```sql
CREATE DATABASE sms_db;
```

Update credentials in `backend/.env` if needed:

```
DATABASE_URL=postgresql+psycopg://postgres:<password>@localhost:5432/sms_db
ASYNC_DATABASE_URL=postgresql+asyncpg://postgres:<password>@localhost:5432/sms_db
```

### 2. Backend

```bash
cd backend

# Create virtual environment
python -m venv .venv

# Activate it
# Windows:
.venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Seed the database with demo data
python seed.py
```

### 3. Frontend

```bash
cd frontend

# Install dependencies
npm install
```

---

## Running the Application

Start both servers in **separate terminals**:

### Terminal 1 — Backend

```bash
cd backend
python main.py
```

The API runs at `http://localhost:8000`. Swagger docs are at `http://localhost:8000/docs`.

### Terminal 2 — Frontend

```bash
cd frontend
npm run dev
```

The frontend runs at `http://localhost:3000`.

---

## Docker & CI/CD

The whole stack also runs in containers, and every push is built and tested by
GitHub Actions.

### Run it with Docker

```bash
docker compose up --build
```

| Service   | Container port | Host URL              |
|-----------|----------------|-----------------------|
| Frontend  | 3000           | http://localhost:3001 |
| Backend   | 8000           | http://localhost:8001 |
| Postgres  | 5432           | localhost:5433        |

Host ports are offset from the dev servers (`3000` / `8000` / `5432`) so the
container stack and `npm run dev` / `uvicorn --reload` can run side by side.

The database is seeded with the demo school and logins **the first time only**
— on later restarts the seed is skipped, because `backend/seed.py` truncates
every table before inserting.

Data survives restarts in the `pgdata` and `uploads` volumes. Start over with:

```bash
docker compose down -v   # deletes the database volume
```

### Serve phones on your LAN

`NEXT_PUBLIC_API_URL` is baked into the frontend bundle at **build** time, and
a phone's `localhost` is the phone itself — so the default only works in a
browser on this machine.

Because CD pulls the image that CI built, a rebuild done by hand on this
machine is overwritten by the next deploy. Set it once as a repository
variable instead and every build serves phones:

```
Settings → Secrets and variables → Actions → Variables

NEXT_PUBLIC_API_URL = http://192.168.100.6:8001/api/v1
PUBLIC_BASE_URL     = http://192.168.100.6:3001
```

Find your address with `ipconfig` (Windows) or `ip addr` (Linux/macOS).
`PUBLIC_BASE_URL` is separate and equally important: it is what gets printed
into QR links on fee slips and challans, so leaving it on `localhost` produces
codes a phone cannot open. Both are optional — unset they fall back to
`localhost`, and CI/CD are unaffected.

To try it without committing to the variable:

```bash
NEXT_PUBLIC_API_URL=http://192.168.100.6:8001/api/v1 \
PUBLIC_BASE_URL=http://192.168.100.6:3001 \
  docker compose up -d --build
```

Then open `http://192.168.100.6:3001/login` on the phone. Windows normally
blocks inbound connections to a new port the first time — accept the Docker
Desktop firewall prompt, or allow ports `3001` and `8001` in Windows Defender
Firewall → Inbound Rules.

### CI — every push

`.github/workflows/ci.yml` runs:

1. **Backend tests** — `pytest tests` against a throwaway PostgreSQL 18
   service container, seeded first with `seed.py`.
2. **Frontend** — `npx tsc --noEmit`, `npm run lint`, `npm run build`.
3. **Docker images** — builds both Dockerfiles (only after 1 and 2 are green)
   and, on `main`, publishes them to
   `ghcr.io/iftikharviram/sms-backend` and `...-frontend`.

Pull requests run the same checks but never publish.

### CD — after CI goes green on `main`

`.github/workflows/cd.yml` is triggered by **CI completing successfully**
(`workflow_run`), not by the push itself — the images only exist in GHCR once
CI has pushed them, so deploying on a raw push would race the build.

It then pulls the pre-built images and starts the stack on a **self-hosted
runner** on this machine — GitHub's cloud runners cannot reach your laptop's
Docker, and your link to PyPI/npm is far too slow to compile them here.

One-time setup:

```powershell
# Recommended - starts the runner AND Docker Desktop at every logon
.\scripts\install-runner-autostart.ps1

# Alternative - a real Windows service (needs an ELEVATED PowerShell)
.\scripts\register-runner.ps1 -AsService
```

**Why logon rather than a boot-time service:** Docker Desktop has
`AutoStart = False` and its backend service is `DEMAND_START`, so
`docker compose` cannot work until Docker Desktop is running — which only
happens once you sign in. A service starting at boot would beat Docker to the
punch and every deploy would fail. The autostart script therefore brings both
up together, and skips itself if the runner is already running or is
installed as a service.

Runner releases also no longer ship `svc.cmd`; running as a service is the
`--runasservice` configure flag, which is what `-AsService` passes (and why
elevation is required).

Without either, the runner only lives while its window is open — CD jobs then
queue indefinitely rather than failing, so check the Actions tab if a deploy
seems to be doing nothing.

**The laptop must not sleep while a deploy runs.** A self-hosted runner holds
an open websocket to GitHub; if the machine enters Modern Standby the Wi-Fi
goes down with it and GitHub cancels the job mid-step (the pull step is where
it has shown up, since that is the longest one). On AC power, disable sleep:

```powershell
powercfg /change standby-timeout-ac 0     # never sleep while plugged in
powercfg /setacvalueindex SCHEME_CURRENT SUB_SLEEP HIBERNATEIDLE 0
powercfg /setactive SCHEME_CURRENT
```

Battery behaviour is untouched — the machine still sleeps after an hour on DC.
Revert with `powercfg /change standby-timeout-ac 3600`. A cancelled deploy is
safe to re-run: **Actions → CD → Run workflow**.

The repository variable `DEPLOY_ENABLED` must be `true`
(Settings → Secrets and variables → Actions → Variables). While it is absent
the deploy job reports as *skipped* instead of waiting forever for a runner.

Each deploy then pulls, restarts the stack, and verifies
`http://localhost:8001/health`.

### Secrets

`backend/.env` is git-ignored and holds `DATABASE_URL`, `SECRET_KEY` and
`GOOGLE_API_KEY`. It is never committed — a scan of the whole history confirms
it never has been.

- **Locally** you keep your own copy; compose reads it when present and
  carries on without it (`required: false`), so a fresh clone starts cleanly —
  only the AI assistant stays disabled until the key is supplied.
- **On deploy**, the checkout has no `.env`, so the CD job writes one from the
  repository secrets `GOOGLE_API_KEY` and `SECRET_KEY` (Settings → Secrets and
  variables → Actions). Without them a deploy would silently fall back to an
  empty Gemini key and the placeholder JWT secret.

---

## Default Login Credentials

| Role         | Username      | Password        | Scope                                             |
|--------------|---------------|-----------------|---------------------------------------------------|
| Platform Super Admin | `superadmin` | `SuperAdmin@123` | The [platform super admin portal](#platform-super-admin-portal), across **all** schools (no school attached) |
| School Admin (school 1) | `admin` | `admin123` | Full access inside Green Valley High School        |
| Teacher      | `teacher1`    | `teacher123`    | The [teacher portal](#teacher-portal): own dashboard/timetable, assigned classes, attendance, marks, own leave and salary |
| Accountant (school 1) | `accountant1` | `accountant123` | The [accountant portal](#accountant-portal): fee collection, other income, expenses, payroll, cash/bank, ledger, defaulters, approvals (submit), financial reports — never academics, users, roles or platform admin |
| Principal (school 1) | `principal1` | `principal123` | The [principal portal](#principal-portal): the school-wide board (performance, staff, attendance, results, money, signature queues), read-only academics and finance, plus the decisions that belong to the chair — admissions, transfers, promotions, staff leave and financial approvals |
| Registrar (school 1) | `registrar1` | `registrar123` | The [registrar portal](#registrar-portal): inquiries, admissions, student records, parents, allocation, documents, ID cards, transfers, leaving certificates, admission reports — never fees, salaries, settings or other schools |
| Examiner (school 1) | `examiner1` | `examiner123` | The [examination controller portal](#examination-controller-portal): exams, date sheets, marks monitoring, award-sheet verification, result compilation/approval, grading policies, report cards — never fees, salaries, users, settings, promotions or admissions |
| Receptionist (school 1) | `reception1` | `reception123` | The [receptionist portal](#receptionist-portal): visitor log, phone log, appointments, parent inquiries, the admission-inquiry front door, student/parent lookup and read-only notices — never fees, salaries, users, settings, promotions, admission approvals or exams |
| Transport Manager (school 1) | `transport1` | `transport123` | The [transport manager portal](#transport-manager-portal): routes, stops, vehicles, drivers, student allocations, vehicle maintenance, the daily bus attendance sheet and the transport-fee schedule — never fees collection, salaries, users, settings, promotions, approvals or exams |
| Librarian (school 1) | `librarian1` | `librarian123` | The [librarian portal](#librarian-portal): book catalog and categories, copy inventory, issuing & returns, the overdue list, fines and student/staff borrowing history — never fees collection, salaries, users, settings, promotions, approvals or exams |
| Student      | `student1`    | `student123`    | Own profile, homework, attendance, results, timetable, fees |
| Parent       | `parent1`     | `parent123`     | View child's attendance, results, homework, fees  |
| **Multi-role demo** (school 1) | `saad` | `saad123` | Holds **two** portal roles at once — *Receptionist* (active) **+** *Librarian*. Both portals open from one login: the sidebar shows the merged menus of both roles, and the header's switch-portal menu re-picks which one drives the dashboard |

Every other school gets its own school-admin login created by the platform
super admin — see *Schools & Platform Admin* below.

The portal logins above are created **idempotently on backend startup** (right
after the roles themselves), not by `seed.py` — so a fresh `docker compose up`
gets all of them, and restarting never duplicates a user or overwrites a
password you have changed.

**Accountant / Principal / Registrar / Examiner / Receptionist / Transport
Manager / Librarian** logins are ordinary users carrying those roles. The rows
above ship for school 1; for any other school create one with `POST /api/v1/users/`
(`role_id` **5** = Accountant, **6** = Principal, **7** = Registrar, **8** =
Examiner, **9** = Receptionist, **10** = Transport Manager, **11** = Librarian,
requires `create_user`) — the roles and their permission sets
are re-created idempotently on every backend start, so a fresh school always
gets them.

Parents may also sign in with a **family ID** created by their school admin —
see *IDs & Passwords* below; one family login opens every child's records.

---

## Modules & Features

### Schools & Platform Admin
- The **Schools** sidebar entry, the page, and every `/schools` API endpoint are
  reserved for the **platform superadmin** (`superadmin`, the account with no
  school). School admins — including a superuser flag on a school-scoped
  account — never see the menu item and get a 403 from the API
- **Add School** (super admin only) creates the school **and its school-admin
  login on the same form** — the admin ID and password are entered right there
- Per school card the super admin can **reset the admin ID**, **reset the
  admin password**, and **deactivate / activate** the login (a deactivated
  account cannot sign in and its existing sessions stop working)
- Each card also carries the tenant **Suspend / Activate** kill switch (see
  [Platform Super Admin Portal](#platform-super-admin-portal)): suspending
  stops that school's logins and invalidates its already-issued tokens
  (`Your school is suspended — contact the platform`), activating restores
  them — school-scoped accounts never reach these controls
- Schools created without a login get a *Create school admin ID* action
- The school admin changes his own password any time under **Settings → Change
  Password** (current password required)
- School and school-admin management is refused to every non-superadmin account,
  including the school admins themselves

### IDs & Passwords (school-managed logins)
- Sidebar entry **IDs & Passwords** (school admins only — permission `view_user`)
  with three tabs: **Students**, **Families**, **Teachers & Employees**
- The school admin creates the ID + password of **his own school's** students,
  families, teachers and employees, and can **reset the ID**, **reset the
  password**, and **deactivate / activate** any of them
- **IDs are derived from the person's code** (shown as a suggestion, editable):
  - admission number `STD-2026-001` → `std2026001`
  - family code `FAM-1-1001` → `fam11001`
  - employee code `TCH001` → `tch001`  
  IDs are unique across the whole system (login is global)
- The password is shown **exactly once** at creation (copy button) — it can be
  reset afterwards but never read back
- **Family login:** parents sign in with the *family* ID + password instead of
  per-child accounts, and `Students → My Children`, homework, attendance, leave
  and fee pages then show **all** of that family's children. Every child later
  linked to the family automatically becomes visible to that login
- Students/parents manage their own password under **Settings → Change
  Password** (current password required); nobody but the admin can open this
  module (`/school-accounts` requires `view_user` / `create_user` / `update_user`
  and is always scoped to the caller's own school)

### Staff Accounts (multi-role logins)
- Sidebar entry **Staff Accounts** (`/staff`, permission `view_user`) — the
  central place where the School Admin manages **who can log in and as what**
- Every row shows the login's assigned roles as badges; the ★ badge is the
  **active** role that picks the dashboard after login
- **Edit roles** opens the assignment form: tick every portal the person
  should reach (one login, several roles), save replaces the whole list, and
  the per-role rows below show **who granted each role and when** with quick
  actions to ★ make-active or ✕ revoke a single role
- **New Staff Login** creates a username/password with an initial role; more
  roles can be added afterwards from the same form. A login created by the
  School Admin lands in **his own school** automatically
- **Row actions** next to Edit roles: **Reset ID** (new login ID, must be
  unique across *all* schools), **Reset password** (min 6 characters) and
  **Deactivate / Activate** (a deactivated login is refused at the door with
  `403 Account is inactive`, and its already-issued tokens stop working on the
  next request). All three go through `PATCH /users/{id}` with
  `update_user`; your own login cannot be deactivated
  (`400 Cannot deactivate your own login`)
- Admin logins are **not** resettable from this list — a school admin or
  superuser row shows only Edit roles, and the API answers `403 Admin
  accounts are managed from the Schools module` / `403 Only the platform
  superadmin can change an admin login` if called directly
- **Audit Trail** lists every `ROLE_ASSIGN:*` / `ROLE_REVOKE:*` change, newest
  first, naming the admin who made it — the same rows live in `audit_logs`
  and in `user_roles.assigned_by` in the database
- The header's **switch-portal** menu (shown only for multi-role logins)
  re-picks the active role after login without granting anything new, and the
  **sidebar merges the menus of every role the login holds** — a
  Receptionist+Librarian login sees both portals' links at once, deduped by
  page, with the active role's list first
- See *Role-Based Access Control → Multi-Role Accounts* for the API and the
  permission-union rules

### Portals (who can sign in where?)
- Sidebar entry **Portals** (`/portals`, permission `view_user`) — a
  read-only **directory of every front door of the school** and the people
  behind it. Handing out logins stays in *Staff Accounts*; this page only
  reports on the result
- **Four header stats**: total logins, active, locked, and how many logins
  hold **more than one** role
- **One card per portal**, drawn in the colour of its own pages (the card
  hue is `hueFor(portal.href)`, the same rule the sidebar uses). Each card
  carries the portal's icon, what it does, the **roles that open it**, how
  many **permissions** those roles carry, and its `active/total` logins
- **See who opens it** expands the card to the actual logins: name,
  `@username`, school, **every role that login holds** as badges, and an
  Active/Locked badge. A multi-role login (e.g. `saad` = Receptionist +
  Librarian) appears under **each** portal its roles open while being
  counted **once** in the totals
- The search box filters on portals, roles **and** people — typing a
  username finds every portal that person can open
- **Read-only**: no writes at all, so `users`, `user_roles`, `roles` and
  `audit_logs` are untouched by a visit (proved by `test_portals_api.py`)
- **Scoping**: a School Admin always sees **their own school only** and
  never the platform portal, and `?school_id=` cannot widen that. Only the
  **platform superadmin** (the login with no school) sees all schools and
  the 12th, `platform` portal, which lists exactly the
  `is_superuser AND school_id IS NULL` logins

**`GET /api/v1/portals/`** (permission `view_user`, optional
`?school_id=` for the platform superadmin) returns `PortalDirectory`:

| Field | Meaning |
|---|---|
| `portals[]` | `key`, `name`, `description`, `href`, `roles[]`, `platform_only`, `permission_count`, `user_count`, `active_count`, `users[]` |
| `portals[].users[]` | `id`, `username`, `name`, `is_active`, `is_school_admin`, `is_superuser`, `roles[]`, `active_role`, `school_id`, `school_name` |
| `total_users` / `active_users` / `locked_users` | the scope's login counts |
| `multi_role_users` | logins holding more than one role (counted once) |
| `scope_school_id` / `scope_school_name` | the school being shown; `null` = every school |

The 12 portals mirror the 12 curated sidebar role menus exactly:

| Key | Portal | Roles that open it | Representative route |
|---|---|---|---|
| `school_admin` | School Admin | Admin | `/staff` |
| `teacher` | Teacher Portal | Teacher | `/my-classes` |
| `student` | Student Portal | Student | `/myexams` |
| `family` | Family Portal | Parent | `/families` |
| `accountant` | Accountant Portal | Accountant | `/fees` |
| `principal` | Principal Portal | Principal | `/final-results` |
| `registrar` | Registrar Portal | Registrar | `/admissions` |
| `examiner` | Examination Controller | Examiner | `/exams` |
| `receptionist` | Receptionist Portal | Receptionist | `/front-desk` |
| `transport` | Transport Manager | Transport Manager | `/transport` |
| `librarian` | Librarian Portal | Librarian | `/library/issue` |
| `platform` | Platform Super Admin | *(none — superuser, no school)* | `/platform/subscriptions` |

- The list is **derived from `user_roles` on every request**, never from a
  stored copy, so it cannot drift from what the sidebar actually grants
- Covered by `backend/test_portals_api.py` (33 checks: guard, shape,
  authority, multi-role, scoping, read-only)

### Student Management
- Add, edit, delete, and view student profiles
- Student photo upload and document management
- Class and section assignment
- Year-wise academic history per student (see *Student Promotion & Year Closing*)

### Teacher Management
- Teacher profiles with qualifications and documents
- Subject assignments per class/section
- Salary and leave management (Employee module) — a teacher reads **only
  their own** payslips and leave history (see
  [Teacher Portal](#teacher-portal))

### Class & Subject Management
- Classes with sections (A, B, C)
- Subjects with weekly period allocation and lab requirements
- Academic year management

### Attendance
- Daily student attendance (present, absent, late, leave, excused)
- Monthly attendance reports and summaries
- Teacher attendance tracking
- Leave application workflow: a **student applies for their own leave** (and
  cancels it while pending) from **Apply Leave** in the sidebar, a parent
  applies for a child, and staff approve/reject — approving marks attendance
  as leave
- Attendance penalties and fine policies
- Teachers mark attendance for **their assigned sections only** (mark-all-present,
  per-student status, remarks, duplicate-per-date guard, `created_by`/`marked_by`
  audit, corrections after submit) — see [Teacher Portal](#teacher-portal)

### Exams & Results
- Create exams (mid-term, final, monthly)
- Award sheet generation with teacher marks entry
- Excel import/export for marks
- Result calculation with grades, positions, and pass/fail
- Publish and finalize results
- Student/parent result portal

### Paper Generator

Two screens, one workflow: fill the **Question Bank** (`/question-bank`), then draw a
paper out of it at **Paper Generator** (`/paper-generator`).

#### Question Bank
- Every question is filed by **school + class + subject + chapter** (chapter is free
  text, the same string lesson plans use), so a paper can be limited to a chapter range.
- Three types — **MCQ**, **short answer**, **long answer** — each with a difficulty
  (`easy|medium|hard`), marks and an optional model answer.
- An MCQ needs **at least 2 options and exactly 1 correct** one; the form enforces it
  with a radio (one key by construction) and the API rejects anything else with a 422.
- `status` is `draft` or `active`; **only `active` questions are ever drawn**, so half-
  written questions never reach a printed paper.
- Teachers may only add questions for a class/subject they are actually assigned;
  the school comes from the logged-in tenant, never from the form. `created_by_user_id`
  is recorded for audit only — it is never used to decide who may see a question.
- Filters: class, subject, chapter, type, difficulty, status and free-text search.

#### Mediums — English / Urdu
Some campuses teach in Urdu, others in English, so **medium** is a first-class field
rather than a display preference:

- **Stored per question and per paper** (`medium ∈ {english, urdu}`, column default
  `english`), plus one **school default** (`schools.medium`, set in *Settings →
  Instruction Medium*). The default only decides what new content inherits — flipping
  it never rewrites questions already in the bank, which is what lets a bilingual
  campus keep both.
- An **English | اردو toggle** sits on `/question-bank` (it filters the list and is
  pre-filled on new questions) and on `/paper-generator` (it picks what is counted and
  drawn). Until a teacher touches it, both follow the school's default.
- **A paper is monolingual.** The availability panel, the chapter ticks, the draw and
  the *Swap* button all filter on `medium`, so an English paper can never pick up an
  Urdu question, nor an Urdu paper an English one. A chapter that only holds the other
  language is refused with a `400` naming the medium.
- Urdu text is rendered `dir="rtl"` in the bank list, the preview and the printed
  sheet, set in a Nastaliq face with fallbacks.

#### Drawing a paper
- Pick a class and a subject: the **availability panel** lists every chapter with its
  live `mcq / short / long` counts (active questions only), so you see what is drawable
  *before* pressing Generate.
- Tick the **chapter range**, type the **title** and how many questions of each type
  you want (0–200 each, at least one in total).
- The draw is random but **academically balanced**: the request is apportioned equally
  across the selected chapters (capped by each chapter's capacity, overflow
  re-apportioned), then round-robin interleaved so the paper mixes chapters instead of
  running them in blocks. Draw order is MCQ → short → long, and positions are renumbered
  1..n.
- **Never silently short.** If the bank cannot cover the request, the API answers
  `400` with the exact shortfall — *"only 7 eligible MCQ question(s) exist (you asked
  for 12)"* — rather than printing a thinner paper. An unknown chapter name is refused
  with a `400` before anything is drawn.

#### The snapshot rule
`paper_questions` stores a **copy** of the question text, answer, options, marks and
difficulty at generation time. `question_id` is `ON DELETE SET NULL`, so editing or
deleting a bank question later **never changes a paper that has already been made** —
the printed sheet stays exactly what it was.

#### Editing a generated paper
- **Remove** one question — the rest renumber themselves.
- **Swap** a question for another from the *same chapter and type*, keeping the
  paper's structure (counts, marks, chapter spread) intact.
- **Re-draw** the whole paper under its original configuration — a new paper is
  created first and only then is the old one deleted, so a failed draw leaves your
  paper untouched.
- **Print** renders the sheet alone (sidebar and header are `print:hidden`) with blank
  Name / Roll no / Date lines and an answer key at the end.

#### Permissions
| Role | Question Bank | Papers |
| --- | --- | --- |
| Teacher | full CRUD | view / generate / edit / delete |
| Admin | full CRUD | full |
| Examiner | view, add, edit — **no delete** | view, add, edit — **no delete** |
| Principal | view only | view only |
| Student / Parent | none | none |

Eight codenames back this: `view_question`, `create_question`, `update_question`,
`delete_question`, `view_paper`, `create_paper`, `update_paper`, `delete_paper`.

### Student Promotion & Year Closing

The year-end workflow at **Promotions** (`view_promotion` to read, `manage_promotion`
to apply — the **Registrar** holds the extra `submit_promotion` permission, so it
prepares the batch and sends it for approval instead of applying it itself, see
[Registrar Portal](#registrar-portal)).
It runs in four steps and never rewrites history: every student's previous class,
section, roll number, exam results and attendance rows stay exactly as they were.

1. **Choose the years** - pick the closing year and the destination year. If the
   destination year does not exist yet, create it in place: classes, sections and
   their subject links are copied over (fee groups, fee structures and balances are
   **never** copied - they belong to the fee module's own setup).
2. **Class mapping** - map each class to the class it feeds into next year
   (`Class 9` → `Class 10`). The mapping is suggested automatically from the class
   codes, and can be edited. Leave a class empty when it is the final one (Matric /
   O-Level): its students are then suggested for **graduation**.
3. **Review decisions** - a preview lists every student with the final-result
   average, the subjects they failed below their pass marks, and a suggestion:
   - final result **pass** and every subject met its pass marks → *Promote*
   - any subject below its pass marks → *Repeat* (same class level next year)
   - no final result, or marks missing for some subjects → *Review* (decide manually)
   - no next class in the mapping → *Graduate*

   Every suggestion can be overridden per student, with a destination class and
   section (capacity is shown and enforced) plus optional remarks. Graduated and
   withdrawn students are marked inactive in the new year.
4. **Confirm** - the whole batch is processed in a single database transaction:
   either every student succeeds or nothing changes. Roll numbers are kept when
   still free, otherwise the next free one is assigned. Optionally make the new
   year current in the same step.

The **History** tab lists every processed promotion, and each student's profile
shows their year-wise enrollment and promotion decisions. Promotions are guarded
by a unique constraint, so the same student cannot be promoted twice into the same
year, and all endpoints are scoped to the school of the logged-in user.

Permissions: `view_promotion` (view mapping, preview, history) and
`manage_promotion` (save mapping, create the next year, confirm a batch). Both are
granted to the **Admin** role by default; teachers get a 403.

### Fee Management
- Fee heads (tuition, exam fund, sports, etc.)
- Fee groups and structures per class
- Monthly and initial invoice generation
- Payment tracking and receipts (PDF)
- Fee concessions and sibling discount policies
- Family fee profiles and wallet system
- Board fee schedules
- **Record Payment** pre-fills an editable Transaction ID
  (`TXN-YYYYMMDD-HHMMSS-XXXXXX`) — see [Payment IDs](#payment-ids)
- **Searchable student pickers** on Fees, Ledger, Concessions, Transport
  assignment, Penalties, Report Cards, Inventory credit sales and Library
  issue — type to filter instead of scrolling (see
  [Searchable Select](#searchable-select))
- **Automatic monthly billing** — invoices *and* challans generated unattended
  on the 1st, per school, once you turn it on (see
  [Automatic Billing](#automatic-billing))
- **Bank account on the challan** — the 3-copy PSID voucher also prints the
  school's own deposit details (`Deposit in · bank · A/C No. …`) for parents
  who would rather transfer; set them on the Bank Management screen, and a
  school that leaves them blank gets no bank line on the sheet at all
- **Academic years are per school** — each campus sets its own start and end
  dates (see [Academic Years](#academic-years))

#### Academic Years
*Settings → Academic Year.* Every school carries its own calendar:
`academic_years.school_id` is `NOT NULL` and `uq_academic_year_name_school` is
unique over **`(name, school_id)`**, so Green Valley may run `2026-2027` from
April to March while Bright Future runs the *same year name* from January to
December. Nothing is shared, and nothing has to be reconciled between campuses.

| Guarantee | Where |
|---|---|
| Each school sees and edits only its own years | every query in `app/crud/academic_year.py` filters on `school_id` |
| Cross-tenant `GET`/`PATCH`/`DELETE` by id returns 404 | `academic_years.py` compares `academic_year.school_id != current_user.school_id` |
| Marking a year current unsets the previous one **for that school only** | `_unset_current_academic_year(db, school_id)` |
| Two current years can coexist — one per campus | consequence of the line above |

**Dates are validated in both directions.** `end_date <= start_date` is
rejected on create by the schema (422). A `PATCH` is partial, so a lone
`end_date` cannot see the stored `start_date` in the payload — that check runs
in the endpoint against the **merged** row and returns 400. An end date on or
before the start would produce a year that is already over, which automatic
billing then refuses as expired: a typo that would otherwise read like a
scheduler bug.

**Why this card sits above the billing toggle.** `get_current_academic_year()`
only looks at `is_current` and never at the dates, so the billing guard checks
`end_date` itself. The card surfaces both failure states inline — *no academic
year set* and *{year} ended on {date}* — which are precisely the two messages a
`blocked` billing run reports. Fix the year, and the scheduler picks it up on
the next tick.

School-less `superadmin` cannot create years (there is no `school_id` to attach
one to); the card is hidden for him. A year still referenced by classes cannot
be deleted (409). Pinned by `test_academic_years.py` (40 checks).

#### Automatic Billing
Nobody should have to click *Generate Monthly*. `backend/app/services/fee_billing.py`
runs the whole month — invoices first, then the challans that pay them — from a
scheduler hooked into the existing `lifespan` in `backend/app/main.py`. No Redis,
no Celery, no APScheduler: a hand-rolled asyncio loop, because the one thing a
cron library does not give us for free is **catch-up**.

**Ramp-up.** The switch is `schools.auto_billing_enabled`, **off by default** and
per school, exposed at *Settings → Automatic Monthly Billing*. Run it by hand for
a month or two, check what it produces, then flip it on. Each campus decides for
itself; a fresh install bills nothing until someone opts in.

**What fires.** Daily tick at `AUTO_BILLING_HOUR:MINUTE` (00:15 `Asia/Karachi` —
right after the month flips, parents asleep), *level-triggered* rather than a
1st-of-month cron. Waking daily costs one indexed query per opted-in school and
buys three things a cron cannot: a server that was down on the 1st bills on the
2nd, a school switched on mid-month is picked up on the next tick, and an
already-billed month is a cheap early return.

**Why it cannot double-bill** — four independent layers:

| Layer | Where | Stops |
|---|---|---|
| Partial unique index `uq_fee_invoice_student_head_period` | `fee_invoices (student_id, fee_head_id, period)` `WHERE` both `NOT NULL` | Two processes passing the Python `SELECT`-then-`INSERT` check at once |
| Session advisory lock `pg_advisory_lock` | `fee_billing.py`, own connection | Scheduler and a human clicking at the same moment |
| `uq_fee_billing_auto_success` | `fee_billing_runs`, partial on `trigger='auto' AND status='success'` | A restart, a second worker, or a boot tick replaying the month |
| `_already_billed()` pre-check | `run_monthly_billing` | The normal no-op path, before any work starts |

The index is **partial** so the eight legacy ad-hoc invoices (`fee_head_id` and
`period` both `NULL`) are untouched — Postgres treats `NULL`s as distinct, so
they were never at risk, but excluding them keeps the intent explicit and the
index small. `_create_invoice` still does its own check; the index is the
backstop for anything that does not.

**Expired-academic-year guard.** `get_current_academic_year()` only looks at
`is_current` and never at the dates, so a year left flagged current after its
end date would happily bill a dead calendar. A human clicking *Generate* would
notice; a scheduler would not. Automatic runs therefore **refuse** and log
`Academic year 2025-2026 ended on 2026-03-31 but is still marked current` —
the manual button stays available as your deliberate override.

**Audit trail.** `fee_billing_runs`, append-only: one row per attempt with
`trigger` (`auto`/`manual`), `status` (`success`/`blocked`/`failed`), the
invoice and challan counts, a `message` for refusals, and `ran_at`. Manual
*Generate Monthly* and *Generate challans* write a row too, so the table answers
"who billed December?" for both triggers — but a manual row never gates the
scheduler, so clicking *Generate Monthly* (invoices only) can't silently prevent
the missing challans from being issued.

Non-success rows **dedupe** per `(school, period, trigger, status)`: the tick is
daily, so without that an expired year would append one `blocked` row every day
and bury the real history.

**Read it on `/fees`.** The *Billing Runs* strip (fed by
`GET /school-settings/billing-runs`) shows the recent runs with their trigger,
status, counts and time — how you confirm the scheduler fired on the 1st without
querying the database, and how a `blocked` row explains a month with no invoices.

**Failure is not atomic, deliberately.** Invoices commit, then challans commit.
If the second half fails the run is recorded `failed` with the invoice counts
already achieved; a retry skips the existing invoices (idempotent) and only does
the missing half. Partial progress is recoverable, not corrupting. One school's
failure never stops the rest.

Kill-switches: `AUTO_BILLING_SCHEDULER=false` in config disables the loop
globally; the per-school flag disables it for one campus. `test_fee_billing_auto.py`
pins all of it (70 checks).

#### Payment IDs
`fee_payments` carries two partial unique indexes:

| Index | Column | Skips |
|---|---|---|
| `uq_fee_payment_transaction_school` | `transaction_id` | `NULL` |
| `uq_fee_payment_receipt_school` | `receipt_number` | `NULL` |

Postgres treats `''` as **not** `NULL`, so it participates. The Record Payment
dialog used to send `transaction_id: ""`, which meant the first payment of a
session stored `''` and every one after it collided — surfacing as the generic
409 *"the record is still referenced by other records, or that value is already
in use"*, which reads like a foreign-key complaint rather than a duplicate one.

Three fixes, all in `backend/app/crud/fee_payment.py`:

1. **Blank IDs are stored as real `NULL`s** (create *and* PATCH), which the
   index deliberately skips — no client can re-trigger the collision.
2. **Receipt numbers carry a microsecond stamp** (`%Y%m%d%H%M%S%f`), because
   `uq_fee_payment_receipt_school` had the same class of bug at second
   precision: two collections in one second minted the same receipt.
3. **The dialog pre-fills a unique Transaction ID** (`generateTransactionId()`
   in `frontend/src/lib/utils.ts`), still editable for a real bank reference.

Existing blank strings were normalised with `NULLIF(btrim(col), '')`.
`test_fee_payment_ids.py` pins all of it (22 checks).

#### Searchable Select
`frontend/src/components/ui/searchable-select.tsx` is a drop-in `<select>`
replacement: same `options: {value, label}[]` shape, so swapping it in is a
one-line change. It filters on label **or** value as you type, supports
Arrow/Enter/Escape, click-away and Tab-away close, and honours `required` by
keeping the field empty until a row is actually chosen. Use it for any list
that scales with the school — students, borrowers — not for short fixed lists
like fee types or penalty types.

### Homework
- Teachers create homework with attachments
- **Speak the instructions**: the mic button under *Description* dictates the
  homework text (see [Voice Input (Speech-to-Text)](#voice-input-speech-to-text))
- Calendar view and statistics
- Parent/family view of children's homework (`GET /homeworks/my-children`, see
  [Family Portal](#family-portal))
- Students see **their own** homework as one date-sorted **To-Do list** across
  every subject via `GET /homeworks/todo`, and submit work from the same page
  (see [Student Portal](#student-portal)). `GET /homeworks/my` still answers
  with the same rows, unsorted and uncapped, for API consumers.
- Staff-only endpoints (`/homeworks/`, `/stats`, `/assigned`, `/my-children`)
  still answer 403 for a Student login

#### Lesson Plans → Homework (auto-publish)

A teacher plans the year once, then ticks lessons off as they are covered —
the homework promised for each lesson is handed to the class at that moment,
with nothing typed twice.

```
lesson_plans.lesson_no        Lesson 1, 2, 3 … (auto: max+1 per class/section/subject)
lesson_plans.planned_homework "Questions 1-3"  — what the lesson will set
homeworks.lesson_plan_id      FK → lesson_plans, ON DELETE SET NULL
```

**The flow**

1. Teacher creates a plan with a chapter/topic, a planned date, and the
   homework for that lesson (`Planned homework` field, optional).
   `lesson_no` is left blank to get the next number for that
   class/section/subject — a different subject, or a class-wide plan
   (no section), starts its own sequence at 1.
2. Teacher ticks the lesson's **Done** checkbox → `PATCH /lesson-plans/{id}`
   with `status: "completed"` → a homework row is created:
   - **Title** `Lesson {no}: {planned_homework}` — e.g. `Lesson 1: Questions 1-3`
   - **Description** `{chapter} - {topic}`
   - **Due date** today + 7 days (editable afterwards on the homework itself)
   - same class/section/subject/teacher/school/year as the plan
3. Every student in that section sees it immediately on **My To-Do**
   (`GET /homeworks/todo`) alongside the work their other subjects set, and
   students + parents are notified.
4. Unticking the lesson **withdraws** the homework — unless a student has
   already submitted it, in which case the row is kept (submitted work is
   never destroyed).

**Class-wide plans** (`section_id` NULL) fan out to **one homework per
section** of that class, because `homeworks.section_id` is not null.

**Guarantees**

- **Idempotent**: ticking twice cannot produce a second copy — enforced in the
  service *and* by the partial unique index
  `uq_homeworks_lesson_plan_section (lesson_plan_id, section_id)`.
  Editing `planned_homework` on a completed lesson updates the published title
  in place rather than creating a new row.
- **Deleting the plan keeps the students' homework** (`ON DELETE SET NULL`) —
  the lesson record goes, the work the class already received does not.
- **Any teacher of the school may edit any homework** (including one a
  colleague published from their lesson plan) — `_can_edit`. Deleting a
  homework and marking submissions stay with the author/admin (`_can_manage`),
  and cross-school access is still 404.

**Endpoints**

| Method | Path | Notes |
| --- | --- | --- |
| `GET` | `/homeworks/todo` | **Students only** (403 otherwise). One list, every subject, own class/section/current year, soonest deadline first, cut at today's assigned date. |
| `GET` | `/homeworks/?scope=mine\|all` | Teachers. `mine` (default) = own homework only; `all` = the whole school, so a colleague's lesson-published work is reachable for editing. |
| `PATCH` | `/lesson-plans/{id}` | The trigger. Ticking publishes, unticking withdraws; response carries `homework_id` and `homework_published`. |

### Timetable
- Auto-generate timetables
- Conflict detection
- View by class, teacher, room, or student

### Reports
- Attendance reports
- Fee reports
- Student reports
- Exam reports
- Teacher reports

### Notifications

Two different things share this name:

**1. The notification bell (per user)**
- In-app notification bell in the top bar (hidden for students)
- Mark as read / mark all read, unread count badge
- Homework and leave events push a notification to the people concerned

**2. The school-wide notification area (sidebar entry `Notifications`, every
role)** — `/notices/`
- The **school admin types** a notification (title + message) **or uploads a
  file** with it — PDF, Office or image files up to 10MB — straight from the
  composer on the page
- **Students, teachers and families read** the very same list; `GET /notices/`
  answers 200 for all four roles
- The school admin keeps full rights: he can **update** the text, **replace the
  attachment** and **delete** a notification. Everyone else is read-only and
  gets **403** from create/update/delete/upload (`test_notices.py`)
- Notices are school-scoped — a school never sees another school's notices
  (a second school's admin gets 404 on someone else's notice)
- Endpoints: `GET/POST /notices/`, `POST /notices/upload`,
  `PUT/DELETE /notices/{id}`, `POST /notices/{id}/attachment`
- Permissions: `view_notice` (granted to Admin, Teacher, Student and Parent)
  plus `create_notice` / `update_notice` / `delete_notice` (Admin only)
- Files are stored under `uploads/notices/{id}/` and served from `/uploads/...`
- **Class announcements are separate**: a teacher posts to a section they teach
  (`POST /announcements/`, audience students/parents/both) and it fans out to
  that section's notification bell — school notices stay admin-only (see
  [Teacher Portal](#teacher-portal))

### Voice Input (Speech-to-Text)
Every long text box can be **dictated instead of typed**: press the mic
button, speak, press **Stop**, and after a brief *Transcribing…* indicator the
recognized words are **appended** to whatever was already in the field — never
overwritten — with an *Added: "…"* chip offering **Undo**, while the field
itself stays fully editable.

| Where | What you can speak |
|---|---|
| Homework (`/homework`) | the homework instructions / description |
| Leave application (`/leave-management`) | the complete leave reason |
| Employees → Leave Applications (`/employees`) | the leave reason in **Apply Leave**, plus attendance remarks |
| School notifications (`/announcements`) | announcements for students & parents |
| Notices & circulars (`/notices`) | school circulars — both create **and** edit |
| Attendance (`/attendance`) | per-student remarks (mic inside the table row) |
| Promotions (`/promotions`) | per-student promotion remarks |
| Award sheet correction (`/exams/…/award`) | result-override remarks |
| Lesson plans (`/lesson-plans`) | learning objectives and notes |
| Front desk / calls / appointments | visit, phone-call and appointment notes |

- **Component**: `frontend/src/components/ui/voice-input.tsx` — one reusable
  `VoiceInput` providing start / stop / processing indicator / append /
  undo-chip, plus a `variant="compact"` icon-only form for tight table cells.
  Any other textarea joins it in one line: render `<VoiceInput value={…}
  onChange={…} label="…" />` under the field.
- **Backend**: `POST /stt/transcribe` (`app/api/v1/stt.py`) runs
  **Faster-Whisper** (default `base` model, CPU `int8`) over the uploaded clip.
  Requires a login, accepts the webm/opus that `MediaRecorder` produces (plus
  wav/mp3/…), caps clips at 25MB / 5 minutes, and answers `400` with a plain
  message for empty or unreadable audio.
- The model (~145MB) is fetched from Hugging Face **once** on first use and
  warmed up in a background thread at server start; tune with `STT_MODEL_SIZE`
  (`tiny`/`base`/`small`/`medium`) or switch off with `STT_ENABLED=false`.
- **No audio is stored** and no database row is written — each clip lives in a
  temp file that is deleted before the response is sent.
- Checks: `backend/test_stt_voice.py` (10 checks, including a real spoken
  sentence transcribed end-to-end).

### Dashboard
- Overview statistics (students, teachers, attendance, fees, exams)
- **Four interactive recharts cards** (`src/components/charts/dashboard-charts.tsx`),
  each with hover tooltips — no static images:

  | Chart | Endpoint | Notes |
  |---|---|---|
  | Today's attendance | *(in `GET /dashboard/`)* | donut, same green/red/yellow/purple the text rows used |
  | Attendance trend | `GET /dashboard/charts/attendance-trend?days=30` | stacked bars, `days` 7–180 |
  | Billed vs collected | `GET /dashboard/charts/fee-collection?months=12` | invoices *due* vs payments *received*, `months` 3–24 |
  | Enrollment | `GET /dashboard/charts/enrollment` | by class (bars) + by gender (donut) |

- The attendance window **ends on the latest marked day, not on today** — a
  school that has fallen behind still gets a real chart, and the card labels
  the actual dates plus how many days were marked, so nothing pretends the
  data is fresher than it is. Unmarked days report `present_rate: null` (a
  gap), never `0%`.
- Each card `useQuery`s its own endpoint, so one slow aggregation never
  blocks the KPI tiles; the server does the `GROUP BY`, the client only draws.
- Role split: a **Teacher** gets `GET /dashboard/teacher` (own classes only)
  and is **403** on the school-wide `GET /dashboard/` *and all three chart
  endpoints* (they share `_school_dashboard_user`) — see
  [Teacher Portal](#teacher-portal); a Student is redirected to their profile

### Colour System (sidebar + right-hand pane)
- Every sidebar button carries its own hue from an 18-colour palette: the
  whole row is a colour pill (background + label), the icon sits in a solid
  tile, hover deepens one step, and the current page flips to a solid pill —
  white on the *700* shade of every hue so all 18 clear WCAG AA
- No two neighbouring rows in the same portal repeat a hue *or* stack
  near-hues (sky/blue, red/rose, blue/indigo…) — verified across all 12
  role menus, with semantic pages pinned (dashboard=sky, notices=amber,
  fees=emerald, exams=red, settings=slate…)
- The **same hue colours the right-hand pane**: the dashboard layout
  publishes `--pane-*` CSS variables (`src/lib/theme.ts`), so the page
  wash, card borders/shadows, card header fills, page headings and primary
  buttons all match the sidebar entry you clicked; detail pages inherit
  their section's hue by longest-prefix match (`/admissions/12` → fuchsia)
- Colours are written as literal class strings (Tailwind only scans for
  literals) and every token was confirmed present in the built CSS

### Dates & Times (dd/mm/yyyy, Pakistan AM/PM)
- **Every rendered date reads `dd/mm/yyyy`** (`05/12/2026`) and **every
  rendered clock reads 12-hour Pakistan time** (`03:30 PM`) — receipts,
  challans, payslips, reports, tables, dashboards, PDFs, all of it
- The frontend formats through `formatDate` / `formatTime` / `formatDateTime`
  in `src/lib/utils.ts`, all pinned to `Asia/Karachi` — so a device set to
  any other zone still shows the school's wall clock, and a timestamp near
  midnight rolls the *date* to the correct Pakistani day
- The backend formats through `display_date` / `display_datetime` /
  `now_pk` in `app/core/formatting.py`, used by the challan/receipt/payslip
  PDFs, the QR page, finance-report period labels and AI risk alerts
- API payloads stay ISO (`YYYY-MM-DD`, RFC-3339) — only the *display*
  layer converts; `<input type="date">` values are likewise ISO, while the
  browser renders the picked value in the OS locale
- Machine formats are deliberately untouched: receipt-number timestamps,
  gateway `DUEDATE`, and period labels like `Dec 2026`

### Student Portal
A student login sees **nothing else in the app** — only their own records
(the staff side of the same data lives in the [Teacher Portal](#teacher-portal)):

| Sidebar item | Backed by |
|---|---|
| My Profile | `GET /students/me` + change password (replaces Settings) |
| Notifications | `GET /notices/` — the school-wide notice board, **read-only** |
| My To-Do | `GET /homeworks/todo` (one list, every subject, soonest first) + `GET /homeworks/calendar` |
| Apply Leave | `POST /leave-applications/` for **themselves** + `GET /leave-applications/my` + cancel |
| My Attendance | `GET /attendance/reports/student/{own id}` |
| My Results | `GET /exams/my-results` |
| My Timetable | `GET /timetable/student/{own id}` |
| My Fees | `GET /fee-invoices/students/{own id}/ledger` — **shown by default** |

Enforcement is server-side, not just hidden navigation:

- `forbid_student` is mounted on the `dashboard` and `notifications` routers
  (and inline on `/homeworks/stats` and `/leave-applications/pending`), so each
  of those answers **403** for a Student login (`test_student_portal.py`).
- Homework does not use `forbid_student`: its endpoints scope themselves.
  A student reaches `/homeworks/my`, `/homeworks/todo` and `/homeworks/calendar`
  (own class and section only), detail/submit only for homework they can
  actually see (an unknown id is 404), while `/homeworks/`, `/stats`,
  `/assigned`, `/todo` and `/my-children` stay 403 for staff or the wrong
  audience, and create/update/delete stay staff-only.
- Leave works the same way: `POST /leave-applications/` resolves the student
  from the login (applying for anyone else is 403), `/my` lists only their own
  applications and cancel is self-only — while the school-wide list
  (`GET /leave-applications/` → 403 *"Use /leave-applications/my"*), the review
  queue (`/pending`) and approve/reject stay staff-only.
- Notifications are readable but frozen: `GET /notices/` is 200, any write
  attempt answers 403 (`test_notices.py`).
- `GET /students/my-children` is for parents/family accounts only — a student
  gets 403 and must use `/students/me`.
- Fee access for role `Student` additionally checks the school's opt-out
  switch; a parent is never gated by it.
- The AI Assistant and the notification bell are hidden for students.
- `/dashboard` redirects a student to `/profile` (`/homework`,
  `/attendance/leave` and `/notices` render their own pages instead).

**Settings → Student Portal → "Show fees to students"** is the school admin's
opt-out switch (default **on**, so every student sees their own fees out of the
box). It lives on `/school-settings/student-portal`, a deliberately
non-`/schools` route, because `/schools/*` is reserved for the platform
superadmin.

### Family Portal

A **family login (role `Parent`)** gets the *same eight sidebar entries* as the
[Student Portal](#student-portal) — only the data behind them widens from
"me" to "**all of my children**". Everything is **read-only** wherever the
school staff works (the writing side lives in the
[Teacher Portal](#teacher-portal)).

| Sidebar item | Backed by | Scope |
|---|---|---|
| My Profile | `GET /students/my-children` + change password | Lists **their** children (photo, class, roll, status); a family with no children linked yet gets `[]`, not an error |
| Notifications | `GET /notices/` | Same school-wide notice board, **read-only** — create/update/delete/upload answer 403 |
| My Homework | `GET /homeworks/my-children` | Grouped per child: `{student_id, student_name, items[]}`, each item inside that child's own class + section |
| Apply Leave | `POST /leave-applications/` + `GET /leave-applications/my` + cancel | Applies for **their child** (`applicant_type = "parent"`); `GET /leave-applications/` is open but scoped to their own children |
| My Attendance | `GET /attendance/reports/student/{child id}` | Their child only — any other student is **403** |
| My Results | `GET /exams/my-results` | Published results of **their children** |
| My Timetable | `GET /timetable/student/{child id}` | Their child only — any other student is **403** |
| My Fees | `GET /fee-invoices/students/{child id}/ledger` | Their child only — any other student is **403**; never gated by the student fee opt-out |

Enforcement (`test_family_portal.py`):

- `/students/my-children` and `/homeworks/my-children` are **403** for anyone
  who is not a parent/family login (a student must use `/students/me`,
  `/homeworks/my`); among parents the answer is scoped to their own children.
- Cross-child reads are 403: another family's attendance report, timetable and
  fee ledger all answer **403**, and `my-children` never lists a stranger.
- Staff-side writes stay closed: post/edit/delete a notice, mark attendance,
  create homework, the leave review queue (`/leave-applications/pending`) and
  the whole-school student list all answer **403**.
- A family ID the school admin creates through **IDs & Passwords**
  (`POST /school-accounts/family/{id}`) behaves exactly the same on first
  login: profile/notifications/homework/leave/results answer 200 (empty lists
  when nothing is linked yet), everything else is 403.
- Teachers and admins are unaffected by any of this (`test_leave_api.py`,
  `test_homework_api.py`, `test_notices.py` keep covering their side).

The profile page branches by role: **Student** → own record, **Parent** → the
children table, other roles → their account card. All three share the same
`My Login` and `Change Password` cards.

### Teacher Portal

A **teacher login (role `Teacher`)** gets a 14-item workspace sidebar
(`teacherNavItems` in `sidebar.tsx`) and a dedicated dashboard. It is built
around the daily workflow: check the timetable → see assigned classes → mark
attendance → enter homework and lesson progress → enter marks → monitor
performance → communicate.

| Sidebar item | Backed by |
|---|---|
| Dashboard | `GET /dashboard/teacher` — Today's classes, attendance pending, total students, homework pending, upcoming exams, notices, today's timetable + quick actions |
| My Timetable | `GET /timetable/teacher/{own id}` — free/substitution periods; another teacher's id answers **403** |
| My Classes & Students | `GET /teachers/my-classes` (sections, subjects, strength) + `GET /students/` scoped to those sections |
| Attendance | `GET /attendance/section/{id}/marks`, `POST /attendance/` (mark-all-present + individual statuses + remarks), `PUT /attendance/{id}` for corrections, `GET /attendance/?section_id=` history, `GET /attendance/reports/student/{id}` |
| Lesson Planning | `GET/POST/PATCH/DELETE /lesson-plans/` (chapter, topic, objectives, schedule, completed) + `GET /lesson-plans/progress` — syllabus completion % per subject/class/section, visible to the principal/admin |
| Homework & Assignments | `GET /homeworks/assigned` (own combos) + the existing homework create/review/marks flow |
| Examinations & Marks | `GET /award-sheets/` + `GET /award-sheets/{id}` + `POST /award-sheets/{id}/marks` → `/submit` (controller verifies; post-submit changes need approval + audit) |
| Student Performance | `GET /students/performance` — attendance %, published-exam average, homework completion, penalties, open risk alerts (AI summaries stay teacher-reviewed) |
| Communication | `GET/POST/PATCH/DELETE /announcements/` — class announcements that fan out to the section's students **and** parents; school notices are read-only |
| Notifications | `GET /notifications/` (bell) + `GET /notices/` — read-only school notice board |
| Leave Management | `GET/POST /employee/leaves` (own staff leave only) + the embedded student-leave review queue |
| My Salary & Payslips | `GET /employee/salaries` (forced to own `teacher_id`) |
| My Profile | `GET /teachers/me` + assigned classes + change password |
| Account Settings | Change password only |

Security rules enforced server-side (`test_teacher_portal.py`, 116 checks):

- **Every request validates the tenant and the assignment.** A supplied
  `teacher_id` / `school_id` / `class_id` is never trusted: `/lesson-plans/`
  403s on a section you do not teach and on `teacher_id` spoofing,
  `/announcements/` 403s on a foreign section (both for writing *and* for
  `?section_id=` reads), and `/attendance/` refuses a foreign section.
- **No cross-teacher reads.** Lesson plans, announcements, award sheets,
  attendance and the performance watchlist are scoped to your own
  sections/rows; a colleague's plan, sheet or timetable answers **403**.
- **Students are scoped too**: `GET /students/` and `/students/{id}` only
  cover your sections, `/students/performance` is your watchlist only, and
  the school-wide student list is **403**.
- **Salary confidentiality**: `GET /employee/salaries` ignores a spoofed
  `?teacher_id=` and always returns your own slips; `GET /teachers/` and
  `GET /teachers/{id}` **mask `base_salary` to 0** for anyone but an admin
  (your own record keeps its value). Parents and students get 403 on
  `/employee/salaries` and `/employee/leaves`.
- **Staff leave is self-service**: you can file your own leave and read your
  own history, but not a colleague's (403 on create), and **no** teacher can
  approve/reject — even their own (403, admin only).
- **Dashboard split**: a Teacher is **403** on the school-wide
  `GET /dashboard/` (it carries fee and admin totals) and reads
  `/dashboard/teacher` instead; an admin has no teacher dashboard (403).
- Attendance records **who marked and when** (`created_by` on the ledger,
  `marked_by` on every detail, including corrections), rejects a duplicate
  for the same section/date (400) and allows an individual status change
  afterwards.
- Teachers keep their own lesson plans and announcements; admin reads both
  school-wide for monitoring.

New permissions registered for this portal: `view/create/update/delete_lessonplan`,
`view/create/update/delete_announcement` (Teacher + Admin; `view` also to
Student and Parent), `view_ownsalary` (Teacher only) and
`create_leaveapplication` for Teacher (it only unlocks `/employee/leaves` —
`POST /leave-applications/` still rejects teachers with *"Only students and
parents can apply for leave"*).

### Accountant Portal

A **`Accountant` login** gets the
15-item money workspace (`accountantNavItems` in `sidebar.tsx`)
and a dedicated financial dashboard. It owns the school's
money and nothing else: **no** academic writes, **no** user/role management, **no**
platform administration. (The Principal reads the money pages through their own
[principal portal](#principal-portal) instead — same pages, read-only links.)

| Sidebar item | Backed by |
|---|---|
| Dashboard | `GET /accountant/dashboard` — today's/monthly collection, outstanding, today's/monthly expenses, salary payable, cash in hand, bank balance, period income/expense with breakdowns, permission-filtered quick actions, pending-approval count, recent ledger rows |
| Fee Management | `/fees` — search, invoices, full/partial payments, printable receipt PDF, concessions, late fines; **Setup** and *Generate Monthly* are shown only with `view_feeassignment` / `generate_feeinvoice` (see *read-only fee structure* below) |
| Student Fee Accounts | `/fees/ledger` — per-student invoice + payment history and running balance |
| Income Management | `/income` — **Other Income** (donations, rentals, charges) with categories, filters, receipt attachments |
| Expense Management | `/expenses` — date, category, description, amount, method, paid-to, attachment, entered-by, approved-by + approval status |
| Salary & Payroll | `/payroll` — calculate the monthly sheet, open a run, submit → approve → pay, payslip preview + PDF |
| Cash Book | `GET /financial/cash-book` — opening, receipts, payments, running close, custom period |
| Bank Management | `GET /financial/bank-book` + accounts + `POST /financial/transfers` |
| Financial Transactions | `GET /financial/transactions` (the double-entry ledger, filterable) with an **Audit Log** tab (`GET /financial/audit-logs`, `view_audit_log`) |
| Fee Defaulters | `GET /fee-defaulters/` + `/summary` + `/followups` + `POST /fee-defaulters/{id}/reminders` |
| Financial Approvals | `GET/POST /financial-approvals/*` + the thresholds card `GET/PATCH /financial/settings` |
| Financial Reports | `GET /financial-reports/{report}` in JSON, Excel and PDF for all 10 reports |
| Vouchers & Receipts | `POST /fee-challans/generate`, `GET /fee-challans/{id}/pdf`, `POST /fee-challans/{id}/settle`, `GET /fee-invoices/{id}/receipt-pdf`, `GET /qr/invoices/{id}` |
| Financial Documents | `GET /financial/documents` — every attached expense receipt and income slip, openable in place |
| My Profile | Profile + change password |

Money rules enforced server-side (`test_accountant_portal.py`, **153 checks**):

- **One payment, one record.** A fee collection posts straight to the
  `financial_transactions` ledger (`direction` debit = in, credit = out, with an
  `entry_group` tying transfer legs). Other Income is for non-fee money only —
  recording the same receipt in both places would double-count, so the two
  flows never share a payment.
- **Approvals before money moves.** An expense at or above
  `School.expense_approval_threshold` (default ₹10,000) is stored as *pending*
  with a `FinancialApproval` row and **stays out of the ledger and every
  report** until an approver signs it. `decide()` refuses self-approval and
  non-approvers: the Accountant submits, the Principal approves, and the School
  Admin sets the thresholds (`GET/PATCH /financial/settings`, `update_school`).
  The same rule holds for large concessions and (optionally) payroll runs.
- **Transfers are not income.** A cash-to-bank deposit writes two ledger legs
  under one `entry_group` — cash book shows it out, bank book shows it in — and
  the income/expense totals never move.
- **Fee structure is read-only for the Accountant.** The role holds only
  `view_feetype` / `view_feehead` / `view_feegroup` / `view_feestructure` /
  `view_boardfee` (+ `view_feeassignment`), so `/fees/setup` opens with a
  *Read-only* banner and no Add/Edit/Delete buttons; the create/update/delete
  permissions stay with the School Admin. The Principal gets those view
  permissions only (and not `view_feeassignment`), so `/fees/setup` answers 403
  for them.
- **No deletes for the accountant.** There is no `delete_*` permission in the
  role: reversals (and their reasons) belong to the approver, and the audit log
  keeps the trail.
- **Recovery never blocks a student.** `/fee-defaulters/*` returns a
  `policy_note` stating that outstanding fees never block academic activities;
  the reminder action only sends a message — `status` stays `active`.
- **Reports are period-driven**: `today | yesterday | this_week | last_week |
  this_month | last_month | this_year | custom` (+ `year` for the annual
  report) over all ten reports — daily collection, monthly fee, outstanding,
  class-wise collection, expense category, salary, cash book, bank book,
  income & expenditure, annual — each printable (Print/PDF) or downloaded as
  Excel/PDF with an empty-row path handled.
- **Ledger is self-healing**: `_backfill_ledger()` runs at startup and
  gap-fills rows that predate the ledger (skipping wallet, pending and
  reversed sources) without ever blocking boot.
- **Every school-owned financial record carries `school_id`** and is filtered
  by it; a second school's rows are never returned.

The **Principal** no longer borrows the accountant's 15 pages: they run their
own [principal portal](#principal-portal), and `/fees`, `/financial-reports`
and `/approvals` sit in it as read-only links (the write controls are hidden by
`can(...)`, the approvals queue is where they sign off). Granting the role extra
permissions (in `role_permissions`) surfaces the corresponding buttons
automatically, with no code change.

### Principal Portal

A **`Principal` login** (`principal1` / `principal123`) gets the 19-item
leadership workspace (`principalNavItems` in `sidebar.tsx`) and a dedicated
school-wide board (`components/dashboard/principal-dashboard.tsx`). It is the
one seat that reads **every** part of the school — performance, people,
results, attendance, money — while each *decision* stays on the page that owns
it.

| Sidebar item | Backed by |
|---|---|
| Dashboard | `GET /principal/dashboard` — the board described below |
| Students | `GET /students/` — school-wide |
| Teachers | `GET /teachers/` — `base_salary` masked to `0` for a non-admin, as everywhere |
| Staff & Payroll | `GET /employee/list` + `/employee/leaves` + `/employee/salaries` + `/employee/policy`, and the staff-leave review |
| Attendance Overview | `GET /registrar/attendance-overview` — per-section month, read-only |
| Lesson Plans | `GET /lesson-plans/` + `/lesson-plans/progress` — **every** teacher's plans |
| Homework | `GET /homeworks/` + `/homeworks/assigned` — school-wide |
| Examinations | `GET /exams/` — read-only |
| Final Results | `GET /final-results/exams?class_id=` |
| Report Cards | `GET /examiner/report-card` |
| Promotions | `GET /registrar/promotion-requests` + the confirm step (`manage_promotion`) |
| Transfers | `GET /registrar/transfers` + decide (approve / reject) |
| Admissions | `GET /admissions/` + approve / reject / enroll |
| Fee Overview | `GET /fee-invoices/` — read-only, never collects |
| Financial Approvals | `GET /financial-approvals/` + approve / reject — what the accountant submitted |
| Financial Reports | `GET /financial-reports/{report}` — the ten period reports |
| AI Risk Alerts | `GET /risk-alerts/` — every alert in the school |
| Notifications | `GET /notices/` — read-only |
| My Profile | own account card + change password |

**The board — `GET /principal/dashboard`** (period `today | yesterday |
this_week | this_month | this_year | custom`; an unknown value falls back to
`this_month`):

- **KPI row** — active students, teaching staff, attendance % today, exams
  published/total, results awaiting approval, period income, period expenses and
  outstanding fees, each linking to the page behind it.
- **Attendance today** — present / absent / late / leave / excused off the
  day's sheets, with a `not taken` badge when nothing has been marked.
- **Financial summary** — income, expenses, net, outstanding fees and payroll
  awaiting approval for the chosen period, plus a door into the reports.
- **Waiting for your signature** — seven counted queues: financial approvals,
  payroll runs, staff leave, student leave, admissions in progress, transfers +
  withdrawals, promotions.
- **Academic oversight** — lesson plans completed/total, active homework,
  sections marked today and open AI risk alerts.
- **Quick actions** — attendance overview, staff & payroll, staff-leave queue,
  exam results, student performance, lesson plans, approvals, financial reports
  and risk alerts, every one filtered by `can(...)`.

Read-only by design: the board reports and never writes. Every number is
tenant-scoped by `current_user.school_id` and comes from the same tables the
teachers, exam desk and money desk write to, and access is **Principal or
School Admin only** (`_require_leadership`) — a Teacher, Student, Accountant or
Examiner login answers **403** even though each of them holds `view_dashboard`
for their own portal.

`test_principal_portal.py` (77 checks) pins the portal down:

- the role holds **exactly** `PRINCIPAL_PERMISSIONS` (54) ∪
  `EXAMINER_READ_PERMISSIONS` (7) = **60** permissions, and none of the
  forbidden ones: no `create/update/delete_lessonplan`, no notice or
  announcement writes, no `create_attendance`, no `create/update/delete_exam`,
  no `manage_result` / `approve_result` / `update_grade`, no user, role or
  school-settings permission, no platform permission;
- every KPI, academic counter and queue count is compared against the database,
  and every `perm` the board quotes — quick actions **and** queues — is one the
  Principal actually holds, so the board never offers a door that returns 403;
- the oversight reads answer 200 **and stay inside the school** (the plans of
  every teacher, the attendance of the school's own sections);
- the writes stay refused 403: posting a lesson plan, a notice, an attendance
  sheet or an exam, listing users or roles, approving a result — while a
  teacher's own writes are untouched.

### Registrar Portal

A **`Registrar` login** (`registrar1` / `registrar123`) gets the 16-item
admission-lifecycle workspace (`registrarNavItems` in `sidebar.tsx`) and its own
8-KPI dashboard. It runs the whole way from *someone called about admission* to
*a student left with a certificate* — and it owns student **identity and
paperwork**, never money: fee collection, fee structure, salaries, users and
school settings are all outside the role's 38 permissions.

Admission itself is a **shared process**: the Registrar, the School Admin and
the Receptionist run the same `/admissions` workflow with the same
permission gates, so the front desk never depends on one login.

| Sidebar item | Backed by |
|---|---|
| Dashboard | `GET /registrar/dashboard` — 8 KPI cards (total students, new admissions this month, pending inquiries, applications awaiting review, documents pending, awaiting class allocation, recently admitted, withdrawn), pending/recent lists, read-only approval-config badge, permission-filtered quick actions |
| Admission Inquiries | `/admission-inquiries` — `GET/POST/PUT /admission-inquiries/` (student, guardian, contact, interested class, previous school, date, source, remarks; statuses New → Contacted → Visit scheduled → Application submitted → Admission approved / Rejected / Converted) + `POST /{id}/convert` which opens a **draft application from the inquiry** instead of re-typing it |
| New Student Admission | `/admissions` (+ `/admissions/new`, `/admissions/[id]`) — 5-step wizard (personal → parent/guardian → academic → documents → review) over `GET/POST/PUT /admissions/`, `POST /{id}/submit|review|approve|reject|enroll`, `GET/POST /{id}/documents`, and `GET /admissions/sections/seats?class_id=` so only **sections with a free seat** are offered |
| Student Records | `/students` + `/students/[id]` — search by admission number / name, profile, edit, documents, admission history, status, print, ID cards, and the **change history** (`GET /registrar/changes?student_id=` — who, when, from → to) |
| Parent & Guardian Management | `/parents` — `GET/POST /registrar/parents` (search by name/phone/CNIC), `POST /{id}/link` (link extra children — siblings share the family), `POST/DELETE /{id}/portal` (activate/deactivate the shared family login) |
| Class & Section Allocation | `/allocations` — `GET /registrar/allocations` (capacity/occupied/free per section + students awaiting a section) and `POST /registrar/allocations/assign` |
| Student Promotion | `/promotions` — `GET /promotions/mapping|preview|history` (read + local editing of the batch) and `POST /registrar/promotion-requests` → `POST /registrar/promotion-requests/{id}/decide`; pending batches appear in a "awaiting approval" panel |
| Student Transfers | `/transfers` — `GET/POST /registrar/transfers` (section / class / school moves with destination, effective date and reason) + `POST /{id}/decide` for the approver |
| Leaving Certificates | `/leaving-certificates` — `GET/POST/PUT /registrar/withdrawals` (leaving date, reason, last class, destination school, **dues clearance**, property return), `POST /{id}/decide`, `POST /{id}/certificate` (LC or TC, minted `CODE-YEAR-LC0001`), `GET /registrar/certificates` + `GET /registrar/certificates/{id}?format=pdf` |
| Student Documents | `/student-documents` — `GET /registrar/documents?status=pending` queue + `PUT /registrar/documents/{id}` (`verified` / `rejected` with a note; every decision lands in the student's change history) |
| Student ID Cards | `/id-cards` — `GET /registrar/id-cards?class_id=&section_id=&q=` — printable cards carrying **both identifiers** (admission number + internal student code), blood group, class/section and session validity |
| Attendance Overview | `/attendance-overview` — `GET /registrar/attendance-overview?month=YYYY-MM` — per-section summary, **read-only** (marking stays with teachers) |
| Admission Fee Status | `/admission-fees` — `GET /registrar/admission-fees` — invoiced/paid/outstanding and clearance per student, **read-only** (no write endpoint exists on this desk) |
| Admission Reports | `/registrar-reports` — `GET /registrar/reports/{report}` for all **10 reports** (new admissions, class list, section strength, gender, age, pending applications, incomplete documents, withdrawn, promotions, parent contacts) with class/section/date/status/q filters, in **JSON, Excel and PDF** |
| Notifications | `/notices` — school announcements, same as every other role |
| My Profile | Profile + change password |

Rules enforced server-side (`test_registrar_portal.py`, **359 checks**):

- **Admission numbers are minted once, per school.** Approval assigns
  `SCHOOL-CODE-YEAR-00001` from an atomic `admission_number_sequences` row with a
  **unique constraint on `(admission_number, school_id)`**, so two schools may
  both hold `...-2026-00001` but one school never repeats itself. Students carry
  **two identifiers**: the human-readable admission number and the internal
  `student_id`.
- **Configurable approval.** With `schools.admission_requires_approval = false`
  (the default) the Registrar approves their own applications; when the school
  switches it on, `POST /admissions/{id}/approve|reject` refuses anyone without
  `manage_admission` — *"This school requires Principal/Admin approval for
  admissions"*. The switch is read at `GET /school-settings/admissions`; only
  `PATCH` with `update_school` can change it, so the Registrar sees the rule but
  cannot rewrite it.
- **Workflow is explicit**: draft → submitted → under review → approved →
  enrolled (or rejected). The student row **only exists after approval** — the
  admission number, the family record and the current-session enrollment are all
  materialised at that moment, and the application's documents are re-pointed to
  the new student.
- **Guardians are reused, never duplicated.** Step 2 searches existing parents
  by phone/name; a shared landline is matched *role-compatibly* so a father and
  mother are never merged into one person. Siblings land in the same `family`
  and share one portal login — the existing family module is reused as-is.
- **Capacity is a hard bound.** Sections are offered with their free-seat count,
  a full section is refused (`409`), and approving an admission re-checks the
  seat so two applications cannot claim the last one.
- **Enrollment history is append-only.** `students` (identity) is separate from
  `student_enrollments` (class/section/session): a move writes a new enrollment
  row and a `StudentTransfer` log entry with `decision_note = "Class/section
  allocation"` — the previous placement is never overwritten.
- **Promotions are submit-only for the Registrar.** The role holds
  `submit_promotion` but not `manage_promotion`, so the batch is sent as a
  `PromotionRequest` and applied **only** when an approver (Principal / School
  Admin) calls decide — approval runs the same confirm transaction, rejection
  changes nothing. Nothing is ever auto-promoted.
- **Withdrawals are submit-only too.** Approval (`approve_studentwithdrawal`)
  refuses while `dues_status = pending` (*"Outstanding dues must be cleared
  (or waived) before approval"*), and on approval the student is set to
  `withdrawn` and their enrollment archived — **academic and financial history
  is kept forever, never deleted**. Certificates (`create_studentcertificate`)
  can only be issued from an `approved` withdrawal, once.
- **Money stays with the Accountant.** Attendance and fee status are readable
  (a registrar needs them to quote a record on a transfer or LC) but there is
  **no endpoint on this desk that writes a financial row**; fee structure,
  collection, payroll and settings permissions are simply not in the role.
- **Reports are tenant-scoped and exportable**: the same 10 reports return JSON
  on screen and the identical rows as `.xlsx` / `.pdf` (fetched through the
  authenticated client, so no file is reachable without a token).
- **Every school-owned record carries `school_id`** and is filtered by it — a
  registrar never sees another school's inquiries, students, parents,
  certificates or transfers.

The **Principal / School Admin** pages pick the same screens up through
`can(...)`: approve/reject buttons appear where the Registrar only sees
"awaiting Principal approval", and granting the role extra permissions (in
`role_permissions`) surfaces the corresponding controls with no code change.

---

### Examination Controller Portal

A **`Examiner` login** (`examiner1` / `examiner123`) gets the 16-item
examination workspace (`examinerNavItems` in `sidebar.tsx`) and its own KPI
dashboard. It owns the **exam calendar and the results chain** end to end —
date sheets, watching marks come in, verifying award sheets, compiling and
approving results, the grading scale and report cards — and nothing else: fees,
salaries, users, roles, school settings, promotions, admissions and other
schools are all outside the role's **34 permissions**.

| Sidebar item | Backed by |
|---|---|
| Dashboard | `GET /examiner/dashboard` — 12 KPI cards (exams, published, awaiting approval, published/draft date sheets, exams with no date sheet, verified vs total award sheets, corrections pending, grading bands), upcoming exams, the awaiting-sign-off queue, recent/pending sheets and permission-filtered quick actions |
| Examinations | `/exams` (+ `/exams/[id]`) — create/edit exams and their paper list; **delete is Admin-only** (`delete_exam` is not in the role), and the direct marks-entry table on `/exams/[id]` is read-only without `create_examresult` (marks arrive through award sheets) |
| Date Sheet | `/date-sheet` — `GET/POST /exam-schedules/`, `PATCH/DELETE /exam-schedules/{id}`, `POST /exam-schedules/publish` — one row per paper (date, start/end time, venue, notes) saved in a **single bulk upsert**; publishing refuses an empty sheet or two papers booked at the same moment (*"Two papers start at the same time …"*), and editing a published row drops it back to draft so students stop seeing it. The **Scheduling rules** panel feeds the constraint solver (`POST /exam-rolls/generate-datesheet`), and every saved sheet is continuously re-checked for clashes, holidays, non-working days and gap violations |
| Roll Numbers | `/roll-numbers` — `GET/POST /exam-rolls/{exam_id}` + `assign`, `PATCH /exam-rolls/roll/{id}` — per-examination roll numbers with an identity snapshot, then `GET /exam-rolls/{exam_id}/slips.pdf` (whole exam), `?section_id=` (one section) or `?student_id=` (one student), `GET /exam-rolls/roll/{id}/slip.pdf` and `GET /exam-rolls/my-slip.pdf` for the student's own |
| Marks Monitoring | `/marks-monitor` — `GET /examiner/marks-monitor` (aggregate: every exam's draft/submitted/verified/correction counts + pipeline stage) and `?exam_id=` for the per-sheet drill-down (teacher, roster, marks progress, complete flag) |
| Award Sheets | `/award-sheets` — the oversight queue over `GET /award-sheets/` with exam/status filters, per-sheet `verify`, per-exam `bulk-verify` and correction accept/reject, linking into the full workbench at `/exams/[id]/award` |
| Result Compilation | `/result-compilation` — `POST /exams/{id}/calculate` over the **verified** sheets → totals, %, grade and position per student, then `GET /exams/{id}/results` to read them back. Compiling never publishes |
| Result Approval | `/result-approval` — `POST /examiner/exams/{id}/approve` stamps `exams.approved_by` / `approved_at`, then the shared `POST /exams/{id}/finalize` publishes. Approving refuses when nothing is calculated (*"Calculate the results before approving them"*) or when results are already published |
| Grading Policies | `/grading-policies` — `GET/POST/PATCH/DELETE /grades/` — the per-school percentage bands every report card is graded against (bands are school-scoped) |
| Final Results | `/final-results` — the shared class-level compilation (`POST /final-results/calculate`) the Admin uses |
| Report Cards | `/report-cards` — `GET /examiner/report-card?exam_id=&student_id=&format=json\|pdf\|excel` — school/exam/student header, per-subject marks, totals, grade, position, pass status and who approved it; Excel/PDF come back through the authenticated client as a blob |
| Exam Reports | `/reports` — the existing report suite, permission `view_report` |
| Notices / My Profile | School announcements + profile / change password |

Rules enforced server-side (`test_examiner_portal.py`, **179 checks**):

- **The role is exactly 34 permissions** (`EXAMINER_PERMISSIONS` in
  `app/main.py`): exam CRUD without delete/publish, date-sheet view/create/
  update, award-sheet view/create/review, `manage_result` + `approve_result`,
  final-result view/manage, grade view/create/update/delete, `view_reportcard`,
  `view_report`, the paper generator (`view/create/update_question`,
  `view/create/update_paper`) and the context permissions (student, class,
  section, subject, academic year, QR, dashboard, notice, notification). The
  forbidden set
  (`delete_exam`, `publish_exam`, `create_student`, `create_parent`,
  `view_feeinvoice`, `create_feepayment`, `view_employeesalary`, `create_user`,
  `view_role`, `update_school`, `manage_promotion`, admission approvals …) is
  asserted to be absent, and each of those endpoints is called as the Examiner
  to prove it answers **403**.
- **Award-sheet oversight is shared with the Admin.** `_oversees_all_sheets`
  (superuser or role `Admin` / `Examiner`) is what lets this desk verify,
  decide corrections and read every section's sheet; a plain **teacher is still
  refused** with *"Only the school admin or the examination controller can
  perform this action"*, and still only lists the sheets assigned to them.
- **The chain runs end to end from this login**: generate → enter marks →
  submit → verify (bulk) → `calculate` → `approve` → `finalize` → read the
  published result as the student, then print the report card as JSON, Excel
  and PDF.
- **Dashboard KPIs are compared against the database** (exams, published,
  award sheets by status, grading bands, date-sheet counts) rather than
  trusted, and the awaiting-approval count re-queried after publication.
- **Date sheets are school-owned and clash-checked**: rows carry `school_id`,
  a subject may appear **once per exam** (`uq_exam_schedule_subject`), foreign
  subjects are refused, students only read **published** rows **of their own
  class** (`GET /exam-schedules/student`), and a school-3 exam id is a 404 from
  every examiner endpoint (schedule save, monitor, approval, report card) and
  never appears in the pipeline.
- **The Principal gets the read-only half** (`EXAMINER_READ_PERMISSIONS`:
  view exams, award sheets, date sheets, grades, final results, report cards,
  reports — 49 permissions in total now) while `approve_result` and
  `update_grade` are asserted to be absent.
- **Everything created is removed**: exams, subjects, results, award sheets
  (and their marks), schedules, extra grade bands and the school-3 probe rows
  are deleted against id floors, the seven original grade bands are restored
  row by row, and the baseline (students 25, permissions 298, `exam_schedules`
  0, Examiner 34) is re-checked at the end.

---

### Examination preparation: date sheet generation, roll numbers & slips

Three tables were added for this workflow (`app/models/exam_roll.py`), all
created automatically by `Base.metadata.create_all` on boot:

| Table | Holds |
|---|---|
| `exam_datesheet_rules` | One row per exam: permitted weekdays, daily sessions, papers per day, the gap between papers, the difficult subjects and their longer gap, blackout dates, whether to skip holidays, and the venue stamped on every paper |
| `school_holidays` | Named closures, school-wide, unique per date (`uq_school_holiday_date`) |
| `exam_roll_numbers` | One row per student **per exam**: the issued `roll_number` plus a snapshot of `student_name`, `father_name`, `admission_number`, `class_name`, `section_name` and `photo` taken at registration time |

**The generator is a solver, not a prompt** (`app/services/date_sheet.py`).
It takes the paper list and the stored rules and does a depth-first search over
`(date, session)` slots in chronological order, backtracking when a later paper
is squeezed out, under a node cap so a pathological rule set returns an error
instead of hanging. The constraints it enforces:

- **exam days only** — weekdays from the rules, with `school_holidays` and the
  exam's blackout dates removed;
- **one paper per slot** — two papers can never share a `(date, start_time)`,
  which is what the publish gate also refuses by hand;
- **`papers_per_day`** — the daily cap, bounded by the number of sessions;
- **`gap_days`** between papers on different dates;
- **`hard_gap_days`** when *both* neighbouring papers are in
  `hard_subject_ids`, so two difficult subjects are never back to back;
- **inside the exam's own window** (`start_date` … `end_date`).

Anything unsatisfiable raises `ScheduleError` with a message that names the
fix — *"6 paper(s) need at least 6 exam day(s) … offers only 5 permitted day(s)
… Widen the exam window, allow more weekdays, add a session, or reduce the
gap"* — returned as **400**, never a silent partial sheet. Generation writes
**draft** rows and upserts by subject, so notes the controller typed by hand
survive a regeneration while every row drops back to `draft` and has to be
published again.

**Manual edits are warned about, not blocked** (`GET /exam-rolls/conflicts`).
`severity: "error"` means the publish gate will refuse it (two papers at the
same moment); `severity: "warning"` means legal but worth a look — a paper on a
holiday, on a non-working weekday, two papers closer together than the rules
allow, or more papers on one day than `papers_per_day`. Warnings rather than
refusals on purpose: the generator already avoids all of them, so reaching one
means the controller moved it deliberately, and a school that really does sit
a paper on a declared holiday should be able to.

**Roll numbers are issued per examination (Option B).** `students.roll_number`
stays the permanent section roll used by attendance and award sheets, and the
number printed on a slip belongs to that exam alone — a monthly test and the
annual exam can each number from 001. With `preserve: true` (the default) an
already-issued roll is never moved by a regeneration; a student admitted after
the slips went out gets the next free number. `preserve: false` is an explicit
fresh allocation. Uniqueness is enforced in the database
(`uq_exam_roll_number`, `uq_exam_roll_student`) and again on a manual edit.
Numbering is `class_code` (`CLS06` → `06001`), a `custom` prefix, or a plain
sequence, with a configurable start and padding.

**Slips** (`app/services/roll_slip_pdf.py`, ReportLab A4) carry the school name
and address, a photo frame (the student's picture when one is on file, space to
affix one otherwise), name / father / class-section / admission number, the roll
number set large, the **published** date sheet as a date–day–subject–time
table, five hall instructions, a QR that reuses the existing student QR
(`qr_url_for`), and the Examination Controller + Principal signature lines. A
controller printing before publication sees the draft dates; a student fetching
their own only ever gets published rows. `GET /exam-rolls/my-slip.pdf` is
reachable with `view_ownstudent`, so `/my-date-sheet` gives students and parents
both the published papers and their own slip.

**Unpaid fees never block a slip unless the campus opts in**
(`schools.exam_slip_withhold_unpaid`, default `FALSE`, wired through
`GET/PATCH /school-settings/exam-slips` and the **Settings → Roll Slips &
Unpaid Fees** switch). On the default a defaulter is served exactly like
anyone else. Switched on, only a slip aimed at *one* student is withheld -
their own `my-slip.pdf`, a `slips.pdf?student_id=` run, or
`roll/{id}/slip.pdf` - and it comes back **403** with the balance named
(*"Fees outstanding: 48,000.00. This campus withholds roll slips until the
balance is cleared …"*). The controller's whole-exam and section print runs
are deliberately never gated, so the switch cannot stop a school printing the
hall's slips, and clearing the balance releases the next fetch immediately -
nothing about it is cached.

Permissions reuse `view/create/update_datesheet` — roll numbers and slips are
steps 4 and 5 of the same preparation workflow — so no codename was added and
the Examiner's exact permission set assertion is untouched. The useful
consequence: the Principal's read-only `view_datesheet` means they can download
slips but cannot regenerate them.

Verified by `test_exam_prep.py` (**68 checks**, floor-based cleanup): rules
round-trip, the infeasible window failing with an actionable message, a
generated sheet landing inside the window with no Sunday paper and no shared
slot, holiday avoidance, conflict reporting after a hand-edit, roll stability
across a regeneration, duplicate-roll refusal, single/bulk/student slip PDFs,
the fee gate defaulting to off, withholding and releasing a student's slip
while the print runs keep working, and 403/404 for students and other schools.

---

### Receptionist Portal

A **`Receptionist` login** (`reception1` / `reception123`) gets the 10-item
front-desk workspace (`receptionistNavItems` in `sidebar.tsx`) and its own
9-KPI dashboard. It runs everything that happens *at the door*: who walked in,
what was said on the phone, what was promised for the days ahead, what current
parents ask about, and the first contact of every admission lead — and nothing
else. Money, users, roles, school settings, promotions, exams and admission
approvals are all outside the role's **28 permissions**.

Four tables were added for this desk (`app/models/reception.py`): `visitor_logs`,
`phone_calls`, `appointments` and `parent_inquiries` — all school-owned like
everything else here.

| Sidebar item | Backed by |
|---|---|
| Dashboard | `GET /reception/dashboard` — 9 KPI cards (visitors today / on site, calls today split incoming vs outgoing, appointments today / pending, open parent inquiries, open admission inquiries), recent visitors and calls, upcoming appointments, both open-inquiry queues and the six quick actions |
| Front Desk (Visitors) | `/front-desk` — `GET/POST /reception/visitors`, `PATCH /reception/visitors/{id}` — check a visitor in with purpose, who they came to see and an optional student link, search/filter (on site / left), stamp the check-out (or re-open it) |
| Phone Calls | `/phone-calls` — `GET/POST /reception/calls`, `PATCH /reception/calls/{id}` — incoming/outgoing, caller, number, topic, duration, notes, optionally pinned to a student or an admission inquiry; direction and text filters |
| Appointments | `/appointments` — `GET/POST /reception/appointments`, `PATCH /reception/appointments/{id}` — book title/person/date/time, then walk each booking through scheduled → completed / cancelled / no-show (and back with *Rebook*) |
| Admission Inquiries | `/admission-inquiries` — the shared front door with the Registrar: record and update leads, `POST /{id}/convert` opens a draft application, then `submit`/`review` it — while `approve`/`reject`/`enroll` stay **403** |
| Parent Inquiries | `/parent-inquiries` — `GET/POST /reception/parent-inquiries`, `PATCH /reception/parent-inquiries/{id}` — a question from a CURRENT family (subject, channel: phone/walk-in/email/whatsapp/other, optional student + parent links) tracked open → follow-up → resolved with the answer given |
| Student Search | `/student-search` — `GET /reception/students` — the desk's compact lookup (debounced): name, admission number, father's name or phone match → class/section, roll and both parents' phone numbers; read-only |
| Notices / Announcements | The shared communication pages, **read-only**: `view_notice` / `view_announcement` only, so `POST /notices/` and `POST /announcements/` answer **403** |
| My Profile | Profile / change password |

Rules enforced server-side (`test_receptionist_portal.py`, **150 checks**):

- **The role is exactly 28 permissions** (`RECEPTIONIST_PERMISSIONS` in
  `app/main.py`): view/create/update for the four front-desk tables (12), the
  shared admission front door (`view/create/update_admissioninquiry`,
  `view/create/update_admission`, `view/create_studentdocument`), the lookups
  (`view_student`, `view_parent`, `view_class`, `view_section`) and context
  (`view_dashboard`, `view_notification`, `view_notice`, `view_announcement`).
  The forbidden set (`approve_admission`, `create_student`, `create_parent`,
  `create_notice`, `view_feeinvoice`, `create_feepayment`, `view_employeesalary`,
  `create_user`, `view_role`, `update_school`, `manage_promotion`,
  `create_exam` …) is asserted absent, and each is called as the Receptionist to
  prove it answers **403** — including `POST /admissions/{id}/approve`.
- **Dashboard KPIs are compared against the database** (today's visitors,
  who is still inside, today's calls by direction, pending appointments, both
  open-inquiry queues) rather than trusted, and re-counted after each write.
- **Validation answers 400 with the allowed values** in the message:
  `direction must be one of incoming, outgoing`,
  `status must be one of scheduled, completed, cancelled, no_show`,
  `status must be one of open, follow_up, resolved`,
  `channel must be one of phone, walk_in, email, whatsapp, other`.
- **Links are checked, not trusted**: a student/parent/admission-inquiry id
  that does not exist **in this school** is a 404 (`Student not found`,
  `Parent not found`, `Admission inquiry not found`), and a required
  `purpose` / `phone` / `subject` / `appointment_date` is a 422.
- **The admission front door is shared but stops short**: record → contacted →
  convert (twice → **409**) → `submit` → `review` all work from this login,
  while approve/reject/enroll answer **403** — the Registrar/Admin keep the
  decision.
- **Tenant isolation**: school-3 probe rows in all four tables (plus a lead and
  a student) are invisible in every list and dashboard, and patching one by id
  is a **404**; the school-3 probe student never appears in the lookup.
- **The Admin inherits the desk** (granted the same set, 288 permissions now)
  while the **Principal does not** get the front-desk writes, and a deactivated
  `reception1` cannot log in (**403**).
- **Everything created is removed** against id floors, the school-3 probe rows
  are cleaned by name, and the baseline (students 25, users 65, permissions
  290, roles 11, Receptionist 28) is re-checked at the end.

---

### Transport Manager Portal

A **`Transport Manager` login** (`transport1` / `transport123`) gets the 8-item
fleet workspace (`transportManagerNavItems` in `sidebar.tsx`) and its own
9-KPI dashboard. It runs everything that keeps the buses moving: routes and
their stops, the vehicles, the drivers who carry them, which student rides
which bus, the upkeep booked against each vehicle, the daily bus sheet, and
the monthly transport-fee schedule that follows from all of that — and nothing
else. Fee collection, salaries, users, roles, school settings, promotions,
approvals and exams are all outside the role's **15 permissions**.

Three tables were added for this desk (`app/models/transport.py`):
`transport_drivers`, `transport_maintenance` and `transport_attendance` —
alongside the shared fleet tables (`transport_routes`, `transport_stops`,
`transport_vehicles`, `student_transport_assignments`) the whole school
already used.

| Sidebar item | Backed by |
|---|---|
| Dashboard | `GET /transport/dashboard` — 9 KPI cards (routes, stops, vehicles, active drivers, active assignments, students riding, open maintenance, maintenance due, marked today), the monthly transport-fee total, the vehicle load, the due-maintenance queue, recent assignments and the six quick actions |
| Fleet (Routes & Vehicles) | `/transport` — the existing three-tab page: routes + their stops (fee per stop), vehicles with seat capacity and driver contact, and student assignments (route/stop/vehicle, route vs custom fee, start/end, end early or delete) |
| Drivers | `/transport/drivers` — `GET/POST /transport/drivers`, `PATCH/DELETE /transport/drivers/{id}` — name, phone, license + expiry, experience, status (active / on leave / inactive) and an optional vehicle link; linking a driver mirrors the contact onto the vehicle row |
| Maintenance | `/transport/maintenance` — `GET/POST /transport/maintenance`, `PATCH /transport/maintenance/{id}` — book service / repair / insurance / fitness … against a vehicle with cost, vendor, status (scheduled → in progress → completed) and a next-due date; records are kept, never deleted |
| Bus Attendance | `/transport/attendance` — `GET /transport/attendance/roster?date=`, `POST /transport/attendance`, `PATCH /transport/attendance/{id}` — the day's riders with their existing mark merged in; present/absent toggles and one bulk save that upserts per student (re-saving corrects, never duplicates) |
| Transport Fees | `/transport/fees` — `GET /transport/fee-assignments` — who rides, what they pay (custom override > stop charge > route standard) and whether the scheduled `Transport Fee` line in each challan agrees; read-only, collection stays with the Accountant |
| Notices | The shared communication page, **read-only**: `view_notice` only, so `POST /notices/` answers **403** |
| My Profile | Profile / change password |

Rules enforced server-side (`test_transport_manager_portal.py`, **216 checks**):

- **The role is exactly 15 permissions** (`TRANSPORT_MANAGER_PERMISSIONS` in
  `app/main.py`): the shared transport module (`view/create/update/delete_transport`),
  maintenance (`view/create/update_maintenance`), the bus sheet
  (`view/create/update_transportattendance`) and context (`view_student`,
  `view_dashboard`, `view_notification`, `view_notice`, `view_announcement`).
  The forbidden set (`view_feeinvoice`, `create_feepayment`, `view_finance`,
  `view_employeesalary`, `create_user`, `view_role`, `update_school`,
  `manage_promotion`, `create_exam`, `create_notice`, `create_grade`,
  `approve_admission`, `create_student` …) is asserted absent, and 19
  endpoints are called as the Transport Manager to prove each answers **403**.
- **Dashboard KPIs are compared against the database** (all nine, SQL-side)
  rather than trusted, plus the monthly fee total, the vehicle load, the
  due-maintenance queue and the recent-assignment list re-checked after the
  day's writes.
- **Seats are enforced with 409**: a vehicle counts its active,
  effective-today assignments against `capacity`, so the third rider on a
  2-seat bus gets `Vehicle TM-BUS-01 is at capacity (2 seats)` — re-saving an
  existing assignment does not trip its own check, and a route with riders
  cannot be deleted (`Cannot delete: students are assigned to this route…`).
- **The fee line follows the assignment**: every create/update re-syncs the
  student's scheduled `Transport Fee` at the effective fee (custom > stop >
  route); raising the route price reprices route-fee riders only, a stop
  charge survives it, deleting the stop falls riders back to the route fee, a
  custom override wins over both, and deleting an assignment deactivates the
  line — issued challans are never rewritten.
- **Validation answers 400 with the allowed values** in the message:
  `status must be one of active, on_leave, inactive`,
  `maintenance_type must be one of service, oil_change, tyres, repair, insurance, fitness, other`,
  `status must be one of scheduled, in_progress, completed`,
  `status must be one of present, absent`.
- **The bus sheet upserts**: one `(student, date)` mark per row — re-saving
  flips the status instead of duplicating, the roster merges existing marks
  back in, the denormalized route/vehicle come from the assignment, and an
  unknown student is a 404.
- **Tenant isolation**: school-3 probe rows in all six fleet tables (plus a
  student) are invisible in every list and dashboard, patching or deleting one
  by id is a **404** with the exact `… not found` message, and another
  school's student / vehicle / route is refused on create.
- **The Admin inherits the fleet** (granted the same set, 288 permissions
  now) while the **Principal gets none of the 10 fleet permissions**, and a
  deactivated `transport1` cannot log in (**403**).
- **Everything created is removed** against id floors (plus a name-based
  sweep for crashed runs), the school-3 probe rows are cleaned by name, and
  the baseline (students 25, users 65, permissions 290, roles 11,
  Transport Manager 15, `fee_invoices` 153, `student_fee_assignments` 120) is
  re-checked at the end.

---

### Librarian Portal

A **`Librarian` login** (`librarian1` / `librarian123`) gets the 8-item
workspace (`librarianNavItems` in `sidebar.tsx`) and its own 8-KPI dashboard.
It runs the whole reading room: the book catalog and the categories it files
under, the live copy inventory, issuing and taking returns at the desk, the
overdue list, the fine book, and every student's and staff member's borrowing
history — and nothing else. Fee collection, salaries, users, roles, school
settings, promotions, approvals and exams are all outside the role's
**20 permissions**.

Four tables were added for this desk (`app/models/library.py`):
`book_categories`, `books` (with `copies_total` / `copies_available` as live
inventory), `book_issues` (a loan is a row — student **XOR** staff, never
deleted) and `book_fines` (pending / paid / waived, never deleted). Loans and
fines have **no delete endpoints at all** (`DELETE` answers **405**), so the
history only ever grows.

| Sidebar item | Backed by |
|---|---|
| Dashboard | `GET /library/dashboard` — 8 KPI cards (books, categories, copies on shelf, copies out, on loan now, overdue, returned, fines pending), the pending-fine total, the overdue queue, recent loans and the six quick actions |
| Book Catalog | `/library` — `GET/POST /library/books`, `PATCH/DELETE /library/books/{id}` (search by title/author/ISBN, filter by category or free copies only, shelf location and copy count) plus `GET/POST /library/categories`, `PATCH/DELETE /library/categories/{id}` with each category's book count |
| Issue & Returns | `/library/issue` — `GET/POST /library/issues`, `PATCH /library/issues/{id}` — issue a book to a student **or** a staff member (only free copies are offered, default due date +14 days), stamp a return, reschedule the due date, and open a borrower's history from any row |
| Overdue Books | `/library/overdue` — `GET /library/overdue` — worst offender first with days late and the fine it will cost; taking the return here stamps today and raises the fine automatically |
| Fines | `/library/fines` — `GET/POST /library/fines`, `PATCH /library/fines/{id}` — filter by pending/paid/waived, record a manual fine (damage, loss), mark it paid or waive it; settled fines are kept, never deleted |
| Notices | The shared communication page, **read-only**: `view_notice` only, so `POST /notices/` answers **403** |
| Announcements | The shared announcements page, **read-only** — `POST /announcements/` answers **403** |
| My Profile | Profile / change password |

Rules enforced server-side (`test_librarian_portal.py`, **209 checks**):

- **The role is exactly 20 permissions** (`LIBRARIAN_PERMISSIONS` in
  `app/main.py`): the catalog (`view/create/update/delete_book`,
  `view/create/update/delete_bookcategory`), lending
  (`view/create/update_bookissue`), fines
  (`view/create/update_bookfine`) and context (`view_student`, `view_teacher`,
  `view_dashboard`, `view_notification`, `view_notice`, `view_announcement`).
  The forbidden set (`view_feeinvoice`, `create_feepayment`, `view_finance`,
  `create_user`, `view_role`, `update_school`, `manage_promotion`,
  `create_exam`, `create_notice`, `create_grade`, `approve_admission`,
  `create_student` …) is asserted absent, and 20 endpoints are called as the
  Librarian to prove each answers **403**.
- **Dashboard KPIs are compared against the database** (all eight, SQL-side)
  rather than trusted — twice, at the baseline and after the day's writes —
  plus the pending-fine total, the overdue queue and the recent-loan list.
- **The copy inventory is an invariant**: issuing takes a copy off the shelf,
  returning puts it back, and the shelf count can never drop below the copies
  already on loan (`Cannot lower the shelf count: 2 copies are on loan`) —
  raising or lowering `copies_total` keeps `available = total - out`. A
  no-copies issue answers **409**
  (`No copies available: all 2 of 'LIB Test Atlas' are on loan`), and a
  category with books cannot be deleted
  (`Cannot delete: books are filed under this category. Move them first.`).
- **One loan per borrower per book**: a second issue of the same book to the
  same borrower is a **409**, sending both a student and a staff member (or
  neither) is a **400**
  (`Choose exactly one borrower: a student or a staff member`), and
  `due_date must be on or after issue_date`.
- **Returns keep the record**: a late return raises the fine automatically
  (6 days × 10 = **60.0**, `Overdue: 6 day(s) late`), on-time returns raise
  nothing, a second return is a **409** (`This loan is already returned`) and
  a returned loan cannot be rescheduled. Loans and fines answer **405** on
  `DELETE` — history is never destroyed.
- **Fines validate their status**: `status must be one of pending, paid,
  waived` on create and on the list filter, both **400**, and an unknown loan
  or fine is a **404**.
- **Delete guards**: a book with borrowing history cannot be deleted
  (`Cannot delete: this book has borrowing history.`), while an untouched
  book and an empty category go cleanly.
- **Borrowing history** reads any student's or staff member's full loan list
  (open and returned), with **404**s for unknown borrowers and a **400** for a
  bad borrower type.
- **Tenant isolation**: school-3 probe rows in all four library tables (plus a
  student) are invisible in every list and dashboard, patching or deleting one
  by id is a **404** with the exact `… not found` message, and another
  school's student / category is refused on create.
- **The Admin inherits the desk** (granted the same set, 288 permissions now)
  while the **Principal gets none of the 14 library permissions** (only the 5
  shared context ones), and a deactivated `librarian1` cannot log in
  (**403**).
- **Everything created is removed** against id floors (plus a name-based
  sweep for crashed runs), the school-3 probe rows are cleaned by name, and
  the baseline (students 25, users 65, permissions 290, roles 11, Librarian
  20, `fee_invoices` 153, `student_fee_assignments` 120, `fee_heads` 6) is
  re-checked at the end.

---

### Platform Super Admin Portal

The **`superadmin` login** (`superadmin` / `SuperAdmin@123`) — the account with
**no school attached** — gets the 10-item `platformNavItems` workspace and its
own platform dashboard: the whole SaaS business (tenants, MRR, overdue money,
open tickets) instead of any one school's academic numbers. This layer sits
*above* RBAC: it adds **no permission codenames and no roles**, so the
baselines stay **permissions 298 / roles 11**, and every `/platform/*` endpoint
is gated structurally by `platform_admin` (`is_superuser AND school_id IS
NULL`). A school-scoped superuser — `admin`, who *is* a superuser — gets **403**
`Only the platform superadmin can manage the platform` on all of them.

Five tables were added for this layer (`app/models/platform.py`):
`subscription_plans` (the seeded price list), `subscriptions` (one row per
school, unique), `platform_invoices` (one per subscription per month, unique),
`platform_payments` and `support_tickets`. Money history is **never deleted** —
invoices and payments have **no `DELETE` route at all** (405/404), an invoice is
settled by a payment or waived, and a subscription with invoices must be
*cancelled* rather than removed.

| Sidebar item | Backed by |
|---|---|
| Dashboard | `GET /platform/dashboard` — KPI cards (tenants, active, MRR, overdue, unpaid, paid this month, open tickets, platform users), the money-owed card, the per-school stats table and the six quick actions |
| Tenants (Schools) | `/schools` — the existing school cards + admin controls, now with a **Suspend / Activate** button per school: suspension flips `schools.is_active`, which refuses login **and** kills that school's already-issued tokens on their next request (`Your school is suspended — contact the platform`) |
| Subscribed Schools | `/platform/schools` — `GET /platform/schools`: every school with its **active-student headcount** (`enrollment_status = 'active'`, the definition the student lists use) and its **date of subscription**, plus plan/status/fee and summary totals. Built from `schools` rather than `subscriptions`, so a tenant nobody has signed up still appears with a null date instead of vanishing. `?status=` takes `subscribed` or a real status, `?q=` matches name/code with LIKE metacharacters escaped by hand, so a search for `100%` cannot widen into a wildcard match |
| Plans & Subscriptions | `/platform/subscriptions` — `GET/POST/PATCH/DELETE /platform/plans` (duplicate code 400, in-use 409) and `GET/POST/PATCH/DELETE /platform/subscriptions` (one per school **409**, fee defaults to the plan's price, moving plans re-prices, cancel stamps `end_date`, invoiced delete 409 `Cancel it instead`) |
| Billing (Invoices) | `/platform/billing` — `POST /platform/invoices/generate` for any month (idempotent: re-running reports `created 0, skipped N`), `GET /platform/invoices` (filters: status/school/month, `overdue` **computed from the due date** on read), `PATCH /platform/invoices/{id}` (waive/reinstate; `overdue` can never be PATCHed) |
| Payments | `/platform/payments` — `GET/POST /platform/payments` (one accepted payment settles its invoice; overpay 400, waived/already-paid 409, bad method 400); no delete, the ledger only grows |
| Platform Users | `/platform/users` — the **school-less** accounts only (`POST/PATCH/DELETE /platform/users/{id}`, `POST …/password`): duplicate username/email 400, the last platform superadmin cannot be demoted, deactivated or deleted (`Cannot demote: last platform superadmin` / `Cannot deactivate: last platform superadmin` / `Cannot delete yourself`) |
| Portals | `/portals` — the portal directory: which login gets which workspace, with each portal's roles, permission count and user counts |
| Support Tickets | `/platform/support` — `GET/POST/PATCH/DELETE /platform/tickets` (status/priority/school filters, invalid values 400; resolving stamps `resolved_at`, reopening clears it; tickets — unlike money — may be deleted) |
| My Profile | Profile / change password |

Rules enforced server-side (`test_superadmin_portal.py`, **184 checks**):

- **The gate is structural**: a school-scoped superuser, a receptionist, a
  student and school 3's admin are each refused with the exact platform string
  on **all 12 probed routes** (the probes use unknown ids and the suite's own
  markers, so even a broken gate would leave no residue).
- **The roster tells the truth**: `GET /platform/schools` is compared
  field-by-field against SQL — `active_students` equals
  `count(*) … WHERE enrollment_status = 'active'` per school and `start_date`
  equals `subscriptions.start_date` — at seed state (both schools listed, no
  subscription dates, 25 active students) *and* while the suite's own
  subscriptions are live, so a school with no plan shows `null` rather than
  disappearing.
- **The price list behaves**: 3 seeded plans (`BASIC`/`STANDARD`/`ENTERPRISE`),
  code uppercased on create, duplicate code **400** `Plan code already exists`,
  an in-use plan refuses delete **409**, an unused one deletes and re-seeds.
- **One deal per school**: a second subscription is **409**, the fee defaults
  to the plan's price and to *today* as the start date, moving plans re-prices
  in both directions, `status must be one of trial, active, past_due,
  cancelled` answers **400** on create, patch and list filter.
- **Billing is idempotent and computed**: the bulk generator bills every live
  subscription with `due_date = month end`, re-running (even with a mid-month
  day) creates **0** and skips the rest, back-dated months read as `overdue`
  while current-month invoices stay `pending`, and `PATCH status=overdue`
  answers **400** because overdue is derived from the due date, never stored.
- **Money is never destroyed**: `DELETE` on an invoice is **405**, on a payment
  **404/405**; one payment settles its invoice (a second is **409**), overpaying
  is **400** `cannot exceed the invoice amount`, paying a waived invoice is
  **409**, and an invoiced subscription refuses delete **409** `Cancel it
  instead` while cancelling stamps `end_date`.
- **The platform cannot lock itself out**: demoting or deactivating the last
  platform superadmin answers **400** with the exact guard strings, deleting
  yourself answers **400** `Cannot delete yourself`, while a second superadmin
  may be created, promoted and removed freely.
- **Suspension is a true kill switch**: suspending school 1 blocks its login,
  its refresh **and** its existing tokens — each **403** with `Your school is
  suspended — contact the platform` — a school-scoped superuser's token dies
  too, the platform superadmin stays logged in throughout, and activating
  restores everything (double-suspend/double-activate are **400**).
- **Dashboard KPIs are compared against SQL** field-by-field while the suite's
  data is live (all twelve KPIs plus the per-school rows), then re-checked
  after cleanup: no money, no tickets, both tenants active, every school row
  back to `plan_name: null`.
- **Everything created is removed** against id floors plus a marker-scoped
  sweep (`SUITE` notes/code/subject, `suite.*` usernames) for crashed runs, and
  the baseline (students 25, users 65, permissions 290, roles 11, Admin 288,
  `fee_invoices` 153, `student_fee_assignments` 120, `fee_heads` 6, the 3
  seeded plans) is re-checked at the end.

---

## API Documentation

Once the backend is running, visit:

- **Swagger UI**: `http://localhost:8000/docs`
- **ReDoc**: `http://localhost:8000/redoc`

All endpoints are under `/api/v1` and require a Bearer token (except `/auth/login` and `/auth/refresh`).

---

## Role-Based Access Control

| Role        | Capabilities                                                       |
|-------------|--------------------------------------------------------------------|
| Platform Super Admin | The [platform super admin portal](#platform-super-admin-portal): the tenant list with **suspend / activate** (a suspended school's logins and existing tokens die immediately), the subscription price list, one subscription per school, bulk idempotent monthly invoices with computed overdue, the payment ledger, the platform's own school-less staff accounts and the support desk — **no** new permission codenames, granted structurally by `is_superuser AND school_id IS NULL`, so a school-scoped superuser gets 403 on every `/platform/*` route and the 290-permission baseline never moves |
| Super Admin | Full access to all modules across all schools (the school-scoped school admin sees every module of *their own* school, never the platform layer)                      |
| Admin       | Manage students, teachers, classes, exams, fees, attendance, promotions, reports — and type / upload / update / delete the school-wide notifications |
| Teacher     | The [teacher portal](#teacher-portal): own dashboard, own timetable, assigned classes and students, mark attendance for assigned sections, lesson plans, homework, enter/submit exam marks, performance watchlist, class announcements, own leave and own salary — **no** staff management, school settings, fees, accounts, other teachers' HR, platform admin, or the school-wide dashboard |
| Accountant  | The [accountant portal](#accountant-portal) (50 permissions): collect fees, record other income and expenses, run payroll, cash/bank books, the double-entry ledger, fee defaulters & recovery, submit approval requests, the 10 financial reports, vouchers and receipts — **no** academic writes, user/role management, platform administration, financial deletes, or approving their own requests |
| Principal   | The [principal portal](#principal-portal) (60 permissions): the school-wide board (performance, attendance, results, money, signature queues), the people (students, teachers, staff & payroll), the teaching operation read-only (attendance, lesson plans, homework, exams, final results, report cards, risk alerts) and every decision that belongs to the chair — approves/rejects **financial approvals, payroll, staff leave, admissions, transfers, withdrawals and promotion batches**, plus the read-only [examination controller](#examination-controller-portal) view (exams, date sheets, award sheets, grades, final results, report cards) — **no** academic writes, **no** fee collection, **no** settings changes of their own, **no** users/roles or platform admin, and **no** `approve_result` / `update_grade` |
| Registrar   | The [registrar portal](#registrar-portal) (38 permissions): admission inquiries, the 5-step admission workflow, student records and their change history, parents/guardians and family logins, class & section allocation within capacity, document verification, ID cards, read-only attendance/fee status, transfer & withdrawal requests (**submit-only**), leaving certificates after authorization, and the 10 admission reports — **no** fee collection or fee structure, salaries, teacher records, school settings, user management, promotions/approvals of their own, or other schools' data |
| Examiner    | The [examination controller portal](#examination-controller-portal) (28 permissions): create/edit exams, draft & publish date sheets, monitor marks entry, generate/verify award sheets across sections, compile results, **approve** results, manage the grading scale, print report cards and exam reports — **no** exam/result deletes, `publish_exam`, fee or salary data, users/roles, school settings, promotions, admissions, or other schools' data |
| Receptionist | The [receptionist portal](#receptionist-portal) (28 permissions): the visitor/gate log, phone-call log, appointment book and parent inquiries, the shared admission-inquiry front door (record/update/convert/submit drafts), student & parent lookup for the phone, and read-only notices/announcements/notifications — **no** admission approvals, student/parent creation, fee or salary data, users/roles, school settings, promotions, exams, or other schools' data |
| Transport Manager | The [transport manager portal](#transport-manager-portal) (15 permissions): routes & stops, vehicles, drivers, student allocations with seat capacity, vehicle maintenance records, the daily bus attendance sheet, the transport-fee schedule, and read-only notices/notifications — **no** fee collection, salary data, users/roles, school settings, promotions, approval workflows, exams, or other schools' data |
| Librarian | The [librarian portal](#librarian-portal) (20 permissions): the book catalog and its categories, copy inventory, issuing & returns, the overdue list, the fine book, student/staff borrowing history, and read-only notices/announcements/notifications — **no** fee collection, salary data, users/roles, school settings, promotions, approvals, exams, or other schools' data |
| Student     | Own profile, own homework, own leave, own attendance, own results, own timetable, own fees, and read-only school notifications — nothing else |
| Parent      | The family portal: profile + their children, read-only school notifications, children's homework, apply/cancel leave for a child, children's attendance, results, timetable and fees — nothing outside their own children |

The sidebar navigation adapts based on the logged-in user's role.

### Multi-Role Accounts (Staff Accounts)

One login can hold **several** portal roles — the *Staff Accounts* module in
the sidebar (`/staff`, requires `view_user`) is where the School Admin wires
that up:

- **One login, union of permissions.** A person granted *Teacher* +
  *Accountant* passes every check either role passes (verified live: a plain
  teacher gets 403 on `/fee-invoices/`, 200 once the Accountant role is
  added, 403 again after it is revoked — same token, no re-login). Role-name
  gates (e.g. the Principal board) read the full assigned set too.
- **The active role still picks the dashboard.** `users.role_id` decides
  which portal opens after login; every other assigned role only widens what
  that portal may reach. The header shows a **switch-portal** menu when a
  login holds more than one role (`POST /api/v1/auth/switch-role`, which can
  only activate a role you already hold — it never grants anything), and the
  **sidebar merges the menus of all held roles** (active role's links first,
  then the other roles' links, deduped by page), so a second portal is
  reachable without switching first.
- **Credential maintenance.** The same pane resets a staff login's ID and
  password and deactivates/activates it (`PATCH /users/{id}` with `username`,
  `password` or `is_active`). Guards: password ≥ 6 chars, ID unique across
  all schools (`400 ID 'x' is already taken`), no self-deactivation, and
  admin logins are refused (`403`).
- **Assign / revoke / edit.** `POST /users/{id}/roles` (grant one),
  `DELETE /users/{id}/roles/{role_id}` (revoke one), `PUT /users/{id}/roles`
  (set the exact list — the edit form). All three require `update_user`, are
  school-scoped, refuse an empty list, and refuse revoking a login's last
  role. `POST /users/` accepts `role_ids: [...]` for grants at creation.
- **Who granted what, when.** `user_roles.assigned_by` records the acting
  admin on every row, every change appends a `ROLE_ASSIGN:*` /
  `ROLE_REVOKE:*` row to `audit_logs`, and both are readable from the module
  (`GET /users/{id}/roles`, `GET /users/role-audit/`).
- **Tenant isolation + no platform escalation.** A school admin can only
  touch logins of their own school and never a platform (`is_superuser`)
  account; role grants never set `is_superuser`.
- Existing single-role logins are backfilled into `user_roles` on startup, so
  nothing changes for them until an admin adds a second role.

**Try it in 30 seconds:** sign in as `saad` / `saad123` (school 1). The
sidebar lists the Receptionist's links *and* the Librarian's links together,
both `/reception/dashboard` and `/library/dashboard` answer `200` on the same
token, and the header's switch-portal menu moves ★ between *Receptionist* and
*Librarian* without losing either role. Covered by
`test_multi_role_rbac.py` (**104 checks**, all green).

---

## Tech Stack

| Layer      | Technology                                                  |
|------------|-------------------------------------------------------------|
| Backend    | Python 3.12, FastAPI, SQLAlchemy, Alembic, Pydantic         |
| Database   | PostgreSQL (psycopg + asyncpg)                              |
| Frontend   | Next.js 16, React 19, TypeScript, Tailwind CSS v4           |
| Auth       | JWT (access + refresh tokens), bcrypt password hashing      |
| Data       | TanStack React Query, Axios, React Hook Form + Zod          |
| Charts     | Recharts                                                    |
| PDF        | ReportLab (fee receipts)                                    |
| Excel      | OpenPyXL (award sheet import/export)                        |

---

## Environment Variables

Key variables in `backend/.env`:

| Variable | Description | Default |
|----------|-------------|---------|
| `DATABASE_URL` | Sync PostgreSQL connection | `postgresql+psycopg://postgres:<password>@localhost:5432/sms_db` |
| `ASYNC_DATABASE_URL` | Async PostgreSQL connection | `postgresql+asyncpg://postgres:<password>@localhost:5432/sms_db` |
| `SECRET_KEY` | JWT signing key | `change-this-to-a-very-long-secret-key-in-production` |
| `ALGORITHM` | JWT algorithm | `HS256` |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Token expiry | `30` |
| `REFRESH_TOKEN_EXPIRE_DAYS` | Refresh token expiry | `7` |
