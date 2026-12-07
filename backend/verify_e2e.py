from datetime import date, timedelta
from pathlib import Path
from fastapi.testclient import TestClient

from app.main import app
from app.services.pdf_helper import create_simple_pdf


def run_verification():
    with TestClient(app) as client:
        # 1. Health check
        r = client.get("/api/health")
        assert r.status_code == 200, r.text
        print("1. Health:", r.json()["status"], "| DB:", r.json()["database_backend"])

        # 2. RBAC check: unauthenticated & cross-role
        assert client.get("/api/admin/analytics").status_code == 401

        p_login = client.post("/api/auth/login", json={"email": "aarav.sharma@example.com", "password": "Patient@123"})
        assert p_login.status_code == 200, p_login.text
        p_token = p_login.json()["access_token"]
        p_headers = {"Authorization": f"Bearer {p_token}"}

        assert client.get("/api/admin/analytics", headers=p_headers).status_code == 403
        print("2. RBAC enforcement passed (401 unauth, 403 cross-role)")

        # 3. Patient Symptom Triage Multi-Agent Workflow
        sym_res = client.post(
            "/api/patient/symptoms",
            headers=p_headers,
            json={"symptoms": "Mild chest tightness and palpitations on stairs", "severity": "moderate", "duration": "2 days"},
        )
        assert sym_res.status_code == 200, sym_res.text
        sym_data = sym_res.json()
        assert sym_data["suggested_department"] == "Cardiology"
        assert sym_data["staff_confirmation_status"] == "pending_staff_confirmation"
        print("3. Patient Symptom Triage Agent ->", sym_data["suggested_department"], "| Status:", sym_data["staff_confirmation_status"])

        # 4. Patient PDF Upload -> pypdf -> LangChain -> ChromaDB -> Agent Summary
        tmp_pdf = Path("uploads/test_verify_report.pdf")
        create_simple_pdf(
            tmp_pdf,
            "Verify Echocardiogram Report",
            [
                "Patient: Aarav Sharma",
                "LVEF: 60 percent, normal left ventricular systolic function.",
                "No pericardial effusion observed. Blood pressure 132/84 mmHg.",
            ],
        )
        with tmp_pdf.open("rb") as f:
            up_res = client.post(
                "/api/patient/reports/upload",
                headers=p_headers,
                data={"title": "Echocardiogram Verify", "report_type": "Cardiology / ECG"},
                files={"file": ("echo_verify.pdf", f, "application/pdf")},
            )
        assert up_res.status_code == 200, up_res.text
        up_data = up_res.json()
        assert up_data["rag_indexed"] is True and up_data["chroma_chunk_count"] >= 1
        print("4. PDF Upload + ChromaDB RAG indexed chunks:", up_data["chroma_chunk_count"])

        # 5. Doctor Availability, Book & Reschedule Appointment
        docs = client.get("/api/patient/doctors", headers=p_headers).json()
        doc_id = docs[0]["doctor_id"]
        target_d = date.today() + timedelta(days=3)
        while target_d.strftime("%a") not in docs[0]["available_days"]:
            target_d += timedelta(days=1)
        avail = client.get(f"/api/patient/doctors/{doc_id}/availability?target_date={target_d}", headers=p_headers).json()
        open_slot = next(s["time"] for s in avail["slots"] if s["available"])
        book = client.post(
            "/api/patient/appointments",
            headers=p_headers,
            json={"doctor_id": doc_id, "appointment_date": str(target_d), "time_slot": open_slot, "reason": "Verify booking"},
        )
        assert book.status_code == 201, book.text
        appt_id = book.json()["id"]
        next_slot = next(s["time"] for s in avail["slots"] if s["available"] and s["time"] != open_slot)
        resched = client.patch(
            f"/api/patient/appointments/{appt_id}/reschedule",
            headers=p_headers,
            json={"appointment_date": str(target_d), "time_slot": next_slot},
        )
        assert resched.status_code == 200 and resched.json()["status"] == "rescheduled"
        print("5. Doctor Availability + Booking + Rescheduling passed")

        # 6. Doctor Login, RAG Q&A, Staff Triage Confirmation & Manual Prescription
        d_login = client.post("/api/auth/login", json={"email": "dr.cardio@mediagent.ai", "password": "Doctor@123"})
        assert d_login.status_code == 200
        d_headers = {"Authorization": f"Bearer {d_login.json()['access_token']}"}

        rag_q = client.post(
            "/api/doctor/rag/query",
            headers=d_headers,
            json={"patient_id": p_login.json()["user"]["id"], "question": "What was the LVEF in the echocardiogram?"},
        )
        assert rag_q.status_code == 200, rag_q.text
        assert len(rag_q.json()["sources"]) >= 1
        print("6a. Doctor RAG Q&A retrieved", len(rag_q.json()["sources"]), "ChromaDB sources")

        conf = client.post(
            f"/api/doctor/triage/{sym_data['id']}/confirm",
            headers=d_headers,
            json={"confirmed_department": "Cardiology", "status": "confirmed", "notes": "Confirmed by Cardiologist"},
        )
        assert conf.status_code == 200 and conf.json()["staff_confirmation_status"] == "confirmed"

        rx = client.post(
            "/api/doctor/consultations",
            headers=d_headers,
            json={
                "appointment_id": appt_id,
                "patient_id": p_login.json()["user"]["id"],
                "clinical_notes": "Reviewed echocardiogram and BP log.",
                "prescription_items": [{"medicine": "Atorvastatin", "dosage": "10mg", "frequency": "Nightly", "duration": "30 days", "instructions": "After dinner"}],
                "follow_up_instructions": "Repeat lipid profile in 4 weeks.",
                "send_follow_up_email": True,
            },
        )
        assert rx.status_code == 201 and rx.json()["follow_up_email_sent"] is True
        print("6b. Staff Triage Confirmation + Manual Prescription + Follow-Up Email passed")

        # 7. Admin Login, Analytics, Autonomous Sweeps, HITL Approval & Email Audit
        a_login = client.post("/api/auth/login", json={"email": "admin@mediagent.ai", "password": "Admin@123"})
        assert a_login.status_code == 200
        a_headers = {"Authorization": f"Bearer {a_login.json()['access_token']}"}

        an = client.get("/api/admin/analytics", headers=a_headers)
        assert an.status_code == 200
        sweep = client.post("/api/agents/trigger", headers=a_headers, json={"workflow_type": "operations_sweep"})
        assert sweep.status_code == 200
        rem = client.post("/api/agents/trigger", headers=a_headers, json={"workflow_type": "reminder_dispatch"})
        assert rem.status_code == 200

        hitl_list = client.get("/api/agents/hitl?status=pending", headers=a_headers).json()
        if hitl_list:
            dec = client.post(
                f"/api/agents/hitl/{hitl_list[0]['id']}/decision",
                headers=a_headers,
                json={"decision": "approved", "review_notes": "E2E verified"},
            )
            assert dec.status_code == 200

        runs = client.get("/api/agents/runs", headers=a_headers).json()
        emails = client.get("/api/admin/emails", headers=a_headers).json()
        print(f"7. Admin Sweep & HITL passed | AgentRuns={len(runs)} | EmailsLogged={len(emails)}")

        if tmp_pdf.exists():
            tmp_pdf.unlink()
        print("ALL E2E VERIFICATIONS PASSED!")


if __name__ == "__main__":
    run_verification()
