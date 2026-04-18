"""
routes/github.py — GET /api/github-audit/{username}
Magic tech-stack detection via the public GitHub REST API.
"""

from datetime import datetime
from typing import Dict

import httpx
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from auth_utils import get_current_user
from database import get_db
import json
import models
import schemas

router = APIRouter()

GITHUB_API_BASE = "https://api.github.com"
HEADERS = {
    "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
    # Optionally add: "Authorization": f"Bearer {GITHUB_TOKEN}"
    # for higher rate limits in production.
}


def _calculate_github_score(repos: list, language_totals: Dict[str, int]) -> float:
    """
    Heuristic scoring (0-100) based on:
    - Number of repos (up to 40 pts)
    - Star count (up to 30 pts)
    - Language variety (up to 30 pts)
    """
    repo_score = min(len(repos) / 30 * 40, 40)
    star_total = sum(r.get("stargazers_count", 0) for r in repos)
    star_score = min(star_total / 50 * 30, 30)
    lang_score = min(len(language_totals) / 5 * 30, 30)
    return round(repo_score + star_score + lang_score, 1)


@router.get("/github-audit/{username}", response_model=schemas.GitHubAuditResponse)
async def github_audit(
    username: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """
    1. Fetches all public repos for the given GitHub username.
    2. For each repo, fetches the languages breakdown (bytes per language).
    3. Tallies bytes across all repos and returns the top 3 languages.
    4. Stores results in the user's Assessment row for use in later rounds.
    """
    async with httpx.AsyncClient(headers=HEADERS, timeout=15.0) as client:
        # ── Step 1: Fetch repos (up to 100) ───────────────────────────────────
        r = await client.get(
            f"{GITHUB_API_BASE}/users/{username}/repos",
            params={"per_page": 100, "sort": "updated"},
        )
        if r.status_code == 404:
            raise HTTPException(status_code=404, detail=f"GitHub user '{username}' not found")
        if r.status_code != 200:
            raise HTTPException(status_code=502, detail="GitHub API error — try again shortly")

        repos = r.json()

        # ── Step 2: Aggregate language bytes across all repos ──────────────────
        language_totals: Dict[str, int] = {}
        for repo in repos:
            if repo.get("fork"):         # Skip forks — we want original work
                continue
            lang_url = repo.get("languages_url")
            if not lang_url:
                continue
            lang_r = await client.get(lang_url)
            if lang_r.status_code == 200:
                for lang, byte_count in lang_r.json().items():
                    language_totals[lang] = language_totals.get(lang, 0) + byte_count

    if not language_totals:
        raise HTTPException(
            status_code=422,
            detail="No original public repos with language data found for this user.",
        )

    # ── Step 3: Sort and take top 3 ───────────────────────────────────────────
    total_bytes = sum(language_totals.values())
    sorted_langs = sorted(language_totals.items(), key=lambda x: x[1], reverse=True)
    top3 = sorted_langs[:3]

    top_language_stats = [
        schemas.LanguageStat(
            language=lang,
            bytes=byt,
            percent=round(byt / total_bytes * 100, 1),
        )
        for lang, byt in top3
    ]
    top_language_names = [s.language for s in top_language_stats]
    github_score = _calculate_github_score(repos, language_totals)

    # ── Step 4: Persist to the user's Assessment row ───────────────────────────
    assessment = db.query(models.Assessment).filter(
        models.Assessment.user_id == current_user.id
    ).first()
    if assessment:
        assessment.github_score   = github_score
        assessment.top_languages  = json.dumps(top_language_names)
        db.commit()

    # Also update the github_username on the user record
    current_user.github_username = username
    db.commit()

    return schemas.GitHubAuditResponse(
        github_username=username,
        total_repos=len(repos),
        top_languages=top_language_stats,
        github_score=github_score,
    )
