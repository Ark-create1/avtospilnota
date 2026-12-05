"""Чат із кімнатами. Поки що опитування (polling): GET /chat?room=slug&after_id=N повертає лише нові повідомлення.
Пізніше замінюється на WebSocket без зміни формату повідомлень.

Кімнати: GET /chat/rooms (список, останнє повідомлення, непрочитані за ?seen=slug:id,...).
Кімната read_only (наприклад «Оголошення»): писати в ній можуть лише модератори й власник."""
import secrets
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_
from sqlalchemy.orm import Session, joinedload

from .. import models, schemas, auth
from ..database import get_db
from ..models import now_ms
from ..ratelimit import UserRateLimiter
from .friends import are_friends, user_by_name

router = APIRouter(prefix="/chat", tags=["chat"])

MIN_GAP_MS = 1500
BURST_LIMIT = 5
BURST_WINDOW_MS = 10_000
DUP_WINDOW_MS = 30_000
MAX_SEEN_ENTRIES = 30
MAX_OWN_ROOMS = 3          # скільки кімнат може створити одна людина
MAX_MEMBERS = 50           # учасників у закритій кімнаті

create_room_limiter = UserRateLimiter(10, 86400, "Забагато нових кімнат за добу")
member_limiter = UserRateLimiter(60, 3600, "Забагато змін учасників, спробуйте пізніше")


def _out(m: models.ChatMessage) -> schemas.ChatMessageOut:
    return schemas.ChatMessageOut(id=m.id, author=m.author.name, text=m.text, timestamp=m.timestamp,
                                  room=m.room.slug if m.room else "")


def _ordered_rooms(db: Session) -> List[models.ChatRoom]:
    return db.query(models.ChatRoom).order_by(models.ChatRoom.position, models.ChatRoom.id).all()


def _is_member(db: Session, room: models.ChatRoom, user: Optional[models.User]) -> bool:
    if not user:
        return False
    return db.query(models.ChatRoomMember.id).filter(
        models.ChatRoomMember.room_id == room.id, models.ChatRoomMember.user_id == user.id).first() is not None


def _room_or_404(db: Session, slug: Optional[str], me: Optional[models.User] = None) -> models.ChatRoom:
    """Закрита кімната для не-учасника виглядає як неіснуюча (404), щоб не видавати, що вона є."""
    q = db.query(models.ChatRoom)
    room = q.filter(models.ChatRoom.slug == slug).first() if slug else \
        q.filter(models.ChatRoom.is_private == False).order_by(models.ChatRoom.position, models.ChatRoom.id).first()  # noqa: E712
    if not room or (room.is_private and not _is_member(db, room, me)):
        raise HTTPException(status_code=404, detail="Кімнату не знайдено")
    return room


def _room_out(r: models.ChatRoom, me: Optional[models.User], last_id: int = 0, last_ts: int = 0, unread: int = 0) -> schemas.ChatRoomOut:
    return schemas.ChatRoomOut(
        id=r.id, slug=r.slug, title=r.title, description=r.description or "", icon=r.icon or "ti-hash",
        read_only=bool(r.read_only), last_id=last_id or 0, last_ts=last_ts or 0, unread=unread,
        user_room=r.owner_id is not None, is_private=bool(r.is_private),
        mine=bool(me and r.owner_id == me.id), owner=(r.owner.name if r.owner else ""))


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
    my_room_ids = set()
    if me:
        my_room_ids = {rid for (rid,) in db.query(models.ChatRoomMember.room_id).filter(models.ChatRoomMember.user_id == me.id)}
    rooms = [r for r in rooms if not r.is_private or r.id in my_room_ids]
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
        out.append(_room_out(r, me, last_id, last_ts, unread))
    return out


@router.get("", response_model=List[schemas.ChatMessageOut])
def list_messages(
    room: Optional[str] = Query(None, max_length=40, description="slug кімнати; за замовчуванням перша"),
    after_id: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    me: Optional[models.User] = Depends(auth.get_current_user_optional),
    db: Session = Depends(get_db),
):
    r = _room_or_404(db, room, me)
    q = (db.query(models.ChatMessage)
         .options(joinedload(models.ChatMessage.author), joinedload(models.ChatMessage.room))
         .filter(models.ChatMessage.room_id == r.id))
    if me:
        from .blocks import blocked_ids      # власних заблокованих не показуємо
        hidden = blocked_ids(db, me.id)
        if hidden:
            q = q.filter(or_(models.ChatMessage.author_id.is_(None), ~models.ChatMessage.author_id.in_(hidden)))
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

    room = _room_or_404(db, data.room, current_user)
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


