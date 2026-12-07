import uuid
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import List
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.agents.crew_system import run_report_summary_workflow, run_symptom_triage_workflow
from app.auth import require_roles
from app.config import settings
from app.database import get_db
from app.models import (
    Appointment,
    Bill,
    ConsultationNote,
    DoctorProfile,
    HITLApproval,
    MedicalReport,
    SymptomAssessment,
    User,
)
from app.schemas import (
    AppointmentCreateRequest,
    AppointmentRescheduleRequest,
    SymptomInputRequest,
)
from app.services.email_service import send_hospital_email
from app.services.rag_service import rag_service

router = APIRouter(prefix="/api/patient", tags=["Patient Portal"])
PatientGuard = require_roles("patient")


def _compute_slots(start_hhmm: str, end_hhmm: str, duration_min: int) -> List[str]:
    start_dt = datetime.strptime(start_hhmm, "%H:%M")
    end_dt = datetime.strptime(end_hhmm, "%H:%M")
    slots: List[str] = []
    cur = start_dt
    while cur + timedelta(minutes=duration_min) <= end_dt:
        slots.append(cur.strftime("%H:%M"))
        cur += timedelta(minutes=duration_min)
    return slots


def _serialize_appointment(appt: Appointment, db: Session) -> dict:
    doc = db.query(User).filter(User.id == appt.doctor_id).first()
    pat = db.query(User).filter(User.id == appt.patient_id).first()
    return {
        "id": appt.id,
        "patient_id": appt.patient_id,
        "patient_name": pat.full_name if pat else "",
        "doctor_id": appt.doctor_id,
        "doctor_name": doc.full_name if doc else "",
        "department": appt.department,
        "appointment_date": str(appt.appointment_date),
        "time_slot": appt.time_slot,
        "reason": appt.reason,
        "status": appt.status,
        "reminder_sent": appt.reminder_sent,
        "follow_up_sent": appt.follow_up_sent,
        "notes": appt.notes,
        "created_at": appt.created_at.isoformat() if appt.created_at else None,
    }


@router.get("/dashboard")
def patient_dashboard(current_user: User = Depends(PatientGuard), db: Session = Depends(get_db)):
    appts = (
        db.query(Appointment)
        .filter(Appointment.patient_id == current_user.id)
        .order_by(Appointment.appointment_date.desc())
        .all()
    )
    reports = (
        db.query(MedicalReport)
        .filter(MedicalReport.patient_id == current_user.id)
        .order_by(MedicalReport.uploaded_at.desc())
        .all()
    )
    assessments = (
        db.query(SymptomAssessment)
        .filter(SymptomAssessment.patient_id == current_user.id)
        .order_by(SymptomAssessment.created_at.desc())
        .all()
    )
    bills = db.query(Bill).filter(Bill.patient_id == current_user.id).all()
    pending_amount = sum(b.total_amount for b in bills if b.status != "paid")
    return {
        "upcoming_appointments": len([a for a in appts if a.status in ("scheduled", "confirmed", "rescheduled") and a.appointment_date >= date.today()]),
        "total_reports": len(reports),
        "pending_confirmations": len([s for s in assessments if s.staff_confirmation_status == "pending_staff_confirmation"]),
        "pending_bill_total": round(pending_amount, 2),
        "recent_appointments": [_serialize_appointment(a, db) for a in appts[:5]],
    }


@router.get("/doctors")
def list_doctors(department: str | None = None, current_user: User = Depends(require_roles("patient", "doctor", "admin")), db: Session = Depends(get_db)):
    q = db.query(DoctorProfile, User).join(User, DoctorProfile.user_id == User.id)
    if department:
        q = q.filter(DoctorProfile.department.ilike(f"%{department}%"))
    rows = q.all()
    return [
        {
            "doctor_id": u.id,
            "full_name": u.full_name,
            "email": u.email,
            "department": d.department,
            "specialization": d.specialization,
            "experience_years": d.experience_years,
            "consultation_fee": d.consultation_fee,
            "available_days": d.available_days,
            "slot_start": d.slot_start,
            "slot_end": d.slot_end,
            "bio": d.bio,
        }
        for d, u in rows
    ]


