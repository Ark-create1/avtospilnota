"""Гараж: авто, записи бортжурналу, голосування за записи, стрічка білдів."""
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import String, cast, func, or_
from sqlalchemy.orm import Session, joinedload

from .. import models, schemas, auth, votes
from ..database import get_db
from ..ratelimit import UserRateLimiter
from ..models import now_ms

router = APIRouter(prefix="/cars", tags=["garage"])

car_limiter = UserRateLimiter(10, 86400, "Забагато авто за добу, спробуйте пізніше")
entry_limiter = UserRateLimiter(20, 3600, "Забагато записів за годину, спробуйте пізніше")
garage_router = APIRouter(prefix="/garage", tags=["garage"])

DAY_MS = 86_400_000
WINDOWS = {"week": 7 * DAY_MS, "month": 30 * DAY_MS}


def _like_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _money(e: models.CarEntry, show: bool) -> dict:
    """Суму, пробіг, категорію й дату роботи бачить лише власник авто."""
    if not show:
        return {}
    return dict(cost=float(e.cost) if e.cost is not None else None, currency=e.currency or "UAH",
                mileage=e.mileage, category=e.category or "", spent_at=e.spent_at)


def _entry_out(e: models.CarEntry, score: int, mine: int, show_money: bool = False) -> schemas.CarEntryOut:
    return schemas.CarEntryOut(
        id=e.id, type=e.type or "repair", title=e.title, text=e.text or "", cover=e.cover or "",
        tags=list(e.tags or []), timestamp=e.timestamp,
        score=score, my_vote=mine, liked_by_me=mine > 0, disliked_by_me=mine < 0,
        **_money(e, show_money),
    )


def _car_out(car: models.Car, db: Session, me: Optional[models.User], brief: bool = False) -> schemas.CarOut:
    if brief:   # для списків: без записів і голосів, лише їх кількість (записи несуть важкі фото)
        return schemas.CarOut(
            id=car.id, owner=car.owner.name, make=car.make, model=car.model,
            engine_code=car.engine_code or "", year=car.year, mileage=car.mileage or 0, photo=car.photo or "",
            created_at=car.created_at, entries_count=len([e for e in car.entries if not e.expense_only]), entries=[], is_private=bool(car.is_private),
        )
    entries = sorted([e for e in car.entries if not e.expense_only], key=lambda e: e.timestamp, reverse=True)   # швидкі витрати в блог не потрапляють
    ids = [e.id for e in entries]
    sc = votes.scores(db, "entry", ids)
    mine = votes.my_votes(db, me, "entry", ids)
    return schemas.CarOut(
        id=car.id, owner=car.owner.name, make=car.make, model=car.model,
        engine_code=car.engine_code or "", year=car.year, mileage=car.mileage or 0, photo=car.photo or "",
        created_at=car.created_at, entries_count=len(entries), is_private=bool(car.is_private),
        entries=[_entry_out(e, sc.get(e.id, 0), mine.get(e.id, 0), bool(me and me.id == car.owner_id)) for e in entries],
    )


def _car_visible(car: models.Car, me: Optional[models.User]) -> bool:
    """Приватне авто бачить лише власник (персонал теж ні; видалити його персонал може, але не переглядати)."""
    return not car.is_private or bool(me and car.owner_id == me.id)


def _load_car(db: Session, car_id: int) -> models.Car:
    car = (
        db.query(models.Car)
        .options(joinedload(models.Car.owner), joinedload(models.Car.entries))
        .filter(models.Car.id == car_id)
        .first()
    )
    if not car:
        raise HTTPException(status_code=404, detail="Авто не знайдено")
    return car


