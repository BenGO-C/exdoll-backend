from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, Query
from sqlalchemy.orm import Session
from typing import Optional, List
import os, shutil, re
from app.database import get_db
from app.config import settings
from app.auth import get_current_user, require_user
from app import models, schemas

router = APIRouter(prefix="/assets", tags=["assets"])


def slugify(text: str) -> str:
    text = text.lower().strip()
    text = re.sub(r'[^\w\s-]', '', text)
    return re.sub(r'[-\s]+', '-', text)


@router.get("", response_model=dict)
async def list_assets(
    search: Optional[str] = None,
    tag: Optional[str] = None,
    author: Optional[str] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    q = db.query(models.Asset).filter(models.Asset.is_active == True)

    if search:
        q = q.filter(
            models.Asset.display_name.ilike(f"%{search}%") |
            models.Asset.description.ilike(f"%{search}%")
        )
    if tag:
        q = q.filter(models.Asset.tags.any(tag.lower()))
    if author:
        q = q.join(models.User).filter(models.User.name.ilike(f"%{author}%"))

    total = q.count()
    assets = q.order_by(models.Asset.created_at.desc()).offset((page - 1) * page_size).limit(page_size).all()

    return {
        "data": {"assets": [
            {
                "id": a.id,
                "slug": a.slug,
                "display_name": a.display_name,
                "description": a.description,
                "version": a.version,
                "author": a.author.name if a.author else None,
                "author_avatar": a.author.avatar if a.author else None,
                "downloads": a.downloads,
                "stars": a.stars_count,
                "tags": a.tags or [],
            } for a in assets
        ]},
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.get("/{slug}", response_model=dict)
async def get_asset(slug: str, db: Session = Depends(get_db)):
    asset = db.query(models.Asset).filter(
        models.Asset.slug == slug,
        models.Asset.is_active == True
    ).first()
    if not asset:
        raise HTTPException(status_code=404, detail="Asset not found")
    return {
        "id": asset.id,
        "slug": asset.slug,
        "display_name": asset.display_name,
        "description": asset.description,
        "version": asset.version,
        "author": asset.author.name if asset.author else None,
        "author_avatar": asset.author.avatar if asset.author else None,
        "downloads": asset.downloads,
        "stars": asset.stars_count,
        "tags": asset.tags or [],
        "created_at": asset.created_at.isoformat(),
    }


@router.post("", response_model=dict)
async def create_asset(
    display_name: str = Form(...),
    slug: Optional[str] = Form(None),
    description: Optional[str] = Form(None),
    version: str = Form("1.0.0"),
    tags: Optional[str] = Form(None),
    file: Optional[UploadFile] = File(None),
    db: Session = Depends(get_db),
    user: models.User = Depends(require_user),
):
    final_slug = slug or slugify(display_name)
    # Ensure unique slug
    existing = db.query(models.Asset).filter(models.Asset.slug == final_slug).first()
    if existing:
        final_slug = f"{final_slug}-{user.id[:6]}"

    file_path = None
    if file:
        max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
        os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
        dest = os.path.join(settings.UPLOAD_DIR, f"{final_slug}-{version}.zip")
        with open(dest, "wb") as f:
            content = await file.read(max_bytes + 1)
            if len(content) > max_bytes:
                raise HTTPException(status_code=413, detail=f"File too large (max {settings.MAX_UPLOAD_SIZE_MB}MB)")
            f.write(content)
        file_path = dest

    tag_list = [t.strip().lower() for t in (tags or "").split(",") if t.strip()]

    asset = models.Asset(
        slug=final_slug,
        display_name=display_name,
        description=description,
        version=version,
        author_id=user.id,
        file_path=file_path,
        tags=tag_list,
    )
    db.add(asset)
    db.commit()
    db.refresh(asset)
    return {"success": True, "slug": asset.slug, "id": asset.id}


@router.delete("/{slug}")
async def delete_asset(
    slug: str,
    db: Session = Depends(get_db),
    user: models.User = Depends(require_user),
):
    asset = db.query(models.Asset).filter(models.Asset.slug == slug).first()
    if not asset:
        raise HTTPException(status_code=404, detail="Not found")
    if asset.author_id != user.id:
        raise HTTPException(status_code=403, detail="Not your asset")
    asset.is_active = False
    db.commit()
    return {"success": True}


@router.post("/{slug}/install")
async def install_asset(
    slug: str,
    db: Session = Depends(get_db),
    user: Optional[models.User] = Depends(get_current_user),
):
    asset = db.query(models.Asset).filter(models.Asset.slug == slug, models.Asset.is_active == True).first()
    if not asset:
        raise HTTPException(status_code=404, detail="Not found")
    asset.downloads += 1
    install = models.Install(asset_id=asset.id, user_id=user.id if user else None)
    db.add(install)
    db.commit()
    return {"success": True, "downloads": asset.downloads}


@router.post("/{slug}/star")
async def star_asset(
    slug: str,
    db: Session = Depends(get_db),
    user: models.User = Depends(require_user),
):
    asset = db.query(models.Asset).filter(models.Asset.slug == slug, models.Asset.is_active == True).first()
    if not asset:
        raise HTTPException(status_code=404, detail="Not found")

    existing = db.query(models.Star).filter(
        models.Star.user_id == user.id,
        models.Star.asset_id == asset.id
    ).first()

    if existing:
        db.delete(existing)
        asset.stars_count = max(0, asset.stars_count - 1)
        db.commit()
        return {"success": True, "starred": False, "stars": asset.stars_count}
    else:
        star = models.Star(user_id=user.id, asset_id=asset.id)
        db.add(star)
        asset.stars_count += 1
        db.commit()
        return {"success": True, "starred": True, "stars": asset.stars_count}
