"""
schemas.py — Pydantic request/response models
All API I/O is validated and serialised through these schemas.
"""

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, EmailStr


# ── Auth ───────────────────────────────────────────────────────────────────────

class RegisterRequest(BaseModel):
    name:            str
    email:           EmailStr
    password:        str
    github_username: Optional[str] = None
    target_role:     Optional[str] = None   # e.g. "Full-Stack Engineer"


class LoginRequest(BaseModel):
    email:    EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type:   str = "bearer"
    user_id:      int
    name:         str
    subscription: str


# ── GitHub Audit ───────────────────────────────────────────────────────────────

class LanguageStat(BaseModel):
    language: str
    bytes:    int
    percent:  float


class GitHubAuditResponse(BaseModel):
    github_username: str
    total_repos:     int
    top_languages:   List[LanguageStat]
    github_score:    float   # 0-100 based on repo count, stars, language variety


# ── Round 1 — MCQ ─────────────────────────────────────────────────────────────

class MCQOption(BaseModel):
    key:  str   # "A", "B", "C", "D"
    text: str


class MCQQuestion(BaseModel):
    id:            int
    question:      str
    options:       List[MCQOption]
    correct_answer: str  # "A" / "B" / "C" / "D"
    language:      str   # which language this question targets


class Round1QuestionsResponse(BaseModel):
    questions:   List[MCQQuestion]
    languages:   List[str]
    generated_at: str


class Round1SubmitRequest(BaseModel):
    user_id:  int
    answers:  Dict[str, str]   # { "1": "A", "2": "C", ... }
    questions: List[MCQQuestion]


class Round1SubmitResponse(BaseModel):
    score:     float
    correct:   int
    total:     int
    breakdown: List[Dict[str, Any]]


# ── Round 2 — Adversarial Interview ───────────────────────────────────────────

class Round2Request(BaseModel):
    user_id:          int
    user_answer:      str           # candidate's spoken/typed answer
    current_question: str           # what the AI asked
    conversation_history: Optional[List[Dict[str, str]]] = []  # prior turns


class Round2Response(BaseModel):
    critique:       str     # adversarial feedback from the "Senior Engineer"
    follow_up:      str     # next hard question
    score_so_far:   float   # running qualitative score 0-100
    turn_number:    int


# ── Round 3 — System Design ───────────────────────────────────────────────────

class Round3Request(BaseModel):
    user_id:         int
    design_response: str    # candidate's full system design writeup
    prompt_given:    str    # the system design challenge they were given


class Round3Response(BaseModel):
    score:             float
    verdict:           str          # e.g. "Mid-level Backend Engineer"
    strengths:         List[str]
    weaknesses:        List[str]
    detailed_feedback: str


# ── Roadmap ────────────────────────────────────────────────────────────────────

class WeekPlan(BaseModel):
    week:      int
    theme:     str
    tasks:     List[str]
    resources: List[str]


class RoadmapResponse(BaseModel):
    user_id:     int
    target_role: str
    overview:    str
    weeks:       List[WeekPlan]   # 12 weeks = 90 days
    key_projects: List[str]


# ── Brag Sheet (Trading Card) ──────────────────────────────────────────────────

class BragSheetResponse(BaseModel):
    user_id:        int
    name:           str
    github_username: Optional[str]
    avatar_url:     Optional[str]
    verified_tier:  str           # "Unverified" | "Junior" | "Mid" | "Senior"
    target_role:    Optional[str]
    top_skills:     List[str]
    scores: Dict[str, float]      # github, round1, round2, round3
    overall_score:  float
    badge_color:    str           # maps tier to a hex color for the frontend card
