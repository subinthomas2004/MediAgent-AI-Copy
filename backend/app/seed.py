from datetime import date, datetime, timedelta
from sqlalchemy.orm import Session

from app.auth import hash_password
from app.config import settings
from app.models import (
    AgentMemory,
    AgentRun,
    Appointment,
    Bed,
    Bill,
    ConsultationNote,
    DoctorProfile,
    HITLApproval,
    HospitalExpense,
    MedicalEquipment,
    MedicalReport,
    PatientProfile,
    PharmacyItem,
    PurchaseRequest,
    SymptomAssessment,
    User,
)
from app.services.pdf_helper import create_simple_pdf
from app.services.rag_service import rag_service


def seed_database(db: Session) -> None:
    """Populate realistic synthetic hospital data once on empty database."""
    if db.query(User).count() > 0:
        return

    today = date.today()

    # 1. Administrator
    admin = User(
        email="admin@mediagent.ai",
        password_hash=hash_password("Admin@123"),
        full_name="Elena Vance (Hospital Admin)",
        role="admin",
        phone="+1-555-0100",
    )
    db.add(admin)

    # 2. Doctors across 5 departments
    doctors_spec = [
        ("dr.cardio@mediagent.ai", "Dr. Marcus Sterling", "Cardiology", "Interventional Cardiology", "MED-CAR-4012", 14, 180.0, ["Mon", "Tue", "Wed", "Thu", "Fri"], "09:00", "16:30"),
        ("dr.neuro@mediagent.ai", "Dr. Priya Nair", "Neurology", "Clinical Neurology", "MED-NEU-7719", 11, 175.0, ["Mon", "Tue", "Thu", "Fri"], "09:30", "17:00"),
        ("dr.pulmo@mediagent.ai", "Dr. Julian Brooks", "Pulmonology", "Respiratory & Sleep Medicine", "MED-PUL-2941", 9, 150.0, ["Mon", "Wed", "Thu", "Fri"], "10:00", "17:00"),
        ("dr.ortho@mediagent.ai", "Dr. Sofia Alvarez", "Orthopedics", "Sports & Joint Reconstruction", "MED-ORT-5520", 12, 165.0, ["Tue", "Wed", "Thu", "Sat"], "09:00", "15:30"),
        ("dr.general@mediagent.ai", "Dr. Daniel Kim", "General Medicine", "Internal Medicine", "MED-GEN-1184", 8, 110.0, ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"], "08:30", "17:30"),
    ]
    doctor_users: dict[str, User] = {}
    for email, name, dept, spec, lic, exp, fee, days, s_start, s_end in doctors_spec:
        u = User(email=email, password_hash=hash_password("Doctor@123"), full_name=name, role="doctor", phone="+1-555-0120")
        db.add(u)
        db.flush()
        db.add(
            DoctorProfile(
                user_id=u.id,
                department=dept,
                specialization=spec,
                license_number=lic,
                experience_years=exp,
                consultation_fee=fee,
                available_days=days,
                slot_start=s_start,
                slot_end=s_end,
                slot_duration_minutes=30,
                bio=f"Board-certified specialist in {spec} with {exp} years of clinical experience.",
            )
        )
        doctor_users[dept] = u

    # 3. Synthetic Patients
    patients_spec = [
        ("aarav.sharma@example.com", "Aarav Sharma", "1986-04-12", "Male", "O+", "Penicillin", "+1-555-0211", "412 Oakridge Ave", "History of mild hypertension monitored annually."),
        ("maya.lin@example.com", "Maya Lin", "1992-09-25", "Female", "A+", "None reported", "+1-555-0212", "88 Riverbend Rd", "Seasonal allergic rhinitis; non-smoker."),
        ("lucas.meyer@example.com", "Lucas Meyer", "1975-01-19", "Male", "B-", "Sulfa drugs", "+1-555-0213", "19 Pinehurst Ln", "Prior ACL repair (2021); routine orthopedic follow-ups."),
    ]
    patient_users: list[User] = []
    for email, name, dob, gender, bg, allergies, emg, addr, notes in patients_spec:
        u = User(email=email, password_hash=hash_password("Patient@123"), full_name=name, role="patient", phone="+1-555-0200")
        db.add(u)
        db.flush()
        db.add(
            PatientProfile(
                user_id=u.id,
                date_of_birth=dob,
                gender=gender,
                blood_group=bg,
                allergies=allergies,
                emergency_contact=emg,
                address=addr,
                medical_notes=notes,
            )
        )
        patient_users.append(u)
    db.flush()

    # 4. Synthetic PDF Medical Reports + ChromaDB RAG Indexing
    reports_data = [
        (
            patient_users[0],
            "Annual Lipid & Cardiac Screening Panel",
            "Lab Report",
            "aarav_cardiac_panel.pdf",
            [
                "Patient: Aarav Sharma (Synthetic Record) | Blood Group: O+ | Allergy: Penicillin",
                "Test Date: 2026-11-18 | Lab: MediAgent Central Diagnostics",
                "Resting Blood Pressure: 136/86 mmHg | Resting Heart Rate: 76 bpm",
                "Total Cholesterol: 214 mg/dL | LDL Cholesterol: 138 mg/dL | HDL: 44 mg/dL",
                "Triglycerides: 162 mg/dL | Fasting Glucose: 98 mg/dL | HbA1c: 5.5%",
                "12-Lead ECG: Normal sinus rhythm, no acute ST-T wave abnormalities.",
                "Clinical Note: Recommend Cardiology follow-up for blood pressure trend review.",
            ],
            "Synthetic lipid and resting ECG panel showing borderline-elevated LDL (138 mg/dL) and BP 136/86 mmHg with normal sinus rhythm.",
            ["BP 136/86 mmHg, HR 76 bpm", "LDL Cholesterol 138 mg/dL", "Normal sinus rhythm on 12-Lead ECG", "Known allergy: Penicillin"],
        ),
        (
            patient_users[1],
            "Pulmonary Function & Spirometry Report",
            "Pulmonary Lab",
            "maya_spirometry.pdf",
            [
                "Patient: Maya Lin (Synthetic Record) | Blood Group: A+ | Allergy: None reported",
                "Test Date: 2026-11-22 | Department: Pulmonology",
                "FVC: 94% predicted | FEV1: 82% predicted | FEV1/FVC Ratio: 0.74",
                "SpO2 on room air: 98% | Peak Expiratory Flow: 410 L/min",
                "Chest X-Ray Impression: Clear lung fields, normal cardiomediastinal silhouette.",
                "Observation: Mild reversible airway reactivity noted post-exercise.",
            ],
            "Spirometry and chest imaging summary showing SpO2 98%, clear chest X-ray, and mild post-exercise airway reactivity.",
            ["SpO2 98% on room air", "FEV1 82% predicted, FEV1/FVC 0.74", "Chest X-Ray: clear lung fields"],
        ),
    ]
    for p_user, title, rtype, fname, lines, summary, findings in reports_data:
        pdf_path = settings.upload_path / f"seed_{p_user.id}_{fname}"
        create_simple_pdf(pdf_path, title, lines)
        extracted = rag_service.extract_pdf_text(pdf_path) or "\n".join(lines)
        rep = MedicalReport(
            patient_id=p_user.id,
            title=title,
            report_type=rtype,
            file_name=fname,
            file_path=str(pdf_path),
            extracted_text=extracted,
            ai_summary=summary,
            ai_key_findings=findings,
            rag_indexed=True,
            chroma_chunk_count=0,
        )
        db.add(rep)
        db.flush()
        chunks = rag_service.index_report(p_user.id, rep.id, title, rtype, extracted)
        rep.chroma_chunk_count = chunks

    # 5. Appointments & Consultations
    appt1 = Appointment(
        patient_id=patient_users[0].id,
        doctor_id=doctor_users["Cardiology"].id,
        department="Cardiology",
        appointment_date=today + timedelta(days=1),
        time_slot="10:00",
        reason="Follow-up on blood pressure & cholesterol screening",
        status="confirmed",
        reminder_sent=False,
    )
    appt2 = Appointment(
        patient_id=patient_users[1].id,
        doctor_id=doctor_users["Pulmonology"].id,
        department="Pulmonology",
        appointment_date=today + timedelta(days=2),
        time_slot="11:30",
        reason="Seasonal cough & spirometry review",
        status="scheduled",
        reminder_sent=False,
    )
    appt_past = Appointment(
        patient_id=patient_users[0].id,
        doctor_id=doctor_users["General Medicine"].id,
        department="General Medicine",
        appointment_date=today - timedelta(days=14),
        time_slot="09:30",
        reason="Annual preventive wellness check",
        status="completed",
        reminder_sent=True,
        follow_up_sent=True,
    )
    db.add_all([appt1, appt2, appt_past])
    db.flush()

    db.add(
        ConsultationNote(
            appointment_id=appt_past.id,
            patient_id=patient_users[0].id,
            doctor_id=doctor_users["General Medicine"].id,
            clinical_notes="Annual wellness exam completed. Mild elevation in BP noted; referred to Cardiology for follow-up.",
            prescription_items=[
                {"medicine": "Amlodipine", "dosage": "5 mg", "frequency": "Once daily", "duration": "30 days", "instructions": "Take in the morning with water"}
            ],
            follow_up_instructions="Monitor home blood pressure twice weekly and bring log to Cardiology consultation.",
            follow_up_date=today + timedelta(days=1),
            follow_up_email_sent=True,
        )
    )

    # 6. Pending Symptom Assessment + HITL Department Confirmation
    sa = SymptomAssessment(
        patient_id=patient_users[2].id,
        symptoms="Persistent right knee swelling and stiffness after climbing stairs",
        severity="moderate",
        duration="5 days",
        suggested_department="Orthopedics",
        confidence_score=0.91,
        rationale="Symptom intake indicators (knee, swelling, stiffness) align with Orthopedics evaluation. Pending licensed hospital staff confirmation.",
        rag_context_used="Prior ACL repair noted in patient profile.",
        staff_confirmation_status="pending_staff_confirmation",
    )
    db.add(sa)
    db.flush()

    # 7. Hospital Beds
    beds = [
        Bed(bed_number="ICU-101", ward="Intensive Care", department="Cardiology", bed_type="ICU", status="occupied", patient_id=patient_users[0].id, admitted_at=datetime.utcnow() - timedelta(days=1), notes="Post-observation telemetry"),
        Bed(bed_number="ICU-102", ward="Intensive Care", department="Cardiology", bed_type="ICU", status="available"),
        Bed(bed_number="GEN-201", ward="North General", department="General Medicine", bed_type="General", status="available"),
        Bed(bed_number="GEN-202", ward="North General", department="General Medicine", bed_type="General", status="occupied", patient_id=patient_users[1].id, admitted_at=datetime.utcnow() - timedelta(hours=10)),
        Bed(bed_number="GEN-203", ward="North General", department="Pulmonology", bed_type="General", status="maintenance", notes="Sanitization cycle"),
        Bed(bed_number="ORT-301", ward="Surgical East", department="Orthopedics", bed_type="General", status="available"),
        Bed(bed_number="EMG-01", ward="Emergency Bay", department="General Medicine", bed_type="Emergency", status="available"),
        Bed(bed_number="EMG-02", ward="Emergency Bay", department="Neurology", bed_type="Emergency", status="available"),
    ]
    db.add_all(beds)

    # 8. Medical Equipment
    equipment = [
        MedicalEquipment(name="Philips Ingenia 3.0T MRI", asset_tag="EQ-MRI-01", category="Imaging", department="Neurology", status="operational", last_maintenance_date=today - timedelta(days=60), next_maintenance_date=today + timedelta(days=30)),
        MedicalEquipment(name="GE Revolution CT Scanner", asset_tag="EQ-CT-02", category="Imaging", department="Cardiology", status="operational", last_maintenance_date=today - timedelta(days=80), next_maintenance_date=today + timedelta(days=7), notes="Calibration due next week"),
        MedicalEquipment(name="Drager Evita V800 Ventilator", asset_tag="EQ-VNT-05", category="Life Support", department="Pulmonology", status="in_use", last_maintenance_date=today - timedelta(days=20), next_maintenance_date=today + timedelta(days=40)),
        MedicalEquipment(name="Baxter Sigma Spectrum Pump", asset_tag="EQ-INF-11", category="Infusion", department="General Medicine", status="maintenance", last_maintenance_date=today - timedelta(days=95), next_maintenance_date=today - timedelta(days=2), notes="Flow sensor check"),
    ]
    db.add_all(equipment)

    # 9. Pharmacy Inventory (with low stock & near-expiry items for automation!)
    pharmacy_items = [
        PharmacyItem(name="Amoxicillin 500mg", generic_name="Amoxicillin", category="Antibiotic", batch_number="AMX-2026-01", stock_quantity=14, reorder_threshold=40, unit="boxes", unit_price=18.5, expiry_date=today + timedelta(days=180), supplier="BioCare Pharma"),
        PharmacyItem(name="Amlodipine 5mg", generic_name="Amlodipine Besylate", category="Cardiovascular", batch_number="AML-2025-11", stock_quantity=120, reorder_threshold=35, unit="strips", unit_price=9.0, expiry_date=today + timedelta(days=22), supplier="CardioMed Distributors"),
        PharmacyItem(name="Albuterol Inhaler", generic_name="Salbutamol", category="Respiratory", batch_number="ALB-2026-04", stock_quantity=18, reorder_threshold=25, unit="inhalers", unit_price=24.0, expiry_date=today + timedelta(days=240), supplier="RespiraHealth Ltd"),
        PharmacyItem(name="Paracetamol 650mg", generic_name="Acetaminophen", category="Analgesic", batch_number="PCM-2026-09", stock_quantity=260, reorder_threshold=60, unit="strips", unit_price=3.5, expiry_date=today + timedelta(days=365), supplier="MedSupply Corp"),
        PharmacyItem(name="Ceftriaxone 1g Vial", generic_name="Ceftriaxone", category="Antibiotic", batch_number="CFT-2025-07", stock_quantity=45, reorder_threshold=30, unit="vials", unit_price=14.0, expiry_date=today - timedelta(days=3), supplier="BioCare Pharma"),
    ]
    db.add_all(pharmacy_items)
    db.flush()

    # 10. Bills & Expenses
    db.add_all(
        [
            Bill(
                patient_id=patient_users[0].id,
                appointment_id=appt_past.id,
                description="Annual Preventive Wellness & Lipid Panel",
                items=[
                    {"label": "Internal Medicine Consultation", "amount": 110.0},
                    {"label": "Lipid & Cardiac Screening Lab", "amount": 95.0},
                    {"label": "12-Lead ECG", "amount": 60.0},
                ],
                total_amount=265.0,
                status="paid",
                paid_at=datetime.utcnow() - timedelta(days=12),
            ),
            Bill(
                patient_id=patient_users[0].id,
                appointment_id=appt1.id,
                description="Cardiology Consultation & Telemetry Deposit",
                items=[
                    {"label": "Cardiology Specialist Consultation", "amount": 180.0},
                    {"label": "Telemetry Monitoring", "amount": 140.0},
                ],
                total_amount=320.0,
                status="pending",
            ),
            Bill(
                patient_id=patient_users[1].id,
                appointment_id=appt2.id,
                description="Pulmonology Spirometry & Consultation",
                items=[
                    {"label": "Pulmonology Consultation", "amount": 150.0},
                    {"label": "Spirometry Function Test", "amount": 85.0},
                ],
                total_amount=235.0,
                status="pending",
            ),
        ]
    )

    db.add_all(
        [
            HospitalExpense(title="Biomedical MRI Cooling Maintenance", category="equipment", amount=2450.0, vendor="Philips Healthcare", expense_date=today - timedelta(days=6), notes="Quarterly preventative service", recorded_by=admin.id),
            HospitalExpense(title="Monthly Pharmaceutical Replenishment", category="pharmacy", amount=4180.0, vendor="MedSupply Corp", expense_date=today - timedelta(days=3), notes="Core ward stock", recorded_by=admin.id),
            HospitalExpense(title="Hospital Wing Electricity & HVAC", category="utilities", amount=3200.0, vendor="Metro Grid Power", expense_date=today - timedelta(days=1), notes="November billing cycle", recorded_by=admin.id),
        ]
    )

    # 11. Seed initial Purchase Request, AgentRun, HITLApproval, and AgentMemory
    pr = PurchaseRequest(
        pharmacy_item_id=pharmacy_items[0].id,
        item_name=pharmacy_items[0].name,
        requested_quantity=100,
        estimated_cost=1850.0,
        supplier=pharmacy_items[0].supplier,
        reason="Stock (14 boxes) below reorder threshold (40 boxes).",
        status="pending_approval",
        requested_by_agent="Pharmacy & Operations Agent",
    )
    db.add(pr)
    db.flush()

    seed_run = AgentRun(
        workflow_name="Initial Hospital Readiness & Triage Audit",
        trigger_type="scheduled",
        status="awaiting_hitl",
        llm_mode="deterministic_fallback",
        plan_steps=[
            "1. Index synthetic patient medical PDFs in ChromaDB.",
            "2. Review incoming patient symptom assessments for staff confirmation.",
            "3. Audit pharmacy inventory & biomedical equipment readiness.",
        ],
        delegation_trace=[
            {"from": "Hospital Planner", "to": "Medical Record RAG Agent", "task": "Index patient PDF reports", "status": "completed"},
            {"from": "Hospital Planner", "to": "Triage Routing Agent", "task": "Route Lucas Meyer symptom intake", "status": "completed"},
            {"from": "Hospital Planner", "to": "Pharmacy Operations Agent", "task": "Flag Amoxicillin low stock", "status": "completed"},
        ],
        tool_calls=[
            {"tool": "chromadb_upsert", "reports_indexed": 2},
            {"tool": "scan_pharmacy_inventory_and_expiry", "low_stock": 2, "expiring": 2},
        ],
        reflection_notes="Self-reflection passed: Department suggestion and purchase order queued for human-in-the-loop approval.",
        final_output="Hospital baseline initialized with 2 RAG-indexed reports, 1 pending department confirmation, and 1 pending pharmacy purchase request.",
        hitl_required=True,
        duration_ms=420,
    )
    db.add(seed_run)
    db.flush()
    sa.agent_run_id = seed_run.id

    db.add_all(
        [
            HITLApproval(
                agent_run_id=seed_run.id,
                action_type="department_confirmation",
                entity_type="symptom_assessment",
                entity_id=sa.id,
                title=f"Confirm Department Routing: {patient_users[2].full_name} -> Orthopedics",
                summary="Patient reported right knee swelling & stiffness (5 days). Triage agent suggests Orthopedics.",
                proposed_payload={"symptom_assessment_id": sa.id, "suggested_department": "Orthopedics"},
                risk_level="medium",
                status="pending",
            ),
            HITLApproval(
                agent_run_id=seed_run.id,
                action_type="purchase_request",
                entity_type="purchase_request",
                entity_id=pr.id,
                title="Approve Purchase Request: Amoxicillin 500mg (100 boxes)",
                summary="Stock at 14 boxes (threshold 40). Estimated cost $1,850.00 via BioCare Pharma.",
                proposed_payload={"purchase_request_id": pr.id, "quantity": 100, "estimated_cost": 1850.0},
                risk_level="high",
                status="pending",
            ),
        ]
    )

    db.add_all(
        [
            AgentMemory(agent_name="Medical Record RAG Agent", memory_key=f"patient_{patient_users[0].id}_allergy", scope="patient", patient_id=patient_users[0].id, content="Penicillin allergy documented; borderline LDL 138 mg/dL.", importance=0.95),
            AgentMemory(agent_name="Pharmacy & Operations Agent", memory_key="supplier_lead_times", scope="pharmacy", content="BioCare Pharma standard restock lead time is 48 hours; monitor Amoxicillin & Ceftriaxone expiry.", importance=0.85),
        ]
    )
    db.commit()
