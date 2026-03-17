from sqlalchemy import Column, String, Integer, DateTime, ForeignKey, Boolean, Text, ARRAY
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
import uuid
from app.database import Base

def gen_uuid():
    return str(uuid.uuid4())

class User(Base):
    __tablename__ = "users"

    id = Column(String, primary_key=True, default=gen_uuid)
    email = Column(String, unique=True, nullable=False, index=True)
    name = Column(String, nullable=False)
    avatar = Column(String, nullable=True)
    provider = Column(String, nullable=False)  # google | github
    provider_id = Column(String, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    assets = relationship("Asset", back_populates="author")
    stars = relationship("Star", back_populates="user")
    installs = relationship("Install", back_populates="user")


class Asset(Base):
    __tablename__ = "assets"

    id = Column(String, primary_key=True, default=gen_uuid)
    slug = Column(String, unique=True, nullable=False, index=True)
    display_name = Column(String, nullable=False)
    description = Column(Text, nullable=True)
    version = Column(String, default="1.0.0")
    author_id = Column(String, ForeignKey("users.id"), nullable=False)
    file_path = Column(String, nullable=True)
    downloads = Column(Integer, default=0)
    stars_count = Column(Integer, default=0)
    tags = Column(JSON, default=[])
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    author = relationship("User", back_populates="assets")
    stars = relationship("Star", back_populates="asset")
    installs = relationship("Install", back_populates="asset")


class Star(Base):
    __tablename__ = "stars"

    id = Column(String, primary_key=True, default=gen_uuid)
    user_id = Column(String, ForeignKey("users.id"), nullable=False)
    asset_id = Column(String, ForeignKey("assets.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    user = relationship("User", back_populates="stars")
    asset = relationship("Asset", back_populates="stars")


class Install(Base):
    __tablename__ = "installs"

    id = Column(String, primary_key=True, default=gen_uuid)
    user_id = Column(String, ForeignKey("users.id"), nullable=True)
    asset_id = Column(String, ForeignKey("assets.id"), nullable=False)
    installed_at = Column(DateTime(timezone=True), server_default=func.now())

    user = relationship("User", back_populates="installs")
    asset = relationship("Asset", back_populates="installs")
talls")
