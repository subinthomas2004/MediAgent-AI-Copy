from contextlib import asynccontextmanager
import logging
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.agents.crew_system import is_groq_configured
from app.config import settings
from app.database import ACTIVE_DB_BACKEND, Base, SessionLocal, engine
from app.routers import admin_router, agents_router, auth_router, doctor_router, patient_router
from app.seed import seed_database
from app.services.email_service import is_smtp_configured
from app.services.rag_service import rag_service

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_database(db)
    finally:
        db.close()
    yield


app = FastAPI(
    title="MediAgent AI - Multi-Agent Hospital Management System",
    version="1.0.0",
    description="CrewAI + Groq + LangChain/ChromaDB RAG + FastAPI Hospital Operations & Workflow Automation",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router.router)
app.include_router(patient_router.router)
app.include_router(doctor_router.router)
app.include_router(admin_router.router)
app.include_router(agents_router.router)


@app.get("/api/health")
def health_check():
    return {
        "status": "ok",
        "app": settings.APP_NAME,
        "database_backend": ACTIVE_DB_BACKEND,
        "groq_configured": is_groq_configured(),
        "smtp_configured": is_smtp_configured(),
        "rag": rag_service.stats(),
    }
