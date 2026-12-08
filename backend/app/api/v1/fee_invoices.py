from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require_permission
from app.crud.academic_year import get_current_academic_year
from app.crud.fee_invoice import (
    create_bulk_invoices,
    create_fee_invoice,
    delete_fee_invoice,
    effective_status,
    get_fee_invoice,
    get_fee_invoices,
    update_fee_invoice,
)
from app.models.fee_invoice import FeeInvoice
from app.models.school import School
from app.models.user import User
from app.schemas.fee_invoice import BulkInvoiceCreate, FeeInvoiceCreate, FeeInvoiceResponse, FeeInvoiceUpdate
from app.services.receipt_pdf import build_invoice_receipt

router = APIRouter(prefix="/fee-invoices", tags=["Fee Invoices"])


def _to_response(invoice: FeeInvoice) -> FeeInvoiceResponse:
    data = FeeInvoiceResponse.model_validate(invoice)
    data.balance = invoice.amount - invoice.paid_amount
    data.status = effective_status(invoice)
    data.fee_head_name = invoice.fee_head.name if invoice.fee_head else None
    data.fee_type_name = invoice.fee_type.name if invoice.fee_type else None
    data.student_name = f"{invoice.student.first_name} {invoice.student.last_name}" if invoice.student else None
    data.student_no = invoice.student.student_id if invoice.student else None
    return data


@router.get("/", response_model=list[FeeInvoiceResponse])
def list_fee_invoices(
    student_id: int | None = None,
    status: str | None = None,
    class_id: int | None = None,
    section_id: int | None = None,
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_feeinvoice")),
):
    invoices = get_fee_invoices(
        db,
        school_id=current_user.school_id,
        student_id=student_id,
        status=status,
        class_id=class_id,
        section_id=section_id,
        skip=skip,
        limit=limit,
    )
    return [_to_response(inv) for inv in invoices]


@router.get("/{invoice_id}", response_model=FeeInvoiceResponse)
def read_fee_invoice(
    invoice_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("view_feeinvoice"))
):
    invoice = get_fee_invoice(db, invoice_id)
    if not invoice or invoice.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")
    return _to_response(invoice)


@router.post("/", response_model=FeeInvoiceResponse, status_code=status.HTTP_201_CREATED)
def create_new_fee_invoice(
    data: FeeInvoiceCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_feeinvoice")),
):
    academic_year = get_current_academic_year(db, school_id=current_user.school_id)
    if not academic_year:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No current academic year set")
    invoice = create_fee_invoice(db, data, school_id=current_user.school_id, academic_year_id=academic_year.id)
    return _to_response(invoice)


@router.post("/bulk", response_model=list[FeeInvoiceResponse])
def create_bulk_fee_invoices(
    data: BulkInvoiceCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_feeinvoice")),
):
    academic_year = get_current_academic_year(db, school_id=current_user.school_id)
    if not academic_year:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No current academic year set")
    invoices = create_bulk_invoices(
        db,
        data.fee_type_id,
        data.fee_head_id,
        data.amount,
        data.due_date,
        data.student_ids,
        school_id=current_user.school_id,
        academic_year_id=academic_year.id,
        notes=data.notes,
    )
    return [_to_response(inv) for inv in invoices]


@router.patch("/{invoice_id}", response_model=FeeInvoiceResponse)
def update_existing_fee_invoice(
    invoice_id: int,
    data: FeeInvoiceUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_feeinvoice")),
):
    invoice = get_fee_invoice(db, invoice_id)
    if not invoice or invoice.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")
    invoice = update_fee_invoice(db, invoice, data)
    return _to_response(invoice)


@router.delete("/{invoice_id}", response_model=FeeInvoiceResponse)
def delete_existing_fee_invoice(
    invoice_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("delete_feeinvoice")),
):
    invoice = get_fee_invoice(db, invoice_id)
    if not invoice or invoice.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")
    if invoice.payments and len(invoice.payments) > 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot delete invoice with existing payments. Remove payments first.",
        )
    response = _to_response(invoice)
    delete_fee_invoice(db, invoice)
    return response


@router.get("/{invoice_id}/receipt-pdf", response_class=Response)
def invoice_receipt_pdf(
    invoice_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("view_feeinvoice"))
):
    invoice = get_fee_invoice(db, invoice_id)
    if not invoice or invoice.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")

    school = db.query(School).filter(School.id == current_user.school_id).first()
    received_by = None
    if invoice.payments and invoice.payments[-1].received_by:
        user = db.query(User).filter(User.id == invoice.payments[-1].received_by).first()
        if user:
            received_by = f"{user.first_name} {user.last_name}"

    from app.services.qr import qr_url_for

    _, invoice_qr_url = qr_url_for(
        db, invoice.school_id, invoice.student_id, "invoice", invoice.id, created_by=current_user.id
    )
    db.commit()

    pdf = build_invoice_receipt(
        school=school,
        student=invoice.student,
        invoice=invoice,
        payments=invoice.payments,
        class_name=invoice.student.school_class.name if invoice.student.school_class else None,
        session_name=invoice.academic_year.name if invoice.academic_year else None,
        received_by_name=received_by,
        qr_url=invoice_qr_url,
    )
    filename = f"receipt-{invoice.invoice_number}.pdf"
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )
