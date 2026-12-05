"""Підписки на авторів гаража. Стрічка «Підписки» показує публічні записи тих, на кого підписаний користувач."""
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import auth, models
from ..database import get_db
from ..ratelimit import UserRateLimiter
from .friends import user_by_name

router = APIRouter(prefix="/follows", tags=["follows"])

MAX_FOLLOWS = 300
follow_limiter = UserRateLimiter(60, 3600, "Забагато змін підписок, спробуйте пізніше")


@router.get("", response_model=List[str])
def my_follows(me: models.User = Depends(auth.get_current_user), db: Session = Depends(get_db)):
    rows = (db.query(models.User.name).join(models.AuthorFollow, models.AuthorFollow.author_id == models.User.id)
            .filter(models.AuthorFollow.follower_id == me.id).order_by(models.AuthorFollow.id.desc()).all())
    return [n for (n,) in rows]


@router.put("/{name}", status_code=204, dependencies=[Depends(follow_limiter)])
def follow(name: str, me: models.User = Depends(auth.get_current_user), db: Session = Depends(get_db)):
    author = user_by_name(db, name)
    if not author:
        raise HTTPException(status_code=404, detail="Користувача не знайдено")
    if author.id == me.id:
        raise HTTPException(status_code=400, detail="На себе підписуватися не потрібно")
    if db.query(models.AuthorFollow.id).filter_by(follower_id=me.id, author_id=author.id).first():
        return Response(status_code=204)
    count = db.query(func.count(models.AuthorFollow.id)).filter(models.AuthorFollow.follower_id == me.id).scalar() or 0
    if count >= MAX_FOLLOWS:
        raise HTTPException(status_code=409, detail=f"Можна стежити не більше ніж за {MAX_FOLLOWS} авторами")
    db.add(models.AuthorFollow(follower_id=me.id, author_id=author.id))
    db.commit()
    return Response(status_code=204)


@router.delete("/{name}", status_code=204, dependencies=[Depends(follow_limiter)])
def unfollow(name: str, me: models.User = Depends(auth.get_current_user), db: Session = Depends(get_db)):
    author = user_by_name(db, name)
    if author:
        db.query(models.AuthorFollow).filter_by(follower_id=me.id, author_id=author.id).delete()
        db.commit()
    return Response(status_code=204)
