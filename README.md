# CloseAI — Angular 19 + Django 5

**B2B Discovery Call-to-Proposal, Client E-Signature & 30% Deposit Pipeline** — full-stack polyglot architecture combining an **Angular 19 (Standalone Components + Signals + TypeScript)** frontend with a **Django 5.2 (Python + SQLite ORM + REST API)** backend and Docker Compose orchestration.

## Stack
- **Frontend (`frontend/`)**: Angular 19, TypeScript, Signals, Standalone Components, HttpClient
- **Backend (`backend/`)**: Python 3.11+, Django 5.2, SQLite ORM, Decimal financial engine, automated `TestCase` suite
- **Orchestration**: `docker-compose.yml`

## Quick Start

### 1. Django Backend (`http://localhost:8000`)
```bash
cd backend
pip install -r requirements.txt
python manage.py migrate
python manage.py test -v 2
python manage.py runserver 8000
```

### 2. Angular Frontend (`http://localhost:4200`)
```bash
cd frontend
npm install
npm start
```
