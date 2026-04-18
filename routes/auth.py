"""
routes/auth.py — POST /register and POST /login
"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from database import get_db
from auth_utils import hash_password, verify_password, create_access_token
import models
import schemas

router = APIRouter()


@router.post("/register", response_model=schemas.TokenResponse, status_code=201)
def register(body: schemas.RegisterRequest, db: Session = Depends(get_db)):
    """
    Create a new user account.
    - Duplicate emails return 409.
    - Password is bcrypt-hashed before storage.
    - Returns a JWT immediately so the frontend can log the user in right away.
    """
    if db.query(models.User).filter(models.User.email == body.email).first():
        raise HTTPException(status_code=409, detail="Email already registered")

    user = models.User(
        name=body.name,
        email=body.email,
        hashed_password=hash_password(body.password),
        github_username=body.github_username,
        target_role=body.target_role,
        subscription="free",
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    # Seed an empty Assessment row so downstream routes always find one
    assessment = models.Assessment(user_id=user.id)
    db.add(assessment)
    db.commit()

    token = create_access_token(user.id, user.email)
    return schemas.TokenResponse(
        access_token=token,
        user_id=user.id,
        name=user.name,
        subscription=user.subscription,
    )


@router.post("/login", response_model=schemas.TokenResponse)
def login(body: schemas.LoginRequest, db: Session = Depends(get_db)):
    """
    Authenticate with email + password and receive a JWT bearer token.
    """
    user = db.query(models.User).filter(models.User.email == body.email).first()
    if not user or not verify_password(body.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    token = create_access_token(user.id, user.email)
    return schemas.TokenResponse(
        access_token=token,
        user_id=user.id,
        name=user.name,
        subscription=user.subscription,
    )
