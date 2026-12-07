from datetime import date, datetime
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.agents.crew_system import (
    is_groq_configured,
    run_operations_sweep_workflow,
    run_reminder_dispatch_workflow,
)
from app.auth import require_roles
from app.config import settings
from app.database import ACTIVE_DB_BACKEND, get_db
from app.models import (
    AgentMemory,
    AgentRun,
    HITLApproval,
    HospitalExpense,
    MedicalEquipment,
    PharmacyItem,
    PurchaseRequest,
    SymptomAssessment,
    User,
)
from app.schemas import HITLDecisionRequest, WorkflowTriggerRequest
from app.services.email_service import is_smtp_configured, send_hospital_email
from app.services.rag_service import rag_service

router = APIRouter(prefix="/api/agents", tags=["Multi-Agent AI & HITL Governance"])
StaffGuard = require_roles("admin", "doctor")


@router.get("/overview")
def agents_overview(current_user: User = Depends(StaffGuard), db: Session = Depends(get_db)):
    runs = db.query(AgentRun).all()
    return {
        "system_status": {
            "database_backend": ACTIVE_DB_BACKEND,
            "groq_configured": is_groq_configured(),
            "groq_model": settings.GROQ_MODEL,
            "smtp_configured": is_smtp_configured(),
            "rag_stats": rag_service.stats(),
        },
        "metrics": {
            "total_agent_runs": len(runs),
            "groq_live_runs": len([r for r in runs if r.llm_mode == "groq_live"]),
            "pending_hitl": db.query(HITLApproval).filter(HITLApproval.status == "pending").count(),
            "total_memories": db.query(AgentMemory).count(),
        },
        "specialised_agents": [
            {
                "name": "Hospital Operations Planner & Coordinator",
                "role": "Autonomous planning & task delegation across clinical and operational crews",
                "capabilities": ["Planning", "Delegation", "Telemetry Synthesis"],
            },
            {
                "name": "Triage & Department Routing Agent",
                "role": "Maps symptoms + RAG context to department suggestions (requires staff confirmation)",
                "capabilities": ["Tool Calling", "RAG Context", "Non-Diagnostic Routing"],
            },
            {
                "name": "Medical Record & RAG Summarizer Agent",
                "role": "Extracts & indexes PDF medical reports in ChromaDB and drafts factual physician summaries",
                "capabilities": ["LangChain Splitting", "ChromaDB Retrieval", "Persistent Memory"],
            },
            {
                "name": "Pharmacy, Equipment & Scheduling Agent",
                "role": "Monitors low stock, medicine expiry, equipment due dates, and dispatches reminders",
                "capabilities": ["Inventory Audit", "Purchase Drafting", "Gmail SMTP Automation"],
            },
            {
                "name": "Clinical Safety & Self-Reflection Reviewer",
                "role": "Critiques agent outputs for diagnostic/prescriptive drift and gates critical actions via HITL",
                "capabilities": ["Self-Reflection", "Safety Guardrails", "HITL Gating"],
            },
        ],
    }


