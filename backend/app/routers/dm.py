"""Особисті повідомлення. Писати можна лише друзям. Читання й надсилання йдуть через опитування, як і в кімнатах чату:
GET /dm/{name}?after_id=N повертає лише нові повідомлення.
Адміністрація не має доступу до листування (немає й модераторського видалення): це приватні розмови двох друзів."""
from typing import Dict, List

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, case, or_, and_
from sqlalchemy.orm import Session, joinedload

from .. import auth, models, schemas
from ..database import get_db
from ..models import now_ms
from .friends import are_friends, user_by_name

router = APIRouter(prefix="/dm", tags=["dm"])

MIN_GAP_MS = 1000
BURST_LIMIT = 8
BURST_WINDOW_MS = 10_000
DUP_WINDOW_MS = 30_000


def _out(m: models.DirectMessage) -> schemas.DirectMessageOut:
    return schemas.DirectMessageOut(id=m.id, sender=m.sender.name, recipient=m.recipient.name, text=m.text,
                                    timestamp=m.timestamp, read=m.read_at is not None)


def _friend_or_error(db: Session, me: models.User, name: str) -> models.User:
    other = user_by_name(db, name)
    if not other or other.id == me.id:
        raise HTTPException(status_code=404, detail="Користувача не знайдено")
    if not are_friends(db, me.id, other.id):
        raise HTTPException(status_code=403, detail="Писати можна лише друзям")
    return other


def _pair(me_id: int, other_id: int):
    return or_(
        and_(models.DirectMessage.sender_id == me_id, models.DirectMessage.recipient_id == other_id),
        and_(models.DirectMessage.sender_id == other_id, models.DirectMessage.recipient_id == me_id),
    )


def _friend_ids(db: Session, me: models.User) -> Dict[int, str]:
    rows = db.query(models.Friendship).filter(
        models.Friendship.status == "accepted",
        or_(models.Friendship.requester_id == me.id, models.Friendship.addressee_id == me.id)).all()
    out = {}
    for f in rows:
        other = f.addressee if f.requester_id == me.id else f.requester
        out[other.id] = other.name
    return out


@router.get("/threads", response_model=List[schemas.DirectThreadOut])
def threads(me: models.User = Depends(auth.get_current_user), db: Session = Depends(get_db)):
    """Розмови з поточними друзями, у яких є хоча б одне повідомлення; найновіші першими."""
    friends = _friend_ids(db, me)
    if not friends:
        return []
    last_by_other: Dict[int, int] = {}
    for other_id, last_id in db.query(models.DirectMessage.recipient_id, func.max(models.DirectMessage.id)) \
            .filter(models.DirectMessage.sender_id == me.id).group_by(models.DirectMessage.recipient_id):
        last_by_other[other_id] = max(last_by_other.get(other_id, 0), last_id)
    unread: Dict[int, int] = {}
    for other_id, last_id, n_unread in db.query(
            models.DirectMessage.sender_id, func.max(models.DirectMessage.id),
            func.sum(case((models.DirectMessage.read_at.is_(None), 1), else_=0))) \
            .filter(models.DirectMessage.recipient_id == me.id).group_by(models.DirectMessage.sender_id):
        last_by_other[other_id] = max(last_by_other.get(other_id, 0), last_id)
        unread[other_id] = int(n_unread or 0)
    ids = [last_by_other[o] for o in friends if o in last_by_other]
    msgs = {m.id: m for m in db.query(models.DirectMessage).filter(models.DirectMessage.id.in_(ids))} if ids else {}
    out = []
    for other_id, name in friends.items():
        mid = last_by_other.get(other_id)
        if not mid or mid not in msgs:
            continue
        m = msgs[mid]
        out.append(schemas.DirectThreadOut(friend=name, last_id=m.id, last_text=m.text[:120], last_ts=m.timestamp,
                                           unread=unread.get(other_id, 0)))
    out.sort(key=lambda t: -t.last_id)
    return out


@router.get("/unread")
def unread_total(me: models.User = Depends(auth.get_current_user), db: Session = Depends(get_db)):
    friends = _friend_ids(db, me)
    if not friends:
        return {"total": 0}
    n = db.query(func.count(models.DirectMessage.id)).filter(
        models.DirectMessage.recipient_id == me.id, models.DirectMessage.read_at.is_(None),
        models.DirectMessage.sender_id.in_(list(friends))).scalar() or 0
    return {"total": n}


@router.get("/{name}", response_model=List[schemas.DirectMessageOut])
def history(name: str, after_id: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200),
            me: models.User = Depends(auth.get_current_user), db: Session = Depends(get_db)):
    other = _friend_or_error(db, me, name)
    q = (db.query(models.DirectMessage)
         .options(joinedload(models.DirectMessage.sender), joinedload(models.DirectMessage.recipient))
         .filter(_pair(me.id, other.id)))
    if after_id:
        msgs = q.filter(models.DirectMessage.id > after_id).order_by(models.DirectMessage.id.asc()).limit(limit).all()
    else:
        msgs = list(reversed(q.order_by(models.DirectMessage.id.desc()).limit(limit).all()))
    return [_out(m) for m in msgs]


@router.post("/{name}/read")
def mark_read(name: str, me: models.User = Depends(auth.get_current_user), db: Session = Depends(get_db)):
    other = user_by_name(db, name)
    if not other:
        raise HTTPException(status_code=404, detail="Користувача не знайдено")
    n = db.query(models.DirectMessage).filter(
        models.DirectMessage.sender_id == other.id, models.DirectMessage.recipient_id == me.id,
        models.DirectMessage.read_at.is_(None)).update({"read_at": now_ms()}, synchronize_session=False)
    db.commit()
    return {"marked": n}


@router.post("/{name}", response_model=schemas.DirectMessageOut, status_code=201)
def send(name: str, data: schemas.DirectMessageCreate,
         me: models.User = Depends(auth.get_current_user), db: Session = Depends(get_db)):
    text = " ".join(data.text.split())
    if not text:
        raise HTTPException(status_code=422, detail="Напишіть повідомлення")
    other = _friend_or_error(db, me, name)

    now = now_ms()
    recent = (db.query(models.DirectMessage)
              .filter(models.DirectMessage.sender_id == me.id, models.DirectMessage.timestamp >= now - DUP_WINDOW_MS)
              .order_by(models.DirectMessage.timestamp.desc()).all())
    if recent and now - recent[0].timestamp < MIN_GAP_MS:
        raise HTTPException(status_code=429, detail="Не так швидко, зачекайте секунду")
    if sum(1 for m in recent if now - m.timestamp < BURST_WINDOW_MS) >= BURST_LIMIT:
        raise HTTPException(status_code=429, detail="Забагато повідомлень, трохи зачекайте")
    if any(m.text == text and m.recipient_id == other.id for m in recent):
        raise HTTPException(status_code=429, detail="Не повторюйте те саме повідомлення")

    msg = models.DirectMessage(sender_id=me.id, recipient_id=other.id, text=text)
    db.add(msg)
    db.commit()
    db.refresh(msg)
    return _out(msg)
