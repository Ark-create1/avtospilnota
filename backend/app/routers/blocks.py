"""Блокування користувачів: дружба розривається, нових запитів у друзі немає, його повідомлень у чатах не видно."""
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import or_
from sqlalchemy.orm import Session

from .. import auth, models
from ..database import get_db
from ..ratelimit import UserRateLimiter
from .friends import user_by_name

router = APIRouter(prefix="/blocks", tags=["blocks"])

MAX_BLOCKS = 200
block_limiter = UserRateLimiter(60, 3600, "Забагато змін у списку блокувань, спробуйте пізніше")


def blocked_ids(db: Session, user_id: int) -> List[int]:
    """Кого заблокував цей користувач."""
    return [i for (i,) in db.query(models.UserBlock.blocked_id).filter(models.UserBlock.blocker_id == user_id)]


def is_blocked_either_way(db: Session, a_id: int, b_id: int) -> bool:
    return db.query(models.UserBlock.id).filter(or_(
        (models.UserBlock.blocker_id == a_id) & (models.UserBlock.blocked_id == b_id),
        (models.UserBlock.blocker_id == b_id) & (models.UserBlock.blocked_id == a_id))).first() is not None


@router.get("", response_model=List[str])
def my_blocks(me: models.User = Depends(auth.get_current_user), db: Session = Depends(get_db)):
    rows = (db.query(models.User.name).join(models.UserBlock, models.UserBlock.blocked_id == models.User.id)
            .filter(models.UserBlock.blocker_id == me.id).order_by(models.UserBlock.id.desc()).all())
    return [n for (n,) in rows]


@router.put("/{name}", status_code=204, dependencies=[Depends(block_limiter)])
def block(name: str, me: models.User = Depends(auth.get_current_user), db: Session = Depends(get_db)):
    target = user_by_name(db, name)
    if not target:
        raise HTTPException(status_code=404, detail="Користувача не знайдено")
    if target.id == me.id:
        raise HTTPException(status_code=400, detail="Себе заблокувати не можна")
    if db.query(models.UserBlock.id).filter_by(blocker_id=me.id, blocked_id=target.id).first():
        return Response(status_code=204)
    if len(blocked_ids(db, me.id)) >= MAX_BLOCKS:
        raise HTTPException(status_code=409, detail=f"Можна заблокувати не більше {MAX_BLOCKS} людей")
    db.add(models.UserBlock(blocker_id=me.id, blocked_id=target.id))
    # дружба (і запити в будь-який бік) розривається
    db.query(models.Friendship).filter(or_(
        (models.Friendship.requester_id == me.id) & (models.Friendship.addressee_id == target.id),
        (models.Friendship.requester_id == target.id) & (models.Friendship.addressee_id == me.id))
    ).delete(synchronize_session=False)
    # підписка заблокованого на мене/моя на нього теж не має сенсу
    db.query(models.AuthorFollow).filter(or_(
        (models.AuthorFollow.follower_id == me.id) & (models.AuthorFollow.author_id == target.id),
        (models.AuthorFollow.follower_id == target.id) & (models.AuthorFollow.author_id == me.id))
    ).delete(synchronize_session=False)
    db.commit()
    return Response(status_code=204)


@router.delete("/{name}", status_code=204, dependencies=[Depends(block_limiter)])
def unblock(name: str, me: models.User = Depends(auth.get_current_user), db: Session = Depends(get_db)):
    target = user_by_name(db, name)
    if target:
        db.query(models.UserBlock).filter_by(blocker_id=me.id, blocked_id=target.id).delete()
        db.commit()
    return Response(status_code=204)
