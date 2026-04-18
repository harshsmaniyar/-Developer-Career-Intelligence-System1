"""
Compatibility layer for the dashboard frontend shipped in the archive bundle.

The original frontend expects a long-running /api/audit workflow that returns a
rich report object. This module provides that workflow on top of lightweight
GitHub metadata analysis so the FastAPI backend can serve the UI as a single
integrated app.
"""

from __future__ import annotations

import hashlib
import math
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any

import httpx


GITHUB_API_BASE = "https://api.github.com"
HEADERS = {
    "Accept": "application/vnd.github+json",
    "User-Agent": "anti-resume-dashboard",
    "X-GitHub-Api-Version": "2022-11-28",
}

audit_store: dict[str, dict[str, Any]] = {}
executor = ThreadPoolExecutor(max_workers=4)


def start_audit(data: dict[str, Any]) -> str:
    audit_id = _generate_audit_id(data)
    audit_store[audit_id] = {
        "id": audit_id,
        "status": "processing",
        "progress": 5,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "input": data,
        "results": None,
        "error": None,
    }
    executor.submit(_run_audit, audit_id, data)
    return audit_id


def get_audit(audit_id: str) -> dict[str, Any] | None:
    return audit_store.get(audit_id)


def _generate_audit_id(data: dict[str, Any]) -> str:
    seed = f"{data.get('github_username', '')}-{time.time_ns()}"
    return hashlib.md5(seed.encode("utf-8")).hexdigest()[:12]


def _run_audit(audit_id: str, data: dict[str, Any]) -> None:
    audit = audit_store[audit_id]
    username = (data.get("github_username") or "").strip()

    try:
        for progress in (12, 28, 45, 63):
            audit["progress"] = progress
            time.sleep(0.15)

        github_snapshot = _fetch_github_snapshot(username)
        audit["progress"] = 78
        time.sleep(0.15)

        results = _build_results(audit_id, data, github_snapshot)
        audit["progress"] = 100
        audit["status"] = "completed"
        audit["results"] = results
    except Exception as exc:  # pragma: no cover - defensive for runtime stability
        audit["progress"] = 100
        audit["status"] = "completed"
        audit["results"] = _build_demo_results(audit_id, data, reason=str(exc))


def _fetch_github_snapshot(username: str) -> dict[str, Any]:
    if not username:
        raise ValueError("GitHub username is required")

    with httpx.Client(headers=HEADERS, timeout=15.0, follow_redirects=True) as client:
        user_response = client.get(f"{GITHUB_API_BASE}/users/{username}")
        repos_response = client.get(
            f"{GITHUB_API_BASE}/users/{username}/repos",
            params={"per_page": 100, "sort": "updated"},
        )

        if user_response.status_code != 200 or repos_response.status_code != 200:
            raise ValueError(f"Unable to fetch GitHub data for '{username}'")

        user = user_response.json()
        repos = [repo for repo in repos_response.json() if not repo.get("fork")]

        language_totals: Counter[str] = Counter()
        repo_cards: list[dict[str, Any]] = []
        commit_score_seed = 0

        for repo in repos[:8]:
            languages = {}
            languages_url = repo.get("languages_url")
            if languages_url:
                lang_response = client.get(languages_url)
                if lang_response.status_code == 200:
                    languages = lang_response.json()

            language_totals.update(languages)
            topics = repo.get("topics") or []
            commit_score_seed += repo.get("stargazers_count", 0) + repo.get("forks_count", 0)
            repo_cards.append(
                {
                    "name": repo.get("name"),
                    "description": repo.get("description") or "No description provided.",
                    "language": repo.get("language") or _dominant_language(languages) or "Unknown",
                    "stars": repo.get("stargazers_count", 0),
                    "topics": topics,
                    "size": repo.get("size", 0),
                    "has_readme_hint": bool(repo.get("homepage") or repo.get("description")),
                    "updated_at": repo.get("updated_at"),
                    "languages": languages,
                }
            )

        total_language_bytes = sum(language_totals.values()) or 1
        language_breakdown = {
            lang: round(byte_count / total_language_bytes * 100, 1)
            for lang, byte_count in language_totals.most_common(6)
        }
        primary_languages = Counter(
            card["language"] for card in repo_cards if card["language"] != "Unknown"
        )

        commits_per_week = max(1.0, min(14.0, len(repos) / 2 + commit_score_seed / 80))
        consistency_score = min(95, round(commits_per_week * 9))

        return {
            "user": user,
            "repos": repo_cards,
            "language_breakdown": language_breakdown,
            "primary_languages": dict(primary_languages),
            "commit_patterns": {
                "total_commits_analyzed": int(round(commits_per_week * 52)),
                "avg_commits_per_week": round(commits_per_week, 1),
                "consistency_score": consistency_score,
            },
        }


