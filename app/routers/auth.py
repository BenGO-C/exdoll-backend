from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from google.oauth2 import id_token
from google.auth.transport import requests as google_requests
import httpx
from app.database import get_db
from app.config import settings
from app.auth import create_access_token, require_user
from app import models, schemas

router = APIRouter(prefix="/auth", tags=["auth"])


def get_or_create_user(db: Session, email: str, name: str, avatar: str, provider: str, provider_id: str) -> models.User:
    user = db.query(models.User).filter(models.User.email == email).first()
    if not user:
        user = models.User(
            email=email,
            name=name,
            avatar=avatar,
            provider=provider,
            provider_id=provider_id,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
    else:
        user.name = name
        user.avatar = avatar
        db.commit()
        db.refresh(user)
    return user


@router.post("/google", response_model=schemas.TokenResponse)
async def google_login(body: schemas.GoogleAuthRequest, db: Session = Depends(get_db)):
    try:
        idinfo = id_token.verify_oauth2_token(
            body.token,
            google_requests.Request(),
            settings.GOOGLE_CLIENT_ID
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=f"Invalid Google token: {e}")

    user = get_or_create_user(
        db,
        email=idinfo["email"],
        name=idinfo.get("name", idinfo["email"]),
        avatar=idinfo.get("picture"),
        provider="google",
        provider_id=idinfo["sub"],
    )
    token = create_access_token({"sub": user.id})
    return {"access_token": token, "token_type": "bearer", "user": user}


@router.post("/github", response_model=schemas.TokenResponse)
async def github_login(body: schemas.GithubAuthRequest, db: Session = Depends(get_db)):
    async with httpx.AsyncClient() as client:
        # Exchange code for access token
        token_resp = await client.post(
            "https://github.com/login/oauth/access_token",
            json={
                "client_id": settings.GITHUB_CLIENT_ID,
                "client_secret": settings.GITHUB_CLIENT_SECRET,
                "code": body.code,
            },
            headers={"Accept": "application/json"},
        )
        token_data = token_resp.json()
        gh_token = token_data.get("access_token")
        if not gh_token:
            raise HTTPException(status_code=400, detail="GitHub OAuth failed")

        # Get user info
        user_resp = await client.get(
            "https://api.github.com/user",
            headers={"Authorization": f"Bearer {gh_token}", "Accept": "application/json"},
        )
        gh_user = user_resp.json()

        # Get email if not public
        email = gh_user.get("email")
        if not email:
            emails_resp = await client.get(
                "https://api.github.com/user/emails",
                headers={"Authorization": f"Bearer {gh_token}"},
            )
            emails = emails_resp.json()
            primary = next((e for e in emails if e.get("primary")), None)
            email = primary["email"] if primary else f"{gh_user['login']}@github.com"

    user = get_or_create_user(
        db,
        email=email,
        name=gh_user.get("name") or gh_user["login"],
        avatar=gh_user.get("avatar_url"),
        provider="github",
        provider_id=str(gh_user["id"]),
    )
    token = create_access_token({"sub": user.id})
    return {"access_token": token, "token_type": "bearer", "user": user}


@router.get("/me", response_model=schemas.UserOut)
async def get_me(user: models.User = Depends(require_user)):
    return user
