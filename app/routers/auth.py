from fastapi import APIRouter, HTTPException, Depends
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session
from google.oauth2 import id_token
from google.auth.transport import requests as grequests
import requests
import urllib.parse
import jwt
import logging
from datetime import datetime, timedelta

from app.config import settings
from app.database import get_db
from app.models.user import User
from app.schemas.auth import GoogleAuthRequest, GithubAuthRequest, AuthResponse

router = APIRouter()
logger = logging.getLogger(__name__)

GOOGLE_REDIRECT_URI = f"{settings.BACKEND_URL}/api/v1/auth/google/callback"


def create_access_token(user_id: int, email: str) -> str:
    payload = {
        "sub": str(user_id),
        "email": email,
        "exp": datetime.utcnow() + timedelta(days=7),
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm="HS256")


@router.get("/google")
def google_oauth_redirect():
    """Redirect to Google OAuth authorization page"""
    params = {
        "client_id": settings.GOOGLE_CLIENT_ID,
        "redirect_uri": GOOGLE_REDIRECT_URI,
        "response_type": "code",
        "scope": "openid email profile",
        "access_type": "offline",
        "prompt": "select_account",
    }
    url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode(params)
    return RedirectResponse(url)


@router.get("/google/callback")
def google_oauth_callback(code: str, db: Session = Depends(get_db)):
    """Handle Google OAuth callback with authorization code"""
    # Exchange code for tokens
    token_resp = requests.post(
        "https://oauth2.googleapis.com/token",
        data={
            "code": code,
            "client_id": settings.GOOGLE_CLIENT_ID,
            "client_secret": settings.GOOGLE_CLIENT_SECRET,
            "redirect_uri": GOOGLE_REDIRECT_URI,
            "grant_type": "authorization_code",
        },
    )
    if token_resp.status_code != 200:
        logger.error(f"Token exchange failed: {token_resp.text}")
        raise HTTPException(status_code=400, detail="Failed to exchange code for token")

    token_data = token_resp.json()
    id_token_str = token_data.get("id_token")

    # Verify id_token
    try:
        idinfo = id_token.verify_oauth2_token(
            id_token_str, grequests.Request(), settings.GOOGLE_CLIENT_ID
        )
    except Exception as e:
        logger.error(f"Token verification failed: {e}")
        raise HTTPException(status_code=400, detail="Invalid Google token")

    google_id = idinfo["sub"]
    email = idinfo["email"]
    name = idinfo.get("name", email)
    avatar = idinfo.get("picture", "")

    # Find or create user
    user = db.query(User).filter(User.google_id == google_id).first()
    if not user:
        user = db.query(User).filter(User.email == email).first()
    if not user:
        user = User(
            email=email,
            name=name,
            avatar=avatar,
            google_id=google_id,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
    else:
        user.name = name
        user.avatar = avatar
        if not user.google_id:
            user.google_id = google_id
        db.commit()

    access_token = create_access_token(user.id, user.email)

    # Redirect to frontend with token
    frontend_url = settings.FRONTEND_URL
    redirect_url = f"{frontend_url}/auth/callback?token={access_token}&name={urllib.parse.quote(name)}&email={urllib.parse.quote(email)}&avatar={urllib.parse.quote(avatar)}"
    return RedirectResponse(redirect_url)


@router.post("/google", response_model=AuthResponse)
async def google_auth(request: GoogleAuthRequest, db: Session = Depends(get_db)):
    """Verify Google ID token (for GSI popup flow)"""
    try:
        idinfo = id_token.verify_oauth2_token(
            request.token, grequests.Request(), settings.GOOGLE_CLIENT_ID
        )
    except Exception as e:
        logger.error(f"Token verification failed: {e}")
        raise HTTPException(status_code=401, detail="Invalid Google token")

    google_id = idinfo["sub"]
    email = idinfo["email"]
    name = idinfo.get("name", email)
    avatar = idinfo.get("picture", "")

    user = db.query(User).filter(User.google_id == google_id).first()
    if not user:
        user = db.query(User).filter(User.email == email).first()
    if not user:
        user = User(
            email=email,
            name=name,
            avatar=avatar,
            google_id=google_id,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
    else:
        user.name = name
        user.avatar = avatar
        if not user.google_id:
            user.google_id = google_id
        db.commit()

    access_token = create_access_token(user.id, user.email)

    return AuthResponse(
        access_token=access_token,
        user={
            "id": str(user.id),
            "name": user.name,
            "email": user.email,
            "avatar": user.avatar or "",
        },
    )


@router.post("/github", response_model=AuthResponse)
async def github_auth(request: GithubAuthRequest, db: Session = Depends(get_db)):
    """Exchange GitHub OAuth code for access token"""
    token_resp = requests.post(
        "https://github.com/login/oauth/access_token",
        headers={"Accept": "application/json"},
        data={
            "client_id": settings.GITHUB_CLIENT_ID,
            "client_secret": settings.GITHUB_CLIENT_SECRET,
            "code": request.code,
        },
    )
    token_data = token_resp.json()
    github_token = token_data.get("access_token")
    if not github_token:
        raise HTTPException(status_code=400, detail="Failed to get GitHub token")

    user_resp = requests.get(
        "https://api.github.com/user",
        headers={"Authorization": f"Bearer {github_token}"},
    )
    github_user = user_resp.json()

    email_resp = requests.get(
        "https://api.github.com/user/emails",
        headers={"Authorization": f"Bearer {github_token}"},
    )
    emails = email_resp.json()
    primary_email = next(
        (e["email"] for e in emails if e.get("primary") and e.get("verified")),
        github_user.get("email", ""),
    )

    github_id = str(github_user["id"])
    name = github_user.get("name") or github_user.get("login", "")
    avatar = github_user.get("avatar_url", "")

    user = db.query(User).filter(User.github_id == github_id).first()
    if not user and primary_email:
        user = db.query(User).filter(User.email == primary_email).first()
    if not user:
        user = User(
            email=primary_email,
            name=name,
            avatar=avatar,
            github_id=github_id,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
    else:
        user.name = name
        user.avatar = avatar
        if not user.github_id:
            user.github_id = github_id
        db.commit()

    access_token = create_access_token(user.id, user.email)

    return AuthResponse(
        access_token=access_token,
        user={
            "id": str(user.id),
            "name": user.name,
            "email": user.email,
            "avatar": user.avatar or "",
        },
    )