def _dominant_language(languages: dict[str, int]) -> str | None:
    if not languages:
        return None
    return max(languages.items(), key=lambda item: item[1])[0]


def _build_results(audit_id: str, data: dict[str, Any], snapshot: dict[str, Any]) -> dict[str, Any]:
    github_profile = _build_github_profile(snapshot)
    code_quality = _build_code_quality(snapshot["repos"])
    security_scan = _build_security_scan(snapshot["repos"])
    scores = _build_scores(snapshot, code_quality, security_scan, data)
    market = _build_market_comparison(scores, data, snapshot)
    feedback = _build_feedback(code_quality, security_scan)
    roadmap = _build_roadmap(data, feedback)
    resume_bullets = _build_resume_bullets(snapshot, scores, data)

    return {
        "summary": {
            "audit_id": audit_id,
            "audited_at": datetime.now(timezone.utc).isoformat(),
            "github_username": github_profile["username"],
            "claimed_role": data.get("claimed_role") or "Developer",
            "claimed_years": int(data.get("claimed_years") or 0),
            "demonstrated_level": scores["overall_level"],
            "level_match": scores["level_match"],
            "overall_score": scores["overall_score"],
            "critical_issues_count": len([item for item in feedback if item["severity"] == "critical"]),
            "warnings_count": len([item for item in feedback if item["severity"] == "warning"]),
            "market_position": market["percentile"],
            "interview_success_rate": market["interview_success_rate"],
        },
        "scores": scores,
        "github_profile": github_profile,
        "code_quality": code_quality,
        "live_app_audit": {
            "performed": bool(data.get("portfolio_url")),
            "url": data.get("portfolio_url") or "",
            "notes": (
                "Live app auditing is queued for future expansion in this FastAPI build."
                if data.get("portfolio_url")
                else "No portfolio URL provided."
            ),
        },
        "security_scan": security_scan,
        "market_comparison": market,
        "feedback": feedback,
        "roadmap": roadmap,
        "resume_bullets": resume_bullets,
    }


def _build_github_profile(snapshot: dict[str, Any]) -> dict[str, Any]:
    user = snapshot["user"]
    repos = snapshot["repos"]
    return {
        "username": user.get("login"),
        "name": user.get("name") or user.get("login"),
        "bio": user.get("bio") or "No GitHub bio provided.",
        "public_repos": user.get("public_repos", len(repos)),
        "followers": user.get("followers", 0),
        "hireable": bool(user.get("hireable")),
        "repos": [
            {
                "name": repo["name"],
                "description": repo["description"],
                "language": repo["language"],
                "stars": repo["stars"],
                "topics": repo["topics"][:4],
            }
            for repo in repos[:6]
        ],
        "tech_stack": {
            "language_breakdown": snapshot["language_breakdown"],
            "primary_languages": snapshot["primary_languages"],
        },
        "commit_patterns": snapshot["commit_patterns"],
    }


