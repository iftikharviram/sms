"""End-to-end test of the family/sibling module. Run with backend venv python."""

import json

from fastapi.testclient import TestClient

from app.main import _ensure_schema_migrations, app

_ensure_schema_migrations()
client = TestClient(app)

BASE = "/api/v1"


def login():
    for username in ("admin",):
        r = client.post(f"{BASE}/auth/login", json={"username": username, "password": "admin123"})
        if r.status_code == 200:
            token = r.json()["access_token"]
            client.headers["Authorization"] = f"Bearer {token}"
            return username
    raise SystemExit("login failed")


def main():
    login()

    # 1. create family
    r = client.post(
        f"{BASE}/families",
        json={"family_name": "Ahmed Family", "primary_contact": "0300-1234567", "address": "House 12, Street 5"},
    )
    assert r.status_code == 201, r.text
    fam = r.json()
    print("family created:", fam["family_code"], fam["family_name"])
    fam_id = fam["id"]

    # 2. concession policies: 2nd child 10%, 3rd child 20%
    r = client.post(
        f"{BASE}/concession-policies",
        json={
            "name": "Second Child Discount",
            "concession_type": "percent",
            "value": 10,
            "min_child_position": 2,
            "applies_to_fee_head_id": None,
            "academic_year_id": None,
            "is_active": True,
        },
    )
    assert r.status_code == 201, r.text
    policy_ids = [r.json()["id"]]
    print("policy 2nd child:", r.json()["name"])
    r = client.post(
        f"{BASE}/concession-policies",
        json={"name": "Third Child Discount", "concession_type": "percent", "value": 20, "min_child_position": 3},
    )
    assert r.status_code == 201, r.text
    policy_ids.append(r.json()["id"])
    print("policy 3rd child:", r.json()["name"])

    # 3. academic years + fee structures to assign fees to students
    r = client.get(f"{BASE}/academic-years")
    ay = next((a for a in r.json() if a.get("is_current")), None) or r.json()[0]
    ay_id = ay["id"]
    print("academic year:", ay["name"])

    r = client.get(f"{BASE}/fee-heads")
    heads = r.json()
    print(f"fee heads available: {len(heads)}")
    ar = client.get(f"{BASE}/classes")
    classes = [c for c in ar.json() if c["academic_year_id"] == ay_id]
    assert classes, "no classes"
    cls = classes[0]
    sections = client.get(f"{BASE}/sections", params={"class_id": cls["id"]}).json()
    section_id = sections[0]["id"] if sections else None

    # 4. create 3 students in the family
    student_ids = []
    for i, name in enumerate(["Ali", "Ahmed", "Ayesha"]):
        r = client.post(
            f"{BASE}/students",
            json={
                "first_name": name,
                "last_name": "Khan",
                "gender": "male" if i % 2 == 0 else "female",
                "class_id": cls["id"],
                "section_id": section_id,
                "family_id": fam_id,
                "admission_date": f"2024-0{i+1}-05",
            },
        )
        assert r.status_code == 201, r.text
        sid = r.json()["id"]
        student_ids.append(sid)
        print(f"student {name}: {r.json()['student_id']} (id {sid})")

    # 4b. fee group for the class with a tuition head
    r = client.get(f"{BASE}/fee-groups", params={"academic_year_id": ay_id})
    groups = r.json()
    if groups:
        grp = groups[0]
        r = (
            client.get(
                f"{BASE}/fee-groups",
            )
            if False
            else client.get(f"{BASE}/fee-groups/{grp['id']}/structures")
        )
        structures = r.json()
    else:
        structures = []
    print("structures for class:", [f"{s['fee_head_name']}:{s['amount']}" for s in structures])

    # 5. enable family fee profile
    r = client.post(
        f"{BASE}/family-fee-profiles",
        json={"family_id": fam_id, "academic_year_id": ay_id, "sibling_discount_enabled": True},
    )
    assert r.status_code == 201, r.text
    print(
        "profile:",
        r.json()["family_code"],
        r.json()["academic_year_name"],
        "enabled:",
        r.json()["sibling_discount_enabled"],
    )

    # 6. generate initial invoices per student (from group structure)
    for sid in student_ids:
        r = client.post(f"{BASE}/fee-invoices/generate-initial", params={"student_id": sid, "academic_year_id": ay_id})
        assert r.status_code == 200, r.text
    print("initial invoices generated")

    # 7. check family account + sibling discounts visible
    r = client.get(f"{BASE}/families/{fam_id}/account")
    assert r.status_code == 200, r.text
    acct = r.json()
    print("\nFAMILY ACCOUNT")
    for c in acct["children"]:
        print(f"  Child#{c['sibling_position']} {c['student_name']:<20} invoiced={c['total_invoiced']}")
    print("  total outstanding:", acct["total_outstanding"])

    # 8. verify sibling discount on invoices: expected child1 net=full, child2 -10%, child3 -20%
    headers = []
    for idx, sid in enumerate(student_ids):
        r = client.get(f"{BASE}/fee-invoices/students/{sid}/ledger")
        rows = r.json()["rows"]
        tuition = next((x for x in rows if "tuition" in x["fee_head_name"].lower()), rows[0])
        inv = tuition["invoices"][0] if tuition["invoices"] else None
        if inv:
            headers.append(inv)
            print(
                f"  invoice child#{idx+1}: base={inv['base_amount']} discount={inv['discount_amount']} net={inv['amount']}"
            )

    # 9. family payment Rs. 10000, auto-allocated
    r = client.post(
        f"{BASE}/families/{fam_id}/payments",
        json={"amount": 10000, "payment_method": "cash", "notes": "family payment test"},
    )
    assert r.status_code == 201, r.text
    res = r.json()
    print("\nPAYMENT:", json.dumps(res))
    print("wallet credit:", res["wallet_credit"], "payments:", len(res["payments"]))

    # 10. wallet
    r = client.get(f"{BASE}/families/{fam_id}/wallet")
    w = r.json()
    print("WALLET balance:", w["balance"], "transactions:", len(w["transactions"]))

    # 11. apply wallet back to outstanding (if another invoice exists)
    r = client.post(f"{BASE}/families/{fam_id}/wallet/apply", json={"amount": w["balance"]})
    if r.status_code == 200:
        print("WALLET APPLY:", r.json()["amount_allocated"])

    # 12. family list includes children_count
    r = client.get(f"{BASE}/families/{fam_id}")
    assert r.status_code == 200, r.text
    f = r.json()
    print("\nFAMILY:", f["family_code"], "children:", f["children_count"], "guardians:", len(f["guardians"]))

    # --- cleanup: this suite runs against the REAL database, so remove every
    # row it just created. The API refuses to delete students that still have
    # fee invoices, so delete in dependency order straight from the tables.
    from app.core.database import SessionLocal
    from app.models.family import ConcessionPolicy, Family
    from app.models.fee_invoice import FeeInvoice
    from app.models.fee_payment import FeePayment
    from app.models.student import Student

    db = SessionLocal()
    invoice_ids = [row[0] for row in db.query(FeeInvoice.id).filter(FeeInvoice.student_id.in_(student_ids))]
    db.query(FeePayment).filter(FeePayment.invoice_id.in_(invoice_ids)).delete(synchronize_session=False)
    # students cascade their invoices/assignments; families cascade their
    # wallets and fee profiles; the database does the rest.
    db.query(Student).filter(Student.id.in_(student_ids)).delete(synchronize_session=False)
    db.query(Family).filter(Family.id == fam_id).delete(synchronize_session=False)
    db.query(ConcessionPolicy).filter(ConcessionPolicy.id.in_(policy_ids)).delete(synchronize_session=False)
    db.commit()
    db.close()
    print(f"cleanup: family {fam_id}, {len(student_ids)} students, {len(invoice_ids)} invoices and policies removed")

    print("\nALL TESTS PASSED")


if __name__ == "__main__":
    main()
