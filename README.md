# Anti-Resume Platform — Backend API

> AI-driven, 3-round developer assessment system built with FastAPI + SQLite + Anthropic Claude.

---

## Quick Start

```bash
# 1. Clone & enter the project
cd anti-resume-backend

# 2. Create a virtual environment
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Configure environment variables
cp .env.example .env
# Edit .env and add your ANTHROPIC_API_KEY and JWT_SECRET_KEY

# 5. Start the server
uvicorn main:app --reload --port 8000
```

The API will be live at **http://localhost:8000**
Interactive Swagger docs at **http://localhost:8000/docs**

---

## Project Structure

```
anti-resume-backend/
├── main.py              # FastAPI app + CORS + router registration
├── database.py          # SQLAlchemy engine + session factory
├── models.py            # ORM models: User, Assessment, Roadmap
├── schemas.py           # Pydantic request/response schemas
├── auth_utils.py        # JWT creation, verification, password hashing
├── ai_services.py       # All Anthropic API calls (MCQ, interview, roadmap)
├── routes/
│   ├── auth.py          # POST /register, POST /login
│   ├── github.py        # GET /api/github-audit/{username}
│   ├── rounds.py        # Round 1, 2, 3 endpoints
│   └── product.py       # Roadmap (paid), Brag Sheet, admin upgrade
├── requirements.txt
├── .env.example
└── README.md
```

---

## API Reference

### Auth & Onboarding

| Method | Endpoint       | Auth | Description                          |
|--------|----------------|------|--------------------------------------|
| POST   | `/register`    | No   | Create account, returns JWT          |
| POST   | `/login`       | No   | Email + password → JWT               |

All protected endpoints require: `Authorization: Bearer <token>`

### GitHub Audit

| Method | Endpoint                        | Auth | Description                              |
|--------|--------------------------------|------|------------------------------------------|
| GET    | `/api/github-audit/{username}` | Yes  | Fetch repos, tally languages, return top 3 |

### Assessment Rounds

| Method | Endpoint                         | Auth | Description                                   |
|--------|----------------------------------|------|-----------------------------------------------|
| GET    | `/api/round1/generate-questions` | Yes  | LLM generates 5 MCQs from GitHub languages    |
| POST   | `/api/round1/submit`             | Yes  | Score submitted MCQ answers                   |
| GET    | `/api/round2/start`              | Yes  | Get opening adversarial question              |
| POST   | `/api/round2/interview-response` | Yes  | Submit answer → critique + follow-up          |
| GET    | `/api/round3/prompt`             | Yes  | Get system design challenge                   |
| POST   | `/api/round3/evaluate`           | Yes  | Evaluate design → final verdict + scores      |

### Product (Paywall)

| Method | Endpoint                    | Auth        | Description                              |
|--------|-----------------------------|-------------|------------------------------------------|
| GET    | `/api/roadmap/generate`     | Paid only   | Generate/retrieve 90-day roadmap         |
| GET    | `/api/bragsheet/{user_id}`  | Yes         | Trading card data for the frontend       |
| POST   | `/api/admin/upgrade/{id}`   | Yes (demo)  | Flip user to paid (replace with Stripe)  |

---

## Typical Frontend Flow

```
1. POST /register  →  get JWT, store in localStorage
2. GET  /api/github-audit/{username}  →  display top 3 languages
3. GET  /api/round1/generate-questions  →  render MCQ quiz UI
4. POST /api/round1/submit  →  show score, unlock Round 2
5. GET  /api/round2/start  →  show adversarial question
6. POST /api/round2/interview-response  (loop 4-5 turns)
7. GET  /api/round3/prompt  →  render system design textarea
8. POST /api/round3/evaluate  →  show verdict
9. [Paywall shown for free users]
10. GET /api/roadmap/generate  →  render 90-day roadmap (paid)
11. GET /api/bragsheet/{user_id}  →  render trading card
```

---

## Freemium Model

- **Free** — Rounds 1–3 fully accessible. Results stored.
- **Paid** — Unlocks `/api/roadmap/generate` and the full brag sheet export.
- The `require_paid` FastAPI dependency returns HTTP `402 Payment Required` with an `upgrade_url` payload the frontend can use to redirect to a pricing page.

---

## Environment Variables

| Variable           | Required | Description                              |
|--------------------|----------|------------------------------------------|
| `ANTHROPIC_API_KEY`| Yes      | Your Anthropic API key                   |
| `JWT_SECRET_KEY`   | Yes      | Random secret for JWT signing            |
| `GITHUB_TOKEN`     | No       | Raises GH API rate limit from 60→5000/hr |

---

## Scaling Notes (Post-Hackathon)

- Swap SQLite → PostgreSQL by changing `SQLALCHEMY_DATABASE_URL`
- Add Redis for caching GitHub audit results (TTL: 1 hour)
- Move LLM calls to background tasks with Celery + Redis
- Add Stripe webhook endpoint to replace `/api/admin/upgrade`
- Tighten CORS `allow_origins` to your production frontend domain
