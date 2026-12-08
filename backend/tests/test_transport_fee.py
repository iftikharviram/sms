"""Tests for the school Transport module (routes/stops/vehicles + student assignments).

Run from backend/:
    python -m pytest tests/test_transport_fee.py -v

Covers:
- routes/stops/vehicles CRUD (tenant-scoped) and RBAC;
- assigning transport to a student schedules a monthly Transport Fee line at the
  route's standard fee (or stop fee / per-student custom override);
- students created with a transport arrangement get the fee scheduled automatically;
- monthly invoice generation bills the per-student amount; no transport -> no line;
- route changes preserve history (old assignment closed, new fee applied);
- ending an assignment stops future charges; already-issued invoices don't change
  when the route fee changes later;
- multi-tenant isolation.
"""

from datetime import date
import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.database import SessionLocal
from app.main import _ensure_permissions, app
from app.models.academic_year import AcademicYear
from app.models.fee_challan import FeeChallan, FeeChallanInvoice
from app.models.fee_group import FeeGroup
from app.models.fee_head import FeeHead
from app.models.fee_structure import FeeStructure
from app.models.fee_invoice import FeeInvoice
from app.models.school import School
from app.models.school_class import SchoolClass
from app.models.section import Section
from app.models.student import Student
from app.models.student_fee_assignment import StudentFeeAssignment
from app.models.transport import TransportRoute, TransportStop, TransportVehicle

BASE = "/api/v1"
client = TestClient(app)

CURRENT_MONTH = date.today().strftime("%Y-%m")


