from datetime import date, datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.auth import require_roles
from app.database import get_db
from app.models import (
    AgentRun,
    Appointment,
    Bed,
    Bill,
    EmailLog,
    HITLApproval,
    HospitalExpense,
    MedicalEquipment,
    PharmacyItem,
    PurchaseRequest,
    User,
)
from app.schemas import (
    BedAssignRequest,
    BedCreateOrUpdateRequest,
    BillCreateRequest,
    EquipmentRequest,
    EquipmentStatusRequest,
    ExpenseCreateRequest,
    HITLDecisionRequest,
    PharmacyItemRequest,
    PharmacyStockAdjustRequest,
)
from app.services.email_service import send_hospital_email

router = APIRouter(prefix="/api/admin", tags=["Hospital Administration"])
AdminGuard = require_roles("admin")


@router.get("/analytics")
def hospital_analytics(current_user: User = Depends(AdminGuard), db: Session = Depends(get_db)):
    today = date.today()
    horizon = today + timedelta(days=45)

    beds = db.query(Bed).all()
    equip = db.query(MedicalEquipment).all()
    pharmacy = db.query(PharmacyItem).all()
    bills = db.query(Bill).all()
    expenses = db.query(HospitalExpense).all()
    appointments = db.query(Appointment).all()
    agent_runs = db.query(AgentRun).all()
    pending_hitl = db.query(HITLApproval).filter(HITLApproval.status == "pending").count()

    total_beds = len(beds)
    occupied_beds = len([b for b in beds if b.status == "occupied"])
    bed_occupancy_pct = round((occupied_beds / total_beds) * 100, 1) if total_beds else 0.0

    low_stock = [p for p in pharmacy if p.stock_quantity <= p.reorder_threshold]
    expiring = [p for p in pharmacy if p.expiry_date <= horizon]

    paid_revenue = sum(b.total_amount for b in bills if b.status == "paid")
    pending_revenue = sum(b.total_amount for b in bills if b.status != "paid")
    total_expenses = sum(e.amount for e in expenses)

    dept_counts: dict[str, int] = {}
    for a in appointments:
        dept_counts[a.department] = dept_counts.get(a.department, 0) + 1

    expense_by_cat: dict[str, float] = {}
    for e in expenses:
        expense_by_cat[e.category] = round(expense_by_cat.get(e.category, 0.0) + e.amount, 2)

    return {
        "beds": {
            "total": total_beds,
            "occupied": occupied_beds,
            "available": len([b for b in beds if b.status == "available"]),
            "maintenance": len([b for b in beds if b.status == "maintenance"]),
            "occupancy_pct": bed_occupancy_pct,
        },
        "equipment": {
            "total": len(equip),
            "operational": len([e for e in equip if e.status in ("operational", "in_use")]),
            "needs_attention": len([e for e in equip if e.status in ("maintenance", "out_of_service")]),
        },
        "pharmacy": {
            "total_items": len(pharmacy),
            "low_stock_count": len(low_stock),
            "expiring_soon_count": len(expiring),
        },
        "financials": {
            "collected_revenue": round(paid_revenue, 2),
            "pending_receivables": round(pending_revenue, 2),
            "total_expenses": round(total_expenses, 2),
            "net_balance": round(paid_revenue - total_expenses, 2),
            "expenses_by_category": expense_by_cat,
        },
        "appointments": {
            "total": len(appointments),
            "by_department": dept_counts,
        },
        "agents": {
            "total_runs": len(agent_runs),
            "pending_hitl": pending_hitl,
            "emails_logged": db.query(EmailLog).count(),
        },
    }


@router.get("/beds")
def list_beds(current_user: User = Depends(AdminGuard), db: Session = Depends(get_db)):
    beds = db.query(Bed).order_by(Bed.bed_number.asc()).all()
    out = []
    for b in beds:
        pat = db.query(User).filter(User.id == b.patient_id).first() if b.patient_id else None
        out.append(
            {
                "id": b.id,
                "bed_number": b.bed_number,
                "ward": b.ward,
                "department": b.department,
                "bed_type": b.bed_type,
                "status": b.status,
                "patient_id": b.patient_id,
                "patient_name": pat.full_name if pat else None,
                "admitted_at": b.admitted_at.isoformat() if b.admitted_at else None,
                "notes": b.notes,
            }
        )
    return out


