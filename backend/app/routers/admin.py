"""Адмінка: статистика, користувачі, модерація контенту, журнал дій.

Захист на сервері, а не в інтерфейсі:
  * увесь роутер вимагає мінімум модератора (dependencies на рівні роутера, забути перевірку на окремому
    ендпоінті неможливо);
  * чутливі ендпоінти (ролі, журнал) додатково вимагають власника;
  * роль береться з бази при кожному запиті, а не з токена;
  * кожна дія, що щось змінює, пишеться в audit_log.
Новий маршрут у цьому файлі треба віднести до однієї з груп у tests/smoke_admin.py, інакше тест впаде.
"""
import re
from typing import List, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_
from sqlalchemy.orm import Session, joinedload

from .. import models, schemas, auth, votes
from ..database import get_db
from ..models import now_ms

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(auth.require_moderator)])

DAY = 86_400_000


def _log(db: Session, actor: models.User, action: str, target_type: str, target_id: int, detail: str = "") -> None:
    db.add(models.AuditLog(
        actor_id=actor.id, actor_name=actor.name, action=action,
        target_type=target_type, target_id=target_id, detail=(detail or "")[:500],
    ))


def _user_out(u: models.User, actor: models.User) -> schemas.AdminUserOut:
    return schemas.AdminUserOut(
        id=u.id, name=u.name,
        email=u.email if actor.role == "owner" else "",   # персональні дані бачить лише власник
        role=u.role, is_banned=bool(u.is_banned), created_at=int(u.created_at or 0),
    )


def _get_user(db: Session, user_id: int) -> models.User:
    u = db.query(models.User).filter(models.User.id == user_id).first()
    if not u:
        raise HTTPException(status_code=404, detail="Користувача не знайдено")
    return u


def _check_can_moderate(actor: models.User, target: models.User) -> None:
    if target.id == actor.id:
        raise HTTPException(status_code=403, detail="Не можна застосувати цю дію до себе")
    if target.role == "owner":
        raise HTTPException(status_code=403, detail="Власника не можна блокувати")
    if actor.role != "owner" and target.role != "user":
        raise HTTPException(status_code=403, detail="Модератор може блокувати лише звичайних користувачів")


# ---------- статистика ----------
@router.get("/stats", response_model=schemas.AdminStats)
def stats(db: Session = Depends(get_db)):
    now = now_ms()
    d1, d7 = now - DAY, now - 7 * DAY

    def count(model, col=None, since=None) -> int:
        q = db.query(func.count(model.id))
        if since is not None:
            q = q.filter(col >= since)
        return int(q.scalar() or 0)

    unanswered = (
        db.query(func.count(models.Question.id))
        .select_from(models.Question)
        .outerjoin(models.Answer, models.Answer.question_id == models.Question.id)
        .filter(models.Answer.id.is_(None))
        .scalar()
    )
    cats = (
        db.query(models.Question.category, func.count(models.Question.id))
        .group_by(models.Question.category)
        .order_by(func.count(models.Question.id).desc())
        .limit(5)
        .all()
    )
    return schemas.AdminStats(
        users_total=count(models.User),
        users_24h=count(models.User, models.User.created_at, d1),
        users_7d=count(models.User, models.User.created_at, d7),
        banned=int(db.query(func.count(models.User.id)).filter(models.User.is_banned.is_(True)).scalar() or 0),
        questions_total=count(models.Question),
        questions_24h=count(models.Question, models.Question.timestamp, d1),
        questions_unanswered=int(unanswered or 0),
        answers_total=count(models.Answer),
        answers_24h=count(models.Answer, models.Answer.timestamp, d1),
        topics_total=count(models.Topic),
        topics_24h=count(models.Topic, models.Topic.timestamp, d1),
        posts_total=count(models.Post),
        chat_total=count(models.ChatMessage),
        chat_24h=count(models.ChatMessage, models.ChatMessage.timestamp, d1),
        cars_total=count(models.Car),
        entries_total=count(models.CarEntry),
        masters_total=count(models.Master),
        top_categories=[{"category": c or "Без категорії", "count": int(n)} for c, n in cats],
    )


