"""Збережене: закладки на будь-який матеріал сайту. Фото й відео це не окремі сутності, а ознака матеріалу
(тема, допис чи запис гаража із зображенням або YouTube), тому для них є окремі фільтри."""
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session

from .. import auth, models, schemas
from ..database import get_db

router = APIRouter(prefix="/bookmarks", tags=["bookmarks"])

KINDS = ("question", "answer", "topic", "post", "car", "entry", "master")
MAX_PER_USER = 500
MAX_INLINE_THUMB = 150_000   # довші data:-зображення не віддаємо в списку, щоб він не важив мегабайти


def _clip(text: Optional[str], n: int = 160) -> str:
    t = " ".join((text or "").split())
    return t if len(t) <= n else t[: n - 1] + "…"


def _thumb(url: Optional[str], youtube_id: str = "") -> str:
    if url and not (url.startswith("data:") and len(url) > MAX_INLINE_THUMB):
        return url
    if youtube_id:
        return f"https://img.youtube.com/vi/{youtube_id}/mqdefault.jpg"
    return ""


def _resolve(db: Session, kind: str, ids: List[int], viewer_id: Optional[int] = None) -> Dict[int, dict]:
    """Підтягує дані матеріалів одного типу одним запитом. Видалені матеріали в результат не потрапляють."""
    out: Dict[int, dict] = {}
    if not ids:
        return out
    if kind == "question":
        for q in db.query(models.Question).filter(models.Question.id.in_(ids)):
            out[q.id] = dict(title=q.title, snippet=_clip(q.text if q.text != q.title else ""), url=f"question.html?id={q.id}",
                             author=q.author.name, tag=q.category or "", timestamp=q.timestamp)
    elif kind == "answer":
        for a in db.query(models.Answer).filter(models.Answer.id.in_(ids)):
            out[a.id] = dict(title=f"Відповідь: {a.question.title}", snippet=_clip(a.text), url=f"question.html?id={a.question_id}",
                             author=a.author.name, tag="", timestamp=a.timestamp)
    elif kind == "topic":
        for t in db.query(models.Topic).filter(models.Topic.id.in_(ids)):
            out[t.id] = dict(title=t.title, snippet=_clip(t.text), url=f"topic.html?id={t.id}", author=t.author.name,
                             tag=t.category or "", timestamp=t.timestamp, photo=bool(t.photo_url), video=bool(t.youtube_id),
                             thumb=_thumb(t.photo_url, t.youtube_id))
    elif kind == "post":
        for p in db.query(models.Post).filter(models.Post.id.in_(ids)):
            out[p.id] = dict(title=f"Допис у темі: {p.topic.title}", snippet=_clip(p.text), url=f"topic.html?id={p.topic_id}",
                             author=p.author.name, tag="", timestamp=p.timestamp, photo=bool(p.photo_url),
                             video=bool(p.youtube_id), thumb=_thumb(p.photo_url, p.youtube_id))
    elif kind == "car":
        for c in db.query(models.Car).filter(models.Car.id.in_(ids)):
            if c.is_private and c.owner_id != viewer_id:     # приватне авто чужим не показуємо
                continue
            title = f"{c.make} {c.model}" + (f" {c.year}" if c.year else "")
            bits = [b for b in (c.engine_code, f"{c.mileage} км" if c.mileage else "") if b]
            out[c.id] = dict(title=title, snippet=" · ".join(bits), url=f"car.html?id={c.id}", author=c.owner.name,
                             tag="", timestamp=c.created_at)
    elif kind == "entry":
        for e in db.query(models.CarEntry).filter(models.CarEntry.id.in_(ids)):
            if (e.car.is_private and e.car.owner_id != viewer_id) or e.expense_only:
                continue
            out[e.id] = dict(title=e.title, snippet=_clip(e.text), url=f"car.html?id={e.car_id}", author=e.car.owner.name,
                             tag=e.type or "", timestamp=e.timestamp, photo=bool(e.cover), thumb=_thumb(e.cover))
    elif kind == "master":
        for m in db.query(models.Master).filter(models.Master.id.in_(ids)):
            out[m.id] = dict(title=m.name, snippet=_clip(m.address), url="masters.html", author="",
                             tag=", ".join(m.specialization or [])[:60], timestamp=m.created_at)
    return out