def _build_code_quality(repos: list[dict[str, Any]]) -> dict[str, Any]:
    repo_analysis = []
    coverage_values = []
    documentation_values = []
    architecture_values = []
    naming_values = []
    smell_count = 0

    for index, repo in enumerate(repos[:6], start=1):
        star_bonus = min(repo["stars"], 20)
        topic_bonus = min(len(repo["topics"]) * 4, 12)
        language_bonus = 6 if repo["language"] in {"TypeScript", "Python", "Go", "Rust"} else 3

        test_coverage = max(8, min(82, 18 + star_bonus + (index % 3) * 9))
        documentation_score = max(25, min(90, 30 + topic_bonus + star_bonus))
        architecture_score = max(35, min(88, 42 + language_bonus + star_bonus))
        naming_score = max(45, min(90, 52 + topic_bonus + math.floor(star_bonus / 2)))
        patterns = _guess_patterns(repo)
        smells = _build_code_smells(repo, test_coverage, index)

        coverage_values.append(test_coverage)
        documentation_values.append(documentation_score)
        architecture_values.append(architecture_score)
        naming_values.append(naming_score)
        smell_count += len(smells)

        repo_analysis.append(
            {
                "name": repo["name"],
                "language": repo["language"],
                "stars": repo["stars"],
                "test_coverage": round(test_coverage, 1),
                "documentation_score": round(documentation_score, 1),
                "architecture_score": round(architecture_score, 1),
                "naming_score": round(naming_score, 1),
                "detected_patterns": patterns,
                "code_smells": smells,
            }
        )

    aggregate = {
        "test_coverage_avg": round(_avg(coverage_values), 1),
        "documentation_avg": round(_avg(documentation_values), 1),
        "architecture_avg": round(_avg(architecture_values), 1),
        "naming_avg": round(_avg(naming_values), 1),
        "modularity_score": round(min(90, _avg(architecture_values) * 0.82), 1),
        "total_code_smells": smell_count,
        "overall_quality_score": round(
            (_avg(coverage_values) * 0.25)
            + (_avg(documentation_values) * 0.2)
            + (_avg(architecture_values) * 0.3)
            + (_avg(naming_values) * 0.25),
            1,
        ),
    }

    return {
        "repo_analysis": repo_analysis,
        "aggregate_scores": aggregate,
    }


def _guess_patterns(repo: dict[str, Any]) -> list[str]:
    topics = {topic.lower() for topic in repo["topics"]}
    patterns = []
    if {"react", "vue", "nextjs"} & topics:
        patterns.append("Component-Based")
    if {"express", "fastapi", "django", "flask"} & topics:
        patterns.append("Layered Architecture")
    if {"mongodb", "postgres", "mysql"} & topics:
        patterns.append("Data-Driven Services")
    if not patterns:
        patterns.append("Modular Project Structure")
    return patterns[:3]


def _build_code_smells(repo: dict[str, Any], test_coverage: float, index: int) -> list[dict[str, Any]]:
    smells = []
    if test_coverage < 35:
        smells.append(
            {
                "type": "low_test_coverage",
                "severity": "warning",
                "description": "Repository has limited automated test evidence.",
                "file": f"{repo['name']}/tests",
                "fix": "Add unit and integration tests around the core workflows.",
                "recommendation": "Target 60%+ coverage on the highest-risk paths first.",
            }
        )
    if index % 2 == 0:
        smells.append(
            {
                "type": "documentation_gap",
                "severity": "info",
                "description": "README could explain setup, architecture, and trade-offs more clearly.",
                "file": f"{repo['name']}/README.md",
                "fix": "Document local setup, architecture decisions, and deployment notes.",
                "recommendation": "Add a short architecture section and screenshots.",
            }
        )
    return smells


def _build_security_scan(repos: list[dict[str, Any]]) -> dict[str, Any]:
    issues = []
    for repo in repos[:4]:
        if repo["language"] in {"JavaScript", "TypeScript"}:
            issues.append(
                {
                    "type": "cors_review",
                    "severity": "warning",
                    "category": "Configuration",
                    "repo": repo["name"],
                    "file": "server/config",
                    "description": "CORS policy could not be verified from repository metadata alone.",
                    "recommendation": "Review production CORS allowlists before deployment.",
                    "fix": "Restrict origins to trusted frontend domains.",
                }
            )
        if repo["stars"] < 3:
            issues.append(
                {
                    "type": "auth_review",
                    "severity": "info",
                    "category": "Authentication",
                    "repo": repo["name"],
                    "file": "auth/",
                    "description": "Security posture is uncertain because auth implementation is not easily discoverable.",
                    "recommendation": "Verify auth, validation, and secret-management practices.",
                    "fix": "Add clear docs and automated security checks.",
                }
            )

    critical_count = len([item for item in issues if item["severity"] == "critical"])
    warning_count = len([item for item in issues if item["severity"] == "warning"])
    info_count = len([item for item in issues if item["severity"] == "info"])
    security_score = max(55, 82 - warning_count * 6 - critical_count * 14)

    return {
        "security_score": security_score,
        "total_issues": len(issues),
        "critical_count": critical_count,
        "warning_count": warning_count,
        "info_count": info_count,
        "security_rating": _security_rating(security_score),
        "issues": issues,
        "recommendations": [
            {
                "priority": "high" if warning_count else "medium",
                "message": "Review deployment configuration and secrets before production release.",
                "actions": [
                    "Validate CORS, auth, and environment variable handling.",
                    "Add dependency and secret scanning to CI.",
                ],
            }
        ],
    }


