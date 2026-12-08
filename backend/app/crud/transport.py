from datetime import date

from sqlalchemy.orm import Session, joinedload

from app.models.student import Student
from app.models.transport import StudentTransportAssignment as Assignment
from app.models.transport import TransportRoute, TransportStop, TransportVehicle
from app.schemas.transport import (
    StudentTransportInput,
    TransportAssignmentCreate,
    TransportAssignmentUpdate,
    TransportRouteCreate,
    TransportRouteUpdate,
    TransportStopCreate,
    TransportStopUpdate,
    TransportVehicleCreate,
    TransportVehicleUpdate,
)


def get_route(db: Session, route_id: int) -> TransportRoute | None:
    return db.query(TransportRoute).options(joinedload(TransportRoute.stops)).filter(TransportRoute.id == route_id).first()


def get_routes(db: Session, school_id: int) -> list[TransportRoute]:
    return (
        db.query(TransportRoute)
        .options(joinedload(TransportRoute.stops))
        .filter(TransportRoute.school_id == school_id)
        .order_by(TransportRoute.name)
        .all()
    )


def create_route(db: Session, data: TransportRouteCreate, school_id: int) -> TransportRoute:
    route = TransportRoute(**data.model_dump(), school_id=school_id)
    db.add(route)
    db.commit()
    db.refresh(route)
    return route


def update_route(db: Session, route: TransportRoute, data: TransportRouteUpdate) -> TransportRoute:
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(route, field, value)
    db.commit()
    db.refresh(route)
    return route


def delete_route(db: Session, route: TransportRoute) -> None:
    db.delete(route)
    db.commit()


def get_stop(db: Session, stop_id: int) -> TransportStop | None:
    return db.query(TransportStop).filter(TransportStop.id == stop_id).first()


def get_stops(db: Session, school_id: int, route_id: int | None = None) -> list[TransportStop]:
    query = db.query(TransportStop).filter(TransportStop.school_id == school_id)
    if route_id is not None:
        query = query.filter(TransportStop.route_id == route_id)
    return query.order_by(TransportStop.order_index, TransportStop.name).all()


def create_stop(db: Session, data: TransportStopCreate, school_id: int) -> TransportStop:
    stop = TransportStop(**data.model_dump(), school_id=school_id)
    db.add(stop)
    db.commit()
    db.refresh(stop)
    return stop


def update_stop(db: Session, stop: TransportStop, data: TransportStopUpdate) -> TransportStop:
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(stop, field, value)
    db.commit()
    db.refresh(stop)
    return stop


def delete_stop(db: Session, stop: TransportStop) -> None:
    db.delete(stop)
    db.commit()


def get_vehicle(db: Session, vehicle_id: int) -> TransportVehicle | None:
    return db.query(TransportVehicle).filter(TransportVehicle.id == vehicle_id).first()


def get_vehicles(db: Session, school_id: int) -> list[TransportVehicle]:
    return (
        db.query(TransportVehicle)
        .filter(TransportVehicle.school_id == school_id)
        .order_by(TransportVehicle.registration_no)
        .all()
    )


def create_vehicle(db: Session, data: TransportVehicleCreate, school_id: int) -> TransportVehicle:
    vehicle = TransportVehicle(**data.model_dump(), school_id=school_id)
    db.add(vehicle)
    db.commit()
    db.refresh(vehicle)
    return vehicle


def update_vehicle(db: Session, vehicle: TransportVehicle, data: TransportVehicleUpdate) -> TransportVehicle:
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(vehicle, field, value)
    db.commit()
    db.refresh(vehicle)
    return vehicle


def delete_vehicle(db: Session, vehicle: TransportVehicle) -> None:
    db.delete(vehicle)
    db.commit()


