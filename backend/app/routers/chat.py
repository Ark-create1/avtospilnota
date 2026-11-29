"""Чат із кімнатами. Поки що опитування (polling): GET /chat?room=slug&after_id=N повертає лише нові повідомлення.
Пізніше замінюється на WebSocket без зміни формату повідомлень.

Кімнати: GET /chat/rooms (список, останнє повідомлення, непрочитані за ?seen=slug:id,...).
Кімната read_only (наприклад «Оголошення»): писати в ній можуть лише модератори й власник."""
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from .. import models, schemas, auth
from ..database import get_db
from ..models import now_ms

router = APIRouter(prefix="/chat", tags=["chat"])

MIN_GAP_MS = 1500
BURST_LIMIT = 5
BURST_WINDOW_MS = 10_000
DUP_WINDOW_MS = 30_000
MAX_SEEN_ENTRIES = 30


def _out(m: models.ChatMessage) -> schemas.ChatMessageOut:
    return schemas.ChatMessageOut(id=m.id, author=m.author.name, text=m.text, timestamp=m.timestamp,
                                  room=m.room.slug if m.room else "")


def _ordered_rooms(db: Session) -> List[models.ChatRoom]:
    return db.query(models.ChatRoom).order_by(models.ChatRoom.position, models.ChatRoom.id).all()


def _room_or_404(db: Session, slug: Optional[str]) -> models.ChatRoom:
    q = db.query(models.ChatRoom)
    room = q.filter(models.ChatRoom.slug == slug).first() if slug else \
        q.order_by(models.ChatRoom.position, models.ChatRoom.id).first()
    if not room:
        raise HTTPException(status_code=404, detail="Кімнату не знайдено")
    return room


def _parse_seen(raw: str) -> Dict[str, int]:
    """'general:120,vag:5' -> {'general': 120, 'vag': 5}. Некоректні елементи тихо ігноруємо."""
    out: Dict[str, int] = {}
    for part in (raw or "").split(",")[:MAX_SEEN_ENTRIES]:
        slug, _, num = part.partition(":")
        slug = slug.strip()
        if slug and num.strip().isdigit():
            out[slug] = int(num.strip())
    return out


@router.get("/rooms", response_model=List[schemas.ChatRoomOut])
def list_rooms(
    seen: str = Query("", max_length=1000, description="Прочитане: slug:id,slug:id. Для цих кімнат повертаємо unread"),
    me: Optional[models.User] = Depends(auth.get_current_user_optional),
    db: Session = Depends(get_db),
):
    rooms = _ordered_rooms(db)
    last = {rid: (mid, mts) for rid, mid, mts in db.query(
        models.ChatMessage.room_id, func.max(models.ChatMessage.id), func.max(models.ChatMessage.timestamp)
    ).group_by(models.ChatMessage.room_id)}
    seen_map = _parse_seen(seen)
    out = []
    for r in rooms:
        last_id, last_ts = last.get(r.id, (0, 0))
        unread = 0
        if r.slug in seen_map and last_id > seen_map[r.slug]:
            q = db.query(func.count(models.ChatMessage.id)).filter(
                models.ChatMessage.room_id == r.id, models.ChatMessage.id > seen_map[r.slug])
            if me:
                q = q.filter(models.ChatMessage.author_id != me.id)
            unread = q.scalar() or 0
        out.append(schemas.ChatRoomOut(
            id=r.id, slug=r.slug, title=r.title, description=r.description or "", icon=r.icon or "ti-hash",
            read_only=bool(r.read_only), last_id=last_id or 0, last_ts=last_ts or 0, unread=unread))
    return out


@router.get("", response_model=List[schemas.ChatMessageOut])
def list_messages(
    room: Optional[str] = Query(None, max_length=40, description="slug кімнати; за замовчуванням перша"),
    after_id: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    r = _room_or_404(db, room)
    q = (db.query(models.ChatMessage)
         .options(joinedload(models.ChatMessage.author), joinedload(models.ChatMessage.room))
         .filter(models.ChatMessage.room_id == r.id))
    if after_id:
        msgs = q.filter(models.ChatMessage.id > after_id).order_by(models.ChatMessage.id.asc()).limit(limit).all()
    else:
        msgs = list(reversed(q.order_by(models.ChatMessage.id.desc()).limit(limit).all()))
    return [_out(m) for m in msgs]


@router.post("", response_model=schemas.ChatMessageOut, status_code=201)
def send_message(
    data: schemas.ChatMessageCreate,
    current_user: models.User = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    text = " ".join(data.text.split())
    if not text:
        raise HTTPException(status_code=422, detail="Напишіть повідомлення")

    room = _room_or_404(db, data.room)
    if room.read_only and not current_user.is_admin:
        raise HTTPException(status_code=403, detail="У цій кімнаті пишуть лише модератори й адміністрація")

    now = now_ms()
    recent = (
        db.query(models.ChatMessage)
        .filter(models.ChatMessage.author_id == current_user.id, models.ChatMessage.timestamp >= now - DUP_WINDOW_MS)
        .order_by(models.ChatMessage.timestamp.desc())
        .all()
    )
    if recent and now - recent[0].timestamp < MIN_GAP_MS:
        raise HTTPException(status_code=429, detail="Не так швидко, зачекайте секунду")
    if sum(1 for m in recent if now - m.timestamp < BURST_WINDOW_MS) >= BURST_LIMIT:
        raise HTTPException(status_code=429, detail="Забагато повідомлень, трохи зачекайте")
    if any(m.text == text and m.room_id == room.id for m in recent):
        raise HTTPException(status_code=429, detail="Не повторюйте те саме повідомлення")

    msg = models.ChatMessage(author_id=current_user.id, room_id=room.id, text=text)
    db.add(msg)
    db.commit()
    db.refresh(msg)
    return _out(msg)
