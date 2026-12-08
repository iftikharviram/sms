from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.deps import require_permission
from app.crud.fee_operations import sync_transport_fee
from app.crud.student import get_student
from app.crud.transport import (
    active_assignment_for,
    assignment_to_response,
    create_assignment,
    create_route,
    create_stop,
    create_vehicle,
    delete_assignment,
    delete_route,
    delete_stop,
    delete_vehicle,
    effective_transport_fee,
    get_assignments,
    get_route,
    get_routes,
    get_stop,
    get_stops,
    get_vehicle,
    get_vehicles,
    update_assignment,
    update_route,
    update_stop,
    update_vehicle,
    validate_transport_input,
)
from app.models.academic_year import AcademicYear
from app.models.fee_head import FeeHead
from app.models.school_class import SchoolClass
from app.models.student import Student
from app.models.student_fee_assignment import StudentFeeAssignment
from app.models.transport import (
    StudentTransportAssignment,
    TransportAttendance,
    TransportDriver,
    TransportMaintenance,
    TransportRoute,
    TransportStop,
    TransportVehicle,
)
from app.models.user import User
from app.schemas.transport import (
    StudentTransportInput,
    TransportAssignmentCreate,
    TransportAssignmentResponse,
    TransportAssignmentUpdate,
    TransportAttendanceResponse,
    TransportAttendanceSheet,
    TransportAttendanceUpdate,
    TransportDashboard,
    TransportDriverCreate,
    TransportDriverResponse,
    TransportDriverUpdate,
    TransportFeeAssignmentRow,
    TransportMaintenanceCreate,
    TransportMaintenanceResponse,
    TransportMaintenanceUpdate,
    TransportRosterRow,
    TransportRouteCreate,
    TransportRouteResponse,
    TransportRouteUpdate,
    TransportStopCreate,
    TransportStopResponse,
    TransportStopUpdate,
    TransportVehicleCreate,
    TransportVehicleResponse,
    TransportVehicleUpdate,
)

router = APIRouter(prefix="/transport", tags=["Transport"])

# Allowed values for the Transport Manager Portal's own tables.
DRIVER_STATUSES = ("active", "on_leave", "inactive")
MAINTENANCE_TYPES = ("service", "oil_change", "tyres", "repair", "insurance", "fitness", "other")
MAINTENANCE_STATUSES = ("scheduled", "in_progress", "completed")
ATTENDANCE_STATUSES = ("present", "absent")
# The scheduled fee line this module keeps in sync (see crud/fee_operations).
TRANSPORT_FEE_HEAD = "Transport Fee"


def _school_error(exc: ValueError) -> HTTPException:
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


def _sync_student_fee(db: Session, student_id: int, school_id: int) -> None:
    """Re-sync the student's scheduled Transport Fee after a transport change."""
    student = get_student(db, student_id)
    if not student or student.school_id != school_id:
        return
    if not student.class_id:
        return
    school_class = db.query(SchoolClass).filter(SchoolClass.id == student.class_id).first()
    if not school_class:
        return
    academic_year = db.query(AcademicYear).filter(AcademicYear.id == school_class.academic_year_id).first()
    if not academic_year:
        return
    sync_transport_fee(db, student, academic_year.id)
    db.commit()


def _sync_students_for_route(db: Session, route_id: int, school_id: int) -> None:
    """Re-sync every student with an active assignment on this route (fee changes propagate)."""
    today = date.today()
    student_ids = [
        row[0]
        for row in db.query(StudentTransportAssignment.student_id)
        .filter(
            StudentTransportAssignment.route_id == route_id,
            StudentTransportAssignment.school_id == school_id,
            StudentTransportAssignment.is_active == True,  # noqa: E712
            StudentTransportAssignment.start_date <= today,
            (StudentTransportAssignment.end_date.is_(None)) | (StudentTransportAssignment.end_date >= today),
        )
        .distinct()
        .all()
    ]
    for sid in student_ids:
        _sync_student_fee(db, sid, school_id)


