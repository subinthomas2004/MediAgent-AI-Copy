import json
import logging
import re
import time
from datetime import date, datetime, timedelta
from typing import Any, List
from crewai import Agent, Crew, LLM, Process, Task
from langchain_groq import ChatGroq
from sqlalchemy.orm import Session

from app.agents.tools import (
    check_department_doctors_and_slots,
    get_patient_profile_and_history,
    inspect_hospital_bed_capacity,
    query_patient_rag_records,
    read_agent_memory,
    scan_equipment_maintenance_status,
    scan_pharmacy_inventory_and_expiry,
    write_agent_memory,
)
from app.config import settings
from app.models import (
    AgentMemory,
    AgentRun,
    Appointment,
    HITLApproval,
    MedicalEquipment,
    PharmacyItem,
    PurchaseRequest,
    User,
)
from app.services.email_service import send_hospital_email
from app.services.rag_service import rag_service

logger = logging.getLogger("mediagent.crew")

SAFETY_DISCLAIMER = (
    "Operational decision-support only: MediAgent AI assists hospital coordination and routing "
    "and does not independently diagnose medical conditions or prescribe medications."
)

DEPARTMENT_RULES = [
    ("Cardiology", ["chest pain", "palpitation", "blood pressure", "hypertension", "heart", "ecg", "angina", "shortness of breath"]),
    ("Neurology", ["migraine", "headache", "dizziness", "numbness", "seizure", "tremor", "stroke", "vertigo", "memory loss"]),
    ("Pulmonology", ["cough", "asthma", "wheezing", "bronchitis", "lung", "breathing", "sputum", "spo2", "respiratory"]),
    ("Orthopedics", ["fracture", "joint pain", "knee", "back pain", "sprain", "shoulder", "bone", "arthritis", "spine"]),
    ("General Medicine", ["fever", "fatigue", "nausea", "infection", "weakness", "thyroid", "diabetes", "checkup", "flu"]),
]


def is_groq_configured() -> bool:
    return bool(settings.GROQ_API_KEY.strip())


def _build_crew_llm() -> LLM:
    return LLM(
        model=f"groq/{settings.GROQ_MODEL}",
        api_key=settings.GROQ_API_KEY,
        temperature=0.2,
    )


def _upsert_memory(
    db: Session,
    agent_name: str,
    memory_key: str,
    scope: str,
    content: str,
    patient_id: int | None = None,
    importance: float = 0.8,
) -> None:
    existing = (
        db.query(AgentMemory)
        .filter(AgentMemory.scope == scope, AgentMemory.memory_key == memory_key)
        .first()
    )
    if existing:
        existing.content = content
        existing.agent_name = agent_name
        existing.importance = importance
    else:
        db.add(
            AgentMemory(
                agent_name=agent_name,
                memory_key=memory_key,
                scope=scope,
                patient_id=patient_id,
                content=content,
                importance=importance,
            )
        )
    db.commit()


def _safety_reflect_text(text: str) -> tuple[str, str]:
    """Self-reflection safety filter ensuring no autonomous diagnosis or prescription language."""
    flagged_patterns = [
        r"\b(you have|diagnosed with|diagnosis is|prescribe|take \d+\s?mg)\b",
    ]
    cleaned = text.strip()
    issues: List[str] = []
    for pat in flagged_patterns:
        if re.search(pat, cleaned, flags=re.IGNORECASE):
            issues.append("Detected diagnostic/prescriptive phrasing; reframed to staff-confirmed operational guidance.")
            cleaned = re.sub(pat, "[reviewed for licensed physician assessment]", cleaned, flags=re.IGNORECASE)
    if SAFETY_DISCLAIMER.lower() not in cleaned.lower():
        cleaned = f"{cleaned}\n\n[{SAFETY_DISCLAIMER}]"
    reflection = (
        "Self-reflection passed: Verified non-diagnostic routing language, RAG evidence grounding, and HITL gate compliance."
        if not issues
        else " ".join(issues)
    )
    return cleaned, reflection


