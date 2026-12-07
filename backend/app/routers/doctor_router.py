from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.agents.crew_system import answer_patient_rag_question
from app.auth import require_roles, serialize_user
from app.database import get_db
from app.models import (
    Appointment,
    ConsultationNote,
    HITLApproval,
    MedicalReport,
    SymptomAssessment,
    User,
)
from app.schemas import (
    AppointmentStatusRequest,
    ConfirmDepartmentRequest,
    ConsultationCreateRequest,
    RagQueryRequest,
)
from app.services.email_service import send_hospital_email

router = APIRouter(prefix="/api/doctor", tags=["Doctor Portal"])
DoctorGuard = require_roles("doctor")


@router.get("/dashboard")
def doctor_dashboard(current_user: User = Depends(DoctorGuard), db: Session = Depends(get_db)):
    appts = (
        db.query(Appointment)
        .filter(Appointment.doctor_id == current_user.id)
        .order_by(Appointment.appointment_date.asc(), Appointment.time_slot.asc())
        .all()
    )
    pending_triage = (
        db.query(SymptomAssessment)
        .filter(SymptomAssessment.staff_confirmation_status == "pending_staff_confirmation")
        .order_by(SymptomAssessment.created_at.desc())
        .all()
    )
    consultations_count = db.query(ConsultationNote).filter(ConsultationNote.doctor_id == current_user.id).count()
    patient_ids = {a.patient_id for a in appts}
    return {
        "total_appointments": len(appts),
        "upcoming_appointments": len([a for a in appts if a.status in ("scheduled", "confirmed", "rescheduled")]),
        "pending_triage_confirmations": len(pending_triage),
        "consultations_logged": consultations_count,
        "assigned_patients_count": len(patient_ids),
    }


@router.get("/appointments")
def doctor_appointments(current_user: User = Depends(DoctorGuard), db: Session = Depends(get_db)):
    appts = (
        db.query(Appointment)
        .filter(Appointment.doctor_id == current_user.id)
        .order_by(Appointment.appointment_date.asc(), Appointment.time_slot.asc())
        .all()
    )
    res = []
    for a in appts:
        pat = db.query(User).filter(User.id == a.patient_id).first()
        res.append(
            {
                "id": a.id,
                "patient_id": a.patient_id,
                "patient_name": pat.full_name if pat else "",
                "patient_email": pat.email if pat else "",
                "department": a.department,
                "appointment_date": str(a.appointment_date),
                "time_slot": a.time_slot,
                "reason": a.reason,
                "status": a.status,
                "notes": a.notes,
                "reminder_sent": a.reminder_sent,
                "follow_up_sent": a.follow_up_sent,
            }
        )
    return res


@router.patch("/appointments/{appointment_id}/status")
def update_appointment_status(
    appointment_id: int,
    payload: AppointmentStatusRequest,
    current_user: User = Depends(DoctorGuard),
    db: Session = Depends(get_db),
):
    appt = (
        db.query(Appointment)
        .filter(Appointment.id == appointment_id, Appointment.doctor_id == current_user.id)
        .first()
    )
    if not appt:
        raise HTTPException(status_code=404, detail="Appointment not found")
    appt.status = payload.status
    if payload.notes is not None:
        appt.notes = payload.notes
    db.commit()
    db.refresh(appt)
    return {"id": appt.id, "status": appt.status, "notes": appt.notes}


@router.get("/patients")
def list_patients(current_user: User = Depends(require_roles("doctor", "admin")), db: Session = Depends(get_db)):
    patients = db.query(User).filter(User.role == "patient").order_by(User.full_name.asc()).all()
    return [serialize_user(p) for p in patients]


@router.get("/patients/{patient_id}")
def get_patient_full_record(
    patient_id: int,
    current_user: User = Depends(require_roles("doctor", "admin")),
    db: Session = Depends(get_db),
):
    patient = db.query(User).filter(User.id == patient_id, User.role == "patient").first()
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    reports = (
        db.query(MedicalReport)
        .filter(MedicalReport.patient_id == patient_id)
        .order_by(MedicalReport.uploaded_at.desc())
        .all()
    )
    symptoms = (
        db.query(SymptomAssessment)
        .filter(SymptomAssessment.patient_id == patient_id)
        .order_by(SymptomAssessment.created_at.desc())
        .all()
    )
    consultations = (
        db.query(ConsultationNote)
        .filter(ConsultationNote.patient_id == patient_id)
        .order_by(ConsultationNote.created_at.desc())
        .all()
    )
    appts = (
        db.query(Appointment)
        .filter(Appointment.patient_id == patient_id)
        .order_by(Appointment.appointment_date.desc())
        .all()
    )

    return {
        "patient": serialize_user(patient),
        "reports": [
            {
                "id": r.id,
                "title": r.title,
                "report_type": r.report_type,
                "file_name": r.file_name,
                "ai_summary": r.ai_summary,
                "ai_key_findings": r.ai_key_findings,
                "rag_indexed": r.rag_indexed,
                "chroma_chunk_count": r.chroma_chunk_count,
                "uploaded_at": r.uploaded_at.isoformat(),
            }
            for r in reports
        ],
        "symptom_assessments": [
            {
                "id": s.id,
                "symptoms": s.symptoms,
                "severity": s.severity,
                "duration": s.duration,
                "suggested_department": s.suggested_department,
                "confirmed_department": s.confirmed_department,
                "staff_confirmation_status": s.staff_confirmation_status,
                "rationale": s.rationale,
                "created_at": s.created_at.isoformat(),
            }
            for s in symptoms
        ],
        "consultations": [
            {
                "id": c.id,
                "doctor_id": c.doctor_id,
                "doctor_name": (db.query(User).filter(User.id == c.doctor_id).first() or User(full_name="Physician")).full_name,
                "clinical_notes": c.clinical_notes,
                "prescription_items": c.prescription_items,
                "follow_up_instructions": c.follow_up_instructions,
                "follow_up_date": str(c.follow_up_date) if c.follow_up_date else None,
                "follow_up_email_sent": c.follow_up_email_sent,
                "created_at": c.created_at.isoformat(),
            }
            for c in consultations
        ],
        "appointments": [
            {
                "id": a.id,
                "department": a.department,
                "appointment_date": str(a.appointment_date),
                "time_slot": a.time_slot,
                "status": a.status,
                "reason": a.reason,
            }
            for a in appts
        ],
    }