def _sync_students_for_stop(db: Session, stop_id: int, school_id: int) -> None:
    """Re-sync every student assigned to this stop (stop fee changes)."""
    today = date.today()
    student_ids = [
        row[0]
        for row in db.query(StudentTransportAssignment.student_id)
        .filter(
            StudentTransportAssignment.stop_id == stop_id,
            StudentTransportAssignment.school_id == school_id,
            StudentTransportAssignment.is_active == True,  # noqa: E712
            StudentTransportAssignment.start_date <= today,
            (StudentTransportAssignment.end_date.is_(None)) | (StudentTransportAssignment.end_date >= today),
        )
        .distinct()
        .all()
    ]
    for sid in student_ids:
        _sync_student_fee(db, sid, school_id)


# ---------------------------------------------------------------- Routes


@router.get("/routes", response_model=list[TransportRouteResponse])
def list_routes(db: Session = Depends(get_db), current_user: User = Depends(require_permission("view_transport"))):
    return get_routes(db, current_user.school_id)


@router.post("/routes", response_model=TransportRouteResponse, status_code=status.HTTP_201_CREATED)
def create_new_route(
    data: TransportRouteCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_transport")),
):
    return create_route(db, data, current_user.school_id)


@router.patch("/routes/{route_id}", response_model=TransportRouteResponse)
def update_existing_route(
    route_id: int,
    data: TransportRouteUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_transport")),
):
    route = get_route(db, route_id)
    if not route or route.school_id != current_user.school_id:
        raise HTTPException(status_code=404, detail="Route not found")
    route = update_route(db, route, data)
    if "monthly_fee" in data.model_dump(exclude_unset=True):
        _sync_students_for_route(db, route_id, current_user.school_id)
    return route


@router.delete("/routes/{route_id}")
def delete_existing_route(
    route_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("delete_transport"))
):
    route = get_route(db, route_id)
    if not route or route.school_id != current_user.school_id:
        raise HTTPException(status_code=404, detail="Route not found")
    in_use = db.query(StudentTransportAssignment.id).filter(StudentTransportAssignment.route_id == route_id).first()
    if in_use:
        raise HTTPException(
            status_code=409, detail="Cannot delete: students are assigned to this route. End their assignments first."
        )
    delete_route(db, route)
    return {"message": "Route deleted"}


# ---------------------------------------------------------------- Stops


@router.get("/stops", response_model=list[TransportStopResponse])
def list_stops(
    route_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_transport")),
):
    return get_stops(db, current_user.school_id, route_id=route_id)


@router.post("/stops", response_model=TransportStopResponse, status_code=status.HTTP_201_CREATED)
def create_new_stop(
    data: TransportStopCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_transport")),
):
    route = get_route(db, data.route_id)
    if not route or route.school_id != current_user.school_id:
        raise HTTPException(status_code=404, detail="Route not found")
    return create_stop(db, data, current_user.school_id)


@router.patch("/stops/{stop_id}", response_model=TransportStopResponse)
def update_existing_stop(
    stop_id: int,
    data: TransportStopUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_transport")),
):
    stop = get_stop(db, stop_id)
    if not stop or stop.school_id != current_user.school_id:
        raise HTTPException(status_code=404, detail="Stop not found")
    stop = update_stop(db, stop, data)
    if "monthly_fee" in data.model_dump(exclude_unset=True):
        _sync_students_for_stop(db, stop_id, current_user.school_id)
    return stop


@router.delete("/stops/{stop_id}")
def delete_existing_stop(
    stop_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("delete_transport"))
):
    stop = get_stop(db, stop_id)
    if not stop or stop.school_id != current_user.school_id:
        raise HTTPException(status_code=404, detail="Stop not found")
    route_id = stop.route_id
    delete_stop(db, stop)
    # Assignments that pointed at this stop now fall back to the route fee.
    _sync_students_for_route(db, route_id, current_user.school_id)
    return {"message": "Stop deleted"}


# ---------------------------------------------------------------- Vehicles


@router.get("/vehicles", response_model=list[TransportVehicleResponse])
def list_vehicles(db: Session = Depends(get_db), current_user: User = Depends(require_permission("view_transport"))):
    return get_vehicles(db, current_user.school_id)


