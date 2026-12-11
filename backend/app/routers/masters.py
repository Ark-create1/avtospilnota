"""Майстри (СТО) на карті."""
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import String, cast, func, or_
from sqlalchemy.orm import Session, joinedload

from .. import models, schemas, auth
from ..database import get_db
from ..ratelimit import UserRateLimiter

router = APIRouter(prefix="/masters", tags=["masters"])

master_limiter = UserRateLimiter(5, 86400, "Забагато СТО за добу, спробуйте пізніше")
review_limiter = UserRateLimiter(20, 86400, "Забагато відгуків за добу, спробуйте пізніше")
like_limiter = UserRateLimiter(200, 3600, "Забагато лайків, спробуйте пізніше")


def _like_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _stats(db: Session, master_ids: List[int]) -> dict:
    """{master_id: (середній рейтинг, кількість)} одним запитом."""
    if not master_ids:
        return {}
    rows = (db.query(models.MasterReview.master_id, func.avg(models.MasterReview.rating), func.count(models.MasterReview.id))
            .filter(models.MasterReview.master_id.in_(master_ids)).group_by(models.MasterReview.master_id).all())
    return {mid: (round(float(avg), 2), int(n)) for mid, avg, n in rows}


def _out(m: models.Master, stats: Optional[dict] = None, me: Optional[models.User] = None) -> schemas.MasterOut:
    avg, n = (stats or {}).get(m.id, (None, 0))
    partner = (m.tier or "free") == "partner"
    details = None
    if partner:
        try:
            details = schemas.MasterDetails(**(m.details or {}))
        except Exception:
            details = schemas.MasterDetails()
    return schemas.MasterOut(
        id=m.id, name=m.name, address=m.address, phone=m.phone or "",
        specialization=list(m.specialization or []), description=m.description or "",
        lat=m.lat, lng=m.lng, added_by=m.added_by.name if m.added_by else None, created_at=m.created_at,
        tier=m.tier or "free", rating_avg=avg, rating_count=n, owner=m.owner.name if m.owner else None,
        is_owner=bool(me and m.owner_id == me.id), details=details,
    )