@router.get("/ids")
def my_bookmark_ids(user: models.User = Depends(auth.get_current_user), db: Session = Depends(get_db)):
    """Усі збережені id по типах: за ними кнопки-закладки на сторінках підсвічуються."""
    result: Dict[str, List[int]] = {k: [] for k in KINDS}
    for kind, item_id in db.query(models.Bookmark.kind, models.Bookmark.item_id).filter(models.Bookmark.user_id == user.id):
        if kind in result:
            result[kind].append(item_id)
    return result


@router.get("", response_model=schemas.BookmarkList)
def list_bookmarks(
    kind: Optional[str] = Query(None, description="question | answer | topic | post | car | entry | master"),
    media: Optional[str] = Query(None, description="photo | video"),
    limit: int = Query(30, ge=1, le=100),
    offset: int = Query(0, ge=0),
    user: models.User = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    rows = (db.query(models.Bookmark).filter(models.Bookmark.user_id == user.id)
            .order_by(models.Bookmark.created_at.desc(), models.Bookmark.id.desc()).all())
    by_kind: Dict[str, List[int]] = {k: [] for k in KINDS}
    for r in rows:
        if r.kind in by_kind:
            by_kind[r.kind].append(r.item_id)
    resolved = {k: _resolve(db, k, ids, user.id) for k, ids in by_kind.items()}

    items: List[schemas.BookmarkItem] = []
    dangling: List[int] = []
    for r in rows:
        data = resolved.get(r.kind, {}).get(r.item_id)
        if data is None:                       # матеріал видалили, закладка більше нікуди не веде
            dangling.append(r.id)
            continue
        items.append(schemas.BookmarkItem(kind=r.kind, item_id=r.item_id, saved_at=r.created_at or 0, **data))
    if dangling:
        db.query(models.Bookmark).filter(models.Bookmark.id.in_(dangling)).delete(synchronize_session=False)
        db.commit()

    counts = {k: 0 for k in KINDS}
    counts.update(all=len(items), photo=0, video=0)
    for it in items:
        counts[it.kind] += 1
        counts["photo"] += it.photo
        counts["video"] += it.video

    sel = [it for it in items
           if (not kind or it.kind == kind) and (media != "photo" or it.photo) and (media != "video" or it.video)]
    page = sel[offset: offset + limit]
    keep = {id(p) for p in page}
    for it in sel:                              # мініатюри віддаємо тільки для поточної сторінки
        if id(it) not in keep:
            it.thumb = ""
    return schemas.BookmarkList(items=page, total=len(sel), counts=counts)


@router.post("", status_code=201)
def add_bookmark(data: schemas.BookmarkIn, response: Response,
                 user: models.User = Depends(auth.get_current_user), db: Session = Depends(get_db)):
    if not _resolve(db, data.kind, [data.item_id], user.id):
        raise HTTPException(status_code=404, detail="Матеріал не знайдено")
    exists = db.query(models.Bookmark).filter_by(user_id=user.id, kind=data.kind, item_id=data.item_id).first()
    if exists:
        response.status_code = 200
        return {"saved": True}
    if db.query(models.Bookmark).filter_by(user_id=user.id).count() >= MAX_PER_USER:
        raise HTTPException(status_code=409, detail=f"Можна зберегти не більше {MAX_PER_USER} матеріалів")
    db.add(models.Bookmark(user_id=user.id, kind=data.kind, item_id=data.item_id))
    db.commit()
    return {"saved": True}


@router.delete("/{kind}/{item_id}", status_code=204)
def remove_bookmark(kind: str, item_id: int, user: models.User = Depends(auth.get_current_user), db: Session = Depends(get_db)):
    db.query(models.Bookmark).filter_by(user_id=user.id, kind=kind, item_id=item_id).delete()
    db.commit()
    return Response(status_code=204)
