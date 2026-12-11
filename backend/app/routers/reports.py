"""Скарги користувачів на контент і людей. Розглядає персонал (вкладка «Скарги» в адмінці)."""
from typing import Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import auth, models, schemas
from ..database import get_db
from ..ratelimit import UserRateLimiter

router = APIRouter(prefix="/reports", tags=["reports"])

report_limiter = UserRateLimiter(20, 86400, "Забагато скарг за добу")
MAX_OPEN_PER_USER = 30


def describe_target(db: Session, kind: str, item_id: int) -> Optional[Tuple[Optional[int], str, str, str]]:
    """(id автора, ім'я автора, уривок, посилання) або None, якщо об'єкта немає."""
    def name_of(uid):
        u = db.query(models.User).filter(models.User.id == uid).first() if uid else None
        return u.name if u else ""

    if kind == "question":
        o = db.query(models.Question).filter(models.Question.id == item_id).first()
        return o and (o.author_id, name_of(o.author_id), o.title, f"question.html?id={o.id}")
    if kind == "answer":
        o = db.query(models.Answer).filter(models.Answer.id == item_id).first()
        return o and (o.author_id, name_of(o.author_id), o.text, f"question.html?id={o.question_id}")
    if kind == "topic":
        o = db.query(models.Topic).filter(models.Topic.id == item_id).first()
        return o and (o.author_id, name_of(o.author_id), o.title, f"topic.html?id={o.id}")
    if kind == "post":
        o = db.query(models.Post).filter(models.Post.id == item_id).first()
        return o and (o.author_id, name_of(o.author_id), o.text or "", f"topic.html?id={o.topic_id}")
    if kind == "chat":
        o = db.query(models.ChatMessage).filter(models.ChatMessage.id == item_id).first()
        # у закритій кімнаті скарга є єдиним способом показати персоналу конкретне повідомлення
        return o and (o.author_id, name_of(o.author_id), o.text, "")
    if kind == "entry":
        o = db.query(models.CarEntry).filter(models.CarEntry.id == item_id).first()
        if not o or o.car.is_private or o.expense_only:
            return None
        return (o.car.owner_id, name_of(o.car.owner_id), o.title, f"car.html?id={o.car_id}")
    if kind == "car":
        o = db.query(models.Car).filter(models.Car.id == item_id).first()
        if not o or o.is_private:
            return None
        return (o.owner_id, name_of(o.owner_id), f"{o.make} {o.model}", f"car.html?id={o.id}")
    if kind == "review":
        o = db.query(models.MasterReview).filter(models.MasterReview.id == item_id).first()
        return o and (o.user_id, name_of(o.user_id), o.text or f"{o.rating} з 5", f"masters.html?sto={o.master_id}")
    if kind == "master":
        o = db.query(models.Master).filter(models.Master.id == item_id).first()
        return o and (o.added_by_id, name_of(o.added_by_id), o.name, "masters.html")
    o = db.query(models.User).filter(models.User.id == item_id).first()      # user
    return o and (o.id, o.name, o.name, f"profile.html?user={o.name}")


@router.post("", status_code=201, dependencies=[Depends(report_limiter)])
def create_report(
    data: schemas.ReportCreate,
    me: models.User = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    target = describe_target(db, data.kind, data.item_id)
    if not target:
        raise HTTPException(status_code=404, detail="Не знайдено")
    author_id, author_name, snippet, link = target
    if author_id == me.id:
        raise HTTPException(status_code=400, detail="На власний контент скаржитись не потрібно")
    if db.query(models.Report.id).filter_by(reporter_id=me.id, kind=data.kind, item_id=data.item_id, status="open").first():
        raise HTTPException(status_code=409, detail="Ви вже надіслали скаргу на це")
    if db.query(models.Report.id).filter_by(reporter_id=me.id, status="open").count() >= MAX_OPEN_PER_USER:
        raise HTTPException(status_code=429, detail="Забагато нерозглянутих скарг, зачекайте на відповідь")
    db.add(models.Report(
        reporter_id=me.id, kind=data.kind, item_id=data.item_id, reason=data.reason,
        note=" ".join((data.note or "").split())[:500], author_id=author_id, author_name=author_name or "",
        snippet=" ".join((snippet or "").split())[:300], link=link))
    db.commit()
    return {"ok": True}