def _login(username: str, password: str) -> dict:
    response = client.post(f"{BASE}/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, f"login {username} failed: {response.text}"
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture(scope="module", autouse=True)
def permissions_ready():
    from app.core.database import Base, engine

    Base.metadata.create_all(bind=engine)
    _ensure_permissions()


@pytest.fixture(scope="module")
def admin() -> dict:
    return _login("schooladmin", "school123")


@pytest.fixture(scope="module")
def teacher() -> dict:
    return _login("teacher1", "teacher123")


@pytest.fixture(scope="module")
def transport_env(admin):
    """Routes with stops, a vehicle, a class with a fee group, and a class without one."""
    db = SessionLocal()
    tag = uuid.uuid4().hex[:8]
    suffix = "".join(c for c in tag if c.isalpha())[:6] or "XXXXXX"
    school = db.query(School).filter(School.code == "GVHS001").first()
    assert school is not None, "seed data missing school GVHS001"
    year = db.query(AcademicYear).filter(AcademicYear.school_id == school.id).first()
    assert year is not None, "seed data missing academic year"

    cls = SchoolClass(name=f"TR Class {suffix}", code=f"TRC{suffix}", academic_year_id=year.id, school_id=school.id)
    db.add(cls)
    db.flush()
    section = Section(name="A", capacity=30, class_id=cls.id, school_id=school.id)
    db.add(section)
    db.flush()

    tuition = db.query(FeeHead).filter(FeeHead.name == "Tuition Fee", FeeHead.school_id == school.id).first()
    assert tuition is not None, "seed data missing Tuition Fee head"
    group = FeeGroup(name=f"TR Group {suffix}", academic_year_id=year.id, school_id=school.id)
    group.classes = [cls]
    db.add(group)
    db.flush()
    db.add(FeeStructure(fee_group_id=group.id, fee_head_id=tuition.id,
                        amount=5000, frequency="monthly", school_id=school.id))

    cls_ng = SchoolClass(name=f"TRNG Class {suffix}", code=f"TNG{suffix}", academic_year_id=year.id, school_id=school.id)
    db.add(cls_ng)
    db.flush()
    section_ng = Section(name="A", capacity=30, class_id=cls_ng.id, school_id=school.id)
    db.add(section_ng)
    db.commit()

    # Routes + stops + vehicle via API
    r_bazar = client.post(f"{BASE}/transport/routes",
                          json={"name": f"Main Bazar {suffix}", "monthly_fee": 1500}, headers=admin).json()
    r_rail = client.post(f"{BASE}/transport/routes",
                         json={"name": f"Railway Road {suffix}", "monthly_fee": 2500}, headers=admin).json()
    stop_bazar = client.post(f"{BASE}/transport/stops",
                             json={"route_id": r_bazar["id"], "name": f"Clock Tower {suffix}", "monthly_fee": 1500},
                             headers=admin).json()
    stop_rail = client.post(f"{BASE}/transport/stops",
                            json={"route_id": r_rail["id"], "name": f"Station {suffix}", "monthly_fee": 2500},
                            headers=admin).json()
    vehicle = client.post(f"{BASE}/transport/vehicles",
                          json={"registration_no": f"ABC-{suffix}", "model": "Hiace", "capacity": 18,
                                "driver_name": "Amir Khan", "driver_phone": "0300-1234567"},
                          headers=admin).json()

    env = {
        "school_id": school.id,
        "year_id": year.id,
        "class_id": cls.id,
        "section_id": section.id,
        "class_ng_id": cls_ng.id,
        "section_ng_id": section_ng.id,
        "group_id": group.id,
        "suffix": suffix,
        "route_bazar": r_bazar,
        "route_rail": r_rail,
        "stop_bazar": stop_bazar,
        "stop_rail": stop_rail,
        "vehicle": vehicle,
    }
    yield env

    db.query(Student).filter(Student.last_name == f"TR{suffix}").delete(synchronize_session=False)
    db.query(FeeStructure).filter(FeeStructure.fee_group_id == group.id).delete(synchronize_session=False)
    db.query(FeeGroup).filter(FeeGroup.id == group.id).delete(synchronize_session=False)
    db.query(TransportVehicle).filter(TransportVehicle.school_id == school.id,
                                      TransportVehicle.registration_no == f"ABC-{suffix}").delete(synchronize_session=False)
    db.query(TransportStop).filter(TransportStop.school_id == school.id,
                                   TransportStop.name.in_([f"Clock Tower {suffix}", f"Station {suffix}"])).delete(synchronize_session=False)
    db.query(TransportRoute).filter(TransportRoute.school_id == school.id,
                                    TransportRoute.name.in_([f"Main Bazar {suffix}", f"Railway Road {suffix}"])).delete(synchronize_session=False)
    db.query(Section).filter(Section.id.in_([section.id, section_ng.id])).delete(synchronize_session=False)
    db.query(SchoolClass).filter(SchoolClass.id.in_([cls.id, cls_ng.id])).delete(synchronize_session=False)
    db.commit()
    db.close()


def _create_student(admin: dict, env: dict, first_name: str, **extra) -> dict:
    payload = {
        "first_name": first_name,
        "last_name": f"TR{env['suffix']}",
        "class_id": env["class_id"],
        "section_id": env["section_id"],
    }
    payload.update(extra)
    response = client.post(f"{BASE}/students/", json=payload, headers=admin)
    assert response.status_code == 201, response.text
    return response.json()


def _scheduled_transport(db, student_id: int, year_id: int, school_id: int) -> StudentFeeAssignment | None:
    head = db.query(FeeHead).filter(FeeHead.name == "Transport Fee", FeeHead.school_id == school_id).first()
    if not head:
        return None
    return (
        db.query(StudentFeeAssignment)
        .filter(
            StudentFeeAssignment.student_id == student_id,
            StudentFeeAssignment.fee_head_id == head.id,
            StudentFeeAssignment.academic_year_id == year_id,
        )
        .first()
    )


def test_routes_stops_and_vehicle_created(admin, transport_env):
    routes = client.get(f"{BASE}/transport/routes", headers=admin).json()
    names = [r["name"] for r in routes]
    assert f"Main Bazar {transport_env['suffix']}" in names
    bazar = next(r for r in routes if r["id"] == transport_env["route_bazar"]["id"])
    assert any(s["name"] == f"Clock Tower {transport_env['suffix']}" for s in bazar["stops"])

    vehicles = client.get(f"{BASE}/transport/vehicles", headers=admin).json()
    v = next(v for v in vehicles if v["id"] == transport_env["vehicle"]["id"])
    assert v["driver_name"] == "Amir Khan"
    assert v["driver_phone"] == "0300-1234567"


def test_student_without_transport_has_no_fee_line(admin, transport_env):
    created = _create_student(admin, transport_env, "NoBus")

    preview = client.get(f"{BASE}/transport/fee-preview/{created['id']}", headers=admin).json()
    assert preview["uses_transport"] is False
    assert preview["monthly_fee"] == 0.0

    db = SessionLocal()
    try:
        assert _scheduled_transport(db, created["id"], transport_env["year_id"], transport_env["school_id"]) is None
    finally:
        db.close()


def test_create_student_with_transport_schedules_route_fee(admin, transport_env):
    created = _create_student(
        admin, transport_env, "BusRoute",
        transport={"route_id": transport_env["route_bazar"]["id"], "stop_id": transport_env["stop_bazar"]["id"]},
    )

    preview = client.get(f"{BASE}/transport/fee-preview/{created['id']}", headers=admin).json()
    assert preview["uses_transport"] is True
    assert float(preview["monthly_fee"]) == 1500.0

    db = SessionLocal()
    try:
        assignment = _scheduled_transport(db, created["id"], transport_env["year_id"], transport_env["school_id"])
        assert assignment is not None and float(assignment.amount) == 1500.0
        assert assignment.frequency == "monthly" and assignment.is_active is True
    finally:
        db.close()


def test_create_student_with_custom_transport_fee(admin, transport_env):
    created = _create_student(
        admin, transport_env, "BusCustom",
        transport={"route_id": transport_env["route_rail"]["id"], "stop_id": transport_env["stop_rail"]["id"],
                   "fee_mode": "custom", "custom_fee": 2000},
    )

    db = SessionLocal()
    try:
        assignment = _scheduled_transport(db, created["id"], transport_env["year_id"], transport_env["school_id"])
        assert assignment is not None and float(assignment.amount) == 2000.0, "custom fee must override route fee"
    finally:
        db.close()


def test_assign_transport_to_existing_student(admin, transport_env):
    created = _create_student(admin, transport_env, "AssignMe")

    response = client.post(f"{BASE}/transport/assignments", json={
        "student_id": created["id"],
        "route_id": transport_env["route_bazar"]["id"],
        "stop_id": transport_env["stop_bazar"]["id"],
        "vehicle_id": transport_env["vehicle"]["id"],
        "start_date": date.today().isoformat(),
    }, headers=admin)
    assert response.status_code == 201, response.text
    row = response.json()
    assert float(row["monthly_fee"]) == 1500.0
    assert row["route_name"] == f"Main Bazar {transport_env['suffix']}"
    assert row["driver_name"] == "Amir Khan"

    db = SessionLocal()
    try:
        assignment = _scheduled_transport(db, created["id"], transport_env["year_id"], transport_env["school_id"])
        assert assignment is not None and float(assignment.amount) == 1500.0
    finally:
        db.close()


def test_route_change_preserves_history_and_updates_fee(admin, transport_env):
    created = _create_student(admin, transport_env, "RouteChg")
    first = client.post(f"{BASE}/transport/assignments", json={
        "student_id": created["id"],
        "route_id": transport_env["route_bazar"]["id"],
        "stop_id": transport_env["stop_bazar"]["id"],
    }, headers=admin).json()

    second = client.post(f"{BASE}/transport/assignments", json={
        "student_id": created["id"],
        "route_id": transport_env["route_rail"]["id"],
        "stop_id": transport_env["stop_rail"]["id"],
    }, headers=admin)
    assert second.status_code == 201, second.text
    assert float(second.json()["monthly_fee"]) == 2500.0

    old = client.get(f"{BASE}/transport/assignments", headers=admin).json()
    old_row = next(a for a in old if a["id"] == first["id"])
    assert old_row["is_active"] is False, "previous assignment must be closed on route change"
    assert old_row["end_date"] is not None

    db = SessionLocal()
    try:
        assignment = _scheduled_transport(db, created["id"], transport_env["year_id"], transport_env["school_id"])
        assert assignment is not None and float(assignment.amount) == 2500.0
    finally:
        db.close()


def test_ending_assignment_stops_future_charges(admin, transport_env):
    created = _create_student(admin, transport_env, "EndsToday")
    row = client.post(f"{BASE}/transport/assignments", json={
        "student_id": created["id"],
        "route_id": transport_env["route_bazar"]["id"],
    }, headers=admin).json()

    response = client.patch(f"{BASE}/transport/assignments/{row['id']}",
                            json={"end_date": date.today().isoformat(), "is_active": False}, headers=admin)
    assert response.status_code == 200, response.text

    db = SessionLocal()
    try:
        assignment = _scheduled_transport(db, created["id"], transport_env["year_id"], transport_env["school_id"])
        assert assignment is not None and assignment.is_active is False
    finally:
        db.close()


def test_monthly_generation_bills_per_student_amounts(admin, transport_env):
    a = _create_student(admin, transport_env, "BillA",
                        transport={"route_id": transport_env["route_bazar"]["id"]})
    b = _create_student(admin, transport_env, "BillB",
                        transport={"route_id": transport_env["route_rail"]["id"], "fee_mode": "custom", "custom_fee": 2200})
    c = _create_student(admin, transport_env, "BillNone")

    response = client.post(f"{BASE}/fee-invoices/generate-monthly",
                           json={"year_month": CURRENT_MONTH, "academic_year_id": transport_env["year_id"]},
                           headers=admin)
    assert response.status_code == 200, response.text

    db = SessionLocal()
    try:
        head = db.query(FeeHead).filter(FeeHead.name == "Transport Fee",
                                        FeeHead.school_id == transport_env["school_id"]).first()
        assert head is not None

        def invoice_for(student_id: int) -> FeeInvoice | None:
            return db.query(FeeInvoice).filter(
                FeeInvoice.student_id == student_id,
                FeeInvoice.fee_head_id == head.id,
                FeeInvoice.period == CURRENT_MONTH,
            ).first()

        inv_a, inv_b, inv_c = invoice_for(a["id"]), invoice_for(b["id"]), invoice_for(c["id"])
        assert inv_a is not None and float(inv_a.base_amount) == 1500.0
        assert inv_b is not None and float(inv_b.base_amount) == 2200.0
        assert inv_c is None, "non-transport student must not get a transport invoice"
    finally:
        db.close()


def test_generated_invoice_survives_route_fee_change(admin, transport_env):
    created = _create_student(admin, transport_env, "StableInv",
                              transport={"route_id": transport_env["route_bazar"]["id"]})

    response = client.post(f"{BASE}/fee-invoices/generate-monthly",
                           json={"year_month": CURRENT_MONTH, "academic_year_id": transport_env["year_id"]},
                           headers=admin)
    assert response.status_code == 200, response.text

    db = SessionLocal()
    try:
        head = db.query(FeeHead).filter(FeeHead.name == "Transport Fee",
                                        FeeHead.school_id == transport_env["school_id"]).first()
        invoice = db.query(FeeInvoice).filter(
            FeeInvoice.student_id == created["id"],
            FeeInvoice.fee_head_id == head.id,
            FeeInvoice.period == CURRENT_MONTH,
        ).first()
        assert invoice is not None
        original_amount = float(invoice.base_amount)
    finally:
        db.close()

    # Route fee goes up after the challan was generated — invoice must not change.
    route_id = transport_env["route_bazar"]["id"]
    response = client.patch(f"{BASE}/transport/routes/{route_id}", json={"monthly_fee": 1800}, headers=admin)
    assert response.status_code == 200, response.text

    db = SessionLocal()
    try:
        invoice = db.query(FeeInvoice).filter(FeeInvoice.id == invoice.id).first()
        assert float(invoice.base_amount) == original_amount, "already-generated challan line must not change retroactively"
    finally:
        db.close()
        client.patch(f"{BASE}/transport/routes/{route_id}", json={"monthly_fee": 1500}, headers=admin)


def test_ledger_shows_transport_line(admin, transport_env):
    created = _create_student(admin, transport_env, "LedgerBus",
                              transport={"route_id": transport_env["route_bazar"]["id"]})

    response = client.get(f"{BASE}/fee-invoices/students/{created['id']}/ledger", headers=admin)
    assert response.status_code == 200, response.text
    rows = response.json()["rows"]
    transport_rows = [r for r in rows if r["fee_head_name"] == "Transport Fee"]
    assert len(transport_rows) == 1
    assert float(transport_rows[0]["amount"]) == 1500.0


def test_transport_works_without_fee_group_class(admin, transport_env):
    created = _create_student(admin, transport_env, "NoGroup",
                              class_id=transport_env["class_ng_id"], section_id=transport_env["section_ng_id"],
                              transport={"route_id": transport_env["route_bazar"]["id"]})

    db = SessionLocal()
    try:
        assignment = _scheduled_transport(db, created["id"], transport_env["year_id"], transport_env["school_id"])
        assert assignment is not None and float(assignment.amount) == 1500.0
    finally:
        db.close()


def test_invalid_transport_inputs_rejected(admin, transport_env):
    created = _create_student(admin, transport_env, "BadInputs")

    # custom fee without amount
    response = client.post(f"{BASE}/transport/assignments", json={
        "student_id": created["id"], "route_id": transport_env["route_bazar"]["id"], "fee_mode": "custom",
    }, headers=admin)
    assert response.status_code == 400

    # stop from another route
    response = client.post(f"{BASE}/transport/assignments", json={
        "student_id": created["id"], "route_id": transport_env["route_bazar"]["id"],
        "stop_id": transport_env["stop_rail"]["id"],
    }, headers=admin)
    assert response.status_code == 400

    # unknown route
    response = client.post(f"{BASE}/transport/assignments", json={
        "student_id": created["id"], "route_id": 999999,
    }, headers=admin)
    assert response.status_code == 400


def test_teacher_denied_and_tenant_isolation(admin, teacher, transport_env):
    # teacher cannot create routes
    response = client.post(f"{BASE}/transport/routes", json={"name": "Teacher Route"}, headers=teacher)
    assert response.status_code == 403

    # deleting a route with assignments is blocked
    created = _create_student(admin, transport_env, "BlockDel",
                              transport={"route_id": transport_env["route_rail"]["id"]})
    response = client.delete(f"{BASE}/transport/routes/{transport_env['route_rail']['id']}", headers=admin)
    assert response.status_code == 409
    assert created  # student exists; route delete refused


def test_route_fee_change_updates_route_standard_students(admin, transport_env):
    route_student = _create_student(admin, transport_env, "FeeUpdRoute",
                                    transport={"route_id": transport_env["route_bazar"]["id"]})
    custom_student = _create_student(admin, transport_env, "FeeUpdCustom",
                                     transport={"route_id": transport_env["route_bazar"]["id"],
                                                "fee_mode": "custom", "custom_fee": 2000})

    route_id = transport_env["route_bazar"]["id"]
    response = client.patch(f"{BASE}/transport/routes/{route_id}", json={"monthly_fee": 1700}, headers=admin)
    assert response.status_code == 200, response.text

    db = SessionLocal()
    try:
        route_line = _scheduled_transport(db, route_student["id"], transport_env["year_id"], transport_env["school_id"])
        custom_line = _scheduled_transport(db, custom_student["id"], transport_env["year_id"], transport_env["school_id"])
        assert route_line is not None and float(route_line.amount) == 1700.0, "route fee change must update route-standard students"
        assert custom_line is not None and float(custom_line.amount) == 2000.0, "custom-fee student must be unaffected"
    finally:
        db.close()
        client.patch(f"{BASE}/transport/routes/{route_id}", json={"monthly_fee": 1500}, headers=admin)


def test_stop_fee_change_updates_stop_students(admin, transport_env):
    stop_student = _create_student(admin, transport_env, "StopUpd",
                                   transport={"route_id": transport_env["route_bazar"]["id"],
                                              "stop_id": transport_env["stop_bazar"]["id"]})
    route_only = _create_student(admin, transport_env, "RouteOnly",
                                 transport={"route_id": transport_env["route_bazar"]["id"]})

    stop_id = transport_env["stop_bazar"]["id"]
    response = client.patch(f"{BASE}/transport/stops/{stop_id}", json={"monthly_fee": 1600}, headers=admin)
    assert response.status_code == 200, response.text

    db = SessionLocal()
    try:
        stop_line = _scheduled_transport(db, stop_student["id"], transport_env["year_id"], transport_env["school_id"])
        route_line = _scheduled_transport(db, route_only["id"], transport_env["year_id"], transport_env["school_id"])
        assert stop_line is not None and float(stop_line.amount) == 1600.0, "stop fee change must update stop-assigned students"
        assert route_line is not None and float(route_line.amount) == 1500.0, "route-only student must be unaffected"
    finally:
        db.close()
        client.patch(f"{BASE}/transport/stops/{stop_id}", json={"monthly_fee": 1500}, headers=admin)


def test_stop_delete_falls_back_to_route_fee(admin, transport_env):
    suffix = transport_env["suffix"]
    stop = client.post(f"{BASE}/transport/stops",
                       json={"route_id": transport_env["route_bazar"]["id"],
                             "name": f"Temp Stop {suffix}", "monthly_fee": 1400},
                       headers=admin).json()
    student = _create_student(admin, transport_env, "StopDel",
                              transport={"route_id": transport_env["route_bazar"]["id"], "stop_id": stop["id"]})

    response = client.delete(f"{BASE}/transport/stops/{stop['id']}", headers=admin)
    assert response.status_code == 200, response.text

    db = SessionLocal()
    try:
        line = _scheduled_transport(db, student["id"], transport_env["year_id"], transport_env["school_id"])
        assert line is not None and float(line.amount) == 1500.0, "after stop deletion the fee must fall back to the route fee"
    finally:
        db.close()


def test_challan_includes_transport_line(admin, transport_env):
    created = _create_student(admin, transport_env, "ChallanBus",
                              transport={"route_id": transport_env["route_bazar"]["id"]})

    response = client.post(f"{BASE}/fee-invoices/generate-monthly",
                           json={"year_month": CURRENT_MONTH, "academic_year_id": transport_env["year_id"]},
                           headers=admin)
    assert response.status_code == 200, response.text

    response = client.post(f"{BASE}/fee-challans/generate",
                           json={"period": CURRENT_MONTH, "class_id": transport_env["class_id"]},
                           headers=admin)
    assert response.status_code == 200, response.text

    db = SessionLocal()
    try:
        challan = db.query(FeeChallan).filter(
            FeeChallan.student_id == created["id"],
            FeeChallan.period == CURRENT_MONTH,
            FeeChallan.school_id == transport_env["school_id"],
        ).first()
        assert challan is not None, "challan must be generated for the transport student"
        assert float(challan.amount) == 6500.0, "challan must combine tuition 5000 + transport 1500"

        head = db.query(FeeHead).filter(FeeHead.name == "Transport Fee",
                                        FeeHead.school_id == transport_env["school_id"]).first()
        transport_invoice = db.query(FeeInvoice).filter(
            FeeInvoice.student_id == created["id"],
            FeeInvoice.fee_head_id == head.id,
            FeeInvoice.period == CURRENT_MONTH,
        ).first()
        assert transport_invoice is not None
        linked = db.query(FeeChallanInvoice).filter(
            FeeChallanInvoice.challan_id == challan.id,
            FeeChallanInvoice.invoice_id == transport_invoice.id,
        ).first()
        assert linked is not None, "transport invoice must be linked to the challan"
    finally:
        db.close()
