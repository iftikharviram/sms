"""Portal directory: every portal of a school and the logins that open it.

Answers the School Admin's "who can sign in where?" in one read-only
screen: each portal with what it does, which roles open it, how many
permissions those roles carry, and the actual people holding them.

Nothing here writes - handing out and taking back logins stays in Staff
Accounts (`/staff`), this module only reports on the result.

Run: .venv/Scripts/python.exe test_portals_api.py
"""

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.database import get_db
from app.core.deps import require_permission
from app.models.role import Role
from app.models.school import School
from app.models.user import User
from app.schemas.portal import Portal, PortalDirectory, PortalUser

router = APIRouter(prefix="/portals", tags=["Portals"])

#: The school's portals, in the order the school thinks about them: who runs
#: it, who teaches, who learns, then the specialist desks, then the layer
#: above the schools. `href` is each portal's representative route - the
#: frontend derives the card colour from it (see hueFor in lib/theme.ts), so
#: a portal is always drawn in the colour of its own sidebar pages.
PORTALS: list[dict] = [
    {
        "key": "school_admin",
        "name": "School Admin",
        "description": "Runs the school: people, classes, fees, staff accounts, settings and every module.",
        "href": "/staff",
        "roles": ["Admin"],
    },
    {
        "key": "teacher",
        "name": "Teacher Portal",
        "description": "Day-to-day teaching: timetable, classes, attendance, lesson plans, homework, exams and announcements.",
        "href": "/my-classes",
        "roles": ["Teacher"],
    },
    {
        "key": "student",
        "name": "Student Portal",
        "description": "Read-only view of their own homework, attendance, results, timetable, fees and notices.",
        "href": "/myexams",
        "roles": ["Student"],
    },
    {
        "key": "family",
        "name": "Family Portal",
        "description": "The same pages as their children, widened to every child in the family.",
        "href": "/families",
        "roles": ["Parent"],
    },
    {
        "key": "accountant",
        "name": "Accountant Portal",
        "description": "Money in and out: fees, income, expenses, payroll, cash, bank, approvals and reports.",
        "href": "/fees",
        "roles": ["Accountant"],
    },
    {
        "key": "principal",
        "name": "Principal Portal",
        "description": "Leadership view: performance, people, teaching operation, approval queues and financial summary.",
        "href": "/final-results",
        "roles": ["Principal"],
    },
    {
        "key": "registrar",
        "name": "Registrar Portal",
        "description": "Admissions lifecycle: inquiries, admission, records, allocation, transfers, documents and IDs.",
        "href": "/admissions",
        "roles": ["Registrar"],
    },
    {
        "key": "examiner",
        "name": "Examination Controller",
        "description": "Exam pipeline: date sheet, marks, award sheets, result compilation, grading and report cards.",
        "href": "/exams",
        "roles": ["Examiner"],
    },
    {
        "key": "receptionist",
        "name": "Receptionist Portal",
        "description": "Front desk: visitors, phone calls, appointments, inquiries and student search.",
        "href": "/front-desk",
        "roles": ["Receptionist"],
    },
    {
        "key": "transport",
        "name": "Transport Manager",
        "description": "Fleet: routes, stops, vehicles, drivers, maintenance, bus attendance and transport fees.",
        "href": "/transport",
        "roles": ["Transport Manager"],
    },
    {
        "key": "librarian",
        "name": "Librarian Portal",
        "description": "Library desk: book catalog, issue and return, overdue books and the fine book.",
        "href": "/library/issue",
        "roles": ["Librarian"],
    },
    {
        "key": "platform",
        "name": "Platform Super Admin",
        "description": "Above the schools: tenants, plans, subscriptions, billing, payments and support.",
        "href": "/platform/subscriptions",
        "roles": [],
        "platform_only": True,
    },
]


def _user_row(user: User) -> PortalUser:
    return PortalUser(
        id=user.id,
        username=user.username,
        name=f"{user.first_name} {user.last_name}".strip(),
        is_active=user.is_active,
        is_school_admin=user.is_school_admin,
        is_superuser=user.is_superuser,
        roles=sorted(user.role_names),
        active_role=user.role.name if user.role else None,
        school_id=user.school_id,
        school_name=user.school.name if user.school else None,
    )


@router.get("/", response_model=PortalDirectory)
def list_portals(
    school_id: int | None = Query(None, description="Platform superadmin only: focus one school."),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_user")),
):
    """Every portal of the school with the logins that can open it.

    A school admin always sees their own school and never sees the platform
    portal; only the platform superadmin (the login with no school) may widen
    the scope to every school or focus a single one with ?school_id=.
    """
    is_platform = current_user.is_superuser and current_user.school_id is None
    scope = school_id if is_platform else current_user.school_id

    stmt = (
        select(User)
        .options(selectinload(User.school), selectinload(User.roles), selectinload(User.role))
        .order_by(User.last_name, User.first_name, User.username)
    )
    if scope is not None:
        stmt = stmt.where(User.school_id == scope)
    users = db.execute(stmt).scalars().all()

    # The platform layer: the same predicate the /platform router guards
    # with, so this list never claims a login that cannot open it.
    platform_users: list[User] = []
    if is_platform:
        platform_users = (
            db.execute(
                select(User)
                .where(User.is_superuser.is_(True), User.school_id.is_(None))
                .options(selectinload(User.school))
                .order_by(User.last_name, User.first_name, User.username)
            )
            .scalars()
            .all()
        )

    # Role name -> logins holding it (union of assigned and active roles).
    by_role: dict[str, list[User]] = {}
    for user in users:
        for name in user.role_names:
            by_role.setdefault(name, []).append(user)

    # Permission breadth of each role, for the "N permissions" stat.
    roles = db.execute(select(Role).options(selectinload(Role.permissions))).scalars().all()
    perms_by_role = {r.name: {p.codename for p in r.permissions} for r in roles}
    all_perms: set[str] = set().union(*perms_by_role.values()) if perms_by_role else set()

    portals: list[Portal] = []
    for spec in PORTALS:
        platform_only = bool(spec.get("platform_only"))
        if platform_only and not is_platform:
            continue

        if platform_only:
            members = platform_users
            permission_count = len(all_perms)
        else:
            picked: dict[int, User] = {}
            for role_name in spec["roles"]:
                for user in by_role.get(role_name, []):
                    picked[user.id] = user
            members = sorted(picked.values(), key=lambda u: (u.last_name.lower(), u.first_name.lower()))
            permission_count = len(
                set().union(*(perms_by_role.get(role_name, set()) for role_name in spec["roles"]))
            )

        rows = [_user_row(u) for u in members]
        portals.append(
            Portal(
                key=spec["key"],
                name=spec["name"],
                description=spec["description"],
                href=spec["href"],
                roles=list(spec["roles"]),
                platform_only=platform_only,
                permission_count=permission_count,
                user_count=len(rows),
                active_count=sum(1 for r in rows if r.is_active),
                users=rows,
            )
        )

    scope_school: School | None = db.get(School, scope) if scope is not None else None
    active = sum(1 for u in users if u.is_active)
    return PortalDirectory(
        portals=portals,
        total_users=len(users),
        active_users=active,
        locked_users=len(users) - active,
        multi_role_users=sum(1 for u in users if len(u.role_names) > 1),
        scope_school_id=scope,
        scope_school_name=scope_school.name if scope_school else None,
    )