@router.get("/doctors/{doctor_id}/availability")
def get_doctor_availability(
    doctor_id: int,
    target_date: date = Query(...),
    current_user: User = Depends(require_roles("patient", "doctor", "admin")),
    db: Session = Depends(get_db),
):
    doc_profile = db.query(DoctorProfile).filter(DoctorProfile.user_id == doctor_id).first()
    if not doc_profile:
        raise HTTPException(status_code=404, detail="Doctor not found")

    weekday = target_date.strftime("%a")
    is_working_day = weekday in (doc_profile.available_days or [])
    all_slots = _compute_slots(doc_profile.slot_start, doc_profile.slot_end, doc_profile.slot_duration_minutes)

    booked = (
        db.query(Appointment)
        .filter(
            Appointment.doctor_id == doctor_id,
            Appointment.appointment_date == target_date,
            Appointment.status != "cancelled",
        )
        .all()
    )
    booked_slots = {a.time_slot for a in booked}
    return {
        "doctor_id": doctor_id,
        "date": str(target_date),
        "weekday": weekday,
        "is_working_day": is_working_day,
        "slots": [
            {"time": slot, "available": is_working_day and (slot not in booked_slots)}
            for slot in all_slots
        ],
    }


@router.post("/reports/upload")
async def upload_medical_report(
    title: str = Form(...),
    report_type: str = Form("Lab / Diagnostic Report"),
    file: UploadFile = File(...),
    current_user: User = Depends(PatientGuard),
    db: Session = Depends(get_db),
):
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF medical reports are supported")

    safe_name = f"p{current_user.id}_{uuid.uuid4().hex[:10]}_{Path(file.filename).name}"
    dest_path = settings.upload_path / safe_name
    content_bytes = await file.read()
    if len(content_bytes) > 15 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="PDF file exceeds 15 MB limit")
    dest_path.write_bytes(content_bytes)

    extracted_text = rag_service.extract_pdf_text(dest_path)
    if not extracted_text:
        extracted_text = f"Uploaded PDF file '{file.filename}' ({title}). No selectable text layer detected."

    report = MedicalReport(
        patient_id=current_user.id,
        title=title.strip(),
        report_type=report_type.strip(),
        file_name=file.filename,
        file_path=str(dest_path),
        extracted_text=extracted_text,
        rag_indexed=False,
        chroma_chunk_count=0,
    )
    db.add(report)
    db.commit()
    db.refresh(report)

    chunk_count = rag_service.index_report(
        patient_id=current_user.id,
        report_id=report.id,
        title=report.title,
        report_type=report.report_type,
        text_content=extracted_text,
    )
    ai_res = run_report_summary_workflow(
        db=db,
        patient_id=current_user.id,
        report_title=report.title,
        extracted_text=extracted_text,
    )
    report.rag_indexed = chunk_count > 0
    report.chroma_chunk_count = chunk_count
    report.ai_summary = ai_res["summary"]
    report.ai_key_findings = ai_res["key_findings"]
    db.commit()
    db.refresh(report)

    return {
        "id": report.id,
        "title": report.title,
        "report_type": report.report_type,
        "file_name": report.file_name,
        "rag_indexed": report.rag_indexed,
        "chroma_chunk_count": report.chroma_chunk_count,
        "ai_summary": report.ai_summary,
        "ai_key_findings": report.ai_key_findings,
        "uploaded_at": report.uploaded_at.isoformat(),
    }


@router.get("/reports")
def list_my_reports(current_user: User = Depends(PatientGuard), db: Session = Depends(get_db)):
    rows = (
        db.query(MedicalReport)
        .filter(MedicalReport.patient_id == current_user.id)
        .order_by(MedicalReport.uploaded_at.desc())
        .all()
    )
    return [
        {
            "id": r.id,
            "title": r.title,
            "report_type": r.report_type,
            "file_name": r.file_name,
            "rag_indexed": r.rag_indexed,
            "chroma_chunk_count": r.chroma_chunk_count,
            "ai_summary": r.ai_summary,
            "ai_key_findings": r.ai_key_findings,
            "uploaded_at": r.uploaded_at.isoformat(),
        }
        for r in rows
    ]


@router.get("/reports/{report_id}/download")
def download_report_pdf(
    report_id: int,
    current_user: User = Depends(require_roles("patient", "doctor", "admin")),
    db: Session = Depends(get_db),
):
    report = db.query(MedicalReport).filter(MedicalReport.id == report_id).first()
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")
    if current_user.role == "patient" and report.patient_id != current_user.id:
        raise HTTPException(status_code=403, detail="Access denied")
    pdf_path = Path(report.file_path)
    if not pdf_path.exists():
        raise HTTPException(status_code=404, detail="PDF file not found on server")
    return FileResponse(path=str(pdf_path), media_type="application/pdf", filename=report.file_name)