@router.post("/rag/query")
def query_patient_records_rag(
    payload: RagQueryRequest,
    current_user: User = Depends(require_roles("doctor", "admin")),
    db: Session = Depends(get_db),
):
    return answer_patient_rag_question(db=db, patient_id=payload.patient_id, question=payload.question)


@router.get("/triage-pending")
def list_pending_triage(current_user: User = Depends(require_roles("doctor", "admin")), db: Session = Depends(get_db)):
    rows = db.query(SymptomAssessment).order_by(SymptomAssessment.created_at.desc()).limit(30).all()
    out = []
    for s in rows:
        pat = db.query(User).filter(User.id == s.patient_id).first()
        out.append(
            {
                "id": s.id,
                "patient_id": s.patient_id,
                "patient_name": pat.full_name if pat else "",
                "symptoms": s.symptoms,
                "severity": s.severity,
                "duration": s.duration,
                "suggested_department": s.suggested_department,
                "confirmed_department": s.confirmed_department,
                "confidence_score": s.confidence_score,
                "rationale": s.rationale,
                "staff_confirmation_status": s.staff_confirmation_status,
                "created_at": s.created_at.isoformat(),
            }
        )
    return out


@router.post("/triage/{assessment_id}/confirm")
def confirm_department_routing(
    assessment_id: int,
    payload: ConfirmDepartmentRequest,
    current_user: User = Depends(require_roles("doctor", "admin")),
    db: Session = Depends(get_db),
):
    sa = db.query(SymptomAssessment).filter(SymptomAssessment.id == assessment_id).first()
    if not sa:
        raise HTTPException(status_code=404, detail="Symptom assessment not found")

    sa.confirmed_department = payload.confirmed_department
    sa.staff_confirmation_status = payload.status
    sa.confirmed_by = current_user.id

    hitl = (
        db.query(HITLApproval)
        .filter(
            HITLApproval.action_type == "department_confirmation",
            HITLApproval.entity_id == sa.id,
            HITLApproval.status == "pending",
        )
        .first()
    )
    if hitl:
        hitl.status = "approved"
        hitl.reviewed_by = current_user.id
        hitl.reviewed_at = datetime.utcnow()
        hitl.review_notes = payload.notes or f"Confirmed department: {payload.confirmed_department}"

    db.commit()
    return {
        "id": sa.id,
        "confirmed_department": sa.confirmed_department,
        "staff_confirmation_status": sa.staff_confirmation_status,
    }


@router.post("/consultations", status_code=201)
def add_consultation_and_prescription(
    payload: ConsultationCreateRequest,
    current_user: User = Depends(DoctorGuard),
    db: Session = Depends(get_db),
):
    patient = db.query(User).filter(User.id == payload.patient_id, User.role == "patient").first()
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    note = ConsultationNote(
        appointment_id=payload.appointment_id,
        patient_id=payload.patient_id,
        doctor_id=current_user.id,
        clinical_notes=payload.clinical_notes,
        prescription_items=[item.model_dump() for item in payload.prescription_items],
        follow_up_instructions=payload.follow_up_instructions,
        follow_up_date=payload.follow_up_date,
        follow_up_email_sent=False,
    )
    db.add(note)

    if payload.appointment_id:
        appt = db.query(Appointment).filter(Appointment.id == payload.appointment_id).first()
        if appt and appt.doctor_id == current_user.id:
            appt.status = "completed"
            if payload.send_follow_up_email:
                appt.follow_up_sent = True

    db.commit()
    db.refresh(note)

    if payload.send_follow_up_email and (payload.follow_up_instructions or payload.prescription_items):
        rx_lines = "\n".join(
            [f"- {p.medicine} ({p.dosage}, {p.frequency} for {p.duration})" for p in payload.prescription_items]
        ) or "No medications prescribed."
        send_hospital_email(
            db=db,
            recipient_email=patient.email,
            recipient_name=patient.full_name,
            subject=f"Consultation Summary & Follow-Up Instructions from {current_user.full_name}",
            body=(
                f"Dear {patient.full_name},\n\n"
                f"Thank you for visiting {current_user.full_name}.\n\n"
                f"Physician Prescription:\n{rx_lines}\n\n"
                f"Follow-Up Instructions:\n{payload.follow_up_instructions or 'Follow care plan as discussed.'}\n"
                + (f"Recommended Follow-Up Date: {payload.follow_up_date}\n\n" if payload.follow_up_date else "\n")
                + "MediAgent AI Hospital"
            ),
            email_type="follow_up",
        )
        note.follow_up_email_sent = True
        db.commit()

    return {"id": note.id, "follow_up_email_sent": note.follow_up_email_sent, "created_at": note.created_at.isoformat()}