@router.post("/vehicles", response_model=TransportVehicleResponse, status_code=status.HTTP_201_CREATED)
def create_new_vehicle(
    data: TransportVehicleCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_transport")),
):
    return create_vehicle(db, data, current_user.school_id)


@router.patch("/vehicles/{vehicle_id}", response_model=TransportVehicleResponse)
def update_existing_vehicle(
    vehicle_id: int,
    data: TransportVehicleUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_transport")),
):
    vehicle = get_vehicle(db, vehicle_id)
    if not vehicle or vehicle.school_id != current_user.school_id:
        raise HTTPException(status_code=404, detail="Vehicle not found")
    return update_vehicle(db, vehicle, data)


@router.delete("/vehicles/{vehicle_id}")
def delete_existing_vehicle(
    vehicle_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("delete_transport"))
):
    vehicle = get_vehicle(db, vehicle_id)
    if not vehicle or vehicle.school_id != current_user.school_id:
        raise HTTPException(status_code=404, detail="Vehicle not found")
    delete_vehicle(db, vehicle)
    return {"message": "Vehicle deleted"}


# ---------------------------------------------------------------- Student assignments


@router.get("/assignments", response_model=list[TransportAssignmentResponse])
def list_assignments(
    student_id: int | None = None,
    route_id: int | None = None,
    active_only: bool = False,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_transport")),
):
    assignments = get_assignments(
        db, current_user.school_id, student_id=student_id, route_id=route_id, active_only=active_only
    )
    return [TransportAssignmentResponse(**assignment_to_response(a)) for a in assignments]


@router.get("/assignments/active/{student_id}", response_model=TransportAssignmentResponse | None)
def read_active_assignment(
    student_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("view_transport"))
):
    student = get_student(db, student_id)
    if not student or student.school_id != current_user.school_id:
        raise HTTPException(status_code=404, detail="Student not found")
    assignment = active_assignment_for(db, student_id)
    if not assignment:
        return None
    return TransportAssignmentResponse(**assignment_to_response(assignment))


@router.post("/assignments", response_model=TransportAssignmentResponse, status_code=status.HTTP_201_CREATED)
def create_new_assignment(
    data: TransportAssignmentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_transport")),
):
    try:
        validate_transport_input(
            db,
            current_user.school_id,
            StudentTransportInput(
                route_id=data.route_id,
                stop_id=data.stop_id,
                vehicle_id=data.vehicle_id,
                fee_mode=data.fee_mode,
                custom_fee=data.custom_fee,
            ),
        )
        _check_vehicle_capacity(db, current_user.school_id, data.vehicle_id, exclude_student_id=data.student_id)
        assignment = create_assignment(db, data, current_user.school_id)
    except ValueError as exc:
        raise _school_error(exc) from exc
    _sync_student_fee(db, data.student_id, current_user.school_id)
    db.refresh(assignment)
    return TransportAssignmentResponse(**assignment_to_response(assignment))


@router.patch("/assignments/{assignment_id}", response_model=TransportAssignmentResponse)
def update_existing_assignment(
    assignment_id: int,
    data: TransportAssignmentUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_transport")),
):
    assignment = (
        db.query(StudentTransportAssignment)
        .filter(
            StudentTransportAssignment.id == assignment_id,
            StudentTransportAssignment.school_id == current_user.school_id,
        )
        .first()
    )
    if not assignment:
        raise HTTPException(status_code=404, detail="Assignment not found")
    update_data = data.model_dump(exclude_unset=True)
    target_vehicle = update_data.get("vehicle_id", assignment.vehicle_id)
    try:
        _check_vehicle_capacity(db, current_user.school_id, target_vehicle, exclude_assignment_id=assignment_id)
        assignment = update_assignment(db, assignment, data)
    except ValueError as exc:
        raise _school_error(exc) from exc
    _sync_student_fee(db, assignment.student_id, current_user.school_id)
    assignment = db.query(StudentTransportAssignment).filter(StudentTransportAssignment.id == assignment_id).first()
    return TransportAssignmentResponse(**assignment_to_response(assignment))


