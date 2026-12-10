from contextlib import asynccontextmanager
from pathlib import Path
import threading

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import IntegrityError

from app.api.v1 import (
    academic_years,
    accountant,
    admission_inquiries,
    admissions,
    ai,
    announcements,
    attendance,
    attendance_policies,
    auth,
    award_sheets,
    board_fees,
    classes,
    concession_policies,
    dashboard,
    employee,
    exam_rolls,
    exam_schedules,
    examiner,
    exams,
    expense_categories,
    expenses,
    families,
    family_fee_profiles,
    fee_assignments,
    fee_challans,
    fee_concessions,
    fee_defaulters,
    fee_groups,
    fee_heads,
    fee_invoices,
    fee_operations,
    fee_payments,
    fee_structures,
    fee_types,
    final_results,
    finance,
    financial,
    financial_approvals,
    financial_reports,
    grades,
    homeworks,
    income,
    inventory,
    leave_applications,
    lesson_plans,
    library,
    notices,
    notifications,
    papers,
    parents,
    payroll,
    penalties,
    periods,
    permissions,
    platform,
    portals,
    principal,
    promotions,
    qr_codes,
    questions,
    reception,
    registrar,
    registrar_reports,
    reports,
    risk_alerts,
    roles,
    rooms,
    school_accounts,
    school_days,
    school_settings,
    schools,
    section_subjects,
    sections,
    students,
    stt,
    subjects,
    teacher_attendance,
    teacher_subjects,
    teachers,
    timetable_advanced,
    timetables,
    transport,
    users,
)
from app.core.config import settings
from app.core.security_headers import SecurityHeadersMiddleware
from app.core.database import Base, SessionLocal, engine


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    _ensure_schema_migrations()
    _seed_subscription_plans()
    _backfill_ledger()
    _print_startup_message()
    if settings.STT_ENABLED and settings.STT_WARMUP_ON_START:
        # Load the Whisper model off the event loop so the first dictation
        # does not wait for a download/parse (failures are logged, not fatal).
        threading.Thread(target=_warm_stt, daemon=True).start()
    # Monthly fee billing. Started LAST so the schema above exists first, and
    # the loop only ever touches schools that opted in via auto_billing_enabled.
    from app.services.fee_billing import start_billing_scheduler

    start_billing_scheduler()
    try:
        yield
    finally:
        from app.services.fee_billing import stop_billing_scheduler

        stop_billing_scheduler()


def _warm_stt() -> None:
    from app.api.v1.stt import warm_up

    warm_up()


def _seed_subscription_plans() -> None:
    """The price list the Platform portal sells from (idempotent).

    Three real plans, inserted only when their code is missing, so restarting
    the server never duplicates them and never overwrites an edit the
    superadmin made to a plan's name or price.
    """
    from app.models.platform import SubscriptionPlan

    plans = (
        ("BASIC", "Basic", "One campus, core modules, email support", 15000.0, 300),
        ("STANDARD", "Standard", "Core modules plus transport & library, priority support", 30000.0, 1000),
        ("ENTERPRISE", "Enterprise", "Everything, unlimited students, dedicated support", 60000.0, None),
    )
    db = SessionLocal()
    try:
        for code, name, description, fee, max_students in plans:
            if db.query(SubscriptionPlan).filter(SubscriptionPlan.code == code).first():
                continue
            db.add(
                SubscriptionPlan(
                    code=code,
                    name=name,
                    description=description,
                    monthly_fee=fee,
                    max_students=max_students,
                    is_active=True,
                )
            )
        db.commit()
    except Exception as exc:  # never block startup on a seed gap
        db.rollback()
        print(f"  [platform] plan seed skipped: {exc}")
    finally:
        db.close()


def _backfill_ledger() -> None:
    """Gap-filling only: post money records that predate the ledger.

    Posting is idempotent per (school, source, account, direction), so this can
    run on every startup without ever double-counting. Wallet payments stay out
    (their money was posted when it first arrived) and expenses still waiting on
    approval are not real money yet.
    """
    from app.models.expense import Expense
    from app.models.fee_payment import FeePayment
    from app.models.financial import FinancialTransaction
    from app.models.income import IncomeTransaction
    from app.models.payroll import SalaryPayment
    from app.services.ledger import post_expense, post_fee_collection, post_income, post_salary_payment

    db = SessionLocal()
    try:
        posted: set[tuple[str, int]] = set()
        for row in (
            db.query(FinancialTransaction.source_type, FinancialTransaction.source_id)
            .filter(FinancialTransaction.source_type.isnot(None))
            .distinct()
        ):
            posted.add((row[0], row[1]))

        for payment in db.query(FeePayment).filter(FeePayment.payment_method != "wallet").all():
            if ("fee_payment", payment.id) not in posted:
                post_fee_collection(db, payment)

        for expense in db.query(Expense).filter(Expense.status == "active").all():
            if expense.approval_status in ("pending", "rejected"):
                continue
            if ("expense", expense.id) not in posted:
                post_expense(db, expense)

        for income in db.query(IncomeTransaction).all():
            if ("income", income.id) not in posted:
                post_income(db, income)

        for payment in db.query(SalaryPayment).filter(SalaryPayment.status == "paid").all():
            if ("salary_payment", payment.id) not in posted:
                post_salary_payment(db, payment)

        db.commit()
    except Exception as exc:  # never block startup on a bookkeeping gap
        db.rollback()
        print(f"  [ledger] backfill skipped: {exc}")
    finally:
        db.close()


def _print_startup_message() -> None:
    host = "127.0.0.1"  # kept for display; uvicorn binds its own host
    port = settings.API_PORT
    print()
    print("=" * 62)
    print(f"  {settings.APP_NAME} v{settings.APP_VERSION}")
    print("  Server started successfully!")
    print(f"  API URL:      http://{host}:{port}/api/v1")
    print(f"  Documentation: http://{host}:{port}/docs")
    print("=" * 62)
    print()