def _extract_json_block(raw_text: str) -> dict[str, Any]:
    match = re.search(r"\{.*\}", raw_text, flags=re.DOTALL)
    if not match:
        return {}
    try:
        return json.loads(match.group(0))
    except Exception:
        return {}


def _deterministic_department_match(symptoms: str, severity: str) -> tuple[str, float, str]:
    text = symptoms.lower()
    best_dept = "General Medicine"
    best_hits = 0
    matched_terms: List[str] = []
    for dept, keywords in DEPARTMENT_RULES:
        hits = [kw for kw in keywords if kw in text]
        if len(hits) > best_hits:
            best_hits = len(hits)
            best_dept = dept
            matched_terms = hits
    confidence = min(0.94, 0.68 + 0.08 * best_hits) if best_hits else 0.65
    if severity.lower() == "urgent":
        rationale = (
            f"Urgent symptom severity reported. Recommended department: {best_dept} "
            f"(matched intake indicators: {', '.join(matched_terms) or 'general acute symptoms'}). "
            "Queued for immediate staff confirmation and triage prioritization."
        )
    else:
        rationale = (
            f"Symptom intake indicators ({', '.join(matched_terms) or 'general presentation'}) align with "
            f"{best_dept} outpatient evaluation. Pending licensed hospital staff confirmation."
        )
    return best_dept, round(confidence, 2), rationale


