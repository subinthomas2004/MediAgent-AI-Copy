# MediAgent AI — Multi-Agent Hospital Management & Workflow Automation System

MediAgent AI is a full-stack hospital operations platform powered by **React + TypeScript + Tailwind CSS**, **FastAPI**, **PostgreSQL** (with optional local SQLite fallback), **CrewAI**, **Groq API**, **LangChain + ChromaDB** RAG, and **Gmail SMTP** email automation.

## Architecture & Key Features

- **Role-Based Portals**:
  - **Patient Portal**: Registration, PDF medical report upload (auto-indexed in ChromaDB + AI summary), symptom intake & department suggestion (pending staff confirmation), doctor availability lookup, booking/rescheduling/cancelling appointments, medical history, prescriptions & bills.
  - **Doctor Portal**: Appointment management, patient records & AI report summaries, natural-language RAG Q&A over patient PDFs, staff confirmation of department routing, and manual physician prescriptions & follow-up instructions (with automated Gmail SMTP follow-up email).
  - **Hospital Administrator Portal**: Bed management, medical equipment tracking, pharmacy inventory & expiry alerts, AI-drafted purchase requests, patient billing & hospital expenses, email logs, and hospital analytics.
- **Multi-Agent Collaboration & Governance**:
  - Specialised CrewAI agents for autonomous planning, delegation, tool calling, persistent memory (`agent_memories`), self-reflection safety auditing, and Human-in-the-Loop (`HITLApproval`) approval queues.
  - Clinical safety guardrails: AI agents never independently diagnose diseases or prescribe medications.

## Demo Accounts (Synthetic Data)

- **Patient**: `aarav.sharma@example.com` / `Patient@123`
- **Doctor (Cardiology)**: `dr.cardio@mediagent.ai` / `Doctor@123`
- **Hospital Admin**: `admin@mediagent.ai` / `Admin@123`

## Configuration (`backend/.env`)

1. Set `DATABASE_URL` to your PostgreSQL instance (`postgresql+psycopg2://user:pass@localhost:5432/mediagent`). Initialize the database with `backend/init_postgres.sql`. If PostgreSQL is unavailable locally and `AUTO_SQLITE_FALLBACK=true`, the backend falls back to `mediagent_local.db`.
2. Set `GROQ_API_KEY` to enable live CrewAI + LangChain `ChatGroq` inference (`llama-3.3-70b-versatile`).
3. Set `SMTP_USER` and `SMTP_APP_PASSWORD` for live Gmail SMTP automation (`smtp.gmail.com:587`).

## Running Locally

### Backend (FastAPI)
```powershell
cd d:\hospital\backend
python -m uvicorn app.main:app --reload --port 8000
```

### Frontend (React + Vite)
```powershell
cd d:\hospital\frontend
npm run dev
```
Open `http://localhost:5173`.

# MediAgent-AI-Copy
