"""
Anti-Resume Platform - FastAPI Backend
======================================
This build serves both the original API and the extracted dashboard frontend.
"""

from pathlib import Path

import audit_compat
import models
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from database import Base, engine
from routes import auth, github, product, rounds


Base.metadata.create_all(bind=engine)

BASE_DIR = Path(__file__).resolve().parent
FRONTEND_DIR = BASE_DIR / "frontend"
INDEX_FILE = FRONTEND_DIR / "index.html"

app = FastAPI(
    title="Anti-Resume Platform API",
    description="AI-driven assessment system with integrated dashboard frontend",
    version="1.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

if FRONTEND_DIR.exists():
    app.mount("/css", StaticFiles(directory=str(FRONTEND_DIR / "css")), name="css")
    app.mount("/js", StaticFiles(directory=str(FRONTEND_DIR / "js")), name="js")

app.include_router(auth.router, prefix="/api", tags=["Auth & Onboarding"])
app.include_router(github.router, prefix="/api", tags=["GitHub Audit"])
app.include_router(rounds.router, prefix="/api", tags=["Assessment Rounds"])
app.include_router(product.router, prefix="/api", tags=["Paywall & Product"])


@app.get("/", include_in_schema=False)
def serve_frontend():
    if INDEX_FILE.exists():
        return FileResponse(INDEX_FILE)
    return {"status": "ok", "message": "Frontend bundle not found, API is live."}


@app.get("/api/health", tags=["Health"])
def health():
    return {"status": "ok", "frontend": INDEX_FILE.exists(), "message": "Integrated app is live"}


@app.post("/api/audit", tags=["Dashboard Compatibility"], status_code=202)
def start_dashboard_audit(payload: dict):
    username = (payload or {}).get("github_username", "").strip()
    if not username:
        raise HTTPException(status_code=400, detail="GitHub username is required")

    audit_id = audit_compat.start_audit(payload)
    return {
        "audit_id": audit_id,
        "status": "processing",
        "message": "Audit started. Poll /api/audit/{id} for results.",
    }


@app.get("/api/audit/{audit_id}", tags=["Dashboard Compatibility"])
def get_dashboard_audit(audit_id: str):
    audit = audit_compat.get_audit(audit_id)
    if not audit:
        raise HTTPException(status_code=404, detail="Audit not found")

    return {
        "audit_id": audit_id,
        "status": audit["status"],
        "progress": audit["progress"],
        "results": audit.get("results"),
        "error": audit.get("error"),
    }