@router.delete("/assignments/{assignment_id}")
def delete_existing_assignment(
    assignment_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("delete_transport")),
):
    assignment = (
        db.query(StudentTransportAssignment)
        .filter(
            StudentTransportAssignment.id == assignment_id,
            StudentTransportAssignment.school_id == current_user.school_id,
        )
        .first()
    )
    if not assignment:
        raise HTTPException(status_code=404, detail="Assignment not found")
    student_id = assignment.student_id
    delete_assignment(db, assignment)
    _sync_student_fee(db, student_id, current_user.school_id)
    return {"message": "Assignment deleted"}


@router.get("/fee-preview/{student_id}")
def preview_student_fee(
    student_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("view_transport"))
):
    """Effective monthly transport fee the student would be charged right now."""
    student = get_student(db, student_id)
    if not student or student.school_id != current_user.school_id:
        raise HTTPException(status_code=404, detail="Student not found")
    assignment = active_assignment_for(db, student_id)
    if not assignment:
        return {
            "student_id": student_id,
            "uses_transport": False,
            "monthly_fee": 0.0,
            "route_name": None,
            "stop_name": None,
        }
    return {
        "student_id": student_id,
        "uses_transport": True,
        "monthly_fee": effective_transport_fee(assignment),
        "route_name": assignment.route.name if assignment.route else None,
        "stop_name": assignment.stop.name if assignment.stop else None,
    }


# ---------------------------------------------------------------- Capacity


def _check_vehicle_capacity(
    db: Session,
    school_id: int,
    vehicle_id: int | None,
    exclude_assignment_id: int | None = None,
    exclude_student_id: int | None = None,
) -> None:
    """Refuse a seat on a vehicle that is already full (409).

    Counts assignments that are active and effective today. The caller may
    exclude the assignment being updated (so re-saving it does not trip its own
    check) or the student being re-allocated (their prior seat is closed by the
    new assignment, so it must not count against the vehicle either).
    """
    if vehicle_id is None:
        return
    vehicle = get_vehicle(db, vehicle_id)
    if not vehicle or vehicle.school_id != school_id:
        return  # existence is validated elsewhere (validate_transport_input)
    if not vehicle.capacity:
        return  # no capacity recorded = unlimited
    today = func.current_date()
    query = db.query(func.count(StudentTransportAssignment.id)).filter(
        StudentTransportAssignment.vehicle_id == vehicle_id,
        StudentTransportAssignment.school_id == school_id,
        StudentTransportAssignment.is_active == True,  # noqa: E712
        StudentTransportAssignment.start_date <= today,
        (StudentTransportAssignment.end_date.is_(None)) | (StudentTransportAssignment.end_date >= today),
    )
    if exclude_assignment_id is not None:
        query = query.filter(StudentTransportAssignment.id != exclude_assignment_id)
    if exclude_student_id is not None:
        query = query.filter(StudentTransportAssignment.student_id != exclude_student_id)
    taken = int(query.scalar() or 0)
    if taken >= vehicle.capacity:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Vehicle {vehicle.registration_no} is at capacity ({vehicle.capacity} seats)",
        )


# ---------------------------------------------------------------- Dashboard


