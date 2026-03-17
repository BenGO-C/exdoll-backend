from pydantic import BaseModel, EmailStr
from typing import Optional, List
from datetime import datetime

# Auth
class GoogleAuthRequest(BaseModel):
    token: str

class GithubAuthRequest(BaseModel):
    code: str

class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: "UserOut"

# User
class UserOut(BaseModel):
    id: str
    email: str
    name: str
    avatar: Optional[str] = None
    provider: str
    created_at: datetime

    class Config:
        from_attributes = True

TokenResponse.model_rebuild()

# Asset
class AssetOut(BaseModel):
    id: str
    slug: str
    display_name: str
    description: Optional[str] = None
    version: str
    author: Optional[UserOut] = None
    downloads: int
    stars: int = 0
    tags: Optional[List[str]] = []
    created_at: datetime

    class Config:
        from_attributes = True

class AssetListResponse(BaseModel):
    data: dict
    total: int
    page: int
    page_size: int

class MessageResponse(BaseModel):
    message: str
    success: bool = True