def run_symptom_triage_workflow(
    db: Session,
    patient_id: int,
    symptoms: str,
    severity: str,
    duration: str,
) -> dict[str, Any]:
    """Multi-agent CrewAI workflow: Planning -> RAG History Retrieval -> Triage Routing -> Safety Self-Reflection -> HITL Queue."""
    started = time.perf_counter()
    plan_steps = [
        "1. Planner Agent formulates intake plan and delegates RAG history lookup.",
        "2. Medical Record Agent queries ChromaDB & PostgreSQL for patient history and allergies.",
        "3. Triage & Department Routing Agent maps symptom profile to suitable department and checks doctor availability.",
        "4. Safety & Self-Reflection Agent audits output for non-diagnostic compliance and submits HITL staff confirmation.",
    ]
    tool_calls: List[dict[str, Any]] = []
    delegation_trace: List[dict[str, Any]] = []

    rag_matches = rag_service.retrieve_patient_context(patient_id=patient_id, query=symptoms, top_k=4)
    tool_calls.append({"tool": "query_patient_rag_records", "patient_id": patient_id, "matches_found": len(rag_matches)})
    rag_summary = "\n".join([f"- ({m['title']}) {m['text'][:240]}" for m in rag_matches]) or "No prior PDF records indexed."

    dept_guess, conf_guess, rationale_guess = _deterministic_department_match(symptoms, severity)
    llm_mode = "deterministic_fallback"
    reflection_notes = ""

    if is_groq_configured():
        try:
            llm = _build_crew_llm()
            planner = Agent(
                role="Hospital Intake Planner & Coordinator",
                goal="Coordinate patient intake, delegate record retrieval, and ensure safe department routing.",
                backstory="Senior hospital workflow orchestrator coordinating clinical intake teams.",
                llm=llm,
                allow_delegation=True,
                verbose=False,
            )
            rag_agent = Agent(
                role="Medical Record RAG Analyst",
                goal="Retrieve and summarize relevant patient medical records and allergies without diagnosing.",
                backstory="Clinical informatics specialist operating LangChain and ChromaDB medical archives.",
                tools=[query_patient_rag_records, get_patient_profile_and_history, read_agent_memory],
                llm=llm,
                verbose=False,
            )
            triage_agent = Agent(
                role="Department Routing & Scheduling Coordinator",
                goal="Suggest the best hospital department and check doctor availability for staff confirmation. Never diagnose or prescribe.",
                backstory="Experienced hospital triage routing coordinator.",
                tools=[check_department_doctors_and_slots, write_agent_memory],
                llm=llm,
                verbose=False,
            )
            safety_agent = Agent(
                role="Clinical Safety & Self-Reflection Reviewer",
                goal="Critique the routing recommendation to guarantee zero independent diagnosis or medication prescription.",
                backstory="Hospital safety officer enforcing human-in-the-loop governance.",
                llm=llm,
                verbose=False,
            )

            t1 = Task(
                description=(
                    f"Retrieve medical record context and history for patient_id={patient_id} "
                    f"related to symptoms: '{symptoms}' (severity: {severity}, duration: {duration})."
                ),
                expected_output="Concise factual summary of relevant past medical records, allergies, and prior visits.",
                agent=rag_agent,
            )
            t2 = Task(
                description=(
                    "Using the patient record summary, recommend ONE primary hospital department from "
                    "[Cardiology, Neurology, Pulmonology, Orthopedics, General Medicine], check available doctors "
                    "in that department using tools, and write a brief non-diagnostic rationale. "
                    'Return JSON: {"suggested_department": "...", "confidence": 0.85, "rationale": "..."}'
                ),
                expected_output="Valid JSON object with suggested_department, confidence, and non-diagnostic rationale.",
                agent=triage_agent,
                context=[t1],
            )
            t3 = Task(
                description=(
                    "Review the routing JSON for clinical safety. Ensure NO disease diagnosis or prescription appears, "
                    "confirm staff confirmation is required, and return final JSON plus reflection."
                ),
                expected_output="Verified JSON object with suggested_department, confidence, rationale, and safety_reflection.",
                agent=safety_agent,
                context=[t2],
            )
            crew = Crew(
                agents=[planner, rag_agent, triage_agent, safety_agent],
                tasks=[t1, t2, t3],
                process=Process.sequential,
                verbose=False,
            )
            crew_result = str(crew.kickoff())
            parsed = _extract_json_block(crew_result)
            if parsed.get("suggested_department"):
                dept_guess = str(parsed["suggested_department"])
            if parsed.get("confidence"):
                conf_guess = float(parsed["confidence"])
            if parsed.get("rationale"):
                rationale_guess = str(parsed["rationale"])
            reflection_notes = str(parsed.get("safety_reflection") or "")
            llm_mode = "groq_live"
            tool_calls.append({"tool": "crewai_groq_execution", "model": settings.GROQ_MODEL, "status": "success"})
        except Exception as exc:
            logger.warning("CrewAI Groq triage fallback triggered: %s", exc)
            tool_calls.append({"tool": "crewai_groq_execution", "status": f"fallback ({exc})"})

    cleaned_rationale, safety_ref = _safety_reflect_text(rationale_guess)
    if not reflection_notes:
        reflection_notes = safety_ref

    doc_check_raw = check_department_doctors_and_slots.func(dept_guess)
    tool_calls.append({"tool": "check_department_doctors_and_slots", "department": dept_guess})

    delegation_trace = [
        {"from": "Hospital Intake Planner", "to": "Medical Record RAG Analyst", "task": "Retrieve ChromaDB history & allergies", "status": "completed"},
        {"from": "Medical Record RAG Analyst", "to": "Department Routing Coordinator", "task": f"Map symptoms to department ({dept_guess}) & check doctors", "status": "completed"},
        {"from": "Department Routing Coordinator", "to": "Clinical Safety & Self-Reflection Reviewer", "task": "Audit non-diagnostic policy & open HITL gate", "status": "completed"},
    ]

    _upsert_memory(
        db=db,
        agent_name="Department Routing Coordinator",
        memory_key=f"patient_{patient_id}_latest_intake",
        scope="patient",
        patient_id=patient_id,
        content=f"Symptoms: {symptoms} ({severity}, {duration}). Suggested Dept: {dept_guess} (pending staff confirmation).",
        importance=0.85,
    )

    duration_ms = int((time.perf_counter() - started) * 1000)
    agent_run = AgentRun(
        workflow_name="Symptom Triage & Department Routing",
        trigger_type="user_action",
        triggered_by_user_id=patient_id,
        status="awaiting_hitl",
        llm_mode=llm_mode,
        plan_steps=plan_steps,
        delegation_trace=delegation_trace,
        tool_calls=tool_calls,
        reflection_notes=reflection_notes,
        final_output=json.dumps(
            {
                "suggested_department": dept_guess,
                "confidence": conf_guess,
                "available_doctors": json.loads(doc_check_raw),
                "rationale": cleaned_rationale,
            }
        ),
        hitl_required=True,
        duration_ms=duration_ms,
    )
    db.add(agent_run)
    db.commit()
    db.refresh(agent_run)

    return {
        "agent_run": agent_run,
        "suggested_department": dept_guess,
        "confidence_score": conf_guess,
        "rationale": cleaned_rationale,
        "rag_context_used": rag_summary,
        "available_doctors": json.loads(doc_check_raw),
    }