@router.post("/symptoms")
def submit_symptoms(
    payload: SymptomInputRequest,
    current_user: User = Depends(PatientGuard),
    db: Session = Depends(get_db),
):
    triage_res = run_symptom_triage_workflow(
        db=db,
        patient_id=current_user.id,
        symptoms=payload.symptoms,
        severity=payload.severity,
        duration=payload.duration,
    )
    sa = SymptomAssessment(
        patient_id=current_user.id,
        symptoms=payload.symptoms,
        severity=payload.severity,
        duration=payload.duration,
        suggested_department=triage_res["suggested_department"],
        confidence_score=triage_res["confidence_score"],
        rationale=triage_res["rationale"],
        rag_context_used=triage_res["rag_context_used"],
        staff_confirmation_status="pending_staff_confirmation",
        agent_run_id=triage_res["agent_run"].id,
    )
    db.add(sa)
    db.commit()
    db.refresh(sa)

    hitl = HITLApproval(
        agent_run_id=triage_res["agent_run"].id,
        action_type="department_confirmation",
        entity_type="symptom_assessment",
        entity_id=sa.id,
        title=f"Confirm Department Routing: {current_user.full_name} -> {sa.suggested_department}",
        summary=f"Symptoms ({sa.severity}, {sa.duration}): {sa.symptoms[:180]}",
        proposed_payload={"symptom_assessment_id": sa.id, "suggested_department": sa.suggested_department},
        risk_level="high" if payload.severity.lower() == "urgent" else "medium",
        status="pending",
    )
    db.add(hitl)
    db.commit()

    return {
        "id": sa.id,
        "suggested_department": sa.suggested_department,
        "confidence_score": sa.confidence_score,
        "rationale": sa.rationale,
        "staff_confirmation_status": sa.staff_confirmation_status,
        "available_doctors": triage_res["available_doctors"],
        "agent_run_id": sa.agent_run_id,
        "llm_mode": triage_res["agent_run"].llm_mode,
        "created_at": sa.created_at.isoformat(),
    }


