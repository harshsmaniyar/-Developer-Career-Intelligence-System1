"""
models.py — SQLAlchemy ORM models
Defines three tables: users, assessments, roadmaps
"""

import json
from sqlalchemy import Column, Integer, String, Float, Enum, Text, ForeignKey
from sqlalchemy.orm import relationship
from database import Base


class User(Base):
    __tablename__ = "users"

    id              = Column(Integer, primary_key=True, index=True)
    name            = Column(String,  nullable=False)
    email           = Column(String,  unique=True, index=True, nullable=False)
    hashed_password = Column(String,  nullable=False)
    github_username = Column(String,  nullable=True)
    target_role     = Column(String,  nullable=True)          # e.g. "Backend Engineer"
    subscription    = Column(
        Enum("free", "paid", name="subscription_enum"),
        default="free",
        nullable=False,
    )

    assessment = relationship("Assessment", back_populates="user", uselist=False)
    roadmap    = relationship("Roadmap",    back_populates="user", uselist=False)


class Assessment(Base):
    __tablename__ = "assessments"

    id                 = Column(Integer, primary_key=True, index=True)
    user_id            = Column(Integer, ForeignKey("users.id"), unique=True, nullable=False)

    # Round 1 — MCQ scores (0–100)
    github_score       = Column(Float,  default=0.0)
    round1_score       = Column(Float,  default=0.0)

    # Round 2 — adversarial interview (qualitative, stored as text summary)
    round2_feedback    = Column(Text,   default="")
    round2_score       = Column(Float,  default=0.0)

    # Round 3 — system design evaluation
    round3_score       = Column(Float,  default=0.0)
    round3_feedback    = Column(Text,   default="")

    # Aggregate output
    final_role_verdict = Column(String, default="Unverified")   # e.g. "Junior Backend Dev"
    top_languages      = Column(Text,   default="[]")           # JSON-encoded list

    user = relationship("User", back_populates="assessment")

    # Helper to decode the stored JSON languages list
    @property
    def top_languages_list(self):
        return json.loads(self.top_languages or "[]")


class Roadmap(Base):
    __tablename__ = "roadmaps"

    id           = Column(Integer, primary_key=True, index=True)
    user_id      = Column(Integer, ForeignKey("users.id"), unique=True, nullable=False)
    roadmap_json = Column(Text, default="{}")  # Full 90-day plan as JSON string

    user = relationship("User", back_populates="roadmap")

    @property
    def roadmap_data(self):
        return json.loads(self.roadmap_json or "{}")