def effective_transport_fee(assignment: Assignment) -> float:
    """Monthly fee: custom override, else stop charge, else route standard charge."""
    if assignment.fee_mode == "custom" and assignment.custom_fee is not None:
        return float(assignment.custom_fee)
    if assignment.stop is not None:
        return float(assignment.stop.monthly_fee)
    return float(assignment.route.monthly_fee)


def active_assignment_for(db: Session, student_id: int, on_date: date | None = None) -> Assignment | None:
    """The student's currently effective transport assignment (started, not ended, still active)."""
    on_date = on_date or date.today()
    return (
        db.query(Assignment)
        .options(
            joinedload(Assignment.route),
            joinedload(Assignment.stop),
            joinedload(Assignment.vehicle),
        )
        .filter(
            Assignment.student_id == student_id,
            Assignment.is_active == True,  # noqa: E712
            Assignment.start_date <= on_date,
            (Assignment.end_date.is_(None)) | (Assignment.end_date >= on_date),
        )
        .order_by(Assignment.start_date.desc(), Assignment.id.desc())
        .first()
    )


def _validate_route_stop_vehicle(db: Session, school_id: int, route_id: int, stop_id: int | None, vehicle_id: int | None) -> TransportRoute:
    route = db.query(TransportRoute).filter(TransportRoute.id == route_id, TransportRoute.school_id == school_id).first()
    if not route:
        raise ValueError("Transport route not found")
    if stop_id is not None:
        stop = db.query(TransportStop).filter(TransportStop.id == stop_id, TransportStop.school_id == school_id).first()
        if not stop or stop.route_id != route.id:
            raise ValueError("Transport stop not found for this route")
    if vehicle_id is not None:
        vehicle = db.query(TransportVehicle).filter(TransportVehicle.id == vehicle_id, TransportVehicle.school_id == school_id).first()
        if not vehicle:
            raise ValueError("Transport vehicle not found")
    return route


def _validate_fee_mode(fee_mode: str, custom_fee: float | None) -> None:
    if fee_mode not in ("route", "custom"):
        raise ValueError("fee_mode must be 'route' or 'custom'")
    if fee_mode == "custom" and custom_fee is None:
        raise ValueError("custom_fee is required when fee_mode is 'custom'")


def _close_active_assignments(db: Session, student_id: int, school_id: int, before_date: date) -> None:
    """End the student's other active assignments the day before a new one starts (route changes keep history)."""
    others = (
        db.query(Assignment)
        .filter(
            Assignment.student_id == student_id,
            Assignment.school_id == school_id,
            Assignment.is_active == True,  # noqa: E712
        )
        .all()
    )
    for other in others:
        other.is_active = False
        if other.end_date is None or other.end_date >= before_date:
            other.end_date = before_date.fromordinal(before_date.toordinal() - 1)


def create_assignment(db: Session, data: TransportAssignmentCreate, school_id: int) -> Assignment:
    student = db.query(Student).filter(Student.id == data.student_id, Student.school_id == school_id).first()
    if not student:
        raise ValueError("Student not found")
    _validate_fee_mode(data.fee_mode, data.custom_fee)
    _validate_route_stop_vehicle(db, school_id, data.route_id, data.stop_id, data.vehicle_id)

    start_date = data.start_date or date.today()
    _close_active_assignments(db, data.student_id, school_id, start_date)

    assignment = Assignment(
        student_id=data.student_id,
        route_id=data.route_id,
        stop_id=data.stop_id,
        vehicle_id=data.vehicle_id,
        fee_mode=data.fee_mode,
        custom_fee=data.custom_fee,
        start_date=start_date,
        notes=data.notes,
        is_active=True,
        school_id=school_id,
    )
    db.add(assignment)
    db.commit()
    db.refresh(assignment)
    return assignment