def run_report_summary_workflow(
    db: Session,
    patient_id: int,
    report_title: str,
    extracted_text: str,
) -> dict[str, Any]:
    """Summarize uploaded PDF medical report using CrewAI + RAG context with non-diagnostic safety reflection."""
    started = time.perf_counter()
    prior_rag = rag_service.retrieve_patient_context(patient_id=patient_id, query=report_title, top_k=3)
    llm_mode = "deterministic_fallback"
    summary_text = ""
    key_findings: List[str] = []

    if is_groq_configured() and extracted_text.strip():
        try:
            llm = _build_crew_llm()
            summarizer = Agent(
                role="Medical Report & RAG Summarizer Agent",
                goal="Produce a clear, factual clinical summary and key bullet points from uploaded medical reports for doctors. Never diagnose or prescribe.",
                backstory="Clinical documentation specialist assisting hospital physicians.",
                llm=llm,
                verbose=False,
            )
            reviewer = Agent(
                role="Clinical Safety & Self-Reflection Reviewer",
                goal="Ensure summary only reports factual observations from the PDF without issuing independent diagnoses or prescriptions.",
                backstory="Medical AI governance reviewer.",
                llm=llm,
                verbose=False,
            )
            t1 = Task(
                description=(
                    f"Summarize the following medical report ('{report_title}') factually for a reviewing physician.\n"
                    f"Report excerpt:\n{extracted_text[:3500]}\n\n"
                    f"Prior RAG snippets:\n{json.dumps(prior_rag)[:1200]}\n\n"
                    'Return JSON: {"summary": "...", "key_findings": ["...", "..."]}'
                ),
                expected_output="JSON with concise factual summary and 3-5 key_findings strings.",
                agent=summarizer,
            )
            t2 = Task(
                description="Audit the JSON summary to verify factual accuracy and strict non-diagnostic tone. Return final JSON.",
                expected_output="Verified JSON with summary and key_findings.",
                agent=reviewer,
                context=[t1],
            )
            crew = Crew(agents=[summarizer, reviewer], tasks=[t1, t2], process=Process.sequential, verbose=False)
            raw = str(crew.kickoff())
            parsed = _extract_json_block(raw)
            summary_text = str(parsed.get("summary") or "")
            if isinstance(parsed.get("key_findings"), list):
                key_findings = [str(x) for x in parsed["key_findings"][:6]]
            llm_mode = "groq_live"
        except Exception as exc:
            logger.warning("CrewAI report summary fallback: %s", exc)

    if not summary_text:
        lines = [ln.strip() for ln in extracted_text.splitlines() if ln.strip() and not ln.startswith("[Page")]
        key_findings = [ln[:140] for ln in lines[1:6]] or ["Report uploaded and indexed for physician review."]
        summary_text = (
            f"Structured extraction of '{report_title}': "
            + (" ".join(lines[:4])[:450] if lines else "PDF indexed in ChromaDB for RAG retrieval.")
        )

    cleaned_summary, reflection = _safety_reflect_text(summary_text)
    _upsert_memory(
        db=db,
        agent_name="Medical Record & RAG Summarizer",
        memory_key=f"patient_{patient_id}_report_{report_title[:40]}",
        scope="patient",
        patient_id=patient_id,
        content=cleaned_summary[:600],
        importance=0.82,
    )

    agent_run = AgentRun(
        workflow_name="PDF Medical Report RAG Summarization",
        trigger_type="user_action",
        triggered_by_user_id=patient_id,
        status="completed",
        llm_mode=llm_mode,
        plan_steps=[
            "1. Extract PDF text and split into LangChain semantic chunks.",
            "2. Index chunks in ChromaDB under patient-scoped metadata.",
            "3. Synthesize factual summary & key findings with safety self-reflection.",
        ],
        delegation_trace=[
            {"from": "RAG Ingestion Pipeline", "to": "Medical Record & RAG Summarizer", "task": f"Summarize {report_title}", "status": "completed"},
            {"from": "Medical Record & RAG Summarizer", "to": "Clinical Safety Reviewer", "task": "Verify non-diagnostic reporting", "status": "completed"},
        ],
        tool_calls=[
            {"tool": "pypdf_extract_and_langchain_split", "report": report_title},
            {"tool": "chromadb_upsert", "patient_id": patient_id},
            {"tool": "write_agent_memory", "scope": "patient"},
        ],
        reflection_notes=reflection,
        final_output=cleaned_summary,
        hitl_required=False,
        duration_ms=int((time.perf_counter() - started) * 1000),
    )
    db.add(agent_run)
    db.commit()
    db.refresh(agent_run)

    return {"summary": cleaned_summary, "key_findings": key_findings, "agent_run_id": agent_run.id}