# ====================== Кімнати користувачів ======================
@router.post("/rooms", response_model=schemas.ChatRoomOut, status_code=201, dependencies=[Depends(create_room_limiter)])
def create_user_room(
    data: schemas.UserRoomCreate,
    me: models.User = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    title = " ".join(data.title.split())
    if len(title) < 2:
        raise HTTPException(status_code=422, detail="Назва має містити хоча б 2 символи")
    own = db.query(func.count(models.ChatRoom.id)).filter(models.ChatRoom.owner_id == me.id).scalar() or 0
    if own >= MAX_OWN_ROOMS:
        raise HTTPException(status_code=409, detail=f"Можна мати не більше {MAX_OWN_ROOMS} власних кімнат")
    slug = "u-" + secrets.token_hex(4)
    while db.query(models.ChatRoom.id).filter(models.ChatRoom.slug == slug).first():
        slug = "u-" + secrets.token_hex(4)
    last = db.query(func.max(models.ChatRoom.position)).scalar()
    room = models.ChatRoom(
        slug=slug, title=title, description=" ".join(data.description.split()),
        icon="ti-lock" if data.is_private else "ti-users", position=(last + 1) if last is not None else 0,
        owner_id=me.id, is_private=data.is_private, read_only=False)
    db.add(room)
    db.flush()
    db.add(models.ChatRoomMember(room_id=room.id, user_id=me.id))
    db.commit()
    db.refresh(room)
    return _room_out(room, me)


@router.get("/rooms/{slug}/members", response_model=schemas.RoomMembersOut)
def room_members(
    slug: str,
    me: Optional[models.User] = Depends(auth.get_current_user_optional),
    db: Session = Depends(get_db),
):
    room = _room_or_404(db, slug, me)
    names = [m.user.name for m in db.query(models.ChatRoomMember).options(joinedload(models.ChatRoomMember.user))
             .filter(models.ChatRoomMember.room_id == room.id).order_by(models.ChatRoomMember.id)] if room.is_private else []
    return schemas.RoomMembersOut(owner=room.owner.name if room.owner else "", is_private=bool(room.is_private), members=names)


@router.post("/rooms/{slug}/members", response_model=schemas.RoomMembersOut, status_code=201, dependencies=[Depends(member_limiter)])
def add_member(
    slug: str,
    data: schemas.RoomMemberAdd,
    me: models.User = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    room = _room_or_404(db, slug, me)
    if room.owner_id != me.id:
        raise HTTPException(status_code=403, detail="Учасників додає лише власник кімнати")
    if not room.is_private:
        raise HTTPException(status_code=400, detail="Учасників додають лише в закриту кімнату")
    target = user_by_name(db, data.name)
    if not target or target.id == me.id:
        raise HTTPException(status_code=404, detail="Користувача не знайдено")
    if not are_friends(db, me.id, target.id):
        raise HTTPException(status_code=403, detail="Додати можна лише друзів")
    if _is_member(db, room, target):
        raise HTTPException(status_code=409, detail="Уже в кімнаті")
    count = db.query(func.count(models.ChatRoomMember.id)).filter(models.ChatRoomMember.room_id == room.id).scalar() or 0
    if count >= MAX_MEMBERS:
        raise HTTPException(status_code=409, detail=f"Не більше {MAX_MEMBERS} учасників")
    db.add(models.ChatRoomMember(room_id=room.id, user_id=target.id))
    db.commit()
    return room_members(slug, me, db)


@router.delete("/rooms/{slug}/members/{name}", response_model=schemas.RoomMembersOut, dependencies=[Depends(member_limiter)])
def remove_member(
    slug: str,
    name: str,
    me: models.User = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    room = _room_or_404(db, slug, me)
    target = user_by_name(db, name)
    row = target and db.query(models.ChatRoomMember).filter(
        models.ChatRoomMember.room_id == room.id, models.ChatRoomMember.user_id == target.id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Такого учасника немає")
    if target.id != me.id and room.owner_id != me.id:
        raise HTTPException(status_code=403, detail="Прибрати учасника може лише власник кімнати")
    if target.id == room.owner_id:
        raise HTTPException(status_code=400, detail="Власник не може вийти: видаліть кімнату")
    db.delete(row)
    db.commit()
    return schemas.RoomMembersOut(owner=room.owner.name if room.owner else "", is_private=True,
                                  members=[m.user.name for m in db.query(models.ChatRoomMember).options(joinedload(models.ChatRoomMember.user))
                                           .filter(models.ChatRoomMember.room_id == room.id).order_by(models.ChatRoomMember.id)])


@router.delete("/rooms/{slug}", status_code=204)
def delete_user_room(
    slug: str,
    me: models.User = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    """Видаляє кімнату користувача разом із повідомленнями. Може власник кімнати або персонал.
    Системні кімнати видаляє лише власник сайту через адмінку."""
    room = db.query(models.ChatRoom).filter(models.ChatRoom.slug == slug).first()
    if not room or (room.is_private and not (_is_member(db, room, me) or me.is_admin)):
        raise HTTPException(status_code=404, detail="Кімнату не знайдено")
    if room.owner_id is None:
        raise HTTPException(status_code=403, detail="Системну кімнату видаляє лише власник сайту")
    if room.owner_id != me.id and not me.is_admin:
        raise HTTPException(status_code=403, detail="Видалити кімнату може лише її власник")
    db.query(models.ChatMessage).filter(models.ChatMessage.room_id == room.id).delete(synchronize_session=False)
    db.query(models.ChatRoomMember).filter(models.ChatRoomMember.room_id == room.id).delete(synchronize_session=False)
    db.delete(room)
    db.commit()