def update_assignment(db: Session, assignment: Assignment, data: TransportAssignmentUpdate) -> Assignment:
    update_data = data.model_dump(exclude_unset=True)

    fee_mode = update_data.get("fee_mode", assignment.fee_mode)
    custom_fee = update_data.get("custom_fee", assignment.custom_fee)
    if "fee_mode" in update_data or "custom_fee" in update_data:
        _validate_fee_mode(fee_mode, custom_fee)

    route_id = update_data.get("route_id", assignment.route_id)
    stop_id = update_data.get("stop_id", assignment.stop_id)
    vehicle_id = update_data.get("vehicle_id", assignment.vehicle_id)
    if any(k in update_data for k in ("route_id", "stop_id", "vehicle_id")):
        _validate_route_stop_vehicle(db, assignment.school_id, route_id, stop_id, vehicle_id)

    for field, value in update_data.items():
        setattr(assignment, field, value)
    db.commit()
    db.refresh(assignment)
    return assignment


def delete_assignment(db: Session, assignment: Assignment) -> None:
    db.delete(assignment)
    db.commit()


def assignment_to_response(assignment: Assignment) -> dict:
    return {
        "id": assignment.id,
        "student_id": assignment.student_id,
        "student_name": f"{assignment.student.first_name} {assignment.student.last_name}" if assignment.student else None,
        "student_no": assignment.student.student_id if assignment.student else None,
        "route_id": assignment.route_id,
        "route_name": assignment.route.name if assignment.route else None,
        "stop_id": assignment.stop_id,
        "stop_name": assignment.stop.name if assignment.stop else None,
        "vehicle_id": assignment.vehicle_id,
        "vehicle_registration": assignment.vehicle.registration_no if assignment.vehicle else None,
        "driver_name": assignment.vehicle.driver_name if assignment.vehicle else None,
        "driver_phone": assignment.vehicle.driver_phone if assignment.vehicle else None,
        "fee_mode": assignment.fee_mode,
        "custom_fee": assignment.custom_fee,
        "monthly_fee": effective_transport_fee(assignment) if assignment.route else 0.0,
        "start_date": assignment.start_date,
        "end_date": assignment.end_date,
        "is_active": assignment.is_active,
        "notes": assignment.notes,
        "school_id": assignment.school_id,
        "created_at": assignment.created_at,
        "updated_at": assignment.updated_at,
    }


def get_assignments(
    db: Session,
    school_id: int,
    student_id: int | None = None,
    route_id: int | None = None,
    active_only: bool = False,
) -> list[Assignment]:
    query = (
        db.query(Assignment)
        .options(
            joinedload(Assignment.route),
            joinedload(Assignment.stop),
            joinedload(Assignment.vehicle),
            joinedload(Assignment.student),
        )
        .filter(Assignment.school_id == school_id)
    )
    if student_id is not None:
        query = query.filter(Assignment.student_id == student_id)
    if route_id is not None:
        query = query.filter(Assignment.route_id == route_id)
    if active_only:
        today = date.today()
        query = query.filter(
            Assignment.is_active == True,  # noqa: E712
            Assignment.start_date <= today,
            (Assignment.end_date.is_(None)) | (Assignment.end_date >= today),
        )
    return query.order_by(Assignment.id.desc()).all()


def validate_transport_input(db: Session, school_id: int, data: StudentTransportInput) -> None:
    """Validate a transport arrangement before any rows are written (raises ValueError)."""
    _validate_fee_mode(data.fee_mode, data.custom_fee)
    _validate_route_stop_vehicle(db, school_id, data.route_id, data.stop_id, data.vehicle_id)


def create_student_transport(db: Session, student: Student, data: StudentTransportInput) -> Assignment:
    """Attach a transport arrangement when a student is admitted (used by student creation)."""
    create_data = TransportAssignmentCreate(
        student_id=student.id,
        route_id=data.route_id,
        stop_id=data.stop_id,
        vehicle_id=data.vehicle_id,
        fee_mode=data.fee_mode,
        custom_fee=data.custom_fee,
        start_date=data.start_date,
        notes=data.notes,
    )
    return create_assignment(db, create_data, student.school_id)