# ---------- динаміка по днях ----------
@router.get("/stats/daily", response_model=schemas.AdminDaily)
def stats_daily(days: int = Query(14, ge=2, le=90), db: Session = Depends(get_db)):
    """Кількість нових записів по днях (дні рахуються за UTC) і активні автори за добу та тиждень."""
    import time
    now = now_ms()
    start = (now - now % DAY) - (days - 1) * DAY
    keys = ("users", "questions", "answers", "topics", "posts", "chat")
    series = {k: [0] * days for k in keys}
    sources = (
        ("users", models.User.created_at), ("questions", models.Question.timestamp),
        ("answers", models.Answer.timestamp), ("topics", models.Topic.timestamp),
        ("posts", models.Post.timestamp), ("chat", models.ChatMessage.timestamp),
    )
    for key, col in sources:
        for (ts,) in db.query(col).filter(col >= start).all():
            i = int((ts - start) // DAY)
            if 0 <= i < days:
                series[key][i] += 1

    def active(since: int) -> int:
        ids = set()
        for model in (models.Question, models.Answer, models.Topic, models.Post, models.ChatMessage):
            ids.update(r[0] for r in db.query(model.author_id).filter(model.timestamp >= since).distinct().all())
        return len(ids)

    rows = []
    for i in range(days):
        row = {"date": time.strftime("%Y-%m-%d", time.gmtime((start + i * DAY) / 1000))}
        row.update({k: series[k][i] for k in keys})
        rows.append(row)
    return schemas.AdminDaily(days=rows, active_24h=active(now - DAY), active_7d=active(now - 7 * DAY))


# ---------- користувачі ----------
@router.get("/users", response_model=List[schemas.AdminUserOut])
def list_users(
    search: str = Query("", max_length=100),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    actor: models.User = Depends(auth.require_moderator),
    db: Session = Depends(get_db),
):
    q = db.query(models.User)
    s = search.strip()
    if s:
        cond = models.User.name_key.contains(s.casefold(), autoescape=True)
        if actor.role == "owner":
            cond = or_(cond, models.User.email.contains(s.lower(), autoescape=True))
        q = q.filter(cond)
    users = q.order_by(models.User.id.desc()).limit(limit).offset(offset).all()
    return [_user_out(u, actor) for u in users]


@router.post("/users/{user_id}/ban", response_model=schemas.AdminUserOut)
def ban_user(
    user_id: int,
    data: schemas.BanRequest = schemas.BanRequest(),
    actor: models.User = Depends(auth.require_moderator),
    db: Session = Depends(get_db),
):
    target = _get_user(db, user_id)
    _check_can_moderate(actor, target)
    target.is_banned = True
    _log(db, actor, "ban", "user", target.id, data.reason or target.name)
    db.commit()
    return _user_out(target, actor)


@router.post("/users/{user_id}/unban", response_model=schemas.AdminUserOut)
def unban_user(
    user_id: int,
    actor: models.User = Depends(auth.require_moderator),
    db: Session = Depends(get_db),
):
    target = _get_user(db, user_id)
    _check_can_moderate(actor, target)
    target.is_banned = False
    _log(db, actor, "unban", "user", target.id, target.name)
    db.commit()
    return _user_out(target, actor)


@router.post("/users/{user_id}/role", response_model=schemas.AdminUserOut, dependencies=[Depends(auth.require_owner)])
def set_role(
    user_id: int,
    data: schemas.RoleRequest,
    actor: models.User = Depends(auth.require_owner),
    db: Session = Depends(get_db),
):
    target = _get_user(db, user_id)
    if target.id == actor.id:
        raise HTTPException(status_code=403, detail="Власник не може змінювати власну роль")
    if target.role == "owner":
        raise HTTPException(status_code=403, detail="Роль власника змінюється лише скриптом на сервері")
    old = target.role
    target.role = data.role
    _log(db, actor, "set_role", "user", target.id, f"{target.name}: {old} -> {data.role}")
    db.commit()
    return _user_out(target, actor)


# ---------- модерація контенту ----------
_RECENT = {
    "question": (models.Question, models.Question.timestamp),
    "answer": (models.Answer, models.Answer.timestamp),
    "topic": (models.Topic, models.Topic.timestamp),
    "post": (models.Post, models.Post.timestamp),
    "chat": (models.ChatMessage, models.ChatMessage.timestamp),
}


@router.get("/recent", response_model=List[schemas.AdminContentItem])
def recent(
    kind: Literal["question", "answer", "topic", "post", "chat"] = Query(...),
    limit: int = Query(30, ge=1, le=100),
    db: Session = Depends(get_db),
):
    model, ts = _RECENT[kind]
    rows = (
        db.query(model, models.User.name)
        .join(models.User, models.User.id == model.author_id)
        .order_by(ts.desc(), model.id.desc())
        .limit(limit)
        .all()
    )
    return [
        schemas.AdminContentItem(
            id=obj.id, kind=kind, title=getattr(obj, "title", "") or "",
            text=(getattr(obj, "text", "") or "")[:200], author=name, author_id=obj.author_id,
            timestamp=int(getattr(obj, "timestamp", 0) or 0),
        )
        for obj, name in rows
    ]


@router.delete("/content/{kind}/{item_id}", status_code=204)
def delete_content(
    kind: Literal["question", "answer", "topic", "post", "chat", "entry", "master", "review"],
    item_id: int,
    actor: models.User = Depends(auth.require_moderator),
    db: Session = Depends(get_db),
):
    author_id = None
    snippet = ""
    if kind == "question":
        obj = db.query(models.Question).filter(models.Question.id == item_id).first()
        if obj:
            author_id, snippet = obj.author_id, obj.title
            votes.clear_votes(db, "question", [obj.id])
    elif kind == "answer":
        obj = db.query(models.Answer).filter(models.Answer.id == item_id).first()
        if obj:
            author_id, snippet = obj.author_id, obj.text
    elif kind == "topic":
        obj = db.query(models.Topic).filter(models.Topic.id == item_id).first()
        if obj:
            author_id, snippet = obj.author_id, obj.title
            votes.clear_votes(db, "post", [p.id for p in obj.posts])
            votes.clear_votes(db, "topic", [obj.id])
    elif kind == "post":
        obj = db.query(models.Post).filter(models.Post.id == item_id).first()
        if obj:
            author_id, snippet = obj.author_id, obj.text or ""
            votes.clear_votes(db, "post", [obj.id])
    elif kind == "chat":
        obj = db.query(models.ChatMessage).filter(models.ChatMessage.id == item_id).first()
        if obj:
            author_id, snippet = obj.author_id, obj.text
    elif kind == "entry":
        obj = db.query(models.CarEntry).filter(models.CarEntry.id == item_id).first()
        if obj:
            author_id, snippet = obj.car.owner_id, obj.title
            votes.clear_votes(db, "entry", [obj.id])
    elif kind == "review":
        obj = db.query(models.MasterReview).filter(models.MasterReview.id == item_id).first()
        if obj:
            author_id, snippet = obj.user_id, obj.text or f"{obj.rating}★"
            db.query(models.MasterReviewLike).filter_by(review_id=obj.id).delete(synchronize_session=False)
    else:  # master
        obj = db.query(models.Master).filter(models.Master.id == item_id).first()
        if obj:
            author_id, snippet = obj.added_by_id, obj.name
            rids = [r for (r,) in db.query(models.MasterReview.id).filter(models.MasterReview.master_id == obj.id)]
            if rids:
                db.query(models.MasterReviewLike).filter(models.MasterReviewLike.review_id.in_(rids)).delete(synchronize_session=False)
                db.query(models.MasterReview).filter(models.MasterReview.id.in_(rids)).delete(synchronize_session=False)
    if not obj:
        raise HTTPException(status_code=404, detail="Не знайдено")

    # модератор не може видаляти контент власника
    if author_id is not None and actor.role != "owner":
        author = db.query(models.User).filter(models.User.id == author_id).first()
        if author and author.role == "owner":
            raise HTTPException(status_code=403, detail="Не можна видаляти контент власника")

    _log(db, actor, "delete", kind, item_id, snippet)
    db.delete(obj)
    db.commit()


# ---------- журнал (лише власник) ----------
@router.get("/audit", response_model=List[schemas.AuditOut], dependencies=[Depends(auth.require_owner)])
def audit(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    rows = db.query(models.AuditLog).order_by(models.AuditLog.id.desc()).limit(limit).offset(offset).all()
    return [
        schemas.AuditOut(
            id=r.id, actor=r.actor_name, action=r.action, target_type=r.target_type,
            target_id=r.target_id, detail=r.detail or "", timestamp=int(r.timestamp or 0),
        )
        for r in rows
    ]


# ---------- кімнати чату (лише власник) ----------
_ROOM_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,38}$")
_ROOM_ICON_RE = re.compile(r"^ti-[a-z0-9-]{1,40}$")


def _room_get(db: Session, slug: str) -> models.ChatRoom:
    r = db.query(models.ChatRoom).filter(models.ChatRoom.slug == slug).first()
    if not r:
        raise HTTPException(status_code=404, detail="Кімнату не знайдено")
    return r


def _room_out(r: models.ChatRoom) -> schemas.ChatRoomOut:
    return schemas.ChatRoomOut(id=r.id, slug=r.slug, title=r.title, description=r.description or "",
                               icon=r.icon or "ti-hash", read_only=bool(r.read_only))


def _check_icon(icon: str) -> str:
    icon = (icon or "").strip() or "ti-hash"
    if not _ROOM_ICON_RE.match(icon):
        raise HTTPException(status_code=422, detail="Іконка має виглядати як ti-car (назва з Tabler Icons)")
    return icon


@router.post("/rooms", response_model=schemas.ChatRoomOut, status_code=201, dependencies=[Depends(auth.require_owner)])
def create_room(
    data: schemas.RoomCreate,
    actor: models.User = Depends(auth.require_owner),
    db: Session = Depends(get_db),
):
    slug = data.slug.strip().lower()
    if not _ROOM_SLUG_RE.match(slug):
        raise HTTPException(status_code=422, detail="Ключ кімнати: лише a-z, 0-9 і дефіс, до 39 символів")
    if db.query(models.ChatRoom).filter(models.ChatRoom.slug == slug).first():
        raise HTTPException(status_code=409, detail="Кімната з таким ключем уже є")
    title = " ".join(data.title.split())
    if not title:
        raise HTTPException(status_code=422, detail="Вкажіть назву")
    last = db.query(func.max(models.ChatRoom.position)).scalar()
    room = models.ChatRoom(slug=slug, title=title, description=" ".join(data.description.split()),
                           icon=_check_icon(data.icon), read_only=data.read_only,
                           position=(last + 1) if last is not None else 0)
    db.add(room)
    db.flush()
    _log(db, actor, "room_create", "chat_room", room.id, slug)
    db.commit()
    return _room_out(room)


@router.put("/rooms/order", status_code=204, dependencies=[Depends(auth.require_owner)])
def order_rooms(
    data: schemas.RoomOrder,
    actor: models.User = Depends(auth.require_owner),
    db: Session = Depends(get_db),
):
    rooms = db.query(models.ChatRoom).order_by(models.ChatRoom.position, models.ChatRoom.id).all()
    by_slug = {r.slug: r for r in rooms}
    unknown = [s for s in data.slugs if s not in by_slug]
    if unknown:
        raise HTTPException(status_code=404, detail="Немає кімнат: " + ", ".join(unknown))
    ordered = [by_slug[s] for s in dict.fromkeys(data.slugs)] + [r for r in rooms if r.slug not in data.slugs]
    for i, r in enumerate(ordered):
        r.position = i
    _log(db, actor, "room_order", "chat_room", 0, ",".join(r.slug for r in ordered))
    db.commit()


@router.patch("/rooms/{slug}", response_model=schemas.ChatRoomOut, dependencies=[Depends(auth.require_owner)])
def update_room(
    slug: str,
    data: schemas.RoomUpdate,
    actor: models.User = Depends(auth.require_owner),
    db: Session = Depends(get_db),
):
    r = _room_get(db, slug)
    if data.title is not None:
        title = " ".join(data.title.split())
        if not title:
            raise HTTPException(status_code=422, detail="Назва не може бути порожньою")
        r.title = title
    if data.description is not None:
        r.description = " ".join(data.description.split())
    if data.icon is not None:
        r.icon = _check_icon(data.icon)
    if data.read_only is not None:
        r.read_only = data.read_only
    _log(db, actor, "room_update", "chat_room", r.id, slug)
    db.commit()
    return _room_out(r)


@router.delete("/rooms/{slug}", status_code=204, dependencies=[Depends(auth.require_owner)])
def delete_room(
    slug: str,
    actor: models.User = Depends(auth.require_owner),
    db: Session = Depends(get_db),
):
    r = _room_get(db, slug)
    others = (db.query(models.ChatRoom).filter(models.ChatRoom.id != r.id)
              .order_by(models.ChatRoom.position, models.ChatRoom.id).all())
    if not others:
        raise HTTPException(status_code=400, detail="Це остання кімната, її не можна видалити")
    if r.owner_id is not None:      # кімната користувача: повідомлення видаляються разом із нею
        moved = db.query(models.ChatMessage).filter(models.ChatMessage.room_id == r.id).delete(synchronize_session=False)
        db.query(models.ChatRoomMember).filter(models.ChatRoomMember.room_id == r.id).delete(synchronize_session=False)
        _log(db, actor, "room_delete", "chat_room", r.id, f"{slug}; кімнату користувача видалено з повідомленнями: {moved}")
    else:
        moved = db.query(models.ChatMessage).filter(models.ChatMessage.room_id == r.id).update({"room_id": others[0].id})
        _log(db, actor, "room_delete", "chat_room", r.id, f"{slug}; повідомлень перенесено в {others[0].slug}: {moved}")
    db.delete(r)
    db.commit()


# ---------- скарги (модератори й власник) ----------
@router.get("/reports", response_model=List[schemas.ReportOut])
def list_reports(
    status: Literal["open", "closed", "all"] = "open",
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    actor: models.User = Depends(auth.require_moderator),
    db: Session = Depends(get_db),
):
    q = db.query(models.Report).options(joinedload(models.Report.reporter))
    if status == "open":
        q = q.filter(models.Report.status == "open")
    elif status == "closed":
        q = q.filter(models.Report.status != "open")
    rows = q.order_by(models.Report.created_at.desc(), models.Report.id.desc()).offset(offset).limit(limit).all()
    open_counts = {}
    for kind, item_id, n in (db.query(models.Report.kind, models.Report.item_id, func.count(models.Report.id))
                             .filter(models.Report.status == "open").group_by(models.Report.kind, models.Report.item_id)):
        open_counts[(kind, item_id)] = n
    return [schemas.ReportOut(
        id=r.id, kind=r.kind, item_id=r.item_id, reason=r.reason, note=r.note or "", status=r.status,
        reporter=r.reporter.name if r.reporter else "", author=r.author_name or "", snippet=r.snippet or "",
        link=r.link or "", created_at=r.created_at, resolved_by=r.resolved_by or "", resolved_at=r.resolved_at,
        same_target=open_counts.get((r.kind, r.item_id), 0)) for r in rows]


@router.post("/reports/{report_id}/resolve", status_code=204)
def resolve_report(
    report_id: int,
    data: schemas.ReportResolve,
    actor: models.User = Depends(auth.require_moderator),
    db: Session = Depends(get_db),
):
    """Закриває скаргу (і всі відкриті скарги на той самий об'єкт). Сам контент видаляється окремою дією «Видалити»."""
    r = db.query(models.Report).filter(models.Report.id == report_id).first()
    if not r:
        raise HTTPException(status_code=404, detail="Скаргу не знайдено")
    same = db.query(models.Report).filter(models.Report.kind == r.kind, models.Report.item_id == r.item_id,
                                          models.Report.status == "open").all()
    for x in (same or [r]):
        x.status = data.resolution
        x.resolved_by = actor.name
        x.resolved_at = models.now_ms()
    _log(db, actor, "report_" + data.resolution, r.kind, r.item_id, f"скарга #{r.id}: {r.reason}")
    db.commit()


# ---------- партнерські СТО (лише власник сайту) ----------
@router.patch("/masters/{master_id}", dependencies=[Depends(auth.require_owner)])
def update_master_status(
    master_id: int,
    data: schemas.AdminMasterUpdate,
    actor: models.User = Depends(auth.require_owner),
    db: Session = Depends(get_db),
):
    """Виставляє статус «Партнер» і підтвердженого власника закладу (після перевірки телефоном тощо)."""
    m = db.query(models.Master).filter(models.Master.id == master_id).first()
    if not m:
        raise HTTPException(status_code=404, detail="СТО не знайдено")
    notes = []
    if data.tier is not None:
        m.tier = data.tier
        notes.append(f"тариф: {data.tier}")
    if data.owner_name is not None:
        name = data.owner_name.strip()
        if not name:
            m.owner_id = None
            notes.append("власника знято")
        else:
            from .friends import user_by_name
            u = user_by_name(db, name)
            if not u:
                raise HTTPException(status_code=404, detail="Користувача не знайдено")
            m.owner_id = u.id
            notes.append(f"власник: {u.name}")
    _log(db, actor, "master_update", "master", m.id, f"{m.name}; " + ", ".join(notes))
    db.commit()
    return {"id": m.id, "tier": m.tier, "owner": m.owner.name if m.owner else None}