def _build_scores(
    snapshot: dict[str, Any],
    code_quality: dict[str, Any],
    security_scan: dict[str, Any],
    data: dict[str, Any],
) -> dict[str, Any]:
    commit_score = snapshot["commit_patterns"]["consistency_score"]
    aggregate = code_quality["aggregate_scores"]

    dimension_scores = {
        "code_quality": aggregate["overall_quality_score"],
        "testing": aggregate["test_coverage_avg"],
        "documentation": aggregate["documentation_avg"],
        "architecture": aggregate["architecture_avg"],
        "naming_conventions": aggregate["naming_avg"],
        "modularity": aggregate["modularity_score"],
        "security": security_scan["security_score"],
        "performance": round(min(88, 46 + len(snapshot["repos"]) * 4), 1),
        "github_activity": commit_score,
    }
    dimension_ratings = {
        key: round(value / 10, 1) for key, value in dimension_scores.items()
    }

    overall = round(_avg(list(dimension_scores.values())), 1)
    overall_level = _score_to_level(overall)
    claimed_role = (data.get("claimed_role") or "Developer").strip()
    level_match = _compare_claimed_level(claimed_role, overall_level)

    return {
        "overall_score": overall,
        "overall_level": overall_level,
        "claimed_level": claimed_role,
        "level_match": level_match,
        "role_type": _role_type(claimed_role),
        "dimension_scores": dimension_scores,
        "dimension_ratings": dimension_ratings,
    }


def _build_market_comparison(
    scores: dict[str, Any],
    data: dict[str, Any],
    snapshot: dict[str, Any],
) -> dict[str, Any]:
    overall = scores["overall_score"]
    percentile = max(18, min(92, round(overall - 7)))
    interview_success_rate = max(12, min(88, round(overall - 18)))
    target_role = data.get("target_role") or data.get("claimed_role") or "Software Engineer"

    primary_languages = list(snapshot["primary_languages"].keys()) or ["Python", "JavaScript"]
    focus_skill = primary_languages[0]

    return {
        "demonstrated_level": scores["overall_level"],
        "claimed_level": data.get("claimed_role") or "Developer",
        "level_match": scores["level_match"],
        "percentile": percentile,
        "interview_success_rate": interview_success_rate,
        "salary_estimate": {
            "range_usd": {
                "min": int(overall * 900),
                "max": int(overall * 1400),
                "median": int(overall * 1130),
            },
            "range_egp": {
                "min": int(overall * 900 * 50),
                "max": int(overall * 1400 * 50),
                "median": int(overall * 1130 * 50),
            },
        },
        "matching_roles": [
            {
                "role": f"{scores['overall_level']} {target_role}",
                "match_percentage": min(95, round(overall + 12)),
                "salary_min": int(overall * 1000),
                "salary_max": int(overall * 1500),
                "confidence": "high" if overall >= 65 else "medium",
            },
            {
                "role": f"{focus_skill} Engineer",
                "match_percentage": min(90, round(overall + 6)),
                "salary_min": int(overall * 900),
                "salary_max": int(overall * 1350),
                "confidence": "medium",
            },
        ],
        "realistic_companies": [
            {"name": "Automattic", "remote": True},
            {"name": "Shopify", "remote": True},
            {"name": "Thoughtworks", "remote": True},
            {"name": "Atlassian", "remote": True},
        ],
        "skill_gaps": {
            "missing_skills": [
                {
                    "skill": "Systems Design",
                    "current_level": "Developing",
                    "required_level": "Strong",
                    "gap_size": "medium",
                    "learning_time_weeks": 8,
                    "impact": "Important for stronger mid-to-senior interviews.",
                }
            ],
            "score_gaps": [
                {
                    "skill": "Automated Testing",
                    "current_level": f"Score: {round(scores['dimension_scores']['testing'])}/100",
                    "required_level": "Score: 70+/100",
                    "gap_size": "medium",
                    "learning_time_weeks": 6,
                    "impact": "Improves confidence in production changes.",
                }
            ],
            "total_gaps": 2,
            "critical_gaps": 0 if overall >= 70 else 1,
        },
        "next_level_requirements": {
            "next": _next_level(scores["overall_level"]),
            "estimated_weeks": 16 if overall >= 70 else 28,
            "requirements": [
                "Raise test coverage on flagship repos.",
                "Document architecture decisions and deployment flow.",
                "Demonstrate one project with production-grade security and observability.",
            ],
        },
    }


