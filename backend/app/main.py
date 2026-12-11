"""Точка входу: python -m uvicorn app.main:app --reload"""
import os
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from .database import Base, engine
from . import models  # noqa: F401  (реєструє моделі для create_all / Alembic)
from .routers import auth, users, questions, topics, cars, masters, chat, admin, bookmarks, friends, dm, follows, blocks, reports

IS_DEV = os.environ.get("AUTOSPILNOTA_ENV") == "dev"

# У розробці таблиці створюються автоматично. На продакшені схемою керують міграції: alembic upgrade head


def _dev_upgrade_schema():
    """Лише для розробки на SQLite: create_all не змінює вже існуючі таблиці, тому стара локальна база
    (з колонкою is_admin) без цього падала б після появи ролей. На продакшені це робить міграція 0004."""
    if engine.dialect.name != "sqlite":
        return
    from sqlalchemy import inspect, text
    insp = inspect(engine)
    if "users" not in insp.get_table_names():
        return
    cols = {c["name"] for c in insp.get_columns("users")}
    try:
        with engine.begin() as conn:
            if "role" not in cols:
                conn.execute(text("ALTER TABLE users ADD COLUMN role VARCHAR(20) NOT NULL DEFAULT 'user'"))
                if "is_admin" in cols:
                    conn.execute(text("UPDATE users SET role = 'owner' WHERE is_admin = 1"))
            if "is_banned" not in cols:
                conn.execute(text("ALTER TABLE users ADD COLUMN is_banned BOOLEAN NOT NULL DEFAULT 0"))
            if "is_admin" in cols:
                conn.execute(text("ALTER TABLE users DROP COLUMN is_admin"))
    except Exception as e:  # стара SQLite без DROP COLUMN тощо
        print("[dev] Не вдалося оновити локальну базу автоматично:", e)
        print("[dev] Видаліть backend/app.db (дані розробки зникнуть) і запустіть знову.")
    try:  # секретний код друга (на продакшені це міграція 0008)
        if "friend_code" not in cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE users ADD COLUMN friend_code VARCHAR(16)"))
                conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_users_friend_code ON users (friend_code)"))
    except Exception as e:
        print("[dev] Не вдалося додати users.friend_code:", e)
    try:  # кімната повідомлення чату (на продакшені це міграція 0007)
        if "chat_messages" in insp.get_table_names() and "room_id" not in {c["name"] for c in insp.get_columns("chat_messages")}:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE chat_messages ADD COLUMN room_id INTEGER REFERENCES chat_rooms(id)"))
    except Exception as e:
        print("[dev] Не вдалося додати chat_messages.room_id:", e)
    try:  # кімнати користувачів (на продакшені це міграція 0009)
        if "chat_rooms" in insp.get_table_names():
            room_cols = {c["name"] for c in insp.get_columns("chat_rooms")}
            with engine.begin() as conn:
                if "owner_id" not in room_cols:
                    conn.execute(text("ALTER TABLE chat_rooms ADD COLUMN owner_id INTEGER REFERENCES users(id)"))
                if "is_private" not in room_cols:
                    conn.execute(text("ALTER TABLE chat_rooms ADD COLUMN is_private BOOLEAN NOT NULL DEFAULT 0"))
    except Exception as e:
        print("[dev] Не вдалося додати колонки кімнат користувачів:", e)
    try:  # партнерські СТО (на продакшені це міграція 0013)
        if "masters" in insp.get_table_names():
            mc = {c["name"] for c in insp.get_columns("masters")}
            with engine.begin() as conn:
                if "tier" not in mc:
                    conn.execute(text("ALTER TABLE masters ADD COLUMN tier VARCHAR(10) NOT NULL DEFAULT 'free'"))
                if "owner_id" not in mc:
                    conn.execute(text("ALTER TABLE masters ADD COLUMN owner_id INTEGER REFERENCES users(id)"))
                if "details" not in mc:
                    conn.execute(text("ALTER TABLE masters ADD COLUMN details JSON"))
    except Exception as e:
        print("[dev] Не вдалося додати колонки СТО:", e)
    try:  # аватар і витрати (на продакшені це міграція 0012)
        names = insp.get_table_names()
        adds = []
        if "users" in names and "avatar" not in {c["name"] for c in insp.get_columns("users")}:
            adds.append("ALTER TABLE users ADD COLUMN avatar TEXT NOT NULL DEFAULT ''")
        if "car_entries" in names:
            ec = {c["name"] for c in insp.get_columns("car_entries")}
            for col, ddl in (("cost", "NUMERIC(12, 2)"), ("currency", "VARCHAR(3) NOT NULL DEFAULT 'UAH'"),
                             ("mileage", "INTEGER"), ("category", "VARCHAR(20) NOT NULL DEFAULT ''"), ("spent_at", "BIGINT"),
                             ("expense_only", "BOOLEAN NOT NULL DEFAULT 0")):
                if col not in ec:
                    adds.append(f"ALTER TABLE car_entries ADD COLUMN {col} {ddl}")
        with engine.begin() as conn:
            for stmt in adds:
                conn.execute(text(stmt))
    except Exception as e:
        print("[dev] Не вдалося додати колонки аватара/витрат:", e)
    try:  # приватні авто (на продакшені це міграція 0010)
        if "cars" in insp.get_table_names() and "is_private" not in {c["name"] for c in insp.get_columns("cars")}:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE cars ADD COLUMN is_private BOOLEAN NOT NULL DEFAULT 0"))
    except Exception as e:
        print("[dev] Не вдалося додати cars.is_private:", e)
    try:  # фото авто (на продакшені це міграція 0006)
        if "cars" in insp.get_table_names() and "photo" not in {c["name"] for c in insp.get_columns("cars")}:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE cars ADD COLUMN photo TEXT DEFAULT ''"))
    except Exception as e:
        print("[dev] Не вдалося додати cars.photo:", e)


