# Student Management System (3-Tier Python Flask + NeonDB)

A clean, production-minded 3-tier web application built with **Python Flask**, **Jinja2 + CSS**, and **NeonDB (Serverless PostgreSQL)**.

## Architecture (3-Tier)

1. **Presentation Tier (`templates/`, `static/`)**: Server-rendered responsive HTML templates (`index.html`, `add_student.html`, `edit_student.html`) styled with `static/style.css`.
2. **Application Tier (`app.py`)**: Flask application factory, input validation, error handling, flash notifications, REST-like CRUD routes, and a `/health` readiness endpoint.
3. **Data Tier (`database.py`)**: NeonDB PostgreSQL access layer using `psycopg` v3, SSL enforcement, parameterized queries, and automatic schema initialization.

## Prerequisites

- **Python 3.11+** (tested on Python 3.14)
- A free **NeonDB** account and PostgreSQL project ([neon.tech](https://neon.tech))

## Local Setup & Configuration

### 1. Navigate to the project directory
```bash
cd student_management
```

### 2. Create and activate a virtual environment
**Windows (PowerShell):**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

**macOS / Linux:**
```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install dependencies
```bash
pip install -r requirements.txt
```

### 4. Configure environment variables
Copy `.env.example` to `.env` and fill in your NeonDB connection string:
```bash
cp .env.example .env
```

Example `.env`:
```env
DATABASE_URL=postgresql://neondb_owner:your_password@ep-example-123456.us-east-2.aws.neon.tech/neondb?sslmode=require
FLASK_SECRET_KEY=replace-with-a-random-64-char-secret
FLASK_ENV=development
FLASK_DEBUG=true
PORT=5000
```

> **Note:** On startup, `app.py` automatically creates the `students` table and search index (`idx_students_name_lower`) if they do not exist. You can also run `flask --app app init-db` manually.

### 5. Run the application locally
```bash
python app.py
```
Open your browser at `http://localhost:5000` (health check available at `http://localhost:5000/health`).

## Features & Endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/` | List all students or filter by `?q=<name>` |
| `GET, POST` | `/add` | Add a new student record |
| `GET, POST` | `/edit/<id>` | Update an existing student record |
| `POST` | `/delete/<id>` | Delete a student record |
| `GET` | `/health` | JSON health & NeonDB connectivity check |

## Ready for Next DevOps Steps

This codebase is structured for incremental DevOps adoption:
- `create_app()` factory and `app` WSGI object (`gunicorn -b 0.0.0.0:5000 app:app`)
- 12-factor configuration via environment variables (`.env` locally, secrets in CI/CD & runtime)
- `/health` endpoint for container healthchecks and Kubernetes probes
- `.gitignore` pre-configured to exclude `.env` and `.venv/`