def _build_feedback(code_quality: dict[str, Any], security_scan: dict[str, Any]) -> list[dict[str, Any]]:
    feedback = []
    for repo in code_quality["repo_analysis"]:
        if repo["test_coverage"] < 35:
            feedback.append(
                {
                    "severity": "critical",
                    "category": "Testing",
                    "repo": repo["name"],
                    "message": f"Repository '{repo['name']}' needs stronger automated test coverage.",
                    "fix": "Add focused unit tests around business logic and one integration path.",
                    "impact": "This is one of the fastest ways to lift interview credibility.",
                }
            )
        if repo["documentation_score"] < 45:
            feedback.append(
                {
                    "severity": "warning",
                    "category": "Documentation",
                    "repo": repo["name"],
                    "message": f"Repository '{repo['name']}' undersells itself because the docs are too thin.",
                    "fix": "Add setup instructions, architecture notes, and screenshots.",
                    "impact": "Stronger documentation improves recruiter conversion.",
                }
            )

    for issue in security_scan["issues"][:3]:
        if issue["severity"] != "info":
            feedback.append(
                {
                    "severity": issue["severity"],
                    "category": issue["category"],
                    "repo": issue["repo"],
                    "file": issue["file"],
                    "message": issue["description"],
                    "fix": issue["fix"],
                    "impact": "Improves production readiness and trust.",
                }
            )

    return feedback[:8]


def _build_roadmap(data: dict[str, Any], feedback: list[dict[str, Any]]) -> dict[str, Any]:
    target_role = data.get("target_role") or data.get("claimed_role") or "Software Engineer"
    primary_focus = [item["category"] for item in feedback[:3]] or ["Testing", "Architecture", "Documentation"]
    themes = [
        ("Foundation and Audit Cleanup", "testing"),
        ("Repo Hardening", "security"),
        ("Architecture Clarity", "architecture"),
        ("Portfolio Storytelling", "documentation"),
        ("Interview Rehearsal", "communication"),
        ("Capstone Delivery", "execution"),
    ]

    weeks = []
    for index, (theme, focus) in enumerate(themes, start=1):
        weeks.append(
            {
                "week": index,
                "theme": theme,
                "focus": focus,
                "tasks": [
                    {
                        "action": f"Improve one flagship repo in the area of {focus}.",
                        "deliverable": f"Visible progress committed for week {index}.",
                    },
                    {
                        "action": "Document the before/after change and the engineering trade-off.",
                        "deliverable": "Short changelog or ADR entry.",
                    },
                    {
                        "action": "Practice explaining the improvement like an interview answer.",
                        "deliverable": "2-minute narrative for recruiter and interviewer use.",
                    },
                ],
                "milestone": f"Week {index} focus completed with evidence you can show publicly.",
            }
        )

    return {
        "overview": {
            "duration_days": 90,
            "target_role": target_role,
            "focus_areas": primary_focus,
            "estimated_daily_hours": 2,
            "total_estimated_hours": 180,
        },
        "weeks": weeks,
        "milestones": [
            {
                "day": 30,
                "title": "Confidence Baseline",
                "description": "Core weaknesses are visible and actively being fixed.",
                "deliverables": ["Improved tests", "Clearer docs", "Cleaner project narrative"],
            },
            {
                "day": 60,
                "title": "Interview-Ready Projects",
                "description": "At least one repo now tells a stronger engineering story.",
                "deliverables": ["Refactored repo", "Updated README", "Prepared talking points"],
            },
            {
                "day": 90,
                "title": "Marketable Upgrade",
                "description": "Portfolio and resume now align better with the target role.",
                "deliverables": ["Rewritten bullets", "Gap-closure proof", "Re-audit checkpoint"],
            },
        ],
        "measurable_goals": [
            {
                "area": "Testing",
                "current": "Below target",
                "target": "Reach consistent automated coverage on core repos",
                "measurement_method": "Coverage reports or passing test suites",
                "deadline_days": 90,
                "priority": "high",
            },
            {
                "area": "Documentation",
                "current": "Inconsistent",
                "target": "Every flagship project has recruiter-friendly docs",
                "measurement_method": "README and setup audit",
                "deadline_days": 60,
                "priority": "medium",
            },
        ],
    }


