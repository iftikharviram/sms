from datetime import datetime

from pydantic import BaseModel, EmailStr, Field, field_validator

# The language a campus teaches in; the default every new question/paper takes.
MEDIUMS = ("english", "urdu")


class SchoolBase(BaseModel):
    name: str
    code: str
    # 1-3 digit numeric campus/branch code: the first block of the fee-challan PSID
    campus_code: str | None = Field(default=None, pattern=r"^\d{1,3}$")
    address: str | None = None
    phone: str | None = None
    email: str | None = None
    logo_url: str | None = None
    show_fees_to_students: bool = True
    is_active: bool = True


class SchoolCreate(SchoolBase):
    # School-admin login created together with the school on the superadmin's
    # "Add School" form. Both or neither - an admin needs an ID *and* a password.
    admin_username: str | None = Field(default=None, min_length=3, max_length=100, pattern=r"^[A-Za-z0-9._-]+$")
    admin_password: str | None = Field(default=None, min_length=6, max_length=128)
    admin_email: EmailStr | None = None
    admin_first_name: str | None = None
    admin_last_name: str | None = None


class SchoolUpdate(BaseModel):
    name: str | None = None
    campus_code: str | None = Field(default=None, pattern=r"^\d{1,3}$")
    address: str | None = None
    phone: str | None = None
    email: str | None = None
    logo_url: str | None = None
    show_fees_to_students: bool | None = None
    # Monthly fee billing: TRUE = the scheduler generates invoices + challans
    # unattended on the 1st. FALSE (default) = a human clicks the buttons.
    auto_billing_enabled: bool | None = None
    # Registrar Portal: TRUE = the Principal/School Admin gives the final
    # yes on an admission, FALSE = the Registrar may approve directly.
    admission_requires_approval: bool | None = None
    # Examination slips: TRUE = withhold a student's own slip while their fee
    # balance is outstanding. FALSE (default) = slips are never withheld.
    exam_slip_withhold_unpaid: bool | None = None
    # Instruction medium (`english` | `urdu`): the DEFAULT new questions and
    # papers inherit. It never rewrites questions already in the bank - that
    # is what lets a bilingual campus keep both.
    medium: str | None = None
    is_active: bool | None = None

    @field_validator("medium")
    @classmethod
    def _medium(cls, value: str | None) -> str | None:
        if value is None:
            return value
        cleaned = value.strip().lower()
        if cleaned not in MEDIUMS:
            raise ValueError(f"medium must be one of {MEDIUMS}")
        return cleaned


class SchoolAdminInfo(BaseModel):
    """The school-admin account belonging to a school (never exposes the hash)."""

    school_id: int
    id: int
    username: str
    email: str
    first_name: str
    last_name: str
    is_active: bool


class SchoolAdminCreate(BaseModel):
    username: str = Field(min_length=3, max_length=100, pattern=r"^[A-Za-z0-9._-]+$")
    password: str = Field(min_length=6, max_length=128)
    email: EmailStr | None = None
    first_name: str | None = None
    last_name: str | None = None


class SchoolAdminUpdate(BaseModel):
    """Superadmin actions on one school's admin login: reset the ID,
    reset the password, or deactivate/activate the account."""

    username: str | None = Field(default=None, min_length=3, max_length=100, pattern=r"^[A-Za-z0-9._-]+$")
    password: str | None = Field(default=None, min_length=6, max_length=128)
    is_active: bool | None = None


class SchoolResponse(SchoolBase):
    id: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
