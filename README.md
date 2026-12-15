# MediDesk — Complete Hospital Management & AI Appointment Platform

Full-stack, hospital-configurable administration portal and LangGraph-powered Telegram AI appointment assistant.
Use The Bot : http://t.me/MediDesk_bot

## Architecture

- **Frontend**: React 18 + Vite + Tailwind CSS + Recharts + Lucide Icons (`frontend/`)
- **Backend**: Python + FastAPI + SQLAlchemy 2.0 + WebSockets (`backend/`)
- **Agentic AI**: LangGraph Supervisor (`booking_agent`, `cancellation_agent`, `status_agent`, `knowledge_agent`) + Groq API (`GROQ_API_KEY`) with deterministic SQL/RAG tool execution
- **Telegram Bot**: `python-telegram-bot` + built-in **Telegram Simulator** inside the Admin Portal
- **Database**: PostgreSQL + `pgvector` (via `DATABASE_URL` / `docker-compose.yml`), with zero-setup SQLite fallback for local development

## Quick Start (Local Development)

### 1. Backend (FastAPI)
```bash
cd backend
.\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
```
API Docs: http://localhost:8000/docs

### 2. Frontend (React + Vite)
```bash
cd frontend
npm run dev
```
Admin Portal: http://localhost:5173 (opens directly in single-admin mode, no login required)

### 3. Docker Compose (PostgreSQL + pgvector)
```bash
docker compose up --build
```

## Running Tests
```bash
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```

## AI Appointment Assistant

MediDesk provides a Telegram-powered AI assistant
for hospital appointment booking, cancellation,
rescheduling, and patient queries.