@router.get("/dashboard", response_model=TransportDashboard)
def transport_dashboard(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_dashboard")),
):
    """The fleet at a glance: what runs, what it earns, what needs work."""
    school_id = current_user.school_id
    today = func.current_date()

    def count(model, *extra):
        query = db.query(func.count(model.id)).filter(model.school_id == school_id)
        for clause in extra:
            query = query.filter(clause)
        return int(query.scalar() or 0)

    active_clause = (
        StudentTransportAssignment.is_active == True,  # noqa: E712
        StudentTransportAssignment.start_date <= today,
        (StudentTransportAssignment.end_date.is_(None)) | (StudentTransportAssignment.end_date >= today),
    )

    kpis = {
        "routes": count(TransportRoute),
        "stops": count(TransportStop),
        "vehicles": count(TransportVehicle),
        "drivers_active": count(TransportDriver, TransportDriver.status == "active"),
        "assignments_active": count(StudentTransportAssignment, *active_clause),
        "students_on_transport": int(
            db.query(func.count(func.distinct(StudentTransportAssignment.student_id)))
            .filter(StudentTransportAssignment.school_id == school_id, *active_clause)
            .scalar()
            or 0
        ),
        "maintenance_open": count(TransportMaintenance, TransportMaintenance.status.in_(("scheduled", "in_progress"))),
        "maintenance_due": count(
            TransportMaintenance,
            TransportMaintenance.status != "completed",
            TransportMaintenance.next_due_date.isnot(None),
            TransportMaintenance.next_due_date <= today,
        ),
        "attendance_today": count(TransportAttendance, TransportAttendance.attendance_date == today),
    }

    # Monthly transport revenue, summed Python-side over effective fees
    # (custom override > stop charge > route standard).
    active_assignments = get_assignments(db, school_id, active_only=True)
    monthly_fee_total = float(sum(effective_transport_fee(a) for a in active_assignments if a.route))

    due_maintenance = (
        db.query(TransportMaintenance)
        .options(joinedload(TransportMaintenance.vehicle), joinedload(TransportMaintenance.recorder))
        .filter(
            TransportMaintenance.school_id == school_id,
            TransportMaintenance.status != "completed",
            TransportMaintenance.next_due_date.isnot(None),
            TransportMaintenance.next_due_date <= today,
        )
        .order_by(TransportMaintenance.next_due_date, TransportMaintenance.id)
        .limit(5)
        .all()
    )

    vehicles = get_vehicles(db, school_id)
    load_counts = dict(
        db.query(StudentTransportAssignment.vehicle_id, func.count(StudentTransportAssignment.id))
        .filter(StudentTransportAssignment.school_id == school_id, *active_clause)
        .filter(StudentTransportAssignment.vehicle_id.isnot(None))
        .group_by(StudentTransportAssignment.vehicle_id)
        .all()
    )
    vehicle_load = [
        {
            "vehicle_id": v.id,
            "registration_no": v.registration_no,
            "capacity": v.capacity,
            "assigned": int(load_counts.get(v.id, 0)),
        }
        for v in vehicles
    ]

    return TransportDashboard(
        kpis=kpis,
        monthly_fee_total=monthly_fee_total,
        due_maintenance=[TransportMaintenanceResponse.model_validate(m) for m in due_maintenance],
        vehicle_load=vehicle_load,
        recent_assignments=[TransportAssignmentResponse(**assignment_to_response(a)) for a in active_assignments[:5]],
        quick_actions=[
            {"label": "New route", "href": "/transport"},
            {"label": "Add vehicle", "href": "/transport"},
            {"label": "Add driver", "href": "/transport/drivers"},
            {"label": "Book maintenance", "href": "/transport/maintenance"},
            {"label": "Mark attendance", "href": "/transport/attendance"},
            {"label": "Transport fees", "href": "/transport/fees"},
        ],
    )


# ---------------------------------------------------------------- Drivers


def _mirror_driver_onto_vehicle(db: Session, driver: TransportDriver) -> None:
    """Keep a linked vehicle's denormalised driver contact in step."""
    if driver.vehicle_id is None:
        return
    vehicle = get_vehicle(db, driver.vehicle_id)
    if not vehicle:
        return
    vehicle.driver_name = driver.name
    vehicle.driver_phone = driver.phone


@router.get("/drivers", response_model=list[TransportDriverResponse])
def list_drivers(
    vehicle_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_transport")),
):
    query = (
        db.query(TransportDriver)
        .options(joinedload(TransportDriver.vehicle))
        .filter(TransportDriver.school_id == current_user.school_id)
    )
    if vehicle_id is not None:
        query = query.filter(TransportDriver.vehicle_id == vehicle_id)
    return query.order_by(TransportDriver.name).all()