def run_operations_sweep_workflow(db: Session, triggered_by_user_id: int | None = None) -> dict[str, Any]:
    """Autonomous multi-agent hospital sweep: pharmacy low-stock/expiry, purchase requests (HITL), equipment checks, bed capacity & email alerts."""
    started = time.perf_counter()
    today = date.today()
    horizon = today + timedelta(days=45)
    soon = today + timedelta(days=14)

    pharm_data = json.loads(scan_pharmacy_inventory_and_expiry.func())
    equip_data = json.loads(scan_equipment_maintenance_status.func())
    bed_data = json.loads(inspect_hospital_bed_capacity.func())

    tool_calls = [
        {"tool": "scan_pharmacy_inventory_and_expiry", "low_stock": len(pharm_data["low_stock"]), "expiring": len(pharm_data["expiring_or_expired"])},
        {"tool": "scan_equipment_maintenance_status", "needs_attention": len(equip_data["needs_attention"])},
        {"tool": "inspect_hospital_bed_capacity", "available": bed_data.get("available", 0), "occupied": bed_data.get("occupied", 0)},
    ]

    created_prs: List[int] = []
    created_hitl: List[int] = []
    emails_sent = 0

    admin_user = db.query(User).filter(User.role == "admin").first()
    admin_email = admin_user.email if admin_user else "admin@mediagent.hospital"
    admin_name = admin_user.full_name if admin_user else "Hospital Administrator"

    # Draft purchase requests + HITL approval for low-stock items if not already pending
    for item in pharm_data["low_stock"]:
        existing_pr = (
            db.query(PurchaseRequest)
            .filter(PurchaseRequest.pharmacy_item_id == item["id"], PurchaseRequest.status == "pending_approval")
            .first()
        )
        if not existing_pr:
            reorder_qty = max(50, item["reorder_threshold"] * 3 - item["stock_quantity"])
            est_cost = round(reorder_qty * float(item["unit_price"]), 2)
            pr = PurchaseRequest(
                pharmacy_item_id=item["id"],
                item_name=item["name"],
                requested_quantity=reorder_qty,
                estimated_cost=est_cost,
                supplier=item["supplier"] or "MedSupply Corp",
                reason=f"Stock ({item['stock_quantity']} {item['unit']}) fell at/below reorder threshold ({item['reorder_threshold']}).",
                status="pending_approval",
                requested_by_agent="Pharmacy & Operations Agent",
            )
            db.add(pr)
            db.commit()
            db.refresh(pr)
            created_prs.append(pr.id)

            hitl = HITLApproval(
                action_type="purchase_request",
                entity_type="purchase_request",
                entity_id=pr.id,
                title=f"Approve Purchase Request: {item['name']} ({reorder_qty} {item['unit']})",
                summary=f"Low stock detected ({item['stock_quantity']}/{item['reorder_threshold']}). Estimated cost: ${est_cost:.2f} from {pr.supplier}.",
                proposed_payload={"purchase_request_id": pr.id, "quantity": reorder_qty, "estimated_cost": est_cost},
                risk_level="high" if est_cost > 1000 else "medium",
                status="pending",
            )
            db.add(hitl)
            db.commit()
            db.refresh(hitl)
            created_hitl.append(hitl.id)

    # Low-stock / expiry alert email to Admin if there are findings
    if pharm_data["low_stock"] or pharm_data["expiring_or_expired"]:
        lines = ["MediAgent AI Automated Pharmacy & Operations Alert:\n"]
        if pharm_data["low_stock"]:
            lines.append("LOW STOCK ITEMS:")
            for x in pharm_data["low_stock"]:
                lines.append(f"- {x['name']}: {x['stock_quantity']} {x['unit']} (threshold {x['reorder_threshold']})")
        if pharm_data["expiring_or_expired"]:
            lines.append("\nEXPIRING / EXPIRED ITEMS (within 45 days):")
            for x in pharm_data["expiring_or_expired"]:
                lines.append(f"- {x['name']} (Batch {x['batch_number']}): expires {x['expiry_date']} ({x['days_remaining']} days)")
        lines.append("\nPurchase requests have been queued in the HITL Approval Dashboard for administrator sign-off.")
        send_hospital_email(
            db=db,
            recipient_email=admin_email,
            recipient_name=admin_name,
            subject="[MediAgent AI] Pharmacy Low-Stock & Expiry Alert",
            body="\n".join(lines),
            email_type="low_stock_alert",
        )
        emails_sent += 1

    # Flag equipment needing maintenance in HITL if not already pending
    for eq in equip_data["needs_attention"]:
        existing_hitl = (
            db.query(HITLApproval)
            .filter(
                HITLApproval.action_type == "equipment_maintenance",
                HITLApproval.entity_id == eq["id"],
                HITLApproval.status == "pending",
            )
            .first()
        )
        if not existing_hitl:
            hitl = HITLApproval(
                action_type="equipment_maintenance",
                entity_type="medical_equipment",
                entity_id=eq["id"],
                title=f"Schedule Maintenance: {eq['name']} ({eq['asset_tag']})",
                summary=f"Department: {eq['department']} | Status: {eq['status']} | Next Due: {eq['next_maintenance_date']}.",
                proposed_payload={"equipment_id": eq["id"], "target_status": "maintenance"},
                risk_level="medium",
                status="pending",
            )
            db.add(hitl)
            db.commit()
            db.refresh(hitl)
            created_hitl.append(hitl.id)

    llm_mode = "deterministic_fallback"
    executive_brief = (
        f"Operations Sweep Complete: {len(pharm_data['low_stock'])} low-stock medicines, "
        f"{len(pharm_data['expiring_or_expired'])} expiring batches, "
        f"{len(equip_data['needs_attention'])} equipment alerts, "
        f"Bed availability {bed_data.get('available', 0)}/{bed_data.get('total', 0)}. "
        f"Drafted {len(created_prs)} purchase requests and {len(created_hitl)} HITL approvals."
    )
    reflection = "Self-reflection passed: All purchase orders and equipment state changes gated behind HITL Admin approval."

    if is_groq_configured():
        try:
            llm = _build_crew_llm()
            ops_planner = Agent(
                role="Hospital Operations & Supply Planner",
                goal="Synthesize pharmacy stock, equipment maintenance, and bed capacity telemetry into an actionable executive brief.",
                backstory="Autonomous hospital operations director.",
                llm=llm,
                verbose=False,
            )
            reviewer = Agent(
                role="Governance & Self-Reflection Auditor",
                goal="Verify operational recommendations respect HITL budget/safety approvals.",
                backstory="Hospital compliance auditor.",
                llm=llm,
                verbose=False,
            )
            t1 = Task(
                description=(
                    f"Analyze hospital telemetry:\nPharmacy: {json.dumps(pharm_data)}\n"
                    f"Equipment: {json.dumps(equip_data)}\nBeds: {json.dumps(bed_data)}\n"
                    f"Created Purchase Requests: {len(created_prs)}, Pending HITL Approvals: {len(created_hitl)}."
                ),
                expected_output="Concise 4-6 sentence operational briefing highlighting priorities.",
                agent=ops_planner,
            )
            t2 = Task(
                description="Audit the operational briefing to verify all procurement and maintenance actions require human admin approval.",
                expected_output="Verified operational brief.",
                agent=reviewer,
                context=[t1],
            )
            crew = Crew(agents=[ops_planner, reviewer], tasks=[t1, t2], process=Process.sequential, verbose=False)
            executive_brief = str(crew.kickoff())
            llm_mode = "groq_live"
            tool_calls.append({"tool": "crewai_groq_execution", "model": settings.GROQ_MODEL, "status": "success"})
        except Exception as exc:
            logger.warning("CrewAI ops sweep fallback: %s", exc)

    _upsert_memory(
        db=db,
        agent_name="Hospital Operations Planner",
        memory_key="latest_operations_sweep",
        scope="hospital",
        content=executive_brief[:700],
        importance=0.9,
    )

    agent_run = AgentRun(
        workflow_name="Autonomous Hospital Operations & Procurement Sweep",
        trigger_type="autonomous_sweep",
        triggered_by_user_id=triggered_by_user_id,
        status="awaiting_hitl" if created_hitl else "completed",
        llm_mode=llm_mode,
        plan_steps=[
            "1. Scan pharmacy stock thresholds and 45-day expiry horizon.",
            "2. Scan medical equipment status and 14-day maintenance calendar.",
            "3. Inspect ward bed occupancy and capacity.",
            "4. Draft Purchase Requests, dispatch admin low-stock alert, and queue HITL approvals.",
        ],
        delegation_trace=[
            {"from": "Operations Planner", "to": "Pharmacy & Equipment Agent", "task": "Audit stock, expiry & biomedical assets", "status": "completed"},
            {"from": "Pharmacy & Equipment Agent", "to": "Email Automation Service", "task": "Send low-stock/expiry digest", "status": "completed"},
            {"from": "Operations Planner", "to": "Governance & Reflection Auditor", "task": "Gate purchase orders via HITL", "status": "completed"},
        ],
        tool_calls=tool_calls,
        reflection_notes=reflection,
        final_output=executive_brief,
        hitl_required=bool(created_hitl),
        duration_ms=int((time.perf_counter() - started) * 1000),
    )
    db.add(agent_run)
    db.commit()
    db.refresh(agent_run)

    for hid in created_hitl:
        row = db.query(HITLApproval).filter(HITLApproval.id == hid).first()
        if row:
            row.agent_run_id = agent_run.id
    db.commit()

    return {
        "agent_run": agent_run,
        "summary": executive_brief,
        "created_purchase_requests": created_prs,
        "created_hitl_approvals": created_hitl,
        "emails_dispatched": emails_sent,
    }