@router.get("/symptoms")
def list_my_symptoms(current_user: User = Depends(PatientGuard), db: Session = Depends(get_db)):
    rows = (
        db.query(SymptomAssessment)
        .filter(SymptomAssessment.patient_id == current_user.id)
        .order_by(SymptomAssessment.created_at.desc())
        .all()
    )
    return [
        {
            "id": s.id,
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
        for s in rows
    ]


@router.get("/appointments")
def list_my_appointments(current_user: User = Depends(PatientGuard), db: Session = Depends(get_db)):
    rows = (
        db.query(Appointment)
        .filter(Appointment.patient_id == current_user.id)
        .order_by(Appointment.appointment_date.desc(), Appointment.time_slot.asc())
        .all()
    )
    return [_serialize_appointment(a, db) for a in rows]


@router.post("/appointments", status_code=201)
def book_appointment(
    payload: AppointmentCreateRequest,
    current_user: User = Depends(PatientGuard),
    db: Session = Depends(get_db),
):
    if payload.appointment_date < date.today():
        raise HTTPException(status_code=400, detail="Cannot book an appointment in the past")

    doc_profile = db.query(DoctorProfile).filter(DoctorProfile.user_id == payload.doctor_id).first()
    doc_user = db.query(User).filter(User.id == payload.doctor_id, User.role == "doctor").first()
    if not doc_profile or not doc_user:
        raise HTTPException(status_code=404, detail="Selected doctor not found")

    weekday = payload.appointment_date.strftime("%a")
    if weekday not in (doc_profile.available_days or []):
        raise HTTPException(status_code=400, detail=f"{doc_user.full_name} is not available on {weekday}")

    conflict = (
        db.query(Appointment)
        .filter(
            Appointment.doctor_id == payload.doctor_id,
            Appointment.appointment_date == payload.appointment_date,
            Appointment.time_slot == payload.time_slot,
            Appointment.status != "cancelled",
        )
        .first()
    )
    if conflict:
        raise HTTPException(status_code=409, detail="Selected slot is already booked")

    appt = Appointment(
        patient_id=current_user.id,
        doctor_id=payload.doctor_id,
        department=payload.department or doc_profile.department,
        appointment_date=payload.appointment_date,
        time_slot=payload.time_slot,
        reason=payload.reason,
        status="scheduled",
    )
    db.add(appt)
    db.flush()

    bill = Bill(
        patient_id=current_user.id,
        appointment_id=appt.id,
        description=f"{appt.department} Consultation - {doc_user.full_name}",
        items=[{"label": f"{appt.department} Consultation Fee", "amount": doc_profile.consultation_fee}],
        total_amount=doc_profile.consultation_fee,
        status="pending",
    )
    db.add(bill)
    db.commit()
    db.refresh(appt)

    send_hospital_email(
        db=db,
        recipient_email=current_user.email,
        recipient_name=current_user.full_name,
        subject=f"Appointment Confirmation: {appt.department} ({appt.appointment_date})",
        body=(
            f"Dear {current_user.full_name},\n\n"
            f"Your appointment has been booked:\n"
            f"- Doctor: {doc_user.full_name} ({appt.department})\n"
            f"- Date: {appt.appointment_date}\n"
            f"- Time: {appt.time_slot}\n\n"
            f"MediAgent AI Hospital"
        ),
        email_type="appointment_update",
    )
    return _serialize_appointment(appt, db)


@router.patch("/appointments/{appointment_id}/reschedule")
def reschedule_appointment(
    appointment_id: int,
    payload: AppointmentRescheduleRequest,
    current_user: User = Depends(PatientGuard),
    db: Session = Depends(get_db),
):
    appt = (
        db.query(Appointment)
        .filter(Appointment.id == appointment_id, Appointment.patient_id == current_user.id)
        .first()
    )
    if not appt:
        raise HTTPException(status_code=404, detail="Appointment not found")
    if appt.status in ("completed", "cancelled"):
        raise HTTPException(status_code=400, detail=f"Cannot reschedule a {appt.status} appointment")
    if payload.appointment_date < date.today():
        raise HTTPException(status_code=400, detail="New date cannot be in the past")

    conflict = (
        db.query(Appointment)
        .filter(
            Appointment.doctor_id == appt.doctor_id,
            Appointment.appointment_date == payload.appointment_date,
            Appointment.time_slot == payload.time_slot,
            Appointment.status != "cancelled",
            Appointment.id != appt.id,
        )
        .first()
    )
    if conflict:
        raise HTTPException(status_code=409, detail="Target slot is already booked")

    appt.appointment_date = payload.appointment_date
    appt.time_slot = payload.time_slot
    if payload.reason:
        appt.reason = payload.reason
    appt.status = "rescheduled"
    appt.reminder_sent = False
    db.commit()
    db.refresh(appt)

    send_hospital_email(
        db=db,
        recipient_email=current_user.email,
        recipient_name=current_user.full_name,
        subject=f"Appointment Rescheduled: {appt.appointment_date} at {appt.time_slot}",
        body=(
            f"Dear {current_user.full_name},\n\n"
            f"Your {appt.department} appointment has been rescheduled to {appt.appointment_date} at {appt.time_slot}.\n\n"
            f"MediAgent AI Hospital"
        ),
        email_type="appointment_update",
    )
    return _serialize_appointment(appt, db)


@router.patch("/appointments/{appointment_id}/cancel")
def cancel_appointment(
    appointment_id: int,
    current_user: User = Depends(PatientGuard),
    db: Session = Depends(get_db),
):
    appt = (
        db.query(Appointment)
        .filter(Appointment.id == appointment_id, Appointment.patient_id == current_user.id)
        .first()
    )
    if not appt:
        raise HTTPException(status_code=404, detail="Appointment not found")
    appt.status = "cancelled"
    db.commit()
    db.refresh(appt)
    return _serialize_appointment(appt, db)


@router.get("/history")
def get_medical_history(current_user: User = Depends(PatientGuard), db: Session = Depends(get_db)):
    consultations = (
        db.query(ConsultationNote)
        .filter(ConsultationNote.patient_id == current_user.id)
        .order_by(ConsultationNote.created_at.desc())
        .all()
    )
    result = []
    for c in consultations:
        doc = db.query(User).filter(User.id == c.doctor_id).first()
        result.append(
            {
                "id": c.id,
                "appointment_id": c.appointment_id,
                "doctor_name": doc.full_name if doc else "",
                "clinical_notes": c.clinical_notes,
                "prescription_items": c.prescription_items,
                "follow_up_instructions": c.follow_up_instructions,
                "follow_up_date": str(c.follow_up_date) if c.follow_up_date else None,
                "created_at": c.created_at.isoformat(),
            }
        )
    return result


@router.get("/bills")
def list_my_bills(current_user: User = Depends(PatientGuard), db: Session = Depends(get_db)):
    bills = (
        db.query(Bill)
        .filter(Bill.patient_id == current_user.id)
        .order_by(Bill.issued_at.desc())
        .all()
    )
    return [
        {
            "id": b.id,
            "description": b.description,
            "items": b.items,
            "total_amount": b.total_amount,
            "status": b.status,
            "issued_at": b.issued_at.isoformat(),
            "paid_at": b.paid_at.isoformat() if b.paid_at else None,
        }
        for b in bills
    ]


@router.post("/bills/{bill_id}/pay")
def pay_bill(bill_id: int, current_user: User = Depends(PatientGuard), db: Session = Depends(get_db)):
    bill = db.query(Bill).filter(Bill.id == bill_id, Bill.patient_id == current_user.id).first()
    if not bill:
        raise HTTPException(status_code=404, detail="Bill not found")
    bill.status = "paid"
    bill.paid_at = datetime.utcnow()
    db.commit()
    db.refresh(bill)
    return {"id": bill.id, "status": bill.status, "paid_at": bill.paid_at.isoformat()}