@router.post("/beds", status_code=201)
def create_bed(payload: BedCreateOrUpdateRequest, current_user: User = Depends(AdminGuard), db: Session = Depends(get_db)):
    if db.query(Bed).filter(Bed.bed_number == payload.bed_number).first():
        raise HTTPException(status_code=400, detail="Bed number already exists")
    bed = Bed(
        bed_number=payload.bed_number,
        ward=payload.ward,
        department=payload.department,
        bed_type=payload.bed_type,
        status=payload.status,
        patient_id=payload.patient_id,
        admitted_at=datetime.utcnow() if payload.status == "occupied" else None,
        notes=payload.notes,
    )
    db.add(bed)
    db.commit()
    db.refresh(bed)
    return {"id": bed.id, "bed_number": bed.bed_number, "status": bed.status}


@router.patch("/beds/{bed_id}")
def update_bed(bed_id: int, payload: BedAssignRequest, current_user: User = Depends(AdminGuard), db: Session = Depends(get_db)):
    bed = db.query(Bed).filter(Bed.id == bed_id).first()
    if not bed:
        raise HTTPException(status_code=404, detail="Bed not found")
    bed.status = payload.status
    bed.notes = payload.notes
    if payload.status == "occupied":
        if not payload.patient_id:
            raise HTTPException(status_code=400, detail="patient_id is required when marking bed occupied")
        bed.patient_id = payload.patient_id
        bed.admitted_at = datetime.utcnow()
    else:
        bed.patient_id = None
        bed.admitted_at = None
    db.commit()
    return {"id": bed.id, "status": bed.status, "patient_id": bed.patient_id}


@router.get("/equipment")
def list_equipment(current_user: User = Depends(AdminGuard), db: Session = Depends(get_db)):
    rows = db.query(MedicalEquipment).order_by(MedicalEquipment.asset_tag.asc()).all()
    return [
        {
            "id": e.id,
            "name": e.name,
            "asset_tag": e.asset_tag,
            "category": e.category,
            "department": e.department,
            "status": e.status,
            "last_maintenance_date": str(e.last_maintenance_date) if e.last_maintenance_date else None,
            "next_maintenance_date": str(e.next_maintenance_date) if e.next_maintenance_date else None,
            "notes": e.notes,
        }
        for e in rows
    ]


@router.post("/equipment", status_code=201)
def create_equipment(payload: EquipmentRequest, current_user: User = Depends(AdminGuard), db: Session = Depends(get_db)):
    if db.query(MedicalEquipment).filter(MedicalEquipment.asset_tag == payload.asset_tag).first():
        raise HTTPException(status_code=400, detail="Asset tag already exists")
    eq = MedicalEquipment(**payload.model_dump())
    db.add(eq)
    db.commit()
    db.refresh(eq)
    return {"id": eq.id, "asset_tag": eq.asset_tag}


@router.patch("/equipment/{equip_id}")
def update_equipment(equip_id: int, payload: EquipmentStatusRequest, current_user: User = Depends(AdminGuard), db: Session = Depends(get_db)):
    eq = db.query(MedicalEquipment).filter(MedicalEquipment.id == equip_id).first()
    if not eq:
        raise HTTPException(status_code=404, detail="Equipment not found")
    eq.status = payload.status
    if payload.status == "operational":
        eq.last_maintenance_date = date.today()
    if payload.next_maintenance_date is not None:
        eq.next_maintenance_date = payload.next_maintenance_date
    if payload.notes is not None:
        eq.notes = payload.notes
    db.commit()
    return {"id": eq.id, "status": eq.status}


@router.get("/pharmacy")
def list_pharmacy(current_user: User = Depends(AdminGuard), db: Session = Depends(get_db)):
    today = date.today()
    rows = db.query(PharmacyItem).order_by(PharmacyItem.expiry_date.asc()).all()
    return [
        {
            "id": p.id,
            "name": p.name,
            "generic_name": p.generic_name,
            "category": p.category,
            "batch_number": p.batch_number,
            "stock_quantity": p.stock_quantity,
            "reorder_threshold": p.reorder_threshold,
            "unit": p.unit,
            "unit_price": p.unit_price,
            "expiry_date": str(p.expiry_date),
            "days_to_expiry": (p.expiry_date - today).days,
            "is_low_stock": p.stock_quantity <= p.reorder_threshold,
            "is_expiring_soon": (p.expiry_date - today).days <= 45,
            "supplier": p.supplier,
        }
        for p in rows
    ]