@router.get("", response_model=List[schemas.MasterOut])
def list_masters(
    search: Optional[str] = Query(None, max_length=100),
    specialization: Optional[str] = Query(None, max_length=60),
    limit: int = Query(200, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    me: Optional[models.User] = Depends(auth.get_current_user_optional),
):
    q = db.query(models.Master).options(joinedload(models.Master.added_by), joinedload(models.Master.owner))
    if search:
        like = f"%{_like_escape(search.strip())}%"
        q = q.filter(or_(models.Master.name.ilike(like, escape="\\"), models.Master.address.ilike(like, escape="\\")))
    if specialization:
        needle = '%"' + _like_escape(specialization.strip()) + '"%'
        q = q.filter(cast(models.Master.specialization, String).like(needle, escape="\\"))
    rows = q.order_by(models.Master.created_at.desc()).offset(offset).limit(limit).all()
    stats = _stats(db, [m.id for m in rows])
    return [_out(m, stats, me) for m in rows]


@router.post("", response_model=schemas.MasterOut, status_code=201, dependencies=[Depends(master_limiter)])
def create_master(
    data: schemas.MasterCreate,
    current_user: models.User = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    m = models.Master(
        name=data.name.strip(), address=data.address.strip(), phone=(data.phone or "").strip(),
        specialization=[s.strip() for s in (data.specialization or []) if s and s.strip()],
        description=(data.description or "").strip(), lat=data.lat, lng=data.lng,
        added_by_id=current_user.id,
    )
    db.add(m)
    db.commit()
    db.refresh(m)
    return _out(m, {}, current_user)


@router.delete("/{master_id}", status_code=204)
def delete_master(
    master_id: int,
    current_user: models.User = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    m = db.query(models.Master).filter(models.Master.id == master_id).first()
    if not m:
        raise HTTPException(status_code=404, detail="СТО не знайдено")
    if m.added_by_id != current_user.id and not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Видалити може лише той, хто додав, або адміністратор")
    rids = [r for (r,) in db.query(models.MasterReview.id).filter(models.MasterReview.master_id == m.id)]
    if rids:     # у SQLite зовнішні ключі не каскадують, чистимо самі
        db.query(models.MasterReviewLike).filter(models.MasterReviewLike.review_id.in_(rids)).delete(synchronize_session=False)
        db.query(models.MasterReview).filter(models.MasterReview.id.in_(rids)).delete(synchronize_session=False)
    db.delete(m)
    db.commit()


# ====================== Відгуки ======================
def _get_master(db: Session, master_id: int) -> models.Master:
    m = db.query(models.Master).filter(models.Master.id == master_id).first()
    if not m:
        raise HTTPException(status_code=404, detail="СТО не знайдено")
    return m


def _can_review(m: models.Master, me: Optional[models.User]):
    """(можна?, причина). Автор записі й власник закладу не оцінюють власне СТО: так менше накруток."""
    if not me:
        return False, "Увійдіть, щоб залишити відгук"
    if m.added_by_id == me.id or m.owner_id == me.id:
        return False, "Власне СТО оцінювати не можна: відгуки залишають клієнти"
    return True, ""


def _review_out(r: models.MasterReview, likes: int, liked: bool, me: Optional[models.User]) -> schemas.ReviewOut:
    return schemas.ReviewOut(
        id=r.id, master_id=r.master_id, author=r.user.name if r.user else "видалений акаунт", rating=r.rating,
        text=r.text or "", created_at=r.created_at, updated_at=r.updated_at or r.created_at, likes=likes,
        liked_by_me=liked, mine=bool(me and r.user_id == me.id), reply=r.reply or "", reply_at=r.reply_at)


def _reviews_out(db: Session, rows: List[models.MasterReview], me: Optional[models.User]) -> List[schemas.ReviewOut]:
    ids = [r.id for r in rows]
    likes = {}
    mine = set()
    if ids:
        likes = dict(db.query(models.MasterReviewLike.review_id, func.count(models.MasterReviewLike.id))
                     .filter(models.MasterReviewLike.review_id.in_(ids)).group_by(models.MasterReviewLike.review_id).all())
        if me:
            mine = {rid for (rid,) in db.query(models.MasterReviewLike.review_id)
                    .filter(models.MasterReviewLike.review_id.in_(ids), models.MasterReviewLike.user_id == me.id)}
    return [_review_out(r, int(likes.get(r.id, 0)), r.id in mine, me) for r in rows]


@router.get("/{master_id}/reviews", response_model=schemas.ReviewsPage)
def list_reviews(
    master_id: int,
    sort: str = Query("top", pattern="^(top|new|high|low)$"),
    limit: int = Query(30, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    me: Optional[models.User] = Depends(auth.get_current_user_optional),
):
    m = _get_master(db, master_id)
    base = db.query(models.MasterReview).options(joinedload(models.MasterReview.user)).filter(models.MasterReview.master_id == m.id)
    avg, n = _stats(db, [m.id]).get(m.id, (None, 0))
    dist = {str(i): 0 for i in range(5, 0, -1)}
    for rating, cnt in db.query(models.MasterReview.rating, func.count(models.MasterReview.id)).filter(
            models.MasterReview.master_id == m.id).group_by(models.MasterReview.rating):
        dist[str(rating)] = int(cnt)
    like_cnt = (db.query(models.MasterReviewLike.review_id.label("rid"), func.count(models.MasterReviewLike.id).label("n"))
                .group_by(models.MasterReviewLike.review_id).subquery())
    q = base.outerjoin(like_cnt, like_cnt.c.rid == models.MasterReview.id)
    order = {
        "top": (func.coalesce(like_cnt.c.n, 0).desc(), models.MasterReview.created_at.desc()),
        "new": (models.MasterReview.created_at.desc(),),
        "high": (models.MasterReview.rating.desc(), models.MasterReview.created_at.desc()),
        "low": (models.MasterReview.rating.asc(), models.MasterReview.created_at.desc()),
    }[sort]
    rows = q.order_by(*order).offset(offset).limit(limit).all()
    can, why = _can_review(m, me)
    mine_row = None
    if me:
        mine_row = base.filter(models.MasterReview.user_id == me.id).first()
    mine_out = _reviews_out(db, [mine_row], me)[0] if mine_row else None
    return schemas.ReviewsPage(rating_avg=avg, rating_count=n, distribution=dist, can_review=can, cant_review_reason=why,
                               my_review=mine_out, reviews=_reviews_out(db, rows, me))


@router.put("/{master_id}/review", response_model=schemas.ReviewOut, dependencies=[Depends(review_limiter)])
def save_review(
    master_id: int,
    data: schemas.ReviewCreate,
    me: models.User = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    """Створює або змінює мій відгук на це СТО (один відгук від людини)."""
    m = _get_master(db, master_id)
    can, why = _can_review(m, me)
    if not can:
        raise HTTPException(status_code=403, detail=why)
    text = "\n".join(line.rstrip() for line in (data.text or "").strip().splitlines())
    r = db.query(models.MasterReview).filter_by(master_id=m.id, user_id=me.id).first()
    now = models.now_ms()
    if r:
        r.rating, r.text, r.updated_at = data.rating, text, now
    else:
        r = models.MasterReview(master_id=m.id, user_id=me.id, rating=data.rating, text=text, created_at=now, updated_at=now)
        db.add(r)
    db.commit()
    db.refresh(r)
    return _reviews_out(db, [r], me)[0]


@router.delete("/{master_id}/review", status_code=204)
def delete_my_review(master_id: int, me: models.User = Depends(auth.get_current_user), db: Session = Depends(get_db)):
    r = db.query(models.MasterReview).filter_by(master_id=master_id, user_id=me.id).first()
    if r:
        db.query(models.MasterReviewLike).filter_by(review_id=r.id).delete(synchronize_session=False)
        db.delete(r)
        db.commit()


def _review_or_404(db: Session, rid: int) -> models.MasterReview:
    r = db.query(models.MasterReview).options(joinedload(models.MasterReview.user)).filter(models.MasterReview.id == rid).first()
    if not r:
        raise HTTPException(status_code=404, detail="Відгук не знайдено")
    return r


@router.put("/reviews/{review_id}/like", status_code=204, dependencies=[Depends(like_limiter)])
def like_review(review_id: int, me: models.User = Depends(auth.get_current_user), db: Session = Depends(get_db)):
    r = _review_or_404(db, review_id)
    if r.user_id == me.id:
        raise HTTPException(status_code=403, detail="За власний відгук ставити лайк не можна")
    if not db.query(models.MasterReviewLike.id).filter_by(review_id=r.id, user_id=me.id).first():
        db.add(models.MasterReviewLike(review_id=r.id, user_id=me.id))
        db.commit()


@router.delete("/reviews/{review_id}/like", status_code=204, dependencies=[Depends(like_limiter)])
def unlike_review(review_id: int, me: models.User = Depends(auth.get_current_user), db: Session = Depends(get_db)):
    db.query(models.MasterReviewLike).filter_by(review_id=review_id, user_id=me.id).delete()
    db.commit()


def _is_place_owner(m: models.Master, me: models.User) -> bool:
    return m.owner_id == me.id or me.is_admin


@router.post("/reviews/{review_id}/reply", response_model=schemas.ReviewOut)
def reply_review(review_id: int, data: schemas.ReviewReply, me: models.User = Depends(auth.get_current_user), db: Session = Depends(get_db)):
    r = _review_or_404(db, review_id)
    m = _get_master(db, r.master_id)
    if not _is_place_owner(m, me):
        raise HTTPException(status_code=403, detail="Відповідати може лише підтверджений власник закладу")
    r.reply = " ".join(data.text.split())
    r.reply_at = models.now_ms()
    db.commit()
    return _reviews_out(db, [r], me)[0]


@router.delete("/reviews/{review_id}/reply", status_code=204)
def delete_reply(review_id: int, me: models.User = Depends(auth.get_current_user), db: Session = Depends(get_db)):
    r = _review_or_404(db, review_id)
    if not _is_place_owner(_get_master(db, r.master_id), me):
        raise HTTPException(status_code=403, detail="Недостатньо прав")
    r.reply, r.reply_at = "", None
    db.commit()


@router.put("/{master_id}/details", response_model=schemas.MasterOut)
def save_details(master_id: int, data: schemas.MasterDetails, me: models.User = Depends(auth.get_current_user), db: Session = Depends(get_db)):
    """Розширена сторінка: редагує підтверджений власник (або персонал); лише для партнерських СТО."""
    m = _get_master(db, master_id)
    if not _is_place_owner(m, me):
        raise HTTPException(status_code=403, detail="Редагувати сторінку може лише підтверджений власник закладу")
    if (m.tier or "free") != "partner":
        raise HTTPException(status_code=403, detail="Розширена сторінка доступна партнерським закладам")
    m.details = data.model_dump()
    db.commit()
    db.refresh(m)
    return _out(m, _stats(db, [m.id]), me)