@router.get("", response_model=List[schemas.CarOut])
def list_cars(
    owner: Optional[str] = None,
    limit: int = Query(30, ge=1, le=100),
    offset: int = Query(0, ge=0),
    brief: bool = Query(False, description="без записів (швидко): лише лічильник entries_count"),
    db: Session = Depends(get_db),
    me: Optional[models.User] = Depends(auth.get_current_user_optional),
):
    q = db.query(models.Car).options(joinedload(models.Car.owner), joinedload(models.Car.entries))
    q = q.filter(models.Car.is_private == False) if not me else q.filter(  # noqa: E712
        or_(models.Car.is_private == False, models.Car.owner_id == me.id))  # noqa: E712
    if owner:
        q = q.join(models.User, models.User.id == models.Car.owner_id).filter(models.User.name == owner)
    cars = q.order_by(models.Car.created_at.desc()).offset(offset).limit(limit).all()
    return [_car_out(c, db, me, brief) for c in cars]


@router.post("", response_model=schemas.CarOut, status_code=201, dependencies=[Depends(car_limiter)])
def create_car(
    data: schemas.CarCreate,
    current_user: models.User = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    car = models.Car(
        owner_id=current_user.id, make=data.make.strip(), model=data.model.strip(),
        engine_code=(data.engine_code or "").strip(), year=data.year, mileage=data.mileage or 0,
        photo=data.photo or "", is_private=data.is_private,
    )
    db.add(car)
    db.commit()
    return _car_out(_load_car(db, car.id), db, current_user)


@router.get("/{car_id}", response_model=schemas.CarOut)
def get_car(
    car_id: int,
    db: Session = Depends(get_db),
    me: Optional[models.User] = Depends(auth.get_current_user_optional),
):
    car = _load_car(db, car_id)
    if not _car_visible(car, me):
        raise HTTPException(status_code=404, detail="Авто не знайдено")
    return _car_out(car, db, me)


@router.patch("/{car_id}", response_model=schemas.CarOut)
def update_car(
    car_id: int,
    data: schemas.CarUpdate,
    current_user: models.User = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    """Зробити авто приватним (бачить лише власник) або знову публічним."""
    car = _load_car(db, car_id)
    if car.owner_id != current_user.id:
        raise HTTPException(status_code=403, detail="Змінювати авто може лише власник")
    car.is_private = data.is_private
    db.commit()
    return _car_out(_load_car(db, car_id), db, current_user)


@router.delete("/{car_id}", status_code=204)
def delete_car(
    car_id: int,
    current_user: models.User = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    car = _load_car(db, car_id)
    if car.owner_id != current_user.id and not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Видалити авто може лише власник або адміністратор")
    votes.clear_votes(db, "entry", [e.id for e in car.entries])
    db.delete(car)
    db.commit()


@router.post("/{car_id}/entries", response_model=schemas.CarEntryOut, status_code=201, dependencies=[Depends(entry_limiter)])
def add_entry(
    car_id: int,
    data: schemas.CarEntryCreate,
    current_user: models.User = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    car = db.query(models.Car).filter(models.Car.id == car_id).first()
    if not car:
        raise HTTPException(status_code=404, detail="Авто не знайдено")
    if car.owner_id != current_user.id:
        raise HTTPException(status_code=403, detail="Додавати записи може лише власник авто")
    entry = models.CarEntry(
        car_id=car.id, type=data.type, title=data.title.strip(), text=(data.text or "").strip(),
        cover=data.cover or "", tags=data.tags or [],
        cost=data.cost, currency=data.currency, mileage=data.mileage, category=data.category,
        spent_at=data.spent_at, expense_only=data.expense_only,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return _entry_out(entry, 0, 0, True)


@router.delete("/{car_id}/entries/{entry_id}", status_code=204)
def delete_entry(
    car_id: int,
    entry_id: int,
    current_user: models.User = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    car = db.query(models.Car).filter(models.Car.id == car_id).first()
    entry = db.query(models.CarEntry).filter(models.CarEntry.id == entry_id, models.CarEntry.car_id == car_id).first()
    if not car or not entry:
        raise HTTPException(status_code=404, detail="Запис не знайдено")
    if car.owner_id != current_user.id and not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Видалити запис може лише власник або адміністратор")
    votes.clear_votes(db, "entry", [entry.id])
    db.delete(entry)
    db.commit()


@router.post("/{car_id}/entries/{entry_id}/vote", response_model=schemas.VoteResult)
def vote_entry(
    car_id: int,
    entry_id: int,
    data: schemas.VoteRequest,
    current_user: models.User = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    """vote: 1, -1 або 0 (зняти голос)."""
    car = db.query(models.Car).filter(models.Car.id == car_id).first()
    entry = db.query(models.CarEntry).filter(models.CarEntry.id == entry_id, models.CarEntry.car_id == car_id).first()
    if not car or not entry or car.is_private or entry.expense_only:
        raise HTTPException(status_code=404, detail="Запис не знайдено")
    if car.owner_id == current_user.id:
        raise HTTPException(status_code=403, detail="За свій запис голосувати не можна")
    votes.set_vote(db, current_user.id, "entry", entry.id, data.vote)
    return schemas.VoteResult(score=votes.scores(db, "entry", [entry.id]).get(entry.id, 0), my_vote=data.vote)


# ====================== Стрічка гаража ======================
def _feed_query(db: Session, public_only: bool = True):
    score_sq = (
        db.query(models.Vote.target_id.label("tid"), func.sum(models.Vote.value).label("score"))
        .filter(models.Vote.target_type == "entry")
        .group_by(models.Vote.target_id)
        .subquery()
    )
    score_col = func.coalesce(score_sq.c.score, 0)
    q = (
        db.query(models.CarEntry, models.Car, models.User, score_col.label("score"))
        .join(models.Car, models.Car.id == models.CarEntry.car_id)
        .join(models.User, models.User.id == models.Car.owner_id)
        .outerjoin(score_sq, score_sq.c.tid == models.CarEntry.id)
    )
    q = q.filter(models.CarEntry.expense_only == False)  # noqa: E712  (швидкі витрати лише у «Сервісній історії»)
    if public_only:
        q = q.filter(models.Car.is_private == False)  # noqa: E712  (стрічка показує лише публічні авто)
    return q, score_col


def _feed_out(rows, db: Session, me: Optional[models.User]) -> List[schemas.FeedEntryOut]:
    ids = [e.id for e, _, _, _ in rows]
    mine = votes.my_votes(db, me, "entry", ids)
    out = []
    for e, car, owner, score in rows:
        m = mine.get(e.id, 0)
        out.append(schemas.FeedEntryOut(
            id=e.id, type=e.type or "repair", title=e.title, text=e.text or "", cover=e.cover or "",
            tags=list(e.tags or []), timestamp=e.timestamp, score=int(score or 0),
            my_vote=m, liked_by_me=m > 0, disliked_by_me=m < 0,
            car_id=car.id, car_make=car.make, car_model=car.model,
            engine_code=car.engine_code or "", owner=owner.name,
            **_money(e, bool(me and me.id == car.owner_id)),
        ))
    return out


@garage_router.get("/feed", response_model=List[schemas.FeedEntryOut])
def garage_feed(
    type: Optional[Literal["repair", "tuning", "project"]] = None,
    sort: Literal["new", "week", "month", "all"] = "new",
    search: Optional[str] = Query(None, max_length=100),
    tag: Optional[str] = Query(None, max_length=40),
    following: bool = Query(False, description="лише автори, на яких підписаний користувач"),
    limit: int = Query(30, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    me: Optional[models.User] = Depends(auth.get_current_user_optional),
):
    """sort=new — за часом; week/month/all — за рейтингом (week/month обмежують період запису)."""
    q, score_col = _feed_query(db)
    if following:
        if not me:
            return []
        q = q.filter(models.Car.owner_id.in_(
            db.query(models.AuthorFollow.author_id).filter(models.AuthorFollow.follower_id == me.id)))
    if type:
        q = q.filter(models.CarEntry.type == type)
    if search:
        like = f"%{_like_escape(search.strip())}%"
        q = q.filter(or_(
            models.CarEntry.title.ilike(like, escape="\\"),
            models.User.name.ilike(like, escape="\\"),
            models.Car.make.ilike(like, escape="\\"),
            models.Car.model.ilike(like, escape="\\"),
            models.Car.engine_code.ilike(like, escape="\\"),
        ))
    if tag:
        needle = '%"' + _like_escape(tag.strip().lower()) + '"%'
        q = q.filter(cast(models.CarEntry.tags, String).like(needle, escape="\\"))
    if sort in WINDOWS:
        q = q.filter(models.CarEntry.timestamp >= now_ms() - WINDOWS[sort])

    if sort == "new":
        q = q.order_by(models.CarEntry.timestamp.desc())
    else:
        q = q.order_by(score_col.desc(), models.CarEntry.timestamp.desc())
    rows = q.offset(offset).limit(limit).all()
    return _feed_out(rows, db, me)


@garage_router.get("/build-of-week", response_model=Optional[schemas.FeedEntryOut])
def build_of_week(
    db: Session = Depends(get_db),
    me: Optional[models.User] = Depends(auth.get_current_user_optional),
):
    """Найкращий за рейтингом тюнінг або проєкт за 7 днів (лише з додатним рахунком)."""
    q, score_col = _feed_query(db)
    row = (
        q.filter(models.CarEntry.type != "repair", models.CarEntry.timestamp >= now_ms() - 7 * DAY_MS, score_col > 0)
        .order_by(score_col.desc(), models.CarEntry.timestamp.desc())
        .first()
    )
    if not row:
        return None
    return _feed_out([row], db, me)[0]


@garage_router.get("/tags", response_model=List[str])
def popular_tags(limit: int = Query(20, ge=1, le=50), db: Session = Depends(get_db)):
    """Найчастіші теги серед останніх 500 записів — для фільтра у стрічці."""
    rows = (db.query(models.CarEntry.tags).join(models.Car, models.Car.id == models.CarEntry.car_id)
            .filter(models.Car.is_private == False, models.CarEntry.expense_only == False)  # noqa: E712
            .order_by(models.CarEntry.timestamp.desc()).limit(500).all())
    counts: dict = {}
    for (tags,) in rows:
        for t in tags or []:
            counts[t] = counts.get(t, 0) + 1
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    return [t for t, _ in ranked[:limit]]


@garage_router.get("/stats", response_model=schemas.GarageStats)
def garage_stats(db: Session = Depends(get_db)):
    return schemas.GarageStats(
        entries=db.query(func.count(models.CarEntry.id)).join(models.Car, models.Car.id == models.CarEntry.car_id)
        .filter(models.Car.is_private == False, models.CarEntry.expense_only == False).scalar() or 0,  # noqa: E712
        cars=db.query(func.count(models.Car.id)).filter(models.Car.is_private == False).scalar() or 0,  # noqa: E712
        owners=db.query(func.count(func.distinct(models.Car.owner_id))).filter(models.Car.is_private == False).scalar() or 0,  # noqa: E712
    )


@garage_router.get("/entries/{entry_id}", response_model=schemas.EntryDetailOut)
def entry_detail(
    entry_id: int,
    db: Session = Depends(get_db),
    me: Optional[models.User] = Depends(auth.get_current_user_optional),
):
    """Один запис бортжурналу для сторінки допису. Запис приватного авто бачить лише його власник."""
    q, _ = _feed_query(db, public_only=False)
    row = q.filter(models.CarEntry.id == entry_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Запис не знайдено")
    entry, car, owner, _score = row
    if not _car_visible(car, me):
        raise HTTPException(status_code=404, detail="Запис не знайдено")
    base = _feed_out([row], db, me)[0]

    def nav(e):
        return schemas.EntryNavOut(id=e.id, title=e.title, cover=e.cover or "", type=e.type or "repair", timestamp=e.timestamp)

    siblings = (db.query(models.CarEntry).filter(models.CarEntry.car_id == car.id, models.CarEntry.expense_only == False)  # noqa: E712
                .order_by(models.CarEntry.timestamp.desc(), models.CarEntry.id.desc()).all())
    idx = next((i for i, e in enumerate(siblings) if e.id == entry.id), 0)
    newer = siblings[idx - 1] if idx > 0 else None
    older = siblings[idx + 1] if idx + 1 < len(siblings) else None
    more = [e for e in siblings if e.id != entry.id][:4]
    return schemas.EntryDetailOut(
        **base.model_dump(), car_photo=car.photo or "", car_year=car.year,
        owner_is_me=bool(me and me.id == car.owner_id),
        prev=nav(older) if older else None, next=nav(newer) if newer else None, more=[nav(e) for e in more])


@garage_router.get("/expenses", response_model=schemas.ExpensesOut)
def my_expenses(me: models.User = Depends(auth.get_current_user), db: Session = Depends(get_db)):
    """Сервісна історія: витрати власника за записами бортжурналів (лише його авто, включно з приватними).
    Валюти не змішуються: для кожної окремі підсумки."""
    from datetime import datetime, timezone
    rows = (db.query(models.CarEntry, models.Car).join(models.Car, models.Car.id == models.CarEntry.car_id)
            .filter(models.Car.owner_id == me.id, models.CarEntry.cost.isnot(None)).all())
    now = datetime.now(timezone.utc)
    months = []
    y, m = now.year, now.month
    for _ in range(12):
        months.append(f"{y:04d}-{m:02d}")
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    months.reverse()

    by_cur = {}
    items = []
    for e, car in rows:
        when = e.spent_at or e.timestamp or 0
        dt = datetime.fromtimestamp(when / 1000, tz=timezone.utc)
        cur = e.currency or "UAH"
        cost = float(e.cost)
        b = by_cur.setdefault(cur, {"total": 0.0, "year": 0.0, "count": 0, "cat": {}, "month": {k: 0.0 for k in months}, "cars": {}})
        b["total"] += cost
        b["count"] += 1
        if dt.year == now.year:
            b["year"] += cost
        cat = e.category or "other"
        b["cat"][cat] = round(b["cat"].get(cat, 0.0) + cost, 2)
        key = f"{dt.year:04d}-{dt.month:02d}"
        if key in b["month"]:
            b["month"][key] += cost
        c = b["cars"].setdefault(car.id, {"name": f"{car.make} {car.model}", "total": 0.0, "count": 0, "mil": []})
        c["total"] += cost
        c["count"] += 1
        if e.mileage is not None:
            c["mil"].append(e.mileage)
        items.append(schemas.ExpenseItemOut(
            id=e.id, car_id=car.id, car_name=f"{car.make} {car.model}", title=e.title, cost=cost, currency=cur,
            category=e.category or "", mileage=e.mileage, when=when, expense_only=bool(e.expense_only)))
    items.sort(key=lambda i: i.when, reverse=True)

    currencies = []
    for cur, b in sorted(by_cur.items(), key=lambda kv: -kv[1]["total"]):
        per_car = []
        for cid, c in sorted(b["cars"].items(), key=lambda kv: -kv[1]["total"]):
            lo, hi = (min(c["mil"]), max(c["mil"])) if c["mil"] else (None, None)
            per1000 = round(c["total"] / (hi - lo) * 1000, 2) if lo is not None and hi - lo >= 1000 else None
            per_car.append(schemas.CarExpenseOut(car_id=cid, name=c["name"], total=round(c["total"], 2), count=c["count"],
                                                 min_mileage=lo, max_mileage=hi, per_1000km=per1000))
        currencies.append(schemas.ExpenseCurrencyOut(
            currency=cur, total=round(b["total"], 2), year_total=round(b["year"], 2), count=b["count"],
            by_category=b["cat"], by_month=[schemas.MonthTotal(month=k, total=round(v, 2)) for k, v in b["month"].items()],
            per_car=per_car))
    return schemas.ExpensesOut(currencies=currencies, items=items[:100])