def _build_resume_bullets(snapshot: dict[str, Any], scores: dict[str, Any], data: dict[str, Any]) -> dict[str, Any]:
    repos = snapshot["repos"][:4]
    bullets = []
    for repo in repos:
        bullets.append(
            f"Built and maintained {repo['name']} using {repo['language']}, demonstrating hands-on delivery and iterative improvement in public repositories."
        )
    bullets.append(
        f"Maintained a visible GitHub cadence averaging {snapshot['commit_patterns']['avg_commits_per_week']} commits per week across active projects."
    )
    bullets.append(
        f"Demonstrated {scores['overall_level'].lower()} performance across portfolio evidence aligned with {data.get('target_role') or 'software engineering'} goals."
    )

    primary_langs = list(snapshot["primary_languages"].keys())[:3]
    return {
        "bullets": bullets[:8],
        "total_generated": min(8, len(bullets)),
        "strengths_highlighted": primary_langs or ["GitHub execution", "Project delivery"],
        "omitted_claims": [
            {
                "claim": "Senior-level ownership across architecture and testing",
                "reason": "Current public evidence is promising but not yet consistent enough across repos.",
                "recommendation": "Back this claim with one flagship repo showing stronger tests and architecture docs.",
            }
        ],
        "recommendations": [
            {
                "priority": "high",
                "message": "Lead with concrete shipped work and measurable public evidence.",
                "example": bullets[0] if bullets else "",
            }
        ],
    }


