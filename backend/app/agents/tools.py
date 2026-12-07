import json
from datetime import date, timedelta
from typing import List
from crewai.tools import tool

from app.database import SessionLocal
from app.models import (
    AgentMemory,
    Appointment,
    Bed,
    DoctorProfile,
    MedicalEquipment,
    PatientProfile,
    PharmacyItem,
    User,
)
from app.services.rag_service import rag_service


@tool("query_patient_rag_records")
def query_patient_rag_records(patient_id: int, query: str) -> str:
    """Retrieve relevant medical report excerpts for a patient from ChromaDB vector store."""
    chunks = rag_service.retrieve_patient_context(patient_id=int(patient_id), query=query, top_k=5)
    if not chunks:
        return json.dumps({"patient_id": patient_id, "matches": [], "note": "No indexed PDF chunks found."})
    return json.dumps({"patient_id": patient_id, "matches": chunks}, default=str)


@tool("get_patient_profile_and_history")
def get_patient_profile_and_history(patient_id: int) -> str:
    """Fetch patient demographics, allergies, and recent appointments from PostgreSQL."""
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.id == int(patient_id)).first()
        if not user:
            return json.dumps({"error": "Patient not found"})
        profile = db.query(PatientProfile).filter(PatientProfile.user_id == int(patient_id)).first()
        appts = (
            db.query(Appointment)
            .filter(Appointment.patient_id == int(patient_id))
            .order_by(Appointment.appointment_date.desc())
            .limit(5)
            .all()
        )
        return json.dumps(
            {
                "full_name": user.full_name,
                "blood_group": profile.blood_group if profile else "",
                "allergies": profile.allergies if profile else "",
                "medical_notes": profile.medical_notes if profile else "",
                "recent_appointments": [
                    {
                        "department": a.department,
                        "date": str(a.appointment_date),
                        "status": a.status,
                        "reason": a.reason,
                    }
                    for a in appts
                ],
            }
        )
    finally:
        db.close()


@tool("check_department_doctors_and_slots")
def check_department_doctors_and_slots(department: str) -> str:
    """Find doctors in a given hospital department and their consultation schedule."""
    db = SessionLocal()
    try:
        rows = (
            db.query(DoctorProfile, User)
            .join(User, DoctorProfile.user_id == User.id)
            .filter(DoctorProfile.department.ilike(f"%{department}%"))
            .all()
        )
        return json.dumps(
            [
                {
                    "doctor_id": u.id,
                    "doctor_name": u.full_name,
                    "department": d.department,
                    "specialization": d.specialization,
                    "available_days": d.available_days,
                    "hours": f"{d.slot_start}-{d.slot_end}",
                }
                for d, u in rows
            ]
        )
    finally:
        db.close()


@tool("inspect_hospital_bed_capacity")
def inspect_hospital_bed_capacity() -> str:
    """Inspect hospital bed availability and occupancy across wards."""
    db = SessionLocal()
    try:
        beds = db.query(Bed).all()
        summary = {"total": len(beds), "available": 0, "occupied": 0, "maintenance": 0, "by_ward": {}}
        for b in beds:
            summary[b.status] = summary.get(b.status, 0) + 1
            ward = summary["by_ward"].setdefault(b.ward, {"available": 0, "occupied": 0, "maintenance": 0})
            ward[b.status] = ward.get(b.status, 0) + 1
        return json.dumps(summary)
    finally:
        db.close()


@tool("scan_pharmacy_inventory_and_expiry")
def scan_pharmacy_inventory_and_expiry() -> str:
    """Scan pharmacy stock for low-stock items and medicines expiring within 45 days."""
    db = SessionLocal()
    try:
        today = date.today()
        horizon = today + timedelta(days=45)
        items = db.query(PharmacyItem).all()
        low_stock: List[dict] = []
        expiring: List[dict] = []
        for item in items:
            if item.stock_quantity <= item.reorder_threshold:
                low_stock.append(
                    {
                        "id": item.id,
                        "name": item.name,
                        "stock_quantity": item.stock_quantity,
                        "reorder_threshold": item.reorder_threshold,
                        "unit": item.unit,
                        "unit_price": item.unit_price,
                        "supplier": item.supplier,
                    }
                )
            if item.expiry_date <= horizon:
                expiring.append(
                    {
                        "id": item.id,
                        "name": item.name,
                        "batch_number": item.batch_number,
                        "expiry_date": str(item.expiry_date),
                        "days_remaining": (item.expiry_date - today).days,
                        "stock_quantity": item.stock_quantity,
                    }
                )
        return json.dumps({"low_stock": low_stock, "expiring_or_expired": expiring})
    finally:
        db.close()


@tool("scan_equipment_maintenance_status")
def scan_equipment_maintenance_status() -> str:
    """Check hospital medical equipment status and maintenance due within 14 days."""
    db = SessionLocal()
    try:
        today = date.today()
        soon = today + timedelta(days=14)
        equip = db.query(MedicalEquipment).all()
        attention = []
        for eq in equip:
            due_soon = eq.next_maintenance_date is not None and eq.next_maintenance_date <= soon
            if eq.status in ("maintenance", "out_of_service") or due_soon:
                attention.append(
                    {
                        "id": eq.id,
                        "name": eq.name,
                        "asset_tag": eq.asset_tag,
                        "department": eq.department,
                        "status": eq.status,
                        "next_maintenance_date": str(eq.next_maintenance_date) if eq.next_maintenance_date else None,
                    }
                )
        return json.dumps({"total_equipment": len(equip), "needs_attention": attention})
    finally:
        db.close()


@tool("read_agent_memory")
def read_agent_memory(scope: str, memory_key: str = "") -> str:
    """Read persistent operational or patient memories stored by MediAgent AI."""
    db = SessionLocal()
    try:
        q = db.query(AgentMemory).filter(AgentMemory.scope == scope)
        if memory_key:
            q = q.filter(AgentMemory.memory_key.ilike(f"%{memory_key}%"))
        rows = q.order_by(AgentMemory.updated_at.desc()).limit(10).all()
        return json.dumps(
            [
                {
                    "agent_name": r.agent_name,
                    "memory_key": r.memory_key,
                    "content": r.content,
                    "importance": r.importance,
                }
                for r in rows
            ]
        )
    finally:
        db.close()


@tool("write_agent_memory")
def write_agent_memory(agent_name: str, scope: str, memory_key: str, content: str) -> str:
    """Persist a structured insight into long-term agent memory in PostgreSQL."""
    db = SessionLocal()
    try:
        existing = (
            db.query(AgentMemory)
            .filter(AgentMemory.scope == scope, AgentMemory.memory_key == memory_key)
            .first()
        )
        if existing:
            existing.content = content
            existing.agent_name = agent_name
            db.commit()
            return json.dumps({"status": "updated", "memory_key": memory_key})
        mem = AgentMemory(
            agent_name=agent_name,
            scope=scope,
            memory_key=memory_key,
            content=content,
            importance=0.8,
        )
        db.add(mem)
        db.commit()
        return json.dumps({"status": "created", "memory_key": memory_key})
    finally:
        db.close()
