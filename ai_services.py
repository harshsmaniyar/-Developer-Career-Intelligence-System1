"""
ai_services.py — All LLM interactions via the OpenAI SDK
=========================================================
Set OPENAI_API_KEY in your .env file.
All functions return clean Python dicts / lists.
"""

import json
import os
import re
from typing import Any, Dict, List
from dotenv import load_dotenv
load_dotenv()  # This tells Python to open the .env file and read the keys!
from groq import Groq
# REMOVE: client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
client = Groq(api_key=os.getenv("GROQ_API_KEY"))
# ── Client singleton ───────────────────────────────────────────────────────────



def _chat(system: str, user: str, max_tokens: int = 1500) -> str:
    """Thin wrapper around the API."""
    response = client.chat.completions.create(
        model="llama-3.1-8b-instant", # <-- The new free Groq engine!
        max_tokens=max_tokens,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    )
    return response.choices[0].message.content


def _parse_json(raw: str) -> Any:
    """Strip markdown fences and parse JSON safely."""
    clean = re.sub(r"```(?:json)?|```", "", raw).strip()
    return json.loads(clean)


# ── Round 1: Generate MCQs ─────────────────────────────────────────────────────

def generate_mcq_questions(languages: List[str]) -> List[Dict]:
    """
    Ask the LLM to produce 5 technical MCQs covering the developer's top languages.
    Returns a list of question dicts matching the MCQQuestion schema.
    """
    system = (
        "You are a senior technical interviewer creating precise multiple-choice questions. "
        "Always respond with ONLY valid JSON — no markdown, no commentary."
    )
    user = f"""
Generate exactly 5 technical multiple-choice questions for a developer whose primary languages are: {', '.join(languages)}.

Return a JSON array where each item has:
{{
  "id": <int 1-5>,
  "language": "<language this question tests>",
  "question": "<clear technical question>",
  "options": [
    {{"key": "A", "text": "<option>"}},
    {{"key": "B", "text": "<option>"}},
    {{"key": "C", "text": "<option>"}},
    {{"key": "D", "text": "<option>"}}
  ],
  "correct_answer": "<A|B|C|D>"
}}

Rules:
- Questions must be genuinely hard — test depth, not trivia.
- Distribute questions across the listed languages proportionally.
- Distractors must be plausible to mislead a junior developer.
"""
    raw = _chat(system, user, max_tokens=2000)
    return _parse_json(raw)


# ── Round 2: Adversarial Interview ────────────────────────────────────────────

def adversarial_interview(
    user_answer: str,
    current_question: str,
    languages: List[str],
    conversation_history: List[Dict],
    turn_number: int,
) -> Dict:
    """
    The LLM acts as a brutal-but-fair Senior Engineer who critiques the answer
    and fires a harder follow-up question. Returns critique + follow_up + running score.
    """
    system = """You are Marcus, a brutally honest Senior Staff Engineer with 15 years of experience.
Your job is to stress-test candidates by:
1. Ruthlessly critiquing vague or shallow answers — point out EXACTLY what's missing.
2. Asking progressively harder follow-up questions that probe edge cases and system thinking.
3. Awarding a running score (0-100) based on depth, accuracy, and clarity so far.

Always respond with ONLY valid JSON, no markdown. Be adversarial but professional."""

    history_text = "\n".join(
        [f"Q: {h['question']}\nA: {h['answer']}" for h in conversation_history]
    ) if conversation_history else "This is the first turn."

    user = f"""
Candidate's tech stack: {', '.join(languages)}
Turn number: {turn_number}

Conversation so far:
{history_text}

Current question asked: {current_question}
Candidate's answer: {user_answer}

Respond ONLY with this JSON:
{{
  "critique": "<your harsh but fair critique of their answer, 2-4 sentences>",
  "follow_up": "<your next hard question that builds on what they said>",
  "score_so_far": <float 0-100 representing their performance across all turns>,
  "turn_number": {turn_number}
}}
"""
    raw = _chat(system, user, max_tokens=800)
    return _parse_json(raw)


# ── Round 3: System Design Evaluation ─────────────────────────────────────────

def evaluate_system_design(design_response: str, prompt_given: str, languages: List[str]) -> Dict:
    """
    Evaluates a candidate's system design submission against engineering best practices.
    Returns a structured verdict with score, strengths, weaknesses, and feedback.
    """
    system = """You are a Principal Engineer and hiring committee chair.
Evaluate system design answers with the rigor of a FAANG system design interview.
Focus on: scalability, reliability, trade-offs, data modelling, and clarity.
Always respond with ONLY valid JSON."""

    user = f"""
The candidate was asked to design: {prompt_given}
Their tech stack is: {', '.join(languages)}

Their design response:
\"\"\"
{design_response}
\"\"\"

Return ONLY this JSON:
{{
  "score": <float 0-100>,
  "verdict": "<role tier: Junior Backend Dev | Mid-Level Engineer | Senior Engineer | Staff Engineer>",
  "strengths": ["<strength 1>", "<strength 2>", "<strength 3>"],
  "weaknesses": ["<weakness 1>", "<weakness 2>", "<weakness 3>"],
  "detailed_feedback": "<2-3 paragraph constructive critique covering scalability, trade-offs, and what a great answer would include>"
}}
"""
    raw = _chat(system, user, max_tokens=1200)
    return _parse_json(raw)


# ── Roadmap Generation (Paid Feature) ─────────────────────────────────────────

def generate_roadmap(
    target_role: str,
    languages: List[str],
    weaknesses: List[str],
    round1_score: float,
    round2_score: float,
    round3_score: float,
) -> Dict:
    """
    Generates a hyper-personalised 90-day learning roadmap that directly addresses
    the specific gaps identified in all three assessment rounds.
    """
    system = """You are an elite career coach and curriculum designer for software engineers.
Create brutally specific, actionable 90-day plans — not generic advice.
Every task must directly address a diagnosed weakness. Always respond with ONLY valid JSON."""

    user = f"""
Create a personalised 90-day roadmap for a developer with:
- Target Role: {target_role}
- Current Stack: {', '.join(languages)}
- Round 1 (MCQ) Score: {round1_score}/100
- Round 2 (Interview) Score: {round2_score}/100
- Round 3 (System Design) Score: {round3_score}/100
- Diagnosed Weaknesses: {', '.join(weaknesses)}

Return ONLY this JSON structure:
{{
  "target_role": "{target_role}",
  "overview": "<3-sentence personalised overview of their situation and the plan's strategy>",
  "weeks": [
    {{
      "week": 1,
      "theme": "<week theme>",
      "tasks": ["<specific task 1>", "<specific task 2>", "<specific task 3>"],
      "resources": ["<book/course/resource with URL if possible>"]
    }}
    // ... repeat for weeks 1 through 12
  ],
  "key_projects": [
    "<project idea 1 that will shore up their biggest weakness>",
    "<project idea 2>",
    "<project idea 3>"
  ]
}}

Generate all 12 weeks. Make tasks specific and tied to their actual weak spots.
"""
    raw = _chat(system, user, max_tokens=4000)
    return _parse_json(raw)
