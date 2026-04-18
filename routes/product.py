"""
routes/product.py — Paywall & Product endpoints

GET /api/roadmap/generate   — Paid only: 90-day personalised learning roadmap
GET /api/bragsheet/{user_id} — "Verified by AI" trading card data
"""

import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

import ai_services
from auth_utils import get_current_user, require_paid
from database import get_db
import models
import schemas

router = APIRouter()


# ── Tier configuration (drives badge colours on the frontend card) ─────────────
TIER_CONFIG = {
    "Staff Engineer":      {"color": "#7C3AED", "label": "Staff Engineer"},
    "Senior Engineer":     {"color": "#2563EB", "label": "Senior Engineer"},
    "Mid-Level Engineer":  {"color": "#16A34A", "label": "Mid-Level Engineer"},
    "Junior Backend Dev":  {"color": "#CA8A04", "label": "Junior Developer"},
    "Unverified":          {"color": "#6B7280", "label": "Unverified"},
}

def _resolve_tier(verdict: str) -> dict:
    for key in TIER_CONFIG:
        if key.lower() in verdict.lower():
            return TIER_CONFIG[key]
    return TIER_CONFIG["Unverified"]


# ══════════════════════════════════════════════════════════════════════════════
# ROADMAP — Paid / Gated Endpoint
# ══════════════════════════════════════════════════════════════════════════════

@router.get("/roadmap/generate", response_model=schemas.RoadmapResponse)
def generate_roadmap(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_paid),   # ← 402 if free tier
):
    """
    GATED: Requires subscription = 'paid'.

    Generates or retrieves the user's personalised 90-day roadmap.
    The roadmap is cached in the DB after first generation to avoid redundant LLM calls.
    """
    # Return cached roadmap if it already exists
    existing = db.query(models.Roadmap).filter(
        models.Roadmap.user_id == current_user.id
    ).first()
    if existing:
        data = existing.roadmap_data
        return schemas.RoadmapResponse(
            user_id=current_user.id,
            target_role=data.get("target_role", current_user.target_role or "Software Engineer"),
            overview=data.get("overview", ""),
            weeks=[schemas.WeekPlan(**w) for w in data.get("weeks", [])],
            key_projects=data.get("key_projects", []),
        )

    # Load assessment to personalise the roadmap
    assessment = db.query(models.Assessment).filter(
        models.Assessment.user_id == current_user.id
    ).first()

    if not assessment:
        raise HTTPException(
            status_code=400,
            detail="Complete all 3 assessment rounds before generating your roadmap.",
        )

    # Extract weaknesses from Round 3 feedback (stored as plain text)
    # In production you could store structured weakness lists; for now we parse the text.
    weaknesses = []
    if assessment.round3_feedback:
        # Simple heuristic: pull bullet-like lines starting with common weakness words
        for line in assessment.round3_feedback.split("\n"):
            stripped = line.strip("-• ").strip()
            if stripped and len(stripped) > 10:
                weaknesses.append(stripped)
    weaknesses = weaknesses[:5] or ["system design depth", "distributed systems", "testing strategy"]

    roadmap_data = ai_services.generate_roadmap(
        target_role=current_user.target_role or "Software Engineer",
        languages=assessment.top_languages_list,
        weaknesses=weaknesses,
        round1_score=assessment.round1_score,
        round2_score=assessment.round2_score,
        round3_score=assessment.round3_score,
    )

    # Persist for caching
    roadmap_row = models.Roadmap(
        user_id=current_user.id,
        roadmap_json=json.dumps(roadmap_data),
    )
    db.add(roadmap_row)
    db.commit()

    return schemas.RoadmapResponse(
        user_id=current_user.id,
        target_role=roadmap_data.get("target_role", current_user.target_role or ""),
        overview=roadmap_data.get("overview", ""),
        weeks=[schemas.WeekPlan(**w) for w in roadmap_data.get("weeks", [])],
        key_projects=roadmap_data.get("key_projects", []),
    )


# ══════════════════════════════════════════════════════════════════════════════
# BRAG SHEET — "Verified by AI" Trading Card
# ══════════════════════════════════════════════════════════════════════════════

@router.get("/bragsheet/{user_id}", response_model=schemas.BragSheetResponse)
def get_brag_sheet(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """
    Returns all data needed to render the frontend "Verified by AI" trading card:
    - Avatar URL (from GitHub)
    - Verified tier + badge colour
    - Top skills from GitHub audit
    - Score breakdown across all 3 rounds

    Any authenticated user can view their own card; viewing other cards
    requires a simple ownership check (can be relaxed for public profiles later).
    """
    # Allow users to view their own card; block access to other users' cards
    if current_user.id != user_id:
        raise HTTPException(
            status_code=403,
            detail="You can only view your own brag sheet unless the profile is public.",
        )

    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    assessment = db.query(models.Assessment).filter(
        models.Assessment.user_id == user_id
    ).first()

    # GitHub avatar is at a predictable public URL
    avatar_url = (
        f"https://github.com/{user.github_username}.png"
        if user.github_username
        else None
    )

    top_skills = assessment.top_languages_list if assessment else []
    verdict    = assessment.final_role_verdict if assessment else "Unverified"
    tier       = _resolve_tier(verdict)

    scores = {
        "github": assessment.github_score  if assessment else 0.0,
        "round1": assessment.round1_score  if assessment else 0.0,
        "round2": assessment.round2_score  if assessment else 0.0,
        "round3": assessment.round3_score  if assessment else 0.0,
    }
    overall = round(sum(scores.values()) / 4, 1)

    return schemas.BragSheetResponse(
        user_id=user.id,
        name=user.name,
        github_username=user.github_username,
        avatar_url=avatar_url,
        verified_tier=tier["label"],
        target_role=user.target_role,
        top_skills=top_skills,
        scores=scores,
        overall_score=overall,
        badge_color=tier["color"],
    )


# ── Admin helper: upgrade a user to paid (for demo / testing) ─────────────────
@router.post("/admin/upgrade/{user_id}")
def upgrade_to_paid(
    user_id: int,
    db: Session = Depends(get_db),
    _: models.User = Depends(get_current_user),   # Must be authenticated
):
    """
    Quick demo endpoint to flip a user to 'paid' without a payment processor.
    In production, this would be triggered by a Stripe webhook.
    """
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    user.subscription = "paid"
    db.commit()
    return {"message": f"User {user.email} upgraded to paid ✅", "subscription": "paid"}