@router.post("/drivers", response_model=TransportDriverResponse, status_code=status.HTTP_201_CREATED)
def create_new_driver(
    data: TransportDriverCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_transport")),
):
    if data.status not in DRIVER_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"status must be one of {', '.join(DRIVER_STATUSES)}",
        )
    if data.vehicle_id is not None:
        vehicle = get_vehicle(db, data.vehicle_id)
        if not vehicle or vehicle.school_id != current_user.school_id:
            raise HTTPException(status_code=404, detail="Vehicle not found")
    driver = TransportDriver(**data.model_dump(), school_id=current_user.school_id)
    db.add(driver)
    db.flush()
    _mirror_driver_onto_vehicle(db, driver)
    db.commit()
    db.refresh(driver)
    return driver


@router.patch("/drivers/{driver_id}", response_model=TransportDriverResponse)
def update_existing_driver(
    driver_id: int,
    data: TransportDriverUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_transport")),
):
    driver = (
        db.query(TransportDriver)
        .filter(TransportDriver.id == driver_id, TransportDriver.school_id == current_user.school_id)
        .first()
    )
    if not driver:
        raise HTTPException(status_code=404, detail="Driver not found")
    update_data = data.model_dump(exclude_unset=True)
    if "status" in update_data and update_data["status"] not in DRIVER_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"status must be one of {', '.join(DRIVER_STATUSES)}",
        )
    if "vehicle_id" in update_data and update_data["vehicle_id"] is not None:
        vehicle = get_vehicle(db, update_data["vehicle_id"])
        if not vehicle or vehicle.school_id != current_user.school_id:
            raise HTTPException(status_code=404, detail="Vehicle not found")
    for field, value in update_data.items():
        setattr(driver, field, value)
    _mirror_driver_onto_vehicle(db, driver)
    db.commit()
    db.refresh(driver)
    return driver


@router.delete("/drivers/{driver_id}")
def delete_existing_driver(
    driver_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("delete_transport"))
):
    driver = (
        db.query(TransportDriver)
        .filter(TransportDriver.id == driver_id, TransportDriver.school_id == current_user.school_id)
        .first()
    )
    if not driver:
        raise HTTPException(status_code=404, detail="Driver not found")
    db.delete(driver)
    db.commit()
    return {"message": "Driver deleted"}


# ---------------------------------------------------------------- Maintenance


@router.get("/maintenance", response_model=list[TransportMaintenanceResponse])
def list_maintenance(
    vehicle_id: int | None = None,
    maintenance_status: str | None = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_maintenance")),
):
    query = (
        db.query(TransportMaintenance)
        .options(joinedload(TransportMaintenance.vehicle), joinedload(TransportMaintenance.recorder))
        .filter(TransportMaintenance.school_id == current_user.school_id)
    )
    if vehicle_id is not None:
        query = query.filter(TransportMaintenance.vehicle_id == vehicle_id)
    if maintenance_status is not None:
        query = query.filter(TransportMaintenance.status == maintenance_status)
    return query.order_by(TransportMaintenance.service_date.desc(), TransportMaintenance.id.desc()).all()


@router.post("/maintenance", response_model=TransportMaintenanceResponse, status_code=status.HTTP_201_CREATED)
def create_new_maintenance(
    data: TransportMaintenanceCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_maintenance")),
):
    if data.maintenance_type not in MAINTENANCE_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"maintenance_type must be one of {', '.join(MAINTENANCE_TYPES)}",
        )
    if data.status not in MAINTENANCE_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"status must be one of {', '.join(MAINTENANCE_STATUSES)}",
        )
    vehicle = get_vehicle(db, data.vehicle_id)
    if not vehicle or vehicle.school_id != current_user.school_id:
        raise HTTPException(status_code=404, detail="Vehicle not found")
    record = TransportMaintenance(**data.model_dump(), recorded_by=current_user.id, school_id=current_user.school_id)
    db.add(record)
    db.commit()
    db.refresh(record)
    return record