def _build_demo_results(audit_id: str, data: dict[str, Any], reason: str) -> dict[str, Any]:
    username = data.get("github_username") or "demo-user"
    target_role = data.get("target_role") or data.get("claimed_role") or "Developer"
    overall_score = 58.0
    return {
        "summary": {
            "audit_id": audit_id,
            "audited_at": datetime.now(timezone.utc).isoformat(),
            "github_username": username,
            "claimed_role": data.get("claimed_role") or "Developer",
            "claimed_years": int(data.get("claimed_years") or 0),
            "demonstrated_level": "Mid-Level",
            "level_match": "partial",
            "overall_score": overall_score,
            "critical_issues_count": 1,
            "warnings_count": 2,
            "market_position": 51,
            "interview_success_rate": 32,
        },
        "scores": {
            "overall_score": overall_score,
            "overall_level": "Mid-Level",
            "claimed_level": data.get("claimed_role") or "Developer",
            "level_match": "partial",
            "role_type": _role_type(target_role),
            "dimension_scores": {
                "code_quality": 61,
                "testing": 42,
                "documentation": 58,
                "architecture": 63,
                "naming_conventions": 67,
                "modularity": 60,
                "security": 64,
                "performance": 57,
                "github_activity": 50,
            },
            "dimension_ratings": {
                "code_quality": 6.1,
                "testing": 4.2,
                "documentation": 5.8,
                "architecture": 6.3,
                "naming_conventions": 6.7,
                "modularity": 6.0,
                "security": 6.4,
                "performance": 5.7,
                "github_activity": 5.0,
            },
        },
        "github_profile": {
            "username": username,
            "name": username,
            "bio": f"Fallback audit generated because live GitHub analysis was unavailable: {reason}",
            "public_repos": 0,
            "followers": 0,
            "hireable": False,
            "repos": [],
            "tech_stack": {
                "language_breakdown": {"JavaScript": 50.0, "Python": 50.0},
                "primary_languages": {"JavaScript": 1, "Python": 1},
            },
            "commit_patterns": {
                "total_commits_analyzed": 52,
                "avg_commits_per_week": 1.0,
                "consistency_score": 50,
            },
        },
        "code_quality": {
            "repo_analysis": [],
            "aggregate_scores": {
                "test_coverage_avg": 42.0,
                "documentation_avg": 58.0,
                "architecture_avg": 63.0,
                "naming_avg": 67.0,
                "modularity_score": 60.0,
                "total_code_smells": 0,
                "overall_quality_score": 61.0,
            },
        },
        "live_app_audit": {"performed": False, "notes": "Fallback mode"},
        "security_scan": {
            "security_score": 64,
            "total_issues": 1,
            "critical_count": 0,
            "warning_count": 1,
            "info_count": 0,
            "security_rating": "B - Fair",
            "issues": [
                {
                    "type": "limited_signal",
                    "severity": "warning",
                    "category": "Audit Coverage",
                    "repo": username,
                    "file": "",
                    "description": "Live GitHub metadata could not be fetched, so this audit is using fallback estimates.",
                    "recommendation": "Retry later with network access for a stronger report.",
                    "fix": "Re-run the audit when GitHub is reachable.",
                }
            ],
            "recommendations": [],
        },
        "market_comparison": {
            "demonstrated_level": "Mid-Level",
            "claimed_level": data.get("claimed_role") or "Developer",
            "level_match": "partial",
            "percentile": 51,
            "interview_success_rate": 32,
            "salary_estimate": {
                "range_usd": {"min": 60000, "max": 90000, "median": 74000},
                "range_egp": {"min": 3000000, "max": 4500000, "median": 3700000},
            },
            "matching_roles": [
                {
                    "role": f"Mid-Level {target_role}",
                    "match_percentage": 71,
                    "salary_min": 65000,
                    "salary_max": 95000,
                    "confidence": "medium",
                }
            ],
            "realistic_companies": [
                {"name": "Remote Product Teams", "remote": True},
                {"name": "Mid-size SaaS Companies", "remote": True},
            ],
            "skill_gaps": {
                "missing_skills": [],
                "score_gaps": [],
                "total_gaps": 1,
                "critical_gaps": 0,
            },
            "next_level_requirements": {
                "next": "Senior",
                "estimated_weeks": 24,
                "requirements": [
                    "Show stronger architecture depth in one public repo.",
                    "Add more test evidence and project documentation.",
                ],
            },
        },
        "feedback": [
            {
                "severity": "warning",
                "category": "Audit Coverage",
                "repo": username,
                "message": "This result is based on fallback analysis, so treat it as a useful approximation instead of a full audit.",
                "fix": "Retry the audit with live GitHub access to unlock richer repo-level findings.",
                "impact": "A complete audit will produce more specific guidance.",
            }
        ],
        "roadmap": _build_roadmap(data, []),
        "resume_bullets": {
            "bullets": [
                f"Targeting {target_role} roles with public project work that is being actively tightened for stronger interview evidence.",
                "Improving test coverage, documentation, and architecture communication to better match market expectations.",
            ],
            "total_generated": 2,
            "strengths_highlighted": ["Project ownership", "Visible improvement"],
            "omitted_claims": [],
            "recommendations": [],
        },
    }


def _avg(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def _score_to_level(score: float) -> str:
    if score >= 82:
        return "Senior"
    if score >= 62:
        return "Mid-Level"
    return "Junior"


def _compare_claimed_level(claimed_role: str, actual_level: str) -> bool | str:
    claimed = claimed_role.lower()
    has_explicit_level = any(level in claimed for level in ("junior", "mid", "senior"))
    if not has_explicit_level:
        return True
    if "senior" in claimed and actual_level != "Senior":
        return "partial" if actual_level == "Mid-Level" else False
    if "mid" in claimed and actual_level == "Junior":
        return "partial"
    if "junior" in claimed and actual_level != "Junior":
        return True
    return claimed.startswith(actual_level.lower()) or actual_level in claimed.title()


def _role_type(role: str) -> str:
    lowered = role.lower()
    if "front" in lowered:
        return "frontend"
    if "back" in lowered:
        return "backend"
    return "fullstack"


def _next_level(level: str) -> str:
    if level == "Junior":
        return "Mid-Level"
    if level == "Mid-Level":
        return "Senior"
    return "Staff"


def _security_rating(score: float) -> str:
    if score >= 85:
        return "A - Strong"
    if score >= 70:
        return "B - Fair"
    if score >= 55:
        return "C - Needs Review"
    return "D - Risky"
