"""Друзі: секретний код, запити, список. Додати друга можна лише за його кодом (не за іменем).
Код бачить тільки власник у розділі «Друзі»; його можна замінити (старий одразу перестає працювати)."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import or_, and_
from sqlalchemy.orm import Session

from .. import auth, models, schemas
from ..database import get_db
from ..friend_codes import normalize_code, new_unique_code
from ..models import now_ms
from ..ratelimit import UserRateLimiter

router = APIRouter(prefix="/friends", tags=["friends"])

add_limiter = UserRateLimiter(20, 3600, "Забагато спроб додати друга, спробуйте пізніше")
regen_limiter = UserRateLimiter(5, 86400, "Код можна міняти не частіше кількох разів на добу")

MAX_FRIENDS = 500


def pair_filter(a_id: int, b_id: int):
    return or_(
        and_(models.Friendship.requester_id == a_id, models.Friendship.addressee_id == b_id),
        and_(models.Friendship.requester_id == b_id, models.Friendship.addressee_id == a_id),
    )


def find_friendship(db: Session, a_id: int, b_id: int) -> Optional[models.Friendship]:
    return db.query(models.Friendship).filter(pair_filter(a_id, b_id)).first()


def are_friends(db: Session, a_id: int, b_id: int) -> bool:
    f = find_friendship(db, a_id, b_id)
    return bool(f and f.status == "accepted")


def user_by_name(db: Session, name: str) -> Optional[models.User]:
    return db.query(models.User).filter(models.User.name_key == (name or "").strip().casefold()).first()


@router.get("/code", response_model=schemas.FriendCodeOut)
def my_code(user: models.User = Depends(auth.get_current_user), db: Session = Depends(get_db)):
    if not user.friend_code:
        user.friend_code = new_unique_code(db)
        db.commit()
    return schemas.FriendCodeOut(code=user.friend_code)


@router.post("/code/regenerate", response_model=schemas.FriendCodeOut, dependencies=[Depends(regen_limiter)])
def regenerate_code(user: models.User = Depends(auth.get_current_user), db: Session = Depends(get_db)):
    user.friend_code = new_unique_code(db)
    db.commit()
    return schemas.FriendCodeOut(code=user.friend_code)


@router.get("", response_model=schemas.FriendsOverview)
def overview(user: models.User = Depends(auth.get_current_user), db: Session = Depends(get_db)):
    rows = db.query(models.Friendship).filter(
        or_(models.Friendship.requester_id == user.id, models.Friendship.addressee_id == user.id)).all()
    friends, incoming, outgoing = [], [], []
    for f in rows:
        other = f.addressee if f.requester_id == user.id else f.requester
        if f.status == "accepted":
            friends.append(schemas.FriendOut(name=other.name, since=f.responded_at or f.created_at or 0))
        elif f.addressee_id == user.id:
            incoming.append(schemas.FriendRequestOut(id=f.id, name=other.name, created_at=f.created_at or 0))
        else:
            outgoing.append(schemas.FriendRequestOut(id=f.id, name=other.name, created_at=f.created_at or 0))
    friends.sort(key=lambda x: x.name.casefold())
    incoming.sort(key=lambda x: -x.created_at)
    outgoing.sort(key=lambda x: -x.created_at)
    return schemas.FriendsOverview(friends=friends, incoming=incoming, outgoing=outgoing)


@router.post("/request", status_code=201, dependencies=[Depends(add_limiter)])
def send_request(data: schemas.FriendRequestIn, response: Response,
                 user: models.User = Depends(auth.get_current_user), db: Session = Depends(get_db)):
    code = normalize_code(data.code)
    target = db.query(models.User).filter(models.User.friend_code == code).first() if code else None
    if not target:   # однакова відповідь і для кривого коду, і для неіснуючого: підказок для підбору немає
        raise HTTPException(status_code=404, detail="Користувача з таким кодом не знайдено")
    if target.id == user.id:
        raise HTTPException(status_code=400, detail="Це ваш власний код")
    from .blocks import is_blocked_either_way      # блокування в будь-який бік: відповідь така сама, як при невірному коді
    if is_blocked_either_way(db, user.id, target.id):
        raise HTTPException(status_code=404, detail="Користувача з таким кодом не знайдено")

    existing = find_friendship(db, user.id, target.id)
    if existing:
        if existing.status == "accepted":
            raise HTTPException(status_code=409, detail="Ви вже друзі")
        if existing.requester_id == user.id:
            raise HTTPException(status_code=409, detail="Запит цій людині вже надіслано")
        existing.status = "accepted"          # зустрічний запит: людина вже надсилала запит нам, тож підтверджуємо
        existing.responded_at = now_ms()
        db.commit()
        response.status_code = 200
        return {"status": "accepted", "name": target.name}

    total = db.query(models.Friendship).filter(models.Friendship.status == "accepted",
                                               or_(models.Friendship.requester_id == user.id,
                                                   models.Friendship.addressee_id == user.id)).count()
    if total >= MAX_FRIENDS:
        raise HTTPException(status_code=409, detail=f"Можна мати не більше {MAX_FRIENDS} друзів")
    db.add(models.Friendship(requester_id=user.id, addressee_id=target.id, status="pending"))
    db.commit()
    return {"status": "pending", "name": target.name}


@router.post("/{request_id}/accept")
def accept(request_id: int, user: models.User = Depends(auth.get_current_user), db: Session = Depends(get_db)):
    f = db.query(models.Friendship).filter(models.Friendship.id == request_id).first()
    if not f or f.addressee_id != user.id or f.status != "pending":
        raise HTTPException(status_code=404, detail="Запит не знайдено")
    f.status = "accepted"
    f.responded_at = now_ms()
    db.commit()
    return {"status": "accepted", "name": f.requester.name}


@router.delete("/{name}", status_code=204)
def remove(name: str, user: models.User = Depends(auth.get_current_user), db: Session = Depends(get_db)):
    """Одна дія для трьох випадків: видалити друга, скасувати свій запит, відхилити чужий."""
    other = user_by_name(db, name)
    if other:
        f = find_friendship(db, user.id, other.id)
        if f:
            db.delete(f)
            db.commit()
    return Response(status_code=204)
