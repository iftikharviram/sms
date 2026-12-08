"""One place where routers ask "may this login see this student / section?".

Students only ever see themselves, parents only their children and teachers
only the sections they were actually assigned - routers re-use these two
helpers instead of trusting a student_id / section_id that React sends in.
"""

from sqlalchemy.orm import Session

from app.models.student import Student
from app.models.user import User


def teacher_section_scope(db: Session, user: User) -> set[int] | None:
    """Sections a Teacher login may work with.

    Returns None for logins this rule does not apply to (superuser, Admin and
    every non-teacher role - they are gated by their own permission checks), an
    empty set for a Teacher login whose profile is not linked/assigned yet.
    """
    if user.is_superuser:
        return None
    if user.has_role("Admin", "Principal"):
        # Oversight roles read the whole school even when they also teach.
        return None
    if not user.has_role("Teacher"):
        return None
    from app.services.leave import get_teacher_for_user, get_teacher_section_ids

    teacher = get_teacher_for_user(db, user.id)
    if teacher is None:
        return set()
    return set(get_teacher_section_ids(db, teacher.id))


def can_view_student(db: Session, user: User, student: Student) -> bool:
    """True when this login may open this student's record at all."""
    if user.is_superuser:
        return True
    if user.has_role("Admin"):
        return True

    from app.services.leave import get_children_for_user, get_family_for_user, get_parent_for_user, get_student_for_user

    if user.has_role("Student"):
        me = get_student_for_user(db, user.id)
        if me and me.id == student.id:
            return True
        # A dual Student+Teacher account keeps going: their teaching scope
        # below may still open this record. A plain student stops here.
        if not user.has_role("Teacher"):
            return False
    if get_parent_for_user(db, user.id) or get_family_for_user(db, user.id):
        if any(c.id == student.id for c in get_children_for_user(db, user.id)):
            return True
        if not user.has_role("Teacher"):
            return False
    if user.has_role("Teacher"):
        sections = teacher_section_scope(db, user)
        if sections is None:
            return True
        return student.section_id in sections
    # Every other login here is school staff (Admin, Accountant, Principal,
    # Registrar, custom roles) that already passed the router's
    # `view_student` permission check - the permission is the gate.
    return True
