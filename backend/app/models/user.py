from sqlalchemy import Boolean, ForeignKey, String, event, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin
from app.models.role import user_roles


class User(Base, TimestampMixin):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    email: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    username: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    first_name: Mapped[str] = mapped_column(String(100), nullable=False)
    last_name: Mapped[str] = mapped_column(String(100), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_superuser: Mapped[bool] = mapped_column(Boolean, default=False)
    # Set on the school-admin login the superadmin creates with a new school.
    is_school_admin: Mapped[bool] = mapped_column(Boolean, default=False)

    role_id: Mapped[int | None] = mapped_column(ForeignKey("roles.id", ondelete="SET NULL"), nullable=True)
    role = relationship("Role", back_populates="users", lazy="selectin")

    # Every portal role this login holds (union source for permission checks).
    # `role_id` above is only the ACTIVE one that picks the dashboard.
    # foreign_keys is required: user_roles also carries assigned_by -> users.
    roles = relationship(
        "Role",
        secondary=user_roles,
        primaryjoin="User.id == user_roles.c.user_id",
        secondaryjoin="Role.id == user_roles.c.role_id",
        lazy="selectin",
        order_by="Role.id",
        overlaps="role",
    )

    school_id: Mapped[int | None] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=True)
    school = relationship("School", back_populates="users")

    @property
    def role_names(self) -> set[str]:
        """Names of every assigned role (never empty for a working login)."""
        names = {r.name for r in self.roles}
        if self.role is not None:
            names.add(self.role.name)
        return names

    @property
    def all_permissions(self) -> set[str]:
        """Union of the permission codenames across every assigned role.

        A person with several roles gets the combined capability set - the
        central rule of the multi-role RBAC model.
        """
        codenames: set[str] = set()
        for r in self.roles:
            codenames.update(p.codename for p in r.permissions)
        if self.role is not None:
            codenames.update(p.codename for p in self.role.permissions)
        return codenames

    def has_role(self, *names: str) -> bool:
        """True when any assigned role matches one of ``names``."""
        mine = self.role_names
        return any(n in mine for n in names)

    def has_permission(self, codename: str) -> bool:
        return codename in self.all_permissions

    def __repr__(self) -> str:
        return f"<User {self.username}>"


@event.listens_for(User, "after_insert")
def _seed_active_role(mapper, connection, target: User) -> None:
    """A brand-new login starts with its active role already assigned.

    Keeps `user_roles` in step with `users.role_id` at INSERT time so a user
    created through any of the user-creation paths (crud, school signup,
    registrar) is immediately visible to the multi-role permission union.
    """
    if target.role_id is None:
        return
    connection.execute(
        pg_insert(user_roles)
        .values(user_id=target.id, role_id=target.role_id, assigned_by=None)
        .on_conflict_do_nothing(index_elements=["user_id", "role_id"])
    )


def backfill_user_roles(connection) -> int:
    """Copy every `users.role_id` into `user_roles` (idempotent, startup).

    Existing single-role logins keep working exactly as before; the row just
    makes their historical role part of the assigned-roles set. Returns how
    many rows were added.
    """
    result = connection.execute(
        pg_insert(user_roles)
        .from_select(
            ["user_id", "role_id"],
            select(User.id, User.role_id).where(User.role_id.is_not(None)),
        )
        .on_conflict_do_nothing(index_elements=["user_id", "role_id"])
    )
    return result.rowcount or 0
