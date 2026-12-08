from datetime import date

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.fee_invoice import FeeInvoice
from app.models.fee_payment import FeePayment
from app.schemas.fee_payment import FeePaymentCreate, FeePaymentUpdate


def get_fee_payment(db: Session, payment_id: int) -> FeePayment | None:
    return db.query(FeePayment).filter(FeePayment.id == payment_id).first()


def get_fee_payments(
    db: Session,
    school_id: int | None = None,
    invoice_id: int | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
    skip: int = 0,
    limit: int = 100,
) -> list[FeePayment]:
    query = db.query(FeePayment)
    if school_id is not None:
        query = query.filter(FeePayment.school_id == school_id)
    if invoice_id is not None:
        query = query.filter(FeePayment.invoice_id == invoice_id)
    if from_date is not None:
        query = query.filter(FeePayment.payment_date >= from_date)
    if to_date is not None:
        query = query.filter(FeePayment.payment_date <= to_date)
    return query.order_by(FeePayment.payment_date.desc()).offset(skip).limit(limit).all()


def create_fee_payment(
    db: Session, data: FeePaymentCreate, school_id: int, received_by: int | None = None
) -> FeePayment:
    from datetime import datetime as _dt

    invoice = db.query(FeeInvoice).filter(FeeInvoice.id == data.invoice_id).first()
    if not invoice or invoice.school_id != school_id:
        return None
    if data.amount_paid <= 0:
        return None
    remaining = invoice.amount - (invoice.paid_amount or 0.0)
    if data.amount_paid > remaining + 1e-9:
        return None

    # A blank Transaction ID is NOT NULL as far as Postgres is concerned, and
    # uq_fee_payment_transaction_school is unique over every non-NULL value -
    # so two payments saved with an empty Transaction ID collided and surfaced
    # as a generic 409. Store real NULLs: that index deliberately skips them.
    transaction_id = (data.transaction_id or "").strip() or None
    reference_number = (data.reference_number or "").strip() or None

    # Microseconds, not seconds: receipts are unique per school too, so two
    # collections in the same second must not mint the same receipt number.
    receipt_number = (data.receipt_number or "").strip() or (
        f"RCP-{school_id}-{_dt.now().strftime('%Y%m%d%H%M%S%f')}"
    )

    payment = FeePayment(
        amount_paid=data.amount_paid,
        payment_date=data.payment_date,
        payment_method=data.payment_method,
        transaction_id=transaction_id,
        reference_number=reference_number,
        receipt_number=receipt_number,
        invoice_id=data.invoice_id,
        received_by=received_by,
        school_id=school_id,
    )
    db.add(payment)

    invoice.paid_amount = (invoice.paid_amount or 0.0) + data.amount_paid
    if invoice.paid_amount >= invoice.amount:
        invoice.status = "paid"
    elif invoice.paid_amount > 0:
        invoice.status = "partially_paid"

    # Counter payments keep the student's open bank challan (PSID) in step so the
    # voucher can never over-state what is still payable.
    from app.crud.fee_challan import link_adhoc_payment

    link_adhoc_payment(db, payment, invoice)

    # Fee collection auto-creates the matching financial transaction.
    db.flush()
    from app.services.ledger import post_fee_collection

    post_fee_collection(db, payment)

    db.commit()
    db.refresh(payment)
    return payment


def update_fee_payment(db: Session, payment: FeePayment, data: FeePaymentUpdate) -> FeePayment:
    update_data = data.model_dump(exclude_unset=True)
    old_amount = payment.amount_paid
    if "amount_paid" in update_data and (update_data["amount_paid"] is None or update_data["amount_paid"] <= 0):
        return None
    for field, value in update_data.items():
        setattr(payment, field, value)

    # Same blank-vs-NULL trap as create: PATCHing an empty Transaction ID
    # would otherwise store '' and collide with every other blank one.
    for field in ("transaction_id", "reference_number", "receipt_number"):
        if hasattr(payment, field):
            setattr(payment, field, (getattr(payment, field) or "").strip() or None)

    if "amount_paid" in update_data:
        invoice = db.query(FeeInvoice).filter(FeeInvoice.id == payment.invoice_id).first()
        if invoice:
            new_paid = (invoice.paid_amount or 0.0) - old_amount + payment.amount_paid
            if new_paid > invoice.amount + 1e-9:
                db.rollback()
                return None
            invoice.paid_amount = new_paid
            if invoice.paid_amount >= invoice.amount:
                invoice.status = "paid"
            elif invoice.paid_amount > 0:
                invoice.status = "partially_paid"
            else:
                invoice.status = "pending"

        # Keep the linked bank challan's paid total in step with the edit.
        if payment.challan_id:
            from app.crud.fee_challan import refresh_challan_totals
            from app.models.fee_challan import FeeChallan

            challan = db.get(FeeChallan, payment.challan_id)
            if challan:
                challan.paid_amount = max(round(challan.paid_amount + (payment.amount_paid - old_amount), 2), 0.0)
                refresh_challan_totals(db, challan)

    # Keep the ledger row in step with the edit (amount / method / date).
    if {"amount_paid", "payment_method", "payment_date"} & set(update_data):
        from app.services.ledger import account_for_method, sync_source_amount

        sync_source_amount(
            db,
            payment.school_id,
            "fee_payment",
            payment.id,
            amount=payment.amount_paid,
            account_id=account_for_method(db, payment.school_id, payment.payment_method).id,
            txn_date=payment.payment_date,
            payment_method=payment.payment_method,
        )

    db.commit()
    db.refresh(payment)
    return payment


def delete_fee_payment(db: Session, payment: FeePayment) -> None:
    # Void (never erase) the ledger row so the audit trail survives the delete.
    from app.services.ledger import reverse_source

    reverse_source(db, payment.school_id, "fee_payment", payment.id, "Fee payment deleted")
    invoice = db.query(FeeInvoice).filter(FeeInvoice.id == payment.invoice_id).first()
    if invoice:
        invoice.paid_amount = (invoice.paid_amount or 0.0) - payment.amount_paid
        if invoice.paid_amount <= 0:
            invoice.paid_amount = 0.0
            invoice.status = "pending"
        elif invoice.paid_amount < invoice.amount:
            invoice.status = "partially_paid"
    if payment.challan_id:
        from app.crud.fee_challan import refresh_challan_totals
        from app.models.fee_challan import FeeChallan

        challan = db.get(FeeChallan, payment.challan_id)
        if challan:
            challan.paid_amount = max(round((challan.paid_amount or 0.0) - payment.amount_paid, 2), 0.0)
            refresh_challan_totals(db, challan)
    db.delete(payment)
    db.commit()