def _ensure_schema_migrations() -> None:
    """Idempotently add columns on pre-existing tables (create_all skips existing tables)."""
    from sqlalchemy import text

    statements = [
        'ALTER TABLE "schools" ADD COLUMN IF NOT EXISTS show_fees_to_students BOOLEAN NOT NULL DEFAULT TRUE',
        # Instruction medium (english | urdu): the school's default plus the
        # per-question/per-paper value the draw actually filters on.
        "ALTER TABLE \"schools\" ADD COLUMN IF NOT EXISTS medium VARCHAR(10) NOT NULL DEFAULT 'english'",
        "ALTER TABLE \"questions\" ADD COLUMN IF NOT EXISTS medium VARCHAR(10) NOT NULL DEFAULT 'english'",
        "ALTER TABLE \"papers\" ADD COLUMN IF NOT EXISTS medium VARCHAR(10) NOT NULL DEFAULT 'english'",
        'ALTER TABLE "students" ADD COLUMN IF NOT EXISTS user_id INTEGER REFERENCES users(id) ON DELETE SET NULL',
        'ALTER TABLE "parents" ADD COLUMN IF NOT EXISTS user_id INTEGER REFERENCES users(id) ON DELETE SET NULL',
        'ALTER TABLE "students" ADD COLUMN IF NOT EXISTS family_id INTEGER REFERENCES families(id) ON DELETE SET NULL',
        'ALTER TABLE "parents" ADD COLUMN IF NOT EXISTS family_id INTEGER REFERENCES families(id) ON DELETE SET NULL',
        'ALTER TABLE "parents" ADD COLUMN IF NOT EXISTS relationship VARCHAR(50)',
        'ALTER TABLE "parents" ADD COLUMN IF NOT EXISTS cnic VARCHAR(20)',
        'ALTER TABLE "parents" ADD COLUMN IF NOT EXISTS is_primary BOOLEAN DEFAULT FALSE',
        'ALTER TABLE "fee_invoices" ADD COLUMN IF NOT EXISTS base_amount FLOAT DEFAULT 0',
        'ALTER TABLE "fee_invoices" ADD COLUMN IF NOT EXISTS discount_amount FLOAT DEFAULT 0',
        'ALTER TABLE "attendance_details" ADD COLUMN IF NOT EXISTS marked_by INTEGER REFERENCES users(id) ON DELETE SET NULL',
        'ALTER TABLE "notifications" ADD COLUMN IF NOT EXISTS leave_application_id INTEGER REFERENCES leave_applications(id) ON DELETE CASCADE',
        "ALTER TABLE \"exams\" ADD COLUMN IF NOT EXISTS status VARCHAR(20) DEFAULT 'open'",
        'ALTER TABLE "exams" ADD COLUMN IF NOT EXISTS overall_pass_percentage FLOAT DEFAULT 40.0',
        'ALTER TABLE "results" ADD COLUMN IF NOT EXISTS section_id INTEGER REFERENCES sections(id) ON DELETE SET NULL',
        'ALTER TABLE "results" ADD COLUMN IF NOT EXISTS section_rank INTEGER',
        "ALTER TABLE \"results\" ADD COLUMN IF NOT EXISTS pass_status VARCHAR(20) DEFAULT 'fail'",
        'ALTER TABLE "results" ADD COLUMN IF NOT EXISTS grace_marks FLOAT DEFAULT 0',
        'ALTER TABLE "results" ADD COLUMN IF NOT EXISTS is_overridden BOOLEAN DEFAULT FALSE',
        'ALTER TABLE "results" ADD COLUMN IF NOT EXISTS override_reason VARCHAR(50)',
        'ALTER TABLE "results" ADD COLUMN IF NOT EXISTS override_remarks TEXT',
        'ALTER TABLE "results" ADD COLUMN IF NOT EXISTS finalized_at TIMESTAMPTZ',
        'ALTER TABLE "teachers" ADD COLUMN IF NOT EXISTS base_salary FLOAT DEFAULT 0',
        'ALTER TABLE "teachers" ADD COLUMN IF NOT EXISTS whatsapp VARCHAR(20)',
        'ALTER TABLE "teachers" ADD COLUMN IF NOT EXISTS qualification VARCHAR(255)',
        'ALTER TABLE "teachers" ADD COLUMN IF NOT EXISTS experience VARCHAR(100)',
        'ALTER TABLE "employee_salary_policies" ADD COLUMN IF NOT EXISTS annual_increment_enabled BOOLEAN DEFAULT FALSE',
        'ALTER TABLE "employee_salary_policies" ADD COLUMN IF NOT EXISTS annual_increment_percentage FLOAT DEFAULT 0',
        'ALTER TABLE "employee_salary_policies" ADD COLUMN IF NOT EXISTS increment_effective_month INTEGER DEFAULT 1',
        'ALTER TABLE "employee_salary_policies" ADD COLUMN IF NOT EXISTS increment_effective_day INTEGER DEFAULT 1',
        "ALTER TABLE \"employee_salary_policies\" ADD COLUMN IF NOT EXISTS allowances JSONB DEFAULT '[]'",
        "ALTER TABLE \"employee_salary_policies\" ADD COLUMN IF NOT EXISTS deductions JSONB DEFAULT '[]'",
        "ALTER TABLE \"employee_salaries\" ADD COLUMN IF NOT EXISTS allowances JSONB DEFAULT '[]'",
        'ALTER TABLE "employee_salaries" ADD COLUMN IF NOT EXISTS total_allowances FLOAT DEFAULT 0',
        'ALTER TABLE "employee_salaries" ADD COLUMN IF NOT EXISTS gross_salary FLOAT DEFAULT 0',
        "ALTER TABLE \"employee_salaries\" ADD COLUMN IF NOT EXISTS deductions JSONB DEFAULT '[]'",
        'ALTER TABLE "employee_salaries" ADD COLUMN IF NOT EXISTS total_deductions FLOAT DEFAULT 0',
        'ALTER TABLE "employee_salaries" ADD COLUMN IF NOT EXISTS attendance_deducted_days FLOAT DEFAULT 0',
        'ALTER TABLE "employee_salaries" ADD COLUMN IF NOT EXISTS attendance_deduction FLOAT DEFAULT 0',
        'ALTER TABLE "employee_salaries" ADD COLUMN IF NOT EXISTS increment_applied FLOAT DEFAULT 0',
        """
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint WHERE conname = 'uq_attendance_detail_student'
            ) THEN
                ALTER TABLE "attendance_details"
                ADD CONSTRAINT uq_attendance_detail_student UNIQUE (attendance_id, student_id);
            END IF;
        END $$;
        """,
        """
        ALTER TABLE "timetable_entries" ADD COLUMN IF NOT EXISTS version_id INTEGER;
        """,
        # Teaching-assignment scheduling fields (§9/§10 of the timetable design)
        """
        ALTER TABLE "teacher_subject_assignments" ADD COLUMN IF NOT EXISTS periods_per_week INTEGER;
        ALTER TABLE "teacher_subject_assignments" ADD COLUMN IF NOT EXISTS preferred_room_id INTEGER REFERENCES rooms(id) ON DELETE SET NULL;
        ALTER TABLE "teacher_subject_assignments" ADD COLUMN IF NOT EXISTS required_room_type VARCHAR(30);
        """,
        # Section assigned room (default room for non-lab periods)
        """
        ALTER TABLE "sections" ADD COLUMN IF NOT EXISTS room_id INTEGER REFERENCES rooms(id) ON DELETE SET NULL;
        """,
        # Adopt legacy entries (created before versioning) into a version row so
        # version-scoped unique constraints and visibility rules work everywhere.
        # Prefer the PUBLISHED version so students/parents keep seeing their timetable.
        """
        INSERT INTO timetable_versions (version_number, status, label, is_active, academic_year_id, school_id, created_at, updated_at)
        SELECT 1, 'published', 'Migrated schedule', TRUE, te.academic_year_id, te.school_id, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP
        FROM (
            SELECT DISTINCT school_id, academic_year_id
            FROM timetable_entries
            WHERE version_id IS NULL
        ) te
        WHERE NOT EXISTS (
            SELECT 1 FROM timetable_versions v
            WHERE v.school_id = te.school_id AND v.academic_year_id = te.academic_year_id
        );
        UPDATE timetable_entries te
        SET version_id = COALESCE(
            (
                SELECT v.id FROM timetable_versions v
                WHERE v.school_id = te.school_id AND v.academic_year_id = te.academic_year_id
                  AND v.status = 'published'
                ORDER BY v.version_number DESC
                LIMIT 1
            ),
            (
                SELECT v.id FROM timetable_versions v
                WHERE v.school_id = te.school_id AND v.academic_year_id = te.academic_year_id
                ORDER BY v.version_number DESC
                LIMIT 1
            )
        )
        WHERE te.version_id IS NULL;
        """,
        # Fixed/preferred period locks (generator pre-places fixed; entries stay locked)
        """
        ALTER TABLE "timetable_entries" ADD COLUMN IF NOT EXISTS is_fixed BOOLEAN DEFAULT FALSE NOT NULL;
        """,
        # Version-scoped double-booking prevention (regenerating V2 never touches V1)
        """
        ALTER TABLE "timetable_entries" DROP CONSTRAINT IF EXISTS uq_timetable_section_slot;
        ALTER TABLE "timetable_entries" DROP CONSTRAINT IF EXISTS uq_timetable_teacher_slot;
        ALTER TABLE "timetable_entries" DROP CONSTRAINT IF EXISTS uq_timetable_room_slot;
        ALTER TABLE "timetable_entries"
            ADD CONSTRAINT uq_timetable_section_slot UNIQUE (academic_year_id, version_id, section_id, day_id, period_id);
        ALTER TABLE "timetable_entries"
            ADD CONSTRAINT uq_timetable_teacher_slot UNIQUE (academic_year_id, version_id, teacher_id, day_id, period_id);
        ALTER TABLE "timetable_entries"
            ADD CONSTRAINT uq_timetable_room_slot UNIQUE (academic_year_id, version_id, room_id, day_id, period_id);
        """,
        # Fee challans (3-copy bank voucher with PSID): new columns/tables.
        'ALTER TABLE "schools" ADD COLUMN IF NOT EXISTS campus_code VARCHAR(3)',
        # Derive a 3-digit campus code from the school id for existing schools.
        "UPDATE schools SET campus_code = LPAD(id::text, 3, '0') WHERE campus_code IS NULL",
        """
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint WHERE conname = 'uq_schools_campus_code'
            ) THEN
                ALTER TABLE "schools" ADD CONSTRAINT uq_schools_campus_code UNIQUE (campus_code);
            END IF;
        END $$;
        """,
        'ALTER TABLE "fee_payments" ADD COLUMN IF NOT EXISTS challan_id INTEGER REFERENCES fee_challans(id) ON DELETE SET NULL',
        "CREATE INDEX IF NOT EXISTS ix_fee_payments_challan_id ON fee_payments (challan_id)",
        # ---- Automatic monthly fee billing -------------------------------- #
        # Per-school switch: OFF = a human clicks Generate Monthly / Generate,
        # ON = the scheduler does both unattended on the 1st. Default OFF so a
        # fresh install bills nothing until someone opts in.
        "ALTER TABLE schools ADD COLUMN IF NOT EXISTS auto_billing_enabled BOOLEAN NOT NULL DEFAULT FALSE",
        # Duplicate-invoice guard, enforced by the database rather than by the
        # SELECT-then-INSERT in _create_invoice(). Without this a scheduler run
        # and a human clicking at the same moment could both pass the check and
        # both insert. Partial so the eight legacy ad-hoc invoices (fee_head_id
        # and period both NULL) are untouched - Postgres treats NULLs as
        # distinct, so they were never at risk, but excluding them makes the
        # intent explicit and keeps the index small.
        """
        CREATE UNIQUE INDEX IF NOT EXISTS uq_fee_invoice_student_head_period
            ON fee_invoices (student_id, fee_head_id, period)
            WHERE fee_head_id IS NOT NULL AND period IS NOT NULL;
        """,
        "CREATE INDEX IF NOT EXISTS ix_fee_billing_runs_school_period ON fee_billing_runs (school_id, period)",
        # Student promotion: the same class code recurs every academic year
        # ("Class 5" in 2025-2026 and again in 2026-2027), so uniqueness of the
        # class code is scoped to the academic year instead of the whole school.
        'ALTER TABLE "classes" DROP CONSTRAINT IF EXISTS uq_class_code_school',
        """
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint WHERE conname = 'uq_class_code_academic_year'
            ) THEN
                ALTER TABLE "classes"
                    ADD CONSTRAINT uq_class_code_academic_year UNIQUE (code, academic_year_id);
            END IF;
        END $$;
        """,
        # Income & Expenses auto-recording: how a cash store sale was paid,
        # and when a penalty fine was actually collected.
        "ALTER TABLE inventory_sales ADD COLUMN IF NOT EXISTS payment_method VARCHAR(20) NOT NULL DEFAULT 'cash'",
        "ALTER TABLE student_penalties ADD COLUMN IF NOT EXISTS paid_at TIMESTAMPTZ",
        # Marks the login the superadmin creates alongside a school, so the
        # platform admin can find/reset/deactivate it per school.
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS is_school_admin BOOLEAN NOT NULL DEFAULT FALSE",
        # Family login created by the school admin (family ID + password).
        "ALTER TABLE families ADD COLUMN IF NOT EXISTS user_id INTEGER REFERENCES users(id) ON DELETE SET NULL",
        # ---- Align legacy tables with the models (additive only) ----------
        # sms_db contains tables built by an earlier accounting design
        # (accounts, journal_*, vendors, ...) that no code here writes. That
        # design's `expenses` table lacks the model's columns and carries NOT
        # NULL columns the model never sets, so every expense insert and the
        # whole Income & Expenses report failed. The same drift made fee
        # payment inserts (fee collection) and student promotions fail.
        # Everything below only ADDS columns or relaxes NOT NULL - nothing is
        # dropped - and each statement is guarded so a schema created straight
        # from the models is left untouched.
        """
        ALTER TABLE expenses ADD COLUMN IF NOT EXISTS expense_category_id INTEGER REFERENCES expense_categories(id) ON DELETE RESTRICT;
        ALTER TABLE expenses ADD COLUMN IF NOT EXISTS vendor_name VARCHAR(120);
        ALTER TABLE expenses ADD COLUMN IF NOT EXISTS "reference" VARCHAR(100);
        ALTER TABLE expenses ADD COLUMN IF NOT EXISTS notes TEXT;
        ALTER TABLE expenses ADD COLUMN IF NOT EXISTS created_by INTEGER REFERENCES users(id) ON DELETE SET NULL;
        CREATE INDEX IF NOT EXISTS ix_expenses_expense_category_id ON expenses (expense_category_id);
        """,
        # legacy CHECK only allowed 'posted'/'reversed'; the model writes
        # 'active'. Keep the old values too so historical rows stay valid.
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_expense_status') THEN
                ALTER TABLE expenses DROP CONSTRAINT ck_expense_status;
            END IF;
            ALTER TABLE expenses ADD CONSTRAINT ck_expense_status
                CHECK (status IN ('active', 'reversed', 'posted'));
        END $$;
        """,
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM information_schema.columns
                       WHERE table_name = 'expenses' AND column_name = 'expense_account_id' AND is_nullable = 'NO') THEN
                ALTER TABLE expenses ALTER COLUMN expense_account_id DROP NOT NULL;
            END IF;
            IF EXISTS (SELECT 1 FROM information_schema.columns
                       WHERE table_name = 'expenses' AND column_name = 'paid_from_account_id' AND is_nullable = 'NO') THEN
                ALTER TABLE expenses ALTER COLUMN paid_from_account_id DROP NOT NULL;
            END IF;
            IF EXISTS (SELECT 1 FROM information_schema.columns
                       WHERE table_name = 'expenses' AND column_name = 'expense_category_id' AND is_nullable = 'YES')
               AND NOT EXISTS (SELECT 1 FROM expenses WHERE expense_category_id IS NULL) THEN
                ALTER TABLE expenses ALTER COLUMN expense_category_id SET NOT NULL;
            END IF;
        END $$;
        """,
        # fee_payments gained a NOT NULL `status` column the model does not
        # have; without a default every fee payment insert was rejected.
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM information_schema.columns
                       WHERE table_name = 'fee_payments' AND column_name = 'status' AND column_default IS NULL) THEN
                ALTER TABLE fee_payments ALTER COLUMN status SET DEFAULT 'posted';
            END IF;
        END $$;
        """,
        # exams / student_promotions columns the models expect
        "ALTER TABLE exams ADD COLUMN IF NOT EXISTS section_ids JSON",
        """
        ALTER TABLE student_promotions ADD COLUMN IF NOT EXISTS suggested_decision VARCHAR(20);
        ALTER TABLE student_promotions ADD COLUMN IF NOT EXISTS is_overridden BOOLEAN NOT NULL DEFAULT FALSE;
        ALTER TABLE student_promotions ADD COLUMN IF NOT EXISTS from_enrollment_id INTEGER REFERENCES student_enrollments(id) ON DELETE SET NULL;
        ALTER TABLE student_promotions ADD COLUMN IF NOT EXISTS to_enrollment_id INTEGER REFERENCES student_enrollments(id) ON DELETE SET NULL;
        ALTER TABLE student_promotions ADD COLUMN IF NOT EXISTS average_percentage FLOAT;
        ALTER TABLE student_promotions ADD COLUMN IF NOT EXISTS pass_status VARCHAR(20);
        ALTER TABLE student_promotions ADD COLUMN IF NOT EXISTS processed_at TIMESTAMPTZ;
        """,
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM information_schema.columns
                       WHERE table_name = 'student_promotions' AND column_name = 'promotion_date' AND column_default IS NULL) THEN
                ALTER TABLE student_promotions ALTER COLUMN promotion_date SET DEFAULT CURRENT_DATE;
            END IF;
        END $$;
        """,
        # ---------------- Accountant Portal: approval workflow --------------- #
        """
        ALTER TABLE "expenses" ADD COLUMN IF NOT EXISTS approval_status VARCHAR(20) NOT NULL DEFAULT 'none';
        ALTER TABLE "expenses" ADD COLUMN IF NOT EXISTS submitted_by INTEGER REFERENCES users(id) ON DELETE SET NULL;
        ALTER TABLE "expenses" ADD COLUMN IF NOT EXISTS approved_by INTEGER REFERENCES users(id) ON DELETE SET NULL;
        ALTER TABLE "expenses" ADD COLUMN IF NOT EXISTS approved_at TIMESTAMPTZ;
        ALTER TABLE "expenses" ADD COLUMN IF NOT EXISTS approval_note TEXT;
        ALTER TABLE "expenses" ADD COLUMN IF NOT EXISTS attachment VARCHAR(500);
        """,
        """
        ALTER TABLE "fee_concessions" ADD COLUMN IF NOT EXISTS approval_status VARCHAR(20) NOT NULL DEFAULT 'none';
        """,
        # School-configurable approval thresholds (School Admin edits these).
        """
        ALTER TABLE "schools" ADD COLUMN IF NOT EXISTS expense_approval_threshold DOUBLE PRECISION NOT NULL DEFAULT 10000;
        ALTER TABLE "schools" ADD COLUMN IF NOT EXISTS concession_approval_threshold DOUBLE PRECISION NOT NULL DEFAULT 5000;
        ALTER TABLE "schools" ADD COLUMN IF NOT EXISTS payroll_requires_approval BOOLEAN NOT NULL DEFAULT TRUE;
        """,
        # `salary_payments` predates the portal and pointed at the never-used
        # `employee_payroll` table. Re-point it at the real salary sheet.
        """
        ALTER TABLE salary_payments DROP CONSTRAINT IF EXISTS salary_payments_payroll_id_fkey;
        ALTER TABLE salary_payments DROP COLUMN IF EXISTS payroll_id;
        ALTER TABLE salary_payments ADD COLUMN IF NOT EXISTS payroll_run_id INTEGER REFERENCES payroll_runs(id) ON DELETE SET NULL;
        ALTER TABLE salary_payments ADD COLUMN IF NOT EXISTS salary_id INTEGER REFERENCES employee_salaries(id) ON DELETE SET NULL;
        ALTER TABLE salary_payments ADD COLUMN IF NOT EXISTS teacher_id INTEGER REFERENCES teachers(id) ON DELETE CASCADE;
        ALTER TABLE salary_payments ADD COLUMN IF NOT EXISTS paid_by INTEGER REFERENCES users(id) ON DELETE SET NULL;
        ALTER TABLE salary_payments ADD COLUMN IF NOT EXISTS financial_transaction_id INTEGER REFERENCES financial_transactions(id) ON DELETE SET NULL;
        """,
        # ---------------- Registrar Portal: admissions lifecycle ---------- #
        # students: the human-readable admission number + personal extras
        # captured by step 1 of the admission form.
        """
        ALTER TABLE "students" ADD COLUMN IF NOT EXISTS admission_number VARCHAR(30);
        ALTER TABLE "students" ADD COLUMN IF NOT EXISTS blood_group VARCHAR(10);
        ALTER TABLE "students" ADD COLUMN IF NOT EXISTS previous_school VARCHAR(255);
        ALTER TABLE "students" ADD COLUMN IF NOT EXISTS previous_class VARCHAR(100);
        ALTER TABLE "students" ADD COLUMN IF NOT EXISTS previous_record TEXT;
        ALTER TABLE "students" ADD COLUMN IF NOT EXISTS emergency_contact VARCHAR(100);
        ALTER TABLE "students" ADD COLUMN IF NOT EXISTS authorized_pickup VARCHAR(200);
        ALTER TABLE "students" ADD COLUMN IF NOT EXISTS student_category VARCHAR(20);
        """,
        # Admission numbers are unique PER SCHOOL (two tenants may both
        # hand out -00001); NULLs are exempt so legacy rows never clash.
        """
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint WHERE conname = 'uq_students_admission_number_school'
            ) THEN
                ALTER TABLE "students"
                    ADD CONSTRAINT uq_students_admission_number_school UNIQUE (admission_number, school_id);
            END IF;
        END $$;
        """,
        # student_documents: tenant ownership + verification workflow; the
        # student link becomes optional so step 4 documents can hang off an
        # application before the student exists.
        """
        ALTER TABLE "student_documents" ADD COLUMN IF NOT EXISTS school_id INTEGER REFERENCES schools(id) ON DELETE CASCADE;
        ALTER TABLE "student_documents" ADD COLUMN IF NOT EXISTS admission_id INTEGER REFERENCES student_admissions(id) ON DELETE SET NULL;
        ALTER TABLE "student_documents" ADD COLUMN IF NOT EXISTS status VARCHAR(20) NOT NULL DEFAULT 'pending';
        ALTER TABLE "student_documents" ADD COLUMN IF NOT EXISTS verified_by INTEGER REFERENCES users(id) ON DELETE SET NULL;
        ALTER TABLE "student_documents" ADD COLUMN IF NOT EXISTS verified_at TIMESTAMPTZ;
        CREATE INDEX IF NOT EXISTS ix_student_documents_school_id ON student_documents (school_id);
        CREATE INDEX IF NOT EXISTS ix_student_documents_admission_id ON student_documents (admission_id);
        """,
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM information_schema.columns
                       WHERE table_name = 'student_documents' AND column_name = 'student_id' AND is_nullable = 'NO') THEN
                ALTER TABLE "student_documents" ALTER COLUMN student_id DROP NOT NULL;
            END IF;
        END $$;
        """,
        # School config: when TRUE only a holder of `manage_admission`
        # (Principal / School Admin) may approve an admission.
        'ALTER TABLE "schools" ADD COLUMN IF NOT EXISTS admission_requires_approval BOOLEAN NOT NULL DEFAULT FALSE',
        # Examination slips vs unpaid fees. Default FALSE: an unpaid fee must
        # never auto-block a slip, so withholding is a campus opt-in.
        'ALTER TABLE "schools" ADD COLUMN IF NOT EXISTS exam_slip_withhold_unpaid BOOLEAN NOT NULL DEFAULT FALSE',
        # Examination Controller sign-off: recorded when compiled results are
        # approved, before publication. NULL = never approved (legacy exams).
        'ALTER TABLE "exams" ADD COLUMN IF NOT EXISTS approved_by INTEGER REFERENCES users(id) ON DELETE SET NULL',
        'ALTER TABLE "exams" ADD COLUMN IF NOT EXISTS approved_at TIMESTAMPTZ',
        # ---------------- Lesson plans -> homework publishing ------------- #
        # The lesson's sequence number ("Lesson 3") and the work promised for
        # it ("Questions 1-5"). Both nullable: existing plans keep working and
        # the API auto-assigns lesson_no as max+1 when the teacher omits it.
        'ALTER TABLE "lesson_plans" ADD COLUMN IF NOT EXISTS lesson_no INTEGER',
        'ALTER TABLE "lesson_plans" ADD COLUMN IF NOT EXISTS planned_homework TEXT',
        # Set only on homework a ticked lesson plan published. ON DELETE SET
        # NULL so removing a plan never removes work students already have.
        'ALTER TABLE "homeworks" ADD COLUMN IF NOT EXISTS lesson_plan_id INTEGER REFERENCES lesson_plans(id) ON DELETE SET NULL',
        "CREATE INDEX IF NOT EXISTS ix_homeworks_lesson_plan_id ON homeworks (lesson_plan_id)",
        # Idempotency for the publish step. A plan is per section (or per class
        # when section_id is NULL), so the key is the pair - ticking the box
        # twice, or two requests racing, cannot hand a student two copies of
        # the same homework.
        """
        CREATE UNIQUE INDEX IF NOT EXISTS uq_homeworks_lesson_plan_section
            ON homeworks (lesson_plan_id, section_id)
            WHERE lesson_plan_id IS NOT NULL;
        """,
    ]
    with engine.begin() as conn:
        for statement in statements:
            conn.execute(text(statement))
    _backfill_admission_numbers()
    _backfill_user_roles()
    _ensure_permissions()
    # After _ensure_permissions(): the portal roles have to exist first, and
    # seed.py never creates them (nor the demo logins that use them).
    _ensure_demo_portal_users()


def _backfill_user_roles() -> None:
    """Copy every existing `users.role_id` into `user_roles` (idempotent).

    Existing single-role logins keep the exact permissions they had; the row
    just makes their historical role part of the assigned-roles set the
    multi-role permission union reads from. Non-fatal: a failure here must
    never stop the API from booting.
    """
    from sqlalchemy import text

    try:
        with engine.begin() as conn:
            conn.execute(
                text(
                    """
                    INSERT INTO user_roles (user_id, role_id, assigned_by, created_at)
                    SELECT u.id, u.role_id, NULL, NOW()
                    FROM users u
                    WHERE u.role_id IS NOT NULL
                      AND NOT EXISTS (
                        SELECT 1 FROM user_roles ur
                        WHERE ur.user_id = u.id AND ur.role_id = u.role_id
                      )
                    """
                )
            )
    except Exception as exc:  # noqa: BLE001 - boot must not fail on this
        print(f"[warn] user_roles backfill skipped: {exc}")


def _backfill_admission_numbers() -> None:
    """Give pre-Registrar students an admission number and seed their counters.

    Idempotent (only rows still NULL are numbered) and non-fatal: a failure
    here must never stop the API from booting.
    """
    from sqlalchemy import text

    try:
        with engine.begin() as conn:
            conn.execute(
                text(
                    """
                    WITH base AS (
                        SELECT st.id,
                               sc.code,
                               EXTRACT(YEAR FROM COALESCE(st.admission_date, st.created_at))::int AS yr,
                               ROW_NUMBER() OVER (
                                   PARTITION BY st.school_id,
                                                EXTRACT(YEAR FROM COALESCE(st.admission_date, st.created_at))
                                   ORDER BY st.id
                               ) AS rn
                        FROM students st
                        JOIN schools sc ON sc.id = st.school_id
                        WHERE st.admission_number IS NULL
                    )
                    UPDATE students s
                    SET admission_number = b.code || '-' || b.yr::text || '-' || LPAD(b.rn::text, 5, '0')
                    FROM base b
                    WHERE s.id = b.id
                    """
                )
            )
            conn.execute(
                text(
                    """
                    INSERT INTO admission_number_sequences (school_id, year, kind, last_number, created_at, updated_at)
                    SELECT st.school_id,
                           EXTRACT(YEAR FROM COALESCE(st.admission_date, st.created_at))::int,
                           'admission',
                           COUNT(*),
                           CURRENT_TIMESTAMP,
                           CURRENT_TIMESTAMP
                    FROM students st
                    WHERE st.admission_number IS NOT NULL
                    GROUP BY 1, 2
                    ON CONFLICT (school_id, year, kind) DO UPDATE
                    SET last_number = GREATEST(admission_number_sequences.last_number, EXCLUDED.last_number),
                        updated_at = CURRENT_TIMESTAMP
                    """
                )
            )
    except Exception as exc:  # noqa: BLE001 - cosmetic migration, never block boot
        import logging

        logging.getLogger(__name__).warning("admission number backfill skipped: %s", exc)


def _ensure_role(conn, role_name: str, description: str) -> None:
    """Create a portal role if it does not exist yet (seed.py must never run)."""
    from sqlalchemy import text

    conn.execute(
        text(
            "INSERT INTO roles (name, description, created_at, updated_at) "
            "SELECT CAST(:name AS VARCHAR), CAST(:desc AS VARCHAR), CURRENT_TIMESTAMP, CURRENT_TIMESTAMP "
            "WHERE NOT EXISTS (SELECT 1 FROM roles WHERE name = :name)"
        ),
        {"name": role_name, "desc": description},
    )


# The Accountant runs the school's money and NOTHING else: no academic
# writes, no user/role management, no platform administration. Deleting a
# financial record is deliberately absent - reversals belong to the approver.
ACCOUNTANT_PERMISSIONS = [
    # Fee management, vouchers and receipts
    "view_feeinvoice",
    "create_feeinvoice",
    "update_feeinvoice",
    "generate_feeinvoice",
    "view_feepayment",
    "create_feepayment",
    "update_feepayment",
    "view_feeconcession",
    "create_feeconcession",
    "update_feeconcession",
    "view_feechallan",
    "create_feechallan",
    "update_feechallan",
    "view_feeassignment",
    "view_qrcode",
    "manage_qrcode",
    # Fee structure is READ-ONLY here: the accountant needs the heads, types,
    # groups and structures to raise an invoice, but changing what a class
    # pays belongs to the School Admin (create/update/delete_* stay absent).
    "view_feetype",
    "view_feehead",
    "view_feegroup",
    "view_feestructure",
    "view_boardfee",
    # Read-only academic context for search and filters
    "view_student",
    "view_class",
    "view_section",
    "view_teacher",
    "view_employee",
    "view_academicyear",
    # Expenses (submit large ones for approval; never approve them)
    "view_expense",
    "create_expense",
    "update_expense",
    "view_expensecategory",
    # Other income
    "view_income",
    "create_income",
    "update_income",
    # Cash book / bank book / ledger
    "view_finance",
    "manage_finance",
    "view_audit_log",
    # Payroll: prepare sheets and record payments, never change structures
    "view_employeesalary",
    "create_employeesalary",
    "view_payroll",
    "manage_payroll",
    "pay_salary",
    "reverse_salarypayment",
    "view_leaveapplication",
    # Approvals (submit only), reports, recovery
    "view_financialapproval",
    "manage_feerecovery",
    "view_report",
    # Day-to-day
    "view_notice",
    "view_notification",
    "view_dashboard",
]

# The principal's default is a READ-ONLY financial overview plus the power to
# approve what the accountant submits. The School Admin can widen or narrow
# this role from Roles & Permissions.
PRINCIPAL_PERMISSIONS = [
    "view_finance",
    "view_report",
    "view_feeinvoice",
    "view_feepayment",
    "view_feeconcession",
    "view_feechallan",
    # Read-only fee structure, so the overview page renders without write access.
    "view_feetype",
    "view_feehead",
    "view_feegroup",
    "view_feestructure",
    "view_boardfee",
    "view_qrcode",
    "view_expense",
    "view_expensecategory",
    "view_income",
    "view_employeesalary",
    "view_payroll",
    "view_financialapproval",
    "approve_financialapproval",
    "approve_payroll",
    "view_student",
    "view_class",
    "view_section",
    "view_teacher",
    "view_employee",
    "view_notice",
    "view_notification",
    "view_dashboard",
    # Registrar Portal: the principal is the approval authority for
    # admissions, transfers, withdrawals, certificates and promotions.
    "view_admission",
    "approve_admission",
    "manage_admission",
    "view_admissioninquiry",
    "view_studentdocument",
    "update_studentdocument",
    "view_studenttransfer",
    "approve_studenttransfer",
    "view_studentwithdrawal",
    "approve_studentwithdrawal",
    "view_studentcertificate",
    "create_studentcertificate",
    "view_promotion",
    "manage_promotion",
    "submit_promotion",
    # Academic oversight: the principal reads the whole teaching operation -
    # attendance and its policy, subjects, homework, lesson plans, the
    # timetable, class announcements, risk alerts, the academic year and BOTH
    # leave queues (student leave plus the staff review queue). Every one of
    # these is a view_* (or the staff-leave review): no create/update/delete
    # lands here, so the School Admin keeps every write in the school.
    "view_attendance",
    "view_attendancepolicy",
    "view_subject",
    "view_homework",
    "view_lessonplan",
    "view_timetable",
    "view_announcement",
    "view_riskalert",
    "view_academicyear",
    "view_leaveapplication",
    "review_leaveapplication",
    # Paper Generator oversight: read the bank and the generated papers, but
    # never add, edit or delete - those writes stay with the teaching desk.
    "view_question",
    "view_paper",
]


# The Registrar runs the admission lifecycle end to end: inquiries ->
# applications -> student/parent records -> class allocation -> documents ->
# ID cards -> transfers/withdrawals -> certificates. Promotions and student
# exits are SUBMIT-ONLY here (no approve_* / manage_promotion): the
# Principal or School Admin signs off. Money (fee collection, structures),
# salaries, school settings, user/role management and other schools are
# deliberately absent - the School Admin can widen or narrow this role.
REGISTRAR_PERMISSIONS = [
    # 1. Admission inquiries
    "view_admissioninquiry",
    "create_admissioninquiry",
    "update_admissioninquiry",
    # 2. New student admission (the school's admission_requires_approval
    #    setting can still force the Principal to give the final yes)
    "view_admission",
    "create_admission",
    "update_admission",
    "approve_admission",
    # 3. Student & parent records
    "view_student",
    "create_student",
    "update_student",
    "view_parent",
    "create_parent",
    "update_parent",
    "view_family",
    # 4. Class & section allocation (capacity-bound, keeps enrollment history)
    "manage_studentallocation",
    "view_class",
    "view_section",
    "view_academicyear",
    # 5. Admission documents
    "view_studentdocument",
    "create_studentdocument",
    "update_studentdocument",
    # 6. Student ID cards
    "view_qrcode",
    # 7. Promotion: preview and submit for approval only
    "view_promotion",
    "submit_promotion",
    # 8. Transfers / withdrawals / certificates: create + view, never approve
    "view_studenttransfer",
    "create_studenttransfer",
    "view_studentwithdrawal",
    "create_studentwithdrawal",
    # The registrar records the accountant's dues clearance on a pending
    # request (a record, never a financial transaction) - approval itself
    # stays with the Principal/School Admin.
    "update_studentwithdrawal",
    "view_studentcertificate",
    "create_studentcertificate",
    # 10. Read-only attendance and fee status (clearance checks only -
    #     fee collection stays with the Accountant)
    "view_attendance",
    "view_feeinvoice",
    "view_feepayment",
    # 11. Reports + day-to-day
    "view_report",
    "view_notice",
    "view_notification",
    "view_dashboard",
]


# The Examination Controller owns the exam calendar and the results chain:
# date sheets, watching marks entry, verifying award sheets, compiling and
# approving results, the grading scale and report cards. Money (fees,
# salaries), school settings, user/role management, promotions and other
# schools are deliberately absent - the School Admin can widen this role.
EXAMINER_PERMISSIONS = [
    # 1. Examinations (create/edit the exam itself; DELETE stays Admin-only)
    "view_exam",
    "create_exam",
    "update_exam",
    # 2. Date sheets / exam schedules
    "view_datesheet",
    "create_datesheet",
    "update_datesheet",
    # 3. Marks entry monitoring + award-sheet verification
    "view_awardsheet",
    "create_awardsheet",
    "review_awardsheet",
    # 4. Result compilation and the sign-off before publication
    "manage_result",
    "approve_result",
    "view_finalresult",
    "manage_finalresult",
    # 5. Grading policy (the per-school grade bands)
    "view_grade",
    "create_grade",
    "update_grade",
    "delete_grade",
    # 6. Report cards + exam reports
    "view_reportcard",
    "view_report",
    # 7. The context every screen above needs
    "view_student",
    "view_class",
    "view_section",
    "view_subject",
    "view_academicyear",
    "view_qrcode",
    # 8. Paper Generator: the examiner runs the examination desk, so they
    #    draw papers from the question bank. Deleting a bank question stays
    #    with the Admin, exactly like deleting an exam.
    "view_question",
    "create_question",
    "update_question",
    "view_paper",
    "create_paper",
    "update_paper",
    # 9. Day-to-day
    "view_dashboard",
    "view_notice",
    "view_notification",
]

# The Principal reads the examination world the way they read the money
# one: every screen, no writes of their own (approval of money stays theirs).
EXAMINER_READ_PERMISSIONS = [
    "view_exam",
    "view_awardsheet",
    "view_datesheet",
    "view_grade",
    "view_finalresult",
    "view_reportcard",
    "view_report",
]

# The Receptionist runs the front desk: the four contact tables (visitors,
# calls, appointments, parent inquiries) plus the admission-inquiry front
# door and a read-only lookup into students, parents and classes. Approvals,
# money, users, settings and every other desk stay outside this set.
RECEPTIONIST_PERMISSIONS = [
    # The desk's own records.
    "view_visitorlog",
    "create_visitorlog",
    "update_visitorlog",
    "view_phonecall",
    "create_phonecall",
    "update_phonecall",
    "view_appointment",
    "create_appointment",
    "update_appointment",
    "view_parentinquiry",
    "create_parentinquiry",
    "update_parentinquiry",
    # Context: who is asking, about whom.
    "view_dashboard",
    "view_notification",
    "view_notice",
    "view_announcement",
    # The shared admission front door (drafts only - approvals stay with
    # the Registrar / Admin through `approve_admission`).
    "view_admissioninquiry",
    "create_admissioninquiry",
    "update_admissioninquiry",
    "view_admission",
    "create_admission",
    "update_admission",
    "view_studentdocument",
    "create_studentdocument",
    # Lookups the desk needs to answer the phone properly.
    "view_student",
    "view_parent",
    "view_class",
    "view_section",
]

# The Transport Manager runs the fleet: routes, stops, vehicles, drivers and
# student allocations (the shared transport module), plus the two tables this
# role owns outright - vehicle maintenance and the daily bus attendance sheet.
# Money, users, settings, promotions, approvals and exams stay outside it.
TRANSPORT_MANAGER_PERMISSIONS = [
    # The shared transport module (routes, stops, vehicles, drivers,
    # allocations and the transport fee view).
    "view_transport",
    "create_transport",
    "update_transport",
    "delete_transport",
    # Vehicle maintenance (booked and updated, never deleted).
    "view_maintenance",
    "create_maintenance",
    "update_maintenance",
    # The daily bus attendance sheet.
    "view_transportattendance",
    "create_transportattendance",
    "update_transportattendance",
    # Context: who is asking, about whom, and the boards they read.
    "view_student",
    "view_dashboard",
    "view_notification",
    "view_notice",
    "view_announcement",
]

# The Librarian runs the library: the book catalog and its categories, the
# live copy inventory, issuing and returning, the overdue list, fines and
# each borrower's history. Money collection, users, settings, promotions,
# approvals and exams stay outside this set.
LIBRARIAN_PERMISSIONS = [
    # The catalog itself.
    "view_book",
    "create_book",
    "update_book",
    "delete_book",
    # The categories the catalog files under.
    "view_bookcategory",
    "create_bookcategory",
    "update_bookcategory",
    "delete_bookcategory",
    # Lending: issue a copy, take it back, reschedule, read the history.
    "view_bookissue",
    "create_bookissue",
    "update_bookissue",
    # Fines: what a late or damaged return costs (never deleted - settled).
    "view_bookfine",
    "create_bookfine",
    "update_bookfine",
    # Context: who is borrowing (students AND staff) and the boards they read.
    "view_student",
    "view_teacher",
    "view_dashboard",
    "view_notification",
    "view_notice",
    "view_announcement",
]


def _ensure_permissions() -> None:
    """Create permission records for modules added after the initial seed so existing installs pick them up."""
    from sqlalchemy import text

    permissions = [
        "view_section",
        "create_section",
        "update_section",
        "delete_section",
        "view_employee",
        "create_employee",
        "update_employee",
        "delete_employee",
        "view_family",
        "create_family",
        "update_family",
        "delete_family",
        "view_concessionpolicy",
        "create_concessionpolicy",
        "update_concessionpolicy",
        "delete_concessionpolicy",
        "view_familyprofile",
        "create_familyprofile",
        "update_familyprofile",
        "delete_familyprofile",
        "view_leaveapplication",
        "create_leaveapplication",
        "review_leaveapplication",
        "view_penalty",
        "create_penalty",
        "update_penalty",
        "delete_penalty",
        "view_attendancepolicy",
        "create_attendancepolicy",
        "update_attendancepolicy",
        "delete_attendancepolicy",
        "view_ownstudent",
        "view_awardsheet",
        "create_awardsheet",
        "review_awardsheet",
        "manage_result",
        "view_employeesalary",
        "create_employeesalary",
        "update_employeesalary",
        "delete_employeesalary",
        "view_academicyear",
        "create_academicyear",
        "update_academicyear",
        "delete_academicyear",
        "view_expense",
        "create_expense",
        "update_expense",
        "delete_expense",
        "view_expensecategory",
        "create_expensecategory",
        "update_expensecategory",
        "delete_expensecategory",
        "view_finance",
        "view_feechallan",
        "create_feechallan",
        "update_feechallan",
        "delete_feechallan",
        "view_qrcode",
        "manage_qrcode",
        # AI chat assistant (read-only Q&A over school data).
        "use_ai_assistant",
        # AI attendance & student risk prediction (warnings for human review).
        "view_riskalert",
        "create_riskalert",
        "update_riskalert",
        "view_ownriskalert",
        # Multi-exam final result (average of selected earlier exams).
        "view_finalresult",
        "manage_finalresult",
        # Student promotion / academic-year closing workflow.
        "view_promotion",
        "manage_promotion",
        # School transport management (routes, stops, vehicles, student assignments).
        "view_transport",
        "create_transport",
        "update_transport",
        "delete_transport",
        # School inventory (stock items + cash/credit sales; credit posts to fee khata).
        "view_inventory",
        "create_inventory",
        "update_inventory",
        "delete_inventory",
        # School-wide notice board: everyone reads, only admin-type roles write.
        "view_notice",
        "create_notice",
        "update_notice",
        "delete_notice",
        # Teacher portal: lesson plans / syllabus progress, class announcements
        # and the teacher's own (confidential) salary.
        "view_lessonplan",
        "create_lessonplan",
        "update_lessonplan",
        "delete_lessonplan",
        "view_announcement",
        "create_announcement",
        "update_announcement",
        "delete_announcement",
        "view_ownsalary",
        # Granted only to admin-type roles (schools, users, roles, grades, parents).
        "view_school",
        "create_school",
        "update_school",
        "delete_school",
        "view_user",
        "create_user",
        "update_user",
        "delete_user",
        "view_role",
        "create_role",
        "update_role",
        "delete_role",
        "view_permission",
        "create_permission",
        "update_permission",
        "delete_permission",
        "view_grade",
        "create_grade",
        "update_grade",
        "delete_grade",
        "view_parent",
        "create_parent",
        "update_parent",
        "delete_parent",
        # Accountant Portal: Other Income, the approval queue and fee recovery.
        "view_income",
        "create_income",
        "update_income",
        "delete_income",
        "view_financialapproval",
        "approve_financialapproval",
        "manage_feerecovery",
        # ---- Registrar Portal (admissions lifecycle) ----
        "view_admissioninquiry",
        "create_admissioninquiry",
        "update_admissioninquiry",
        "view_admission",
        "create_admission",
        "update_admission",
        "approve_admission",
        "manage_admission",
        "view_studentdocument",
        "create_studentdocument",
        "update_studentdocument",
        "manage_studentallocation",
        "view_studenttransfer",
        "create_studenttransfer",
        "approve_studenttransfer",
        "view_studentwithdrawal",
        "create_studentwithdrawal",
        "update_studentwithdrawal",
        "approve_studentwithdrawal",
        "view_studentcertificate",
        "create_studentcertificate",
        "submit_promotion",
        # ---- Examination Controller Portal ----
        # Exam CRUD is registered here as well: `seed.py` must never run, so
        # an install built straight from the models still gets these rows.
        "view_exam",
        "create_exam",
        "update_exam",
        "delete_exam",
        "create_examresult",
        "publish_exam",
        "view_datesheet",
        "create_datesheet",
        "update_datesheet",
        "approve_result",
        "view_reportcard",
        # ---- Receptionist Portal (front desk) ----
        # Visitor log, call log, appointments and parent inquiries: the four
        # tables this desk owns outright.
        "view_visitorlog",
        "create_visitorlog",
        "update_visitorlog",
        "view_phonecall",
        "create_phonecall",
        "update_phonecall",
        "view_appointment",
        "create_appointment",
        "update_appointment",
        "view_parentinquiry",
        "create_parentinquiry",
        "update_parentinquiry",
        # ---- Transport Manager Portal ----
        # Vehicle upkeep and the daily bus sheet: the two tables this desk
        # owns outright beyond the shared transport module.
        "view_maintenance",
        "create_maintenance",
        "update_maintenance",
        "view_transportattendance",
        "create_transportattendance",
        "update_transportattendance",
        # ---- Librarian Portal ----
        # The catalog, its categories, the loan book and the fine book: the
        # four tables this desk owns outright.
        "view_book",
        "create_book",
        "update_book",
        "delete_book",
        "view_bookcategory",
        "create_bookcategory",
        "update_bookcategory",
        "delete_bookcategory",
        "view_bookissue",
        "create_bookissue",
        "update_bookissue",
        "view_bookfine",
        "create_bookfine",
        "update_bookfine",
        # Paper Generator: the question bank a teacher fills in, and the
        # papers drawn out of it.
        "view_question",
        "create_question",
        "update_question",
        "delete_question",
        "view_paper",
        "create_paper",
        "update_paper",
        "delete_paper",
    ]
    admin_only = [
        # The notice board is written by the school admin only.
        "create_notice",
        "update_notice",
        "delete_notice",
        "view_school",
        "create_school",
        "update_school",
        "delete_school",
        "view_user",
        "create_user",
        "update_user",
        "delete_user",
        "view_role",
        "create_role",
        "update_role",
        "delete_role",
        "view_permission",
        "create_permission",
        "update_permission",
        "delete_permission",
        "view_grade",
        "create_grade",
        "update_grade",
        "delete_grade",
        "view_parent",
        "create_parent",
        "update_parent",
        "delete_parent",
        # ---- Registrar Portal (admissions lifecycle) ----
        "view_admissioninquiry",
        "create_admissioninquiry",
        "update_admissioninquiry",
        "view_admission",
        "create_admission",
        "update_admission",
        "approve_admission",
        "manage_admission",
        "view_studentdocument",
        "create_studentdocument",
        "update_studentdocument",
        "manage_studentallocation",
        "view_studenttransfer",
        "create_studenttransfer",
        "approve_studenttransfer",
        "view_studentwithdrawal",
        "create_studentwithdrawal",
        "update_studentwithdrawal",
        "approve_studentwithdrawal",
        "view_studentcertificate",
        "create_studentcertificate",
        "submit_promotion",
    ]
    with engine.begin() as conn:
        for codename in permissions:
            conn.execute(
                text(
                    "INSERT INTO permissions (name, codename, created_at, updated_at) "
                    "SELECT CAST(:name AS VARCHAR), CAST(:codename AS VARCHAR), CURRENT_TIMESTAMP, CURRENT_TIMESTAMP "
                    "WHERE NOT EXISTS (SELECT 1 FROM permissions WHERE codename = :codename)"
                ),
                {"name": codename.replace("_", " ").title(), "codename": codename},
            )
        _grant_role_permissions(
            conn,
            "Teacher",
            [
                "view_awardsheet",
                "create_awardsheet",
                "review_awardsheet",
                "view_class",
                "view_subject",
                "view_section",
                "view_exam",
                "create_exam",
                "view_academicyear",
                "view_qrcode",
                "view_student",
                "view_teacher",
            ],
        )
        _grant_role_permissions(
            conn,
            "Admin",
            [
                "view_section",
                "create_section",
                "update_section",
                "delete_section",
                "view_employee",
                "create_employee",
                "update_employee",
                "delete_employee",
                "view_awardsheet",
                "create_awardsheet",
                "review_awardsheet",
                "manage_result",
                "view_employeesalary",
                "create_employeesalary",
                "update_employeesalary",
                "delete_employeesalary",
                "view_academicyear",
                "create_academicyear",
                "update_academicyear",
                "delete_academicyear",
                "view_expense",
                "create_expense",
                "update_expense",
                "delete_expense",
                "view_expensecategory",
                "create_expensecategory",
                "update_expensecategory",
                "delete_expensecategory",
                "view_finance",
                "view_feechallan",
                "create_feechallan",
                "update_feechallan",
                "delete_feechallan",
                "view_qrcode",
                "manage_qrcode",
                "use_ai_assistant",
                "view_riskalert",
                "create_riskalert",
                "update_riskalert",
                "view_finalresult",
                "manage_finalresult",
                "view_promotion",
                "manage_promotion",
                "view_transport",
                "create_transport",
                "update_transport",
                "delete_transport",
                "view_inventory",
                "create_inventory",
                "update_inventory",
                "delete_inventory",
                "view_notice",
            ]
            + admin_only,
        )
        # Notices are read by everyone in the school; only admin-type roles
        # (granted above) may create, update or delete them.
        _grant_role_permissions(conn, "Teacher", ["view_notice"])
        _grant_role_permissions(conn, "Student", ["view_notice"])
        _grant_role_permissions(conn, "Parent", ["view_notice"])
        # Teacher portal: teachers keep their own lesson plans, send class
        # announcements, read only THEIR OWN salary and file their own staff
        # leave. create_leaveapplication also reaches POST /leave-applications/,
        # but that handler rejects teachers ("Only students and parents"), so
        # the grant only unlocks /employee/leaves for them. The admin monitors
        # lesson plans and announcements school-wide.
        _grant_role_permissions(
            conn,
            "Teacher",
            [
                "view_lessonplan",
                "create_lessonplan",
                "update_lessonplan",
                "delete_lessonplan",
                "view_announcement",
                "create_announcement",
                "update_announcement",
                "delete_announcement",
                "view_ownsalary",
                "create_leaveapplication",
            ],
        )
        _grant_role_permissions(
            conn,
            "Admin",
            [
                "view_lessonplan",
                "create_lessonplan",
                "update_lessonplan",
                "delete_lessonplan",
                "view_announcement",
                "create_announcement",
                "update_announcement",
                "delete_announcement",
            ],
        )
        # Everyone reads the announcements aimed at their class.
        _grant_role_permissions(conn, "Student", ["view_announcement"])
        _grant_role_permissions(conn, "Parent", ["view_announcement"])

        # Paper Generator. Teachers fill the bank with questions for the
        # classes they teach and draw papers from it, so they hold the full
        # set; the School Admin inherits it to supervise. (Principal and
        # Examiner come from PRINCIPAL_PERMISSIONS / EXAMINER_PERMISSIONS.)
        _grant_role_permissions(
            conn,
            "Teacher",
            [
                "view_question",
                "create_question",
                "update_question",
                "delete_question",
                "view_paper",
                "create_paper",
                "update_paper",
                "delete_paper",
            ],
        )
        _grant_role_permissions(
            conn,
            "Admin",
            [
                "view_question",
                "create_question",
                "update_question",
                "delete_question",
                "view_paper",
                "create_paper",
                "update_paper",
                "delete_paper",
            ],
        )
        # Teachers view risk alerts for their own sections; parents get a
        # read-only view of THEIR children's alerts.
        _grant_role_permissions(conn, "Teacher", ["view_riskalert"])
        _grant_role_permissions(conn, "Parent", ["view_ownriskalert"])

        # The school admin inherits every Accountant Portal permission too.
        _grant_role_permissions(
            conn,
            "Admin",
            [
                "view_income",
                "create_income",
                "update_income",
                "delete_income",
                "view_financialapproval",
                "approve_financialapproval",
                "manage_feerecovery",
            ],
        )

        # --- Accountant Portal -------------------------------------------- #
        _ensure_role(
            conn,
            "Accountant",
            "Runs fee collection, income, expenses, payroll, cash/bank and financial reports",
        )
        _grant_role_permissions(conn, "Accountant", ACCOUNTANT_PERMISSIONS)

        # --- Principal (the school's leadership seat) --------------------- #
        # Read-only across academics and money, plus every decision that
        # belongs to the chair: admissions, transfers, promotions, staff leave
        # and the approvals queue.
        _ensure_role(
            conn,
            "Principal",
            "School leadership: performance, staff, results, attendance, read-only academics and finance, plus approvals",
        )
        _grant_role_permissions(conn, "Principal", PRINCIPAL_PERMISSIONS)

        # --- Registrar Portal -------------------------------------------- #
        # The School Admin inherits every Registrar permission (they run the
        # whole portal), while the Registrar role itself stays submit-only
        # for promotions, transfers and withdrawals.
        _grant_role_permissions(
            conn,
            "Admin",
            [
                "view_admissioninquiry",
                "create_admissioninquiry",
                "update_admissioninquiry",
                "view_admission",
                "create_admission",
                "update_admission",
                "approve_admission",
                "manage_admission",
                "view_studentdocument",
                "create_studentdocument",
                "update_studentdocument",
                "manage_studentallocation",
                "view_studenttransfer",
                "create_studenttransfer",
                "approve_studenttransfer",
                "view_studentwithdrawal",
                "create_studentwithdrawal",
                "update_studentwithdrawal",
                "approve_studentwithdrawal",
                "view_studentcertificate",
                "create_studentcertificate",
                "submit_promotion",
            ],
        )
        _ensure_role(
            conn,
            "Registrar",
            "Admissions, student records, class allocation, transfers and certificates",
        )
        _grant_role_permissions(conn, "Registrar", REGISTRAR_PERMISSIONS)

        # --- Examination Controller Portal ------------------------------ #
        # The School Admin inherits the whole portal (they run it too); the
        # Principal gets the read-only view, exactly like the money desk.
        _grant_role_permissions(conn, "Admin", EXAMINER_PERMISSIONS)
        _ensure_role(
            conn,
            "Examiner",
            "Exams, date sheets, marks monitoring, result approval, grading and report cards",
        )
        _grant_role_permissions(conn, "Examiner", EXAMINER_PERMISSIONS)
        _grant_role_permissions(conn, "Principal", EXAMINER_READ_PERMISSIONS)

        # --- Receptionist Portal (front desk) --------------------------- #
        # The School Admin inherits the desk too; the Receptionist role gets
        # exactly its own contact tables plus read-only lookups - no
        # approvals, no money, no users, no settings.
        _grant_role_permissions(conn, "Admin", RECEPTIONIST_PERMISSIONS)
        _ensure_role(
            conn,
            "Receptionist",
            "Front desk: visitors, phone calls, appointments, parent inquiries and admission inquiries",
        )
        _grant_role_permissions(conn, "Receptionist", RECEPTIONIST_PERMISSIONS)

        # --- Transport Manager Portal ------------------------------ #
        # The School Admin inherits the fleet too; the Transport Manager role
        # gets the transport module plus its own maintenance and bus-sheet
        # tables - no money, no users, no settings, no approvals.
        _grant_role_permissions(conn, "Admin", TRANSPORT_MANAGER_PERMISSIONS)
        _ensure_role(
            conn,
            "Transport Manager",
            "Fleet: routes, stops, vehicles, drivers, allocations, maintenance and bus attendance",
        )
        _grant_role_permissions(conn, "Transport Manager", TRANSPORT_MANAGER_PERMISSIONS)

        # --- Librarian Portal ------------------------------------------ #
        # The School Admin inherits the library too; the Librarian role gets
        # exactly the catalog, loan and fine tables plus read-only lookups
        # into students and staff - no fee collection, no users, no settings.
        _grant_role_permissions(conn, "Admin", LIBRARIAN_PERMISSIONS)
        _ensure_role(
            conn,
            "Librarian",
            "Library: book catalog, categories, issuing and returns, overdue, fines and borrowing history",
        )
        _grant_role_permissions(conn, "Librarian", LIBRARIAN_PERMISSIONS)


def _ensure_demo_portal_users() -> None:
    """Create the demo logins the README hands out (idempotent).

    `seed.py` only makes admin, schooladmin, the teachers, students and
    parents. The portal roles themselves are deliberately *not* seeded -
    `_ensure_role` above creates them at startup - so their demo accounts have
    to be created here too, once those roles exist. Without this a fresh
    container boots with 4 of the 13 logins the README documents, leaving the
    accountant, principal, registrar, examiner, reception, transport,
    librarian and platform portals unreachable.

    An existing username is left completely alone, so a password the operator
    changed (or a real account that happens to share a name) survives restarts.
    """
    from app.core.security import hash_password
    from app.models.role import Role
    from app.models.school import School
    from app.models.user import User

    # username, password, first name, last name, email, portal role
    portal_users = (
        ("accountant1", "accountant123", "Accounts", "Officer", "accountant1@gvhs.edu", "Accountant"),
        ("principal1", "principal123", "School", "Principal", "principal1@gvhs.edu", "Principal"),
        ("registrar1", "registrar123", "Rida", "Registrar", "registrar1@gvhs.edu", "Registrar"),
        ("examiner1", "examiner123", "Exam", "Controller", "examiner1@gvhs.edu", "Examiner"),
        ("reception1", "reception123", "Rimsha", "Khan", "reception1@gvhs.edu", "Receptionist"),
        ("transport1", "transport123", "Tina", "Transport", "transport1@gvhs.edu", "Transport Manager"),
        ("librarian1", "librarian123", "Laura", "Librarian", "librarian1@gvhs.edu", "Librarian"),
        ("saad", "saad123", "saad", "iftikhar", "saad@gmail.com", "Receptionist"),
    )

    db = SessionLocal()
    try:
        roles = {r.name: r for r in db.query(Role).all()}
        school_id = db.query(School.id).order_by(School.id).limit(1).scalar()

        # The platform super admin carries no role and no school: the structural
        # gate on the Schools module reads `is_superuser AND school_id IS NULL`.
        if not db.query(User.id).filter(User.username == "superadmin").first():
            db.add(
                User(
                    email="superadmin@greenvalley.edu",
                    username="superadmin",
                    password_hash=hash_password("SuperAdmin@123"),
                    first_name="Platform",
                    last_name="SuperAdmin",
                    is_active=True,
                    is_superuser=True,
                    school_id=None,
                    role_id=None,
                )
            )
            db.flush()

        for username, password, first_name, last_name, email, role_name in portal_users:
            if db.query(User.id).filter(User.username == username).first():
                continue
            role = roles.get(role_name)
            if role is None or school_id is None:
                # Roles arrive from _ensure_permissions() and the school from
                # seed.py; rather than half-create a login, wait for the next boot.
                continue
            user = User(
                email=email,
                username=username,
                password_hash=hash_password(password),
                first_name=first_name,
                last_name=last_name,
                is_active=True,
                is_superuser=False,
                school_id=school_id,
                role_id=role.id,
            )
            db.add(user)
            db.flush()
            if username == "saad":
                # The multi-role demo: Receptionist (the active role_id, which
                # the after_insert listener already copied into user_roles)
                # plus Librarian as the second role.
                librarian = roles.get("Librarian")
                if librarian is not None:
                    user.roles.append(librarian)
        db.commit()
    except Exception as exc:  # never block startup on a demo-data gap
        db.rollback()
        print(f"  [demo] portal logins skipped: {exc}")
    finally:
        db.close()


def _grant_role_permissions(conn, role_name: str, codenames: list[str]) -> None:
    """Idempotently attach permission codenames to a role by name (existing installs)."""
    from sqlalchemy import text

    for codename in codenames:
        conn.execute(
            text(
                """
                INSERT INTO role_permissions (role_id, permission_id)
                SELECT r.id, p.id FROM roles r, permissions p
                WHERE r.name = :role AND p.codename = :perm
                  AND NOT EXISTS (
                      SELECT 1 FROM role_permissions rp
                      WHERE rp.role_id = r.id AND rp.permission_id = p.id
                  )
            """
            ),
            {"role": role_name, "perm": codename},
        )


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    docs_url="/docs",
    lifespan=lifespan,
)


@app.get("/", tags=["System"])
def root():
    return {
        "status": "running",
        "message": f"{settings.APP_NAME} server is running successfully.",
        "version": settings.APP_VERSION,
        "api": "/api/v1",
        "documentation": "/docs",
    }


@app.get("/health", tags=["System"])
def health():
    """Liveness probe for local monitors/IDEs polling the dev server."""
    return {"status": "ok"}


@app.exception_handler(404)
async def not_found_handler(request: Request, exc):
    # Route handlers raise HTTPException(404, detail="Exam not found") etc. Keep their
    # message; only fall back to the generic copy for genuinely unknown URLs.
    detail = exc.detail if isinstance(exc, HTTPException) else None
    if detail and detail != "Not Found":
        return JSONResponse(status_code=404, content={"detail": detail})
    return JSONResponse(
        status_code=404,
        content={
            "detail": "The requested endpoint was not found. Please check the URL and try again.",
            "hint": "Interactive API documentation is available at /docs.",
        },
    )


@app.exception_handler(IntegrityError)
async def integrity_error_handler(request: Request, exc: IntegrityError):
    """FK / unique-constraint clashes become a 409 instead of an opaque 500."""
    return JSONResponse(
        status_code=409,
        content={
            "detail": "The request conflicts with existing data: the record is still referenced "
            "by other records, or that value is already in use.",
        },
    )


# The page runs on a different port than the API, so the browser has to be
# told which origins may read responses. The list is explicit (see
# settings.CORS_ORIGINS) and credentials are *not* allowed: auth is a bearer
# token kept in localStorage, so there is no cookie for a foreign origin to
# ride even if it managed to send the request.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Added last so it is the outermost middleware: its hardening headers are then
# applied to every response, including the CORS preflight replies.
app.add_middleware(SecurityHeadersMiddleware)

app.include_router(academic_years.router, prefix="/api/v1")
app.include_router(ai.router, prefix="/api/v1")
app.include_router(attendance.router, prefix="/api/v1")
app.include_router(attendance_policies.router, prefix="/api/v1")
app.include_router(leave_applications.router, prefix="/api/v1")
app.include_router(penalties.router, prefix="/api/v1")
app.include_router(award_sheets.router, prefix="/api/v1")
app.include_router(auth.router, prefix="/api/v1")
app.include_router(dashboard.router, prefix="/api/v1")
app.include_router(employee.router, prefix="/api/v1")
app.include_router(classes.router, prefix="/api/v1")
app.include_router(exams.router, prefix="/api/v1")
app.include_router(exam_schedules.router, prefix="/api/v1")
app.include_router(exam_rolls.router, prefix="/api/v1")
app.include_router(exam_rolls.holiday_router, prefix="/api/v1")
app.include_router(examiner.router, prefix="/api/v1")
app.include_router(final_results.router, prefix="/api/v1")
app.include_router(reports.router, prefix="/api/v1")
app.include_router(fee_invoices.router, prefix="/api/v1")
app.include_router(fee_operations.router, prefix="/api/v1")
app.include_router(fee_payments.router, prefix="/api/v1")
app.include_router(fee_types.router, prefix="/api/v1")
app.include_router(fee_heads.router, prefix="/api/v1")
app.include_router(fee_groups.router, prefix="/api/v1")
app.include_router(fee_structures.router, prefix="/api/v1")
app.include_router(fee_assignments.router, prefix="/api/v1")
app.include_router(fee_concessions.router, prefix="/api/v1")
app.include_router(fee_challans.router, prefix="/api/v1")
app.include_router(fee_challans.bank_router, prefix="/api/v1")
app.include_router(qr_codes.router, prefix="/api/v1")
app.include_router(risk_alerts.router, prefix="/api/v1")
# the scan page lives at the site root (/s/...) so printed QR codes stay short
app.include_router(qr_codes.public_router)
app.include_router(families.router, prefix="/api/v1")
app.include_router(concession_policies.router, prefix="/api/v1")
app.include_router(family_fee_profiles.router, prefix="/api/v1")
app.include_router(board_fees.router, prefix="/api/v1")
app.include_router(expense_categories.router, prefix="/api/v1")
app.include_router(expenses.router, prefix="/api/v1")
app.include_router(finance.router, prefix="/api/v1")
app.include_router(financial.router, prefix="/api/v1")
app.include_router(financial_approvals.router, prefix="/api/v1")
app.include_router(financial_reports.router, prefix="/api/v1")
app.include_router(income.router, prefix="/api/v1")
app.include_router(payroll.router, prefix="/api/v1")
app.include_router(fee_defaulters.router, prefix="/api/v1")
app.include_router(accountant.router, prefix="/api/v1")
app.include_router(grades.router, prefix="/api/v1")
app.include_router(homeworks.router, prefix="/api/v1")
app.include_router(inventory.router, prefix="/api/v1")
app.include_router(lesson_plans.router, prefix="/api/v1")
app.include_router(announcements.router, prefix="/api/v1")
app.include_router(notifications.router, prefix="/api/v1")
app.include_router(notices.router, prefix="/api/v1")
app.include_router(parents.router, prefix="/api/v1")
app.include_router(permissions.router, prefix="/api/v1")
app.include_router(questions.router, prefix="/api/v1")
app.include_router(papers.router, prefix="/api/v1")
app.include_router(platform.router, prefix="/api/v1")
app.include_router(portals.router, prefix="/api/v1")
app.include_router(principal.router, prefix="/api/v1")
app.include_router(promotions.router, prefix="/api/v1")
app.include_router(roles.router, prefix="/api/v1")
app.include_router(school_accounts.router, prefix="/api/v1")
app.include_router(schools.router, prefix="/api/v1")
app.include_router(school_settings.router, prefix="/api/v1")
app.include_router(sections.router, prefix="/api/v1")
app.include_router(section_subjects.router, prefix="/api/v1")
app.include_router(students.router, prefix="/api/v1")
app.include_router(admission_inquiries.router, prefix="/api/v1")
app.include_router(admissions.router, prefix="/api/v1")
app.include_router(registrar.router, prefix="/api/v1")
app.include_router(registrar_reports.router, prefix="/api/v1")
app.include_router(reception.router, prefix="/api/v1")
app.include_router(subjects.router, prefix="/api/v1")
app.include_router(teacher_attendance.router, prefix="/api/v1")
app.include_router(teachers.router, prefix="/api/v1")
app.include_router(users.router, prefix="/api/v1")
app.include_router(stt.router, prefix="/api/v1")
app.include_router(rooms.router, prefix="/api/v1")
app.include_router(school_days.router, prefix="/api/v1")
app.include_router(periods.router, prefix="/api/v1")
app.include_router(teacher_subjects.router, prefix="/api/v1")
app.include_router(timetables.router, prefix="/api/v1")
app.include_router(timetable_advanced.router, prefix="/api/v1")
app.include_router(transport.router, prefix="/api/v1")
app.include_router(library.router, prefix="/api/v1")

upload_dir = Path(settings.UPLOAD_DIR)
upload_dir.mkdir(parents=True, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=str(upload_dir)), name="uploads")
