from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, Field


class TransportRouteCreate(BaseModel):
    name: str
    description: str | None = None
    monthly_fee: float = Field(default=0.0, ge=0)


class TransportRouteUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    monthly_fee: float | None = Field(default=None, ge=0)


class TransportRouteResponse(BaseModel):
    id: int
    name: str
    description: str | None = None
    monthly_fee: float
    school_id: int
    stops: list[TransportStopResponse] = []
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class TransportStopCreate(BaseModel):
    route_id: int
    name: str
    monthly_fee: float = Field(default=0.0, ge=0)
    order_index: int = 0


class TransportStopUpdate(BaseModel):
    name: str | None = None
    monthly_fee: float | None = Field(default=None, ge=0)
    order_index: int | None = None


class TransportStopResponse(BaseModel):
    id: int
    name: str
    monthly_fee: float
    order_index: int
    route_id: int
    school_id: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class TransportVehicleCreate(BaseModel):
    registration_no: str
    model: str | None = None
    capacity: int | None = None
    driver_name: str | None = None
    driver_phone: str | None = None


class TransportVehicleUpdate(BaseModel):
    registration_no: str | None = None
    model: str | None = None
    capacity: int | None = None
    driver_name: str | None = None
    driver_phone: str | None = None


class TransportVehicleResponse(BaseModel):
    id: int
    registration_no: str
    model: str | None = None
    capacity: int | None = None
    driver_name: str | None = None
    driver_phone: str | None = None
    school_id: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class StudentTransportInput(BaseModel):
    """Transport arrangement passed when creating a student."""

    route_id: int
    stop_id: int | None = None
    vehicle_id: int | None = None
    fee_mode: str = "route"  # route | custom
    custom_fee: float | None = Field(default=None, ge=0)
    start_date: date | None = None
    notes: str | None = None


class TransportAssignmentCreate(StudentTransportInput):
    student_id: int


class TransportAssignmentUpdate(BaseModel):
    route_id: int | None = None
    stop_id: int | None = None
    vehicle_id: int | None = None
    fee_mode: str | None = None  # route | custom
    custom_fee: float | None = Field(default=None, ge=0)
    start_date: date | None = None
    end_date: date | None = None
    is_active: bool | None = None
    notes: str | None = None


class TransportAssignmentResponse(BaseModel):
    id: int
    student_id: int
    student_name: str | None = None
    student_no: str | None = None
    route_id: int
    route_name: str | None = None
    stop_id: int | None = None
    stop_name: str | None = None
    vehicle_id: int | None = None
    vehicle_registration: str | None = None
    driver_name: str | None = None
    driver_phone: str | None = None
    fee_mode: str
    custom_fee: float | None = None
    monthly_fee: float = 0.0
    start_date: date
    end_date: date | None = None
    is_active: bool
    notes: str | None = None
    school_id: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class TransportDriverCreate(BaseModel):
    name: str
    phone: str | None = None
    license_no: str | None = None
    license_expiry: date | None = None
    experience_years: int | None = Field(default=None, ge=0, le=60)
    status: str = "active"  # active | on_leave | inactive
    vehicle_id: int | None = None
    notes: str | None = None


class TransportDriverUpdate(BaseModel):
    name: str | None = None
    phone: str | None = None
    license_no: str | None = None
    license_expiry: date | None = None
    experience_years: int | None = Field(default=None, ge=0, le=60)
    status: str | None = None
    vehicle_id: int | None = None
    notes: str | None = None


class TransportDriverResponse(BaseModel):
    id: int
    name: str
    phone: str | None = None
    license_no: str | None = None
    license_expiry: date | None = None
    experience_years: int | None = None
    status: str
    vehicle_id: int | None = None
    vehicle_registration: str | None = None
    notes: str | None = None
    school_id: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# --------------------------------------------------------------- maintenance


class TransportMaintenanceCreate(BaseModel):
    vehicle_id: int
    maintenance_type: str  # service | oil_change | tyres | repair | insurance | fitness | other
    description: str | None = None
    cost: float = Field(default=0.0, ge=0)
    service_date: date
    status: str = "scheduled"  # scheduled | in_progress | completed
    next_due_date: date | None = None
    vendor: str | None = None
    notes: str | None = None


class TransportMaintenanceUpdate(BaseModel):
    maintenance_type: str | None = None
    description: str | None = None
    cost: float | None = Field(default=None, ge=0)
    service_date: date | None = None
    status: str | None = None
    next_due_date: date | None = None
    vendor: str | None = None
    notes: str | None = None


class TransportMaintenanceResponse(BaseModel):
    id: int
    vehicle_id: int
    vehicle_registration: str | None = None
    maintenance_type: str
    description: str | None = None
    cost: float
    service_date: date
    status: str
    next_due_date: date | None = None
    vendor: str | None = None
    notes: str | None = None
    recorded_by_name: str | None = None
    school_id: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# --------------------------------------------------------------- attendance


class TransportAttendanceMark(BaseModel):
    """One student's mark on the day's sheet."""

    student_id: int
    status: str  # present | absent (validated in the handler)
    notes: str | None = None


class TransportAttendanceSheet(BaseModel):
    """Bulk save: the whole bus marked in one request."""

    attendance_date: date
    items: list[TransportAttendanceMark] = Field(min_length=1, max_length=500)


class TransportAttendanceUpdate(BaseModel):
    status: str | None = None  # present | absent
    notes: str | None = None
    route_id: int | None = None
    vehicle_id: int | None = None


class TransportAttendanceResponse(BaseModel):
    id: int
    attendance_date: date
    student_id: int
    student_name: str | None = None
    student_no: str | None = None
    status: str
    route_id: int | None = None
    route_name: str | None = None
    vehicle_id: int | None = None
    vehicle_registration: str | None = None
    notes: str | None = None
    recorded_by_name: str | None = None
    school_id: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class TransportRosterRow(BaseModel):
    """One student on the day's roster, with their existing mark (if any)."""

    student_id: int
    student_name: str
    student_no: str | None = None
    class_name: str | None = None
    route_id: int | None = None
    route_name: str | None = None
    stop_name: str | None = None
    vehicle_id: int | None = None
    vehicle_registration: str | None = None
    attendance_id: int | None = None
    status: str | None = None
    notes: str | None = None


# ------------------------------------------------------------ fee assignment


class TransportFeeAssignmentRow(BaseModel):
    """Who rides, what they are charged, and whether the fee line agrees."""

    student_id: int
    student_name: str
    student_no: str | None = None
    class_name: str | None = None
    route_name: str | None = None
    stop_name: str | None = None
    vehicle_registration: str | None = None
    fee_mode: str
    custom_fee: float | None = None
    monthly_fee: float = 0.0
    assignment_id: int
    is_active: bool
    start_date: date
    end_date: date | None = None
    # The scheduled `Transport Fee` line in student_fee_assignments (if synced).
    fee_line_amount: float | None = None
    fee_line_active: bool | None = None


# ---------------------------------------------------------------- dashboard


class TransportDashboard(BaseModel):
    kpis: dict[str, int]
    monthly_fee_total: float
    due_maintenance: list[TransportMaintenanceResponse]
    vehicle_load: list[dict]
    recent_assignments: list[TransportAssignmentResponse]
    quick_actions: list[dict]


TransportRouteResponse.model_rebuild()