@router.post("/pharmacy", status_code=201)
def add_pharmacy_item(payload: PharmacyItemRequest, current_user: User = Depends(AdminGuard), db: Session = Depends(get_db)):
    item = PharmacyItem(**payload.model_dump())
    db.add(item)
    db.commit()
    db.refresh(item)
    return {"id": item.id, "name": item.name}


@router.patch("/pharmacy/{item_id}")
def adjust_pharmacy_stock(item_id: int, payload: PharmacyStockAdjustRequest, current_user: User = Depends(AdminGuard), db: Session = Depends(get_db)):
    item = db.query(PharmacyItem).filter(PharmacyItem.id == item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Pharmacy item not found")
    item.stock_quantity = max(0, payload.stock_quantity)
    if payload.reorder_threshold is not None:
        item.reorder_threshold = max(1, payload.reorder_threshold)
    db.commit()
    return {"id": item.id, "stock_quantity": item.stock_quantity}


@router.get("/bills")
def list_all_bills(current_user: User = Depends(AdminGuard), db: Session = Depends(get_db)):
    rows = db.query(Bill).order_by(Bill.issued_at.desc()).all()
    out = []
    for b in rows:
        pat = db.query(User).filter(User.id == b.patient_id).first()
        out.append(
            {
                "id": b.id,
                "patient_id": b.patient_id,
                "patient_name": pat.full_name if pat else "",
                "description": b.description,
                "items": b.items,
                "total_amount": b.total_amount,
                "status": b.status,
                "issued_at": b.issued_at.isoformat(),
                "paid_at": b.paid_at.isoformat() if b.paid_at else None,
            }
        )
    return out


@router.post("/bills", status_code=201)
def create_bill(payload: BillCreateRequest, current_user: User = Depends(AdminGuard), db: Session = Depends(get_db)):
    total = round(sum(float(i.get("amount", 0)) for i in payload.items), 2)
    bill = Bill(
        patient_id=payload.patient_id,
        appointment_id=payload.appointment_id,
        description=payload.description,
        items=payload.items,
        total_amount=total,
        status=payload.status,
        paid_at=datetime.utcnow() if payload.status == "paid" else None,
    )
    db.add(bill)
    db.commit()
    db.refresh(bill)
    return {"id": bill.id, "total_amount": bill.total_amount}


@router.patch("/bills/{bill_id}/mark-paid")
def mark_bill_paid(bill_id: int, current_user: User = Depends(AdminGuard), db: Session = Depends(get_db)):
    bill = db.query(Bill).filter(Bill.id == bill_id).first()
    if not bill:
        raise HTTPException(status_code=404, detail="Bill not found")
    bill.status = "paid"
    bill.paid_at = datetime.utcnow()
    db.commit()
    return {"id": bill.id, "status": bill.status}


@router.get("/expenses")
def list_expenses(current_user: User = Depends(AdminGuard), db: Session = Depends(get_db)):
    rows = db.query(HospitalExpense).order_by(HospitalExpense.expense_date.desc()).all()
    return [
        {
            "id": e.id,
            "title": e.title,
            "category": e.category,
            "amount": e.amount,
            "vendor": e.vendor,
            "expense_date": str(e.expense_date),
            "notes": e.notes,
        }
        for e in rows
    ]


@router.post("/expenses", status_code=201)
def create_expense(payload: ExpenseCreateRequest, current_user: User = Depends(AdminGuard), db: Session = Depends(get_db)):
    exp = HospitalExpense(
        title=payload.title,
        category=payload.category,
        amount=payload.amount,
        vendor=payload.vendor,
        expense_date=payload.expense_date or date.today(),
        notes=payload.notes,
        recorded_by=current_user.id,
    )
    db.add(exp)
    db.commit()
    db.refresh(exp)
    return {"id": exp.id, "amount": exp.amount}


@router.get("/purchase-requests")
def list_purchase_requests(current_user: User = Depends(AdminGuard), db: Session = Depends(get_db)):
    rows = db.query(PurchaseRequest).order_by(PurchaseRequest.created_at.desc()).all()
    return [
        {
            "id": r.id,
            "pharmacy_item_id": r.pharmacy_item_id,
            "item_name": r.item_name,
            "requested_quantity": r.requested_quantity,
            "estimated_cost": r.estimated_cost,
            "supplier": r.supplier,
            "reason": r.reason,
            "status": r.status,
            "requested_by_agent": r.requested_by_agent,
            "created_at": r.created_at.isoformat(),
            "reviewed_at": r.reviewed_at.isoformat() if r.reviewed_at else None,
        }
        for r in rows
    ]


@router.post("/purchase-requests/{pr_id}/review")
def review_purchase_request(
    pr_id: int,
    payload: HITLDecisionRequest,
    current_user: User = Depends(AdminGuard),
    db: Session = Depends(get_db),
):
    pr = db.query(PurchaseRequest).filter(PurchaseRequest.id == pr_id).first()
    if not pr:
        raise HTTPException(status_code=404, detail="Purchase request not found")

    pr.status = "approved" if payload.decision == "approved" else "rejected"
    pr.approved_by = current_user.id
    pr.reviewed_at = datetime.utcnow()

    hitl = (
        db.query(HITLApproval)
        .filter(
            HITLApproval.action_type == "purchase_request",
            HITLApproval.entity_id == pr.id,
            HITLApproval.status == "pending",
        )
        .first()
    )
    if hitl:
        hitl.status = payload.decision
        hitl.reviewed_by = current_user.id
        hitl.reviewed_at = datetime.utcnow()
        hitl.review_notes = payload.review_notes

    if payload.decision == "approved":
        if pr.pharmacy_item_id:
            item = db.query(PharmacyItem).filter(PharmacyItem.id == pr.pharmacy_item_id).first()
            if item:
                item.stock_quantity += pr.requested_quantity
        db.add(
            HospitalExpense(
                title=f"PO Approved: {pr.item_name} ({pr.requested_quantity})",
                category="pharmacy",
                amount=pr.estimated_cost,
                vendor=pr.supplier,
                expense_date=date.today(),
                notes=f"Approved via HITL by {current_user.full_name}",
                recorded_by=current_user.id,
            )
        )
        send_hospital_email(
            db=db,
            recipient_email=current_user.email,
            recipient_name=pr.supplier or "Supplier",
            subject=f"Approved Purchase Order: {pr.item_name} x{pr.requested_quantity}",
            body=(
                f"Purchase Request #{pr.id} approved by {current_user.full_name}.\n"
                f"Item: {pr.item_name}\nQuantity: {pr.requested_quantity}\nEstimated Cost: ${pr.estimated_cost:.2f}"
            ),
            email_type="purchase_request",
        )

    db.commit()
    return {"id": pr.id, "status": pr.status}


@router.get("/appointments")
def admin_all_appointments(current_user: User = Depends(AdminGuard), db: Session = Depends(get_db)):
    rows = db.query(Appointment).order_by(Appointment.appointment_date.desc()).limit(50).all()
    out = []
    for a in rows:
        pat = db.query(User).filter(User.id == a.patient_id).first()
        doc = db.query(User).filter(User.id == a.doctor_id).first()
        out.append(
            {
                "id": a.id,
                "patient_name": pat.full_name if pat else "",
                "doctor_name": doc.full_name if doc else "",
                "department": a.department,
                "appointment_date": str(a.appointment_date),
                "time_slot": a.time_slot,
                "status": a.status,
                "reminder_sent": a.reminder_sent,
            }
        )
    return out


@router.get("/emails")
def list_email_logs(current_user: User = Depends(AdminGuard), db: Session = Depends(get_db)):
    rows = db.query(EmailLog).order_by(EmailLog.created_at.desc()).limit(60).all()
    return [
        {
            "id": e.id,
            "recipient_email": e.recipient_email,
            "recipient_name": e.recipient_name,
            "subject": e.subject,
            "body": e.body,
            "email_type": e.email_type,
            "status": e.status,
            "error_message": e.error_message,
            "created_at": e.created_at.isoformat(),
        }
        for e in rows
    ]
