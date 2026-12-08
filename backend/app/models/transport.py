from datetime import date

from sqlalchemy import Date, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin


class TransportRoute(Base, TimestampMixin):
    """A school transport route with its standard monthly charge."""

    __tablename__ = "transport_routes"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    monthly_fee: Mapped[float] = mapped_column(Float, default=0.0)

    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)

    school = relationship("School")
    stops = relationship(
        "TransportStop", back_populates="route", cascade="all, delete-orphan", order_by="TransportStop.order_index"
    )

    __table_args__ = (UniqueConstraint("name", "school_id", name="uq_transport_route_name_school"),)

    def __repr__(self) -> str:
        return f"<TransportRoute {self.name}>"


class TransportStop(Base, TimestampMixin):
    """A stop belonging to a route; each stop can have its own monthly charge."""

    __tablename__ = "transport_stops"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    monthly_fee: Mapped[float] = mapped_column(Float, default=0.0)
    order_index: Mapped[int] = mapped_column(Integer, default=0)

    route_id: Mapped[int] = mapped_column(
        ForeignKey("transport_routes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)

    route = relationship("TransportRoute", back_populates="stops")

    __table_args__ = (UniqueConstraint("name", "route_id", name="uq_transport_stop_name_route"),)

    def __repr__(self) -> str:
        return f"<TransportStop {self.name}>"


class TransportVehicle(Base, TimestampMixin):
    """A school transport vehicle with driver contact details."""

    __tablename__ = "transport_vehicles"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    registration_no: Mapped[str] = mapped_column(String(30), nullable=False)
    model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    capacity: Mapped[int | None] = mapped_column(Integer, nullable=True)
    driver_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    driver_phone: Mapped[str | None] = mapped_column(String(20), nullable=True)

    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)

    school = relationship("School")

    __table_args__ = (UniqueConstraint("registration_no", "school_id", name="uq_transport_vehicle_reg_school"),)

    def __repr__(self) -> str:
        return f"<TransportVehicle {self.registration_no}>"


class StudentTransportAssignment(Base, TimestampMixin):
    """Which transport arrangement a student uses, and at what monthly fee.

    The effective monthly fee is: custom_fee (when fee_mode == "custom"),
    else the stop's monthly_fee, else the route's standard monthly_fee.
    """

    __tablename__ = "student_transport_assignments"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    fee_mode: Mapped[str] = mapped_column(String(10), default="route")  # route | custom
    custom_fee: Mapped[float | None] = mapped_column(Float, nullable=True)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    is_active: Mapped[bool] = mapped_column(default=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True)
    route_id: Mapped[int] = mapped_column(
        ForeignKey("transport_routes.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    stop_id: Mapped[int | None] = mapped_column(ForeignKey("transport_stops.id", ondelete="SET NULL"), nullable=True)
    vehicle_id: Mapped[int | None] = mapped_column(
        ForeignKey("transport_vehicles.id", ondelete="SET NULL"), nullable=True
    )
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)

    student = relationship("Student", back_populates="transport_assignments")
    route = relationship("TransportRoute")
    stop = relationship("TransportStop")
    vehicle = relationship("TransportVehicle")

    def __repr__(self) -> str:
        return f"<StudentTransportAssignment student={self.student_id} route={self.route_id}>"


class TransportDriver(Base, TimestampMixin):
    """A driver on the school's fleet roster.

    Vehicles keep their own `driver_name` / `driver_phone` columns (the
    original denormalised contact fields the transport page writes); when a
    driver is linked to a vehicle those columns are mirrored from this record
    so anything reading the vehicle still sees who is behind the wheel.
    """

    __tablename__ = "transport_drivers"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    license_no: Mapped[str | None] = mapped_column(String(50), nullable=True)
    license_expiry: Mapped[date | None] = mapped_column(Date, nullable=True)
    experience_years: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # active | on_leave | inactive
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    # The vehicle this driver currently drives (optional - a driver may be spare).
    vehicle_id: Mapped[int | None] = mapped_column(
        ForeignKey("transport_vehicles.id", ondelete="SET NULL"), nullable=True, index=True
    )

    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)

    school = relationship("School")
    vehicle = relationship("TransportVehicle")

    @property
    def vehicle_registration(self) -> str | None:
        return self.vehicle.registration_no if self.vehicle else None

    def __repr__(self) -> str:
        return f"<TransportDriver {self.name} {self.status}>"


class TransportMaintenance(Base, TimestampMixin):
    """One maintenance event on one vehicle: scheduled, under way or done.

    The desk books the slot (`scheduled`), marks it under way, then closes it
    with what it cost - `next_due_date` is what rolls onto the dashboard as
    "due" while the record is still open.
    """

    __tablename__ = "transport_maintenance"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    vehicle_id: Mapped[int] = mapped_column(
        ForeignKey("transport_vehicles.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # service | oil_change | tyres | repair | insurance | fitness | other
    maintenance_type: Mapped[str] = mapped_column(String(30), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    cost: Mapped[float] = mapped_column(Float, default=0.0)
    service_date: Mapped[date] = mapped_column(Date, nullable=False)
    # scheduled | in_progress | completed
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="scheduled")
    next_due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    vendor: Mapped[str | None] = mapped_column(String(100), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    recorded_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)

    school = relationship("School")
    vehicle = relationship("TransportVehicle")
    recorder = relationship("User", foreign_keys=[recorded_by])

    @property
    def vehicle_registration(self) -> str | None:
        return self.vehicle.registration_no if self.vehicle else None

    @property
    def recorded_by_name(self) -> str | None:
        if not self.recorder:
            return None
        return f"{self.recorder.first_name} {self.recorder.last_name}".strip() or self.recorder.username

    def __repr__(self) -> str:
        return f"<TransportMaintenance {self.maintenance_type} vehicle={self.vehicle_id} {self.status}>"


class TransportAttendance(Base, TimestampMixin):
    """Did this student ride the bus on this date? (present | absent)

    One row per student per date (unique), denormalised with the route and
    vehicle of the ride so a day's sheet filters without joins back through
    the assignment history.
    """

    __tablename__ = "transport_attendance"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    attendance_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True)
    # present | absent
    status: Mapped[str] = mapped_column(String(10), nullable=False)
    route_id: Mapped[int | None] = mapped_column(
        ForeignKey("transport_routes.id", ondelete="SET NULL"), nullable=True, index=True
    )
    vehicle_id: Mapped[int | None] = mapped_column(
        ForeignKey("transport_vehicles.id", ondelete="SET NULL"), nullable=True, index=True
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    recorded_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)

    school = relationship("School")
    student = relationship("Student")
    route = relationship("TransportRoute")
    vehicle = relationship("TransportVehicle")
    recorder = relationship("User", foreign_keys=[recorded_by])

    __table_args__ = (UniqueConstraint("student_id", "attendance_date", name="uq_transport_attendance_student_day"),)

    @property
    def student_name(self) -> str | None:
        if not self.student:
            return None
        return f"{self.student.first_name} {self.student.last_name}".strip()

    @property
    def student_no(self) -> str | None:
        return self.student.student_id if self.student else None

    @property
    def route_name(self) -> str | None:
        return self.route.name if self.route else None

    @property
    def vehicle_registration(self) -> str | None:
        return self.vehicle.registration_no if self.vehicle else None

    @property
    def recorded_by_name(self) -> str | None:
        if not self.recorder:
            return None
        return f"{self.recorder.first_name} {self.recorder.last_name}".strip() or self.recorder.username

    def __repr__(self) -> str:
        return f"<TransportAttendance {self.attendance_date} student={self.student_id} {self.status}>"
