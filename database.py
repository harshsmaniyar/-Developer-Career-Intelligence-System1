"""
database.py — SQLAlchemy engine + session factory
"""

from sqlalchemy import create_engine
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker

# SQLite database stored in the project root (perfect for hackathon demos)
SQLALCHEMY_DATABASE_URL = "sqlite:///./anti_resume.db"

engine = create_engine(
    SQLALCHEMY_DATABASE_URL,
    connect_args={"check_same_thread": False},  # Required for SQLite + FastAPI
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


# ── Dependency injected into every route that needs DB access ──────────────────
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