if IS_DEV:
    Base.metadata.create_all(bind=engine)
    _dev_upgrade_schema()

try:  # стандартні кімнати чату (на продакшені їх створює міграція 0007, тут лише страховка)
    from .chat_rooms import ensure_default_rooms
    ensure_default_rooms()
except Exception as e:
    print("[chat] Не вдалося підготувати кімнати чату:", e)

try:  # коди друзів для користувачів, створених до цієї функції (на продакшені їх видає міграція 0008)
    from .friend_codes import ensure_friend_codes
    ensure_friend_codes()
except Exception as e:
    print("[friends] Не вдалося видати коди друзів:", e)

app = FastAPI(title="АвтоСпільнота API")

# CORS: з яких адрес фронтенд може звертатися до API (через кому). Токен передається в заголовку, не в cookie.
_default_origins = "http://localhost:5500,http://127.0.0.1:5500,http://localhost:8000,http://127.0.0.1:8000,http://localhost:3000"
origins = [o.strip() for o in os.environ.get("AUTOSPILNOTA_CORS_ORIGINS", _default_origins).split(",") if o.strip()]
if IS_DEV:
    origins.append("null")  # сторінки, відкриті прямо з диска (file://)

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

for r in (auth.router, users.router, questions.router, topics.router, cars.router, cars.garage_router, masters.router, chat.router, admin.router, bookmarks.router, friends.router, dm.router, follows.router, blocks.router, reports.router):
    app.include_router(r)


@app.get("/health", tags=["service"])
def health():
    return {"status": "ok"}

# ====================== САЙТ (html/css/js) З ТОГО Ж СЕРВЕРА ======================
# Сайт і API на одній адресі: фронтенд викликає /api/..., а тут префікс /api прибирається.
@app.middleware("http")
async def _strip_api_prefix(request, call_next):
    path = request.scope["path"]
    if path.startswith("/api/"):
        request.scope["path"] = path[4:]
        raw = request.scope.get("raw_path")
        if raw and raw.startswith(b"/api/"):
            request.scope["raw_path"] = raw[4:]
    return await call_next(request)


class SiteFiles(StaticFiles):
    """Віддає лише файли сайту. Код бекенду, база (.db), .py, .md, .bat тощо недоступні."""
    ALLOWED = {".html", ".css", ".js", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg", ".ico", ".woff", ".woff2", ".json"}
    BLOCKED_DIRS = {"backend", "venv", ".venv", ".git", "node_modules", "__pycache__"}

    async def get_response(self, path, scope):
        parts = [x for x in path.replace("\\", "/").split("/") if x]
        ext = os.path.splitext(path)[1].lower()
        if (parts and parts[0].lower() in self.BLOCKED_DIRS) or (ext and ext not in self.ALLOWED):
            raise HTTPException(status_code=404)
        return await super().get_response(path, scope)


def _find_site_dir():
    """Папка із index.html: AUTOSPILNOTA_SITE_DIR, або backend/site, або коренева папка проєкту (над backend)."""
    here = os.path.dirname(os.path.abspath(__file__))
    backend_dir = os.path.dirname(here)
    for d in (os.environ.get("AUTOSPILNOTA_SITE_DIR"), os.path.join(backend_dir, "site"), os.path.dirname(backend_dir)):
        if d and os.path.isfile(os.path.join(d, "index.html")):
            return d
    return None


_site_dir = _find_site_dir()
if _site_dir:
    app.mount("/", SiteFiles(directory=_site_dir, html=True), name="site")  # має бути останнім: маршрути API мають пріоритет
