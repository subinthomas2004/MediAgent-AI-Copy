-- PostgreSQL database bootstrap script for MediAgent AI
-- Run: psql -U postgres -f init_postgres.sql
CREATE DATABASE mediagent;
-- Tables are created automatically via SQLAlchemy Base.metadata.create_all(bind=engine) on FastAPI startup.
