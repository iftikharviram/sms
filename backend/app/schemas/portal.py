from pydantic import BaseModel


class PortalUser(BaseModel):
    """One login as it appears under a portal it can open."""

    id: int
    username: str
    name: str
    is_active: bool
    is_school_admin: bool
    is_superuser: bool
    # Every role this login holds - a multi-role login shows up under EACH
    # portal its roles open, which is the union model made visible.
    roles: list[str]
    active_role: str | None = None
    school_id: int | None = None
    school_name: str | None = None


class Portal(BaseModel):
    key: str
    name: str
    description: str
    # The portal's representative route. The frontend colours the card from
    # hueFor(href), so a portal is always drawn in the colour of its own
    # pages rather than a colour chosen twice.
    href: str
    # Role names that open this portal (empty for the platform layer).
    roles: list[str]
    # Only True for the platform portal, which a school admin never sees.
    platform_only: bool = False
    permission_count: int = 0
    user_count: int = 0
    active_count: int = 0
    users: list[PortalUser] = []


class PortalDirectory(BaseModel):
    portals: list[Portal]
    total_users: int = 0
    active_users: int = 0
    locked_users: int = 0
    multi_role_users: int = 0
    # Null means "every school" - only the platform superadmin gets that.
    scope_school_id: int | None = None
    scope_school_name: str | None = None
