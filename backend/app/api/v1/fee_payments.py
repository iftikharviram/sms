from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require_permission
from app.crud.fee_invoice import get_fee_invoice
from app.crud.fee_payment import (
    create_fee_payment,
    delete_fee_payment,
    get_fee_payment,
    get_fee_payments,
    update_fee_payment,
)
from app.models.user import User
from app.schemas.fee_payment import FeePaymentCreate, FeePaymentResponse, FeePaymentUpdate

router = APIRouter(prefix="/fee-payments", tags=["Fee Payments"])


@router.get("/", response_model=list[FeePaymentResponse])
def list_fee_payments(
    invoice_id: int | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_feepayment")),
):
    return get_fee_payments(
        db,
        school_id=current_user.school_id,
        invoice_id=invoice_id,
        from_date=from_date,
        to_date=to_date,
        skip=skip,
        limit=limit,
    )


@router.get("/{payment_id}", response_model=FeePaymentResponse)
def read_fee_payment(
    payment_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("view_feepayment"))
):
    payment = get_fee_payment(db, payment_id)
    if not payment or payment.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Payment not found")
    return payment


@router.post("/", response_model=FeePaymentResponse, status_code=status.HTTP_201_CREATED)
def create_new_fee_payment(
    data: FeePaymentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_feepayment")),
):
    invoice = get_fee_invoice(db, data.invoice_id)
    if not invoice or invoice.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")
    if data.amount_paid <= 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Payment amount must be greater than zero")
    remaining = invoice.amount - invoice.paid_amount
    if data.amount_paid > remaining + 1e-9:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=f"Payment exceeds the invoice balance of {remaining:.2f}"
        )
    payment = create_fee_payment(db, data, school_id=current_user.school_id, received_by=current_user.id)
    if not payment:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unable to record payment")
    return payment


@router.patch("/{payment_id}", response_model=FeePaymentResponse)
def update_existing_fee_payment(
    payment_id: int,
    data: FeePaymentUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_feepayment")),
):
    payment = get_fee_payment(db, payment_id)
    if not payment or payment.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Payment not found")
    if data.amount_paid is not None and data.amount_paid <= 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Payment amount must be greater than zero")
    updated = update_fee_payment(db, payment, data)
    if not updated:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Payment would exceed the invoice balance")
    return updated


@router.delete("/{payment_id}", response_model=FeePaymentResponse)
def delete_existing_fee_payment(
    payment_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("delete_feepayment")),
):
    payment = get_fee_payment(db, payment_id)
    if not payment or payment.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Payment not found")
    delete_fee_payment(db, payment)
    return payment