@router.patch("/maintenance/{record_id}", response_model=TransportMaintenanceResponse)
def update_existing_maintenance(
    record_id: int,
    data: TransportMaintenanceUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_maintenance")),
):
    record = (
        db.query(TransportMaintenance)
        .filter(TransportMaintenance.id == record_id, TransportMaintenance.school_id == current_user.school_id)
        .first()
    )
    if not record:
        raise HTTPException(status_code=404, detail="Maintenance record not found")
    update_data = data.model_dump(exclude_unset=True)
    if "maintenance_type" in update_data and update_data["maintenance_type"] not in MAINTENANCE_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"maintenance_type must be one of {', '.join(MAINTENANCE_TYPES)}",
        )
    if "status" in update_data and update_data["status"] not in MAINTENANCE_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"status must be one of {', '.join(MAINTENANCE_STATUSES)}",
        )
    for field, value in update_data.items():
        setattr(record, field, value)
    db.commit()
    db.refresh(record)
    return record


# ---------------------------------------------------------------- Attendance


@router.get("/attendance", response_model=list[TransportAttendanceResponse])
def list_attendance(
    attendance_date: date | None = Query(default=None, alias="date"),
    route_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_transportattendance")),
):
    day = attendance_date or date.today()
    query = (
        db.query(TransportAttendance)
        .options(
            joinedload(TransportAttendance.student),
            joinedload(TransportAttendance.route),
            joinedload(TransportAttendance.vehicle),
            joinedload(TransportAttendance.recorder),
        )
        .filter(TransportAttendance.school_id == current_user.school_id, TransportAttendance.attendance_date == day)
    )
    if route_id is not None:
        query = query.filter(TransportAttendance.route_id == route_id)
    return query.order_by(TransportAttendance.id).all()


@router.get("/attendance/roster", response_model=list[TransportRosterRow])
def attendance_roster(
    attendance_date: date | None = Query(default=None, alias="date"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_transportattendance")),
):
    """Students riding today with their mark for the date merged in (if any)."""
    day = attendance_date or date.today()
    today = func.current_date()
    assignments = (
        db.query(StudentTransportAssignment)
        .options(
            joinedload(StudentTransportAssignment.student),
            joinedload(StudentTransportAssignment.route),
            joinedload(StudentTransportAssignment.stop),
            joinedload(StudentTransportAssignment.vehicle),
        )
        .filter(
            StudentTransportAssignment.school_id == current_user.school_id,
            StudentTransportAssignment.is_active == True,  # noqa: E712
            StudentTransportAssignment.start_date <= today,
            (StudentTransportAssignment.end_date.is_(None)) | (StudentTransportAssignment.end_date >= today),
        )
        .order_by(StudentTransportAssignment.id)
        .all()
    )
    marks = {
        m.student_id: m
        for m in db.query(TransportAttendance)
        .filter(
            TransportAttendance.school_id == current_user.school_id,
            TransportAttendance.attendance_date == day,
        )
        .all()
    }
    seen: set[int] = set()
    rows: list[TransportRosterRow] = []
    for assignment in assignments:
        if assignment.student_id in seen:
            continue  # one row per student even if history overlaps
        seen.add(assignment.student_id)
        student = assignment.student
        mark = marks.get(assignment.student_id)
        rows.append(
            TransportRosterRow(
                student_id=assignment.student_id,
                student_name=f"{student.first_name} {student.last_name}" if student else "",
                student_no=student.student_id if student else None,
                class_name=student.school_class.name if student and student.school_class else None,
                route_id=assignment.route_id,
                route_name=assignment.route.name if assignment.route else None,
                stop_name=assignment.stop.name if assignment.stop else None,
                vehicle_id=assignment.vehicle_id,
                vehicle_registration=assignment.vehicle.registration_no if assignment.vehicle else None,
                attendance_id=mark.id if mark else None,
                status=mark.status if mark else None,
                notes=mark.notes if mark else None,
            )
        )
    return rows


@router.post("/attendance", response_model=list[TransportAttendanceResponse], status_code=status.HTTP_201_CREATED)
def save_attendance_sheet(
    sheet: TransportAttendanceSheet,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_transportattendance")),
):
    """Bulk-save a day's sheet: one upsert per student on (student, date)."""
    day = sheet.attendance_date
    school_id = current_user.school_id
    saved: list[TransportAttendance] = []
    seen: set[int] = set()
    for item in sheet.items:
        if item.student_id in seen:
            continue
        seen.add(item.student_id)
        if item.status not in ATTENDANCE_STATUSES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"status must be one of {', '.join(ATTENDANCE_STATUSES)}",
            )
        student = get_student(db, item.student_id)
        if not student or student.school_id != school_id:
            raise HTTPException(status_code=404, detail="Student not found")
        assignment = active_assignment_for(db, item.student_id, on_date=day)
        record = (
            db.query(TransportAttendance)
            .filter(
                TransportAttendance.student_id == item.student_id,
                TransportAttendance.attendance_date == day,
            )
            .first()
        )
        if record:
            record.status = item.status
            record.notes = item.notes
            record.recorded_by = current_user.id
            if assignment:
                record.route_id = assignment.route_id
                record.vehicle_id = assignment.vehicle_id
        else:
            record = TransportAttendance(
                attendance_date=day,
                student_id=item.student_id,
                status=item.status,
                route_id=assignment.route_id if assignment else None,
                vehicle_id=assignment.vehicle_id if assignment else None,
                notes=item.notes,
                recorded_by=current_user.id,
                school_id=school_id,
            )
            db.add(record)
        saved.append(record)
    db.commit()
    for record in saved:
        db.refresh(record)
    return saved