@router.get("/runs")
def list_agent_runs(current_user: User = Depends(StaffGuard), db: Session = Depends(get_db)):
    rows = db.query(AgentRun).order_by(AgentRun.created_at.desc()).limit(40).all()
    return [
        {
            "id": r.id,
            "workflow_name": r.workflow_name,
            "trigger_type": r.trigger_type,
            "status": r.status,
            "llm_mode": r.llm_mode,
            "plan_steps": r.plan_steps,
            "delegation_trace": r.delegation_trace,
            "tool_calls": r.tool_calls,
            "reflection_notes": r.reflection_notes,
            "final_output": r.final_output,
            "hitl_required": r.hitl_required,
            "duration_ms": r.duration_ms,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.get("/memories")
def list_agent_memories(current_user: User = Depends(StaffGuard), db: Session = Depends(get_db)):
    rows = db.query(AgentMemory).order_by(AgentMemory.updated_at.desc()).limit(50).all()
    return [
        {
            "id": m.id,
            "agent_name": m.agent_name,
            "memory_key": m.memory_key,
            "scope": m.scope,
            "patient_id": m.patient_id,
            "content": m.content,
            "importance": m.importance,
            "updated_at": m.updated_at.isoformat() if m.updated_at else None,
        }
        for m in rows
    ]


@router.get("/hitl")
def list_hitl_approvals(status: str | None = None, current_user: User = Depends(StaffGuard), db: Session = Depends(get_db)):
    q = db.query(HITLApproval)
    if status:
        q = q.filter(HITLApproval.status == status)
    rows = q.order_by(HITLApproval.created_at.desc()).limit(50).all()
    return [
        {
            "id": h.id,
            "agent_run_id": h.agent_run_id,
            "action_type": h.action_type,
            "entity_type": h.entity_type,
            "entity_id": h.entity_id,
            "title": h.title,
            "summary": h.summary,
            "proposed_payload": h.proposed_payload,
            "risk_level": h.risk_level,
            "status": h.status,
            "review_notes": h.review_notes,
            "created_at": h.created_at.isoformat(),
            "reviewed_at": h.reviewed_at.isoformat() if h.reviewed_at else None,
        }
        for h in rows
    ]


@router.post("/hitl/{hitl_id}/decision")
def decide_hitl_approval(
    hitl_id: int,
    payload: HITLDecisionRequest,
    current_user: User = Depends(StaffGuard),
    db: Session = Depends(get_db),
):
    hitl = db.query(HITLApproval).filter(HITLApproval.id == hitl_id).first()
    if not hitl:
        raise HTTPException(status_code=404, detail="HITL item not found")
    if hitl.status != "pending":
        raise HTTPException(status_code=400, detail=f"HITL item already {hitl.status}")

    if payload.decision not in ("approved", "rejected"):
        raise HTTPException(status_code=400, detail="Decision must be 'approved' or 'rejected'")

    if hitl.action_type in ("purchase_request", "equipment_maintenance") and current_user.role != "admin":
        raise HTTPException(status_code=403, detail="Only hospital administrators can approve procurement or equipment actions")

    hitl.status = payload.decision
    hitl.reviewed_by = current_user.id
    hitl.review_notes = payload.review_notes
    hitl.reviewed_at = datetime.utcnow()

    # Execute downstream domain update cleanly
    if hitl.action_type == "department_confirmation" and hitl.entity_id:
        sa = db.query(SymptomAssessment).filter(SymptomAssessment.id == hitl.entity_id).first()
        if sa:
            if payload.decision == "approved":
                chosen = payload.override_value or sa.suggested_department
                sa.confirmed_department = chosen
                sa.staff_confirmation_status = "reassigned" if payload.override_value else "confirmed"
            else:
                sa.staff_confirmation_status = "reassigned"
                sa.confirmed_department = payload.override_value or "General Medicine"
            sa.confirmed_by = current_user.id

    elif hitl.action_type == "purchase_request" and hitl.entity_id:
        pr = db.query(PurchaseRequest).filter(PurchaseRequest.id == hitl.entity_id).first()
        if pr:
            pr.status = "approved" if payload.decision == "approved" else "rejected"
            pr.approved_by = current_user.id
            pr.reviewed_at = datetime.utcnow()
            if payload.decision == "approved":
                if pr.pharmacy_item_id:
                    pitem = db.query(PharmacyItem).filter(PharmacyItem.id == pr.pharmacy_item_id).first()
                    if pitem:
                        pitem.stock_quantity += pr.requested_quantity
                db.add(
                    HospitalExpense(
                        title=f"PO Approved: {pr.item_name} ({pr.requested_quantity})",
                        category="pharmacy",
                        amount=pr.estimated_cost,
                        vendor=pr.supplier,
                        expense_date=date.today(),
                        notes=f"Approved via HITL #{hitl.id}",
                        recorded_by=current_user.id,
                    )
                )
                send_hospital_email(
                    db=db,
                    recipient_email=current_user.email,
                    recipient_name=pr.supplier or "Supplier",
                    subject=f"Approved Purchase Request: {pr.item_name}",
                    body=f"Purchase order for {pr.requested_quantity} units of {pr.item_name} (${pr.estimated_cost:.2f}) approved.",
                    email_type="purchase_request",
                )

    elif hitl.action_type == "equipment_maintenance" and hitl.entity_id and payload.decision == "approved":
        eq = db.query(MedicalEquipment).filter(MedicalEquipment.id == hitl.entity_id).first()
        if eq:
            eq.status = "maintenance"
            eq.notes = (eq.notes + f" | Maintenance scheduled by {current_user.full_name}").strip(" |")

    if hitl.agent_run_id:
        run = db.query(AgentRun).filter(AgentRun.id == hitl.agent_run_id).first()
        if run:
            still_pending = (
                db.query(HITLApproval)
                .filter(HITLApproval.agent_run_id == run.id, HITLApproval.status == "pending", HITLApproval.id != hitl.id)
                .count()
            )
            if still_pending == 0:
                run.status = "completed"

    db.commit()
    return {"id": hitl.id, "status": hitl.status}


@router.post("/trigger")
def trigger_autonomous_workflow(
    payload: WorkflowTriggerRequest,
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    if payload.workflow_type == "reminder_dispatch":
        res = run_reminder_dispatch_workflow(db=db, triggered_by_user_id=current_user.id)
        return {
            "agent_run_id": res["agent_run"].id,
            "summary": res["summary"],
            "dispatched_count": res["dispatched_count"],
        }
    res = run_operations_sweep_workflow(db=db, triggered_by_user_id=current_user.id)
    return {
        "agent_run_id": res["agent_run"].id,
        "summary": res["summary"],
        "created_purchase_requests": res["created_purchase_requests"],
        "created_hitl_approvals": res["created_hitl_approvals"],
        "emails_dispatched": res["emails_dispatched"],
    }
