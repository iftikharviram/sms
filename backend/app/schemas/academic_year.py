from datetime import date, datetime

from pydantic import BaseModel, model_validator


class AcademicYearBase(BaseModel):
    name: str
    start_date: date
    end_date: date
    is_current: bool = False


class AcademicYearCreate(AcademicYearBase):
    @model_validator(mode="after")
    def _dates_must_span_a_year(self) -> "AcademicYearCreate":
        # An end date on or before the start would produce a year that is
        # already over the moment it is created - and automatic billing would
        # refuse it as expired, which reads like a scheduler bug rather than a
        # typo. Reject it where the user can still see the form.
        if self.end_date <= self.start_date:
            raise ValueError(
                f"End date ({self.end_date.isoformat()}) must be after the "
                f"start date ({self.start_date.isoformat()})"
            )
        return self


class AcademicYearUpdate(BaseModel):
    name: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    is_current: bool | None = None


class AcademicYearResponse(AcademicYearBase):
    id: int
    school_id: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
