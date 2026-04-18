"""
routes/rounds.py — The 3-Round Assessment System

Round 1: GET  /api/round1/generate-questions  — LLM-generated MCQs
          POST /api/round1/submit              — Score the submitted answers

Round 2: GET  /api/round2/start               — Get the opening adversarial question
         POST /api/round2/interview-response   — Submit answer, get critique + follow-up

Round 3: POST /api/round3/evaluate            — Submit system design, get final verdict
"""

import json
from datetime import datetime, timezone
from typing import List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

import ai_services
from auth_utils import get_current_user
from database import get_db
import models
import schemas

router = APIRouter()

# ══════════════════════════════════════════════════════════════════════════════
# ROUND 1 — MCQ Generation & Scoring
# ══════════════════════════════════════════════════════════════════════════════

@router.get("/round1/generate-questions", response_model=schemas.Round1QuestionsResponse)
def generate_questions(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """
    Calls the LLM to generate 5 technical MCQs personalised to the user's
    GitHub language stack. Requires the GitHub audit to have been run first.
    """
    assessment = db.query(models.Assessment).filter(
        models.Assessment.user_id == current_user.id
    ).first()

    languages = assessment.top_languages_list if assessment else []
    if not languages:
        # Graceful fallback if GitHub audit hasn't been run yet
        languages = ["Python", "JavaScript"]

    raw_questions = ai_services.generate_mcq_questions(languages)

    # Coerce into validated Pydantic models
    questions = [schemas.MCQQuestion(**q) for q in raw_questions]

    return schemas.Round1QuestionsResponse(
        questions=questions,
        languages=languages,
        generated_at=datetime.now(timezone.utc).isoformat(),
    )


@router.post("/round1/submit", response_model=schemas.Round1SubmitResponse)
def submit_round1(
    body: schemas.Round1SubmitRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """
    Receives the user's answers dict { "1": "A", "2": "C", ... } and the
    original questions (with correct_answer), scores them, and persists the score.
    """
    correct = 0
    breakdown = []
    for q in body.questions:
        user_ans = body.answers.get(str(q.id), "")
        is_correct = user_ans.upper() == q.correct_answer.upper()
        if is_correct:
            correct += 1
        breakdown.append({
            "question_id":      q.id,
            "question":         q.question,
            "user_answer":      user_ans,
            "correct_answer":   q.correct_answer,
            "is_correct":       is_correct,
            "language":         q.language,
        })

    score = round(correct / len(body.questions) * 100, 1)

    # Persist score
    assessment = db.query(models.Assessment).filter(
        models.Assessment.user_id == current_user.id
    ).first()
    if assessment:
        assessment.round1_score = score
        db.commit()

    return schemas.Round1SubmitResponse(
        score=score,
        correct=correct,
        total=len(body.questions),
        breakdown=breakdown,
    )


# ══════════════════════════════════════════════════════════════════════════════
# ROUND 2 — Adversarial Interview
# ══════════════════════════════════════════════════════════════════════════════

# Hard-coded opening questions by seniority/stack for the initial prompt
OPENING_QUESTIONS = {
    "Python":     "Walk me through how Python's GIL affects your concurrent code. Have you ever hit a real bottleneck because of it?",
    "JavaScript": "Explain the JavaScript event loop to me — and then tell me a production bug you caused because you didn't understand it.",
    "TypeScript": "What's the difference between 'unknown' and 'any' in TypeScript, and when have you actually regretted using 'any'?",
    "Java":       "Explain the difference between heap and stack memory in Java and describe an OutOfMemoryError you've debugged.",
    "Go":         "How does Go's goroutine scheduler differ from OS threads? Describe a concurrency bug you've hit.",
    "Rust":       "Explain the borrow checker's ownership rules and describe a real problem it prevented you from writing.",
    "default":    "Tell me about the most complex system you've built. What would you do completely differently today?",
}


@router.get("/round2/start")
def start_round2(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """
    Returns the adversarial opening question based on the user's top language.
    The frontend should display this and then collect the user's response.
    """
    assessment = db.query(models.Assessment).filter(
        models.Assessment.user_id == current_user.id
    ).first()
    top_langs = assessment.top_languages_list if assessment else []
    primary = top_langs[0] if top_langs else "default"
    opening = OPENING_QUESTIONS.get(primary, OPENING_QUESTIONS["default"])

    return {
        "round": 2,
        "turn": 1,
        "question": opening,
        "interviewer": "Marcus, Staff Engineer @ Anti-Resume",
        "instruction": "Answer as you would in a real technical interview. There are no trick answers — depth and clarity matter.",
    }


@router.post("/round2/interview-response", response_model=schemas.Round2Response)
def interview_response(
    body: schemas.Round2Request,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """
    The core adversarial loop:
    1. Takes the user's answer and the full conversation history.
    2. Sends everything to the LLM acting as a brutally honest Senior Engineer.
    3. Returns a critique, a harder follow-up question, and a running score.
    4. On the final turn (turn 5), persists the Round 2 score.
    """
    assessment = db.query(models.Assessment).filter(
        models.Assessment.user_id == current_user.id
    ).first()
    languages = assessment.top_languages_list if assessment else ["Python"]

    result = ai_services.adversarial_interview(
        user_answer=body.user_answer,
        current_question=body.current_question,
        languages=languages,
        conversation_history=body.conversation_history,
        turn_number=body.conversation_history.__len__() + 1 if body.conversation_history else 1,
    )

    turn_number = result.get("turn_number", 1)

    # Persist score once the interview is complete (after 4-5 turns)
    if turn_number >= 4 and assessment:
        assessment.round2_score    = result.get("score_so_far", 0)
        assessment.round2_feedback = result.get("critique", "")
        db.commit()

    return schemas.Round2Response(
        critique=result["critique"],
        follow_up=result["follow_up"],
        score_so_far=result["score_so_far"],
        turn_number=turn_number,
    )


# ══════════════════════════════════════════════════════════════════════════════
# ROUND 3 — System Design Evaluation
# ══════════════════════════════════════════════════════════════════════════════

# Pool of system design prompts — one is chosen based on the user's stack
DESIGN_PROMPTS: List[str] = [
    "Design a URL shortener (like bit.ly) that must handle 1 billion links and 10,000 redirects/second.",
    "Design a real-time collaborative code editor (like Google Docs for code) supporting 10,000 concurrent users.",
    "Design a distributed job queue system for processing 1 million background tasks per hour with at-least-once delivery.",
    "Design the notification service for a social media platform sending 50 million push notifications per day.",
    "Design an API rate-limiter service that can be used as a sidecar by any microservice in a cluster.",
]


@router.get("/round3/prompt")
def get_round3_prompt(current_user: models.User = Depends(get_current_user)):
    """Returns the system design challenge assigned to this user."""
    # Deterministically assign a prompt based on user ID so it's consistent
    prompt = DESIGN_PROMPTS[current_user.id % len(DESIGN_PROMPTS)]
    return {
        "round": 3,
        "prompt": prompt,
        "time_limit_minutes": 30,
        "instructions": (
            "Write your system design below. Cover: requirements, high-level architecture, "
            "data model, API design, scaling strategy, and any trade-offs you're making."
        ),
    }


@router.post("/round3/evaluate", response_model=schemas.Round3Response)
def evaluate_round3(
    body: schemas.Round3Request,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """
    Sends the user's system design to the LLM for evaluation.
    Calculates the final role verdict and persists all scores.
    """
    assessment = db.query(models.Assessment).filter(
        models.Assessment.user_id == current_user.id
    ).first()
    languages = assessment.top_languages_list if assessment else ["Python"]

    result = ai_services.evaluate_system_design(
        design_response=body.design_response,
        prompt_given=body.prompt_given,
        languages=languages,
    )

    # ── Calculate final composite verdict ─────────────────────────────────────
    if assessment:
        assessment.round3_score    = result["score"]
        assessment.round3_feedback = result["detailed_feedback"]
        assessment.final_role_verdict = result["verdict"]
        db.commit()

    return schemas.Round3Response(
        score=result["score"],
        verdict=result["verdict"],
        strengths=result["strengths"],
        weaknesses=result["weaknesses"],
        detailed_feedback=result["detailed_feedback"],
    )