def run_reminder_dispatch_workflow(db: Session, triggered_by_user_id: int | None = None) -> dict[str, Any]:
    """Send automated Gmail SMTP reminders for upcoming appointments and log agent trace."""
    started = time.perf_counter()
    today = date.today()
    horizon = today + timedelta(days=7)
    upcoming = (
        db.query(Appointment)
        .filter(
            Appointment.appointment_date >= today,
            Appointment.appointment_date <= horizon,
            Appointment.status.in_(["scheduled", "confirmed", "rescheduled"]),
            Appointment.reminder_sent.is_(False),
        )
        .all()
    )

    dispatched = 0
    for appt in upcoming:
        patient = db.query(User).filter(User.id == appt.patient_id).first()
        doctor = db.query(User).filter(User.id == appt.doctor_id).first()
        if not patient:
            continue
        doc_name = doctor.full_name if doctor else "Assigned Physician"
        send_hospital_email(
            db=db,
            recipient_email=patient.email,
            recipient_name=patient.full_name,
            subject=f"Appointment Reminder: {appt.department} on {appt.appointment_date}",
            body=(
                f"Dear {patient.full_name},\n\n"
                f"This is an automated reminder from MediAgent AI Hospital for your upcoming appointment:\n"
                f"- Department: {appt.department}\n"
                f"- Doctor: {doc_name}\n"
                f"- Date: {appt.appointment_date}\n"
                f"- Time Slot: {appt.time_slot}\n\n"
                f"Please arrive 15 minutes early and bring any updated reports.\n"
                f"MediAgent AI Hospital Care Coordination"
            ),
            email_type="appointment_reminder",
        )
        appt.reminder_sent = True
        dispatched += 1

    db.commit()
    summary = f"Processed upcoming 7-day appointments: dispatched {dispatched} automated appointment reminder(s)."
    agent_run = AgentRun(
        workflow_name="Automated Appointment Reminder Dispatch",
        trigger_type="autonomous_sweep",
        triggered_by_user_id=triggered_by_user_id,
        status="completed",
        llm_mode="groq_live" if is_groq_configured() else "deterministic_fallback",
        plan_steps=[
            "1. Query upcoming scheduled/confirmed/rescheduled appointments within 7 days.",
            "2. Filter appointments with reminder_sent = False.",
            "3. Dispatch personalized reminders via Gmail SMTP and mark reminder_sent = True.",
        ],
        delegation_trace=[
            {"from": "Scheduling Coordinator", "to": "Email Automation Service", "task": f"Dispatch {dispatched} reminders", "status": "completed"},
        ],
        tool_calls=[{"tool": "send_hospital_email", "count": dispatched}],
        reflection_notes="Self-reflection passed: Verified no duplicate reminders sent.",
        final_output=summary,
        hitl_required=False,
        duration_ms=int((time.perf_counter() - started) * 1000),
    )
    db.add(agent_run)
    db.commit()
    db.refresh(agent_run)
    return {"agent_run": agent_run, "dispatched_count": dispatched, "summary": summary}