@router.patch("/attendance/{attendance_id}", response_model=TransportAttendanceResponse)
def update_existing_attendance(
    attendance_id: int,
    data: TransportAttendanceUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_transportattendance")),
):
    record = (
        db.query(TransportAttendance)
        .filter(TransportAttendance.id == attendance_id, TransportAttendance.school_id == current_user.school_id)
        .first()
    )
    if not record:
        raise HTTPException(status_code=404, detail="Attendance record not found")
    update_data = data.model_dump(exclude_unset=True)
    if "status" in update_data and update_data["status"] not in ATTENDANCE_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"status must be one of {', '.join(ATTENDANCE_STATUSES)}",
        )
    for field, value in update_data.items():
        setattr(record, field, value)
    record.recorded_by = current_user.id
    db.commit()
    db.refresh(record)
    return record


# ---------------------------------------------------------------- Fee assignments


@router.get("/fee-assignments", response_model=list[TransportFeeAssignmentRow])
def list_fee_assignments(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_transport")),
):
    """Who rides, what they pay, and whether the scheduled fee line agrees."""
    school_id = current_user.school_id
    head = db.query(FeeHead).filter(FeeHead.name == TRANSPORT_FEE_HEAD, FeeHead.school_id == school_id).first()
    fee_lines: dict[int, StudentFeeAssignment] = {}
    if head:
        for line in (
            db.query(StudentFeeAssignment)
            .filter(StudentFeeAssignment.fee_head_id == head.id, StudentFeeAssignment.school_id == school_id)
            .all()
        ):
            current = fee_lines.get(line.student_id)
            if current is None or (line.is_active and not current.is_active):
                fee_lines[line.student_id] = line

    rows: list[TransportFeeAssignmentRow] = []
    for assignment in get_assignments(db, school_id):
        student = assignment.student
        line = fee_lines.get(assignment.student_id)
        rows.append(
            TransportFeeAssignmentRow(
                student_id=assignment.student_id,
                student_name=f"{student.first_name} {student.last_name}" if student else "",
                student_no=student.student_id if student else None,
                class_name=student.school_class.name if student and student.school_class else None,
                route_name=assignment.route.name if assignment.route else None,
                stop_name=assignment.stop.name if assignment.stop else None,
                vehicle_registration=assignment.vehicle.registration_no if assignment.vehicle else None,
                fee_mode=assignment.fee_mode,
                custom_fee=assignment.custom_fee,
                monthly_fee=effective_transport_fee(assignment) if assignment.route else 0.0,
                assignment_id=assignment.id,
                is_active=bool(assignment.is_active),
                start_date=assignment.start_date,
                end_date=assignment.end_date,
                fee_line_amount=float(line.amount) if line else None,
                fee_line_active=bool(line.is_active) if line else None,
            )
        )
    return rows