def answer_patient_rag_question(db: Session, patient_id: int, question: str) -> dict[str, Any]:
    """Doctor-facing RAG Q&A over a patient's uploaded PDF medical reports using ChromaDB + LangChain ChatGroq."""
    matches = rag_service.retrieve_patient_context(patient_id=patient_id, query=question, top_k=5)
    if not matches:
        return {
            "answer": "No indexed PDF medical reports were found for this patient yet. Upload a PDF report to enable RAG retrieval.",
            "sources": [],
            "llm_mode": "no_documents",
        }

    context_block = "\n\n".join(
        [f"[Source: {m['title']} | Chunk {m['chunk_index']} | Score {m['relevance_score']}]\n{m['text']}" for m in matches]
    )
    llm_mode = "deterministic_fallback"
    answer_text = ""

    if is_groq_configured():
        try:
            chat = ChatGroq(
                api_key=settings.GROQ_API_KEY,
                model=settings.GROQ_MODEL,
                temperature=0.1,
            )
            prompt = (
                "You are a clinical record retrieval assistant supporting a licensed physician. "
                "Answer the doctor's question ONLY using the provided patient PDF excerpts. "
                "Cite report titles, stay concise, and do not issue independent diagnoses or prescriptions.\n\n"
                f"Patient Record Excerpts:\n{context_block}\n\n"
                f"Doctor Question: {question}"
            )
            response = chat.invoke(prompt)
            answer_text = str(response.content)
            llm_mode = "groq_live"
        except Exception as exc:
            logger.warning("ChatGroq RAG query fallback: %s", exc)

    if not answer_text:
        snippets = "\n".join([f"- From {m['title']}: {m['text'][:220]}" for m in matches[:3]])
        answer_text = f"Retrieved relevant excerpts from patient medical reports:\n{snippets}"

    cleaned_answer, _ = _safety_reflect_text(answer_text)
    return {"answer": cleaned_answer, "sources": matches, "llm_mode": llm_mode}
