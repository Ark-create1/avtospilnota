"""Перенос SQLite -> PostgreSQL. Потрібен справжній Postgres: задайте AUTOSPILNOTA_TEST_PG_URL
(порожня база з накатаними міграціями: alembic upgrade head). Без змінної тест пропускається.
Запуск з папки backend: python -m tests.smoke_migrate_data"""
import os, sys, warnings, tempfile
warnings.filterwarnings("ignore")
PG = os.environ.get("AUTOSPILNOTA_TEST_PG_URL")
if not PG:
    print("ПРОПУЩЕНО: не задано AUTOSPILNOTA_TEST_PG_URL (потрібен справжній PostgreSQL)")
    sys.exit(0)
SRC = os.path.join(tempfile.mkdtemp(), "src.db")
os.environ["DATABASE_URL"] = "sqlite:///" + SRC
os.environ["AUTOSPILNOTA_ENV"] = "dev"
os.environ["AUTOSPILNOTA_DISABLE_RATELIMIT"] = "1"
import time
from fastapi.testclient import TestClient
from app.main import app

c = TestClient(app)
fails = 0
def ok(cond, msg):
    global fails
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond: fails += 1

def reg(name, email):
    r = c.post("/auth/register", json={"name": name, "email": email, "password": "secret123"})
    assert r.status_code == 201, r.text
    return {"Authorization": "Bearer " + r.json()["access_token"]}

# ---- наповнюємо SQLite (як справжній проєкт) ----
A, B = reg("Олег", "a@e.com"), reg("Іван", "b@e.com")
q = c.post("/questions", headers=A, json={"title": "Питання про BRE", "text": "Текст питання тут", "category": "Двигун"}).json()
c.post(f"/questions/{q['id']}/answers", headers=B, json={"text": "Відповідь"})
c.post("/topics", headers=A, json={"title": "Тема про масла", "text": "Текст теми про масла", "category": "Двигун"})
car = c.post("/cars", headers=A, json={"make": "Audi", "model": "A6", "is_private": True}).json()
c.post(f"/cars/{car['id']}/entries", headers=A, json={"type": "project", "title": "Запис", "text": "Текст запису"})
c.post("/masters", headers=A, json={"name": "СТО", "address": "Прага", "lat": 50.1, "lng": 14.4, "specialization": ["VAG", "BMW"]})
c.post("/bookmarks", headers=B, json={"kind": "question", "item_id": q["id"]})
code = c.get("/friends/code", headers=B).json()["code"]
c.post("/friends/request", headers=A, json={"code": code})
room = c.post("/chat/rooms", headers=A, json={"title": "Моя кімната", "is_private": True}).json()
c.post("/chat", headers=A, json={"room": room["slug"], "text": "Привіт у кімнаті"})
c.put("/follows/Олег", headers=B)
c.post("/reports", headers=B, json={"kind": "question", "item_id": q["id"], "reason": "spam"})
c.put("/blocks/Олег", headers=B)
src_users = len(c.get("/admin/users", headers=A).json()) if False else 2

# ---- переносимо ----
from tools.sqlite_to_postgres import migrate
rep = migrate("sqlite:///" + SRC, PG, log=lambda *_: None)
ok(rep["users"] == (2, 2) and rep["questions"][1] == 1 and rep["cars"][1] == 1 and rep["chat_messages"][1] == 1, "кількості рядків збігаються")
ok(sum(v[1] for v in rep.values()) > 15, "перенесено багато таблиць: " + str(sum(v[1] for v in rep.values())) + " рядків")

# ---- перевіряємо дані вже в Postgres ----
from sqlalchemy import create_engine, text
e = create_engine(PG.replace("postgresql://", "postgresql+psycopg2://", 1))
with e.connect() as cn:
    ok(cn.execute(text("select is_private from cars")).scalar() is True, "булеві значення стали справжніми bool (is_private)")
    ok(cn.execute(text("select name from users order by id limit 1")).scalar() == "Олег", "кирилиця збережена")
    ok(set(cn.execute(text("select specialization from masters")).scalar()) == {"VAG", "BMW"}, "JSON-поле (спеціалізації) збережене")
    ok(cn.execute(text("select count(*) from chat_rooms")).scalar() == 8, "кімнати: 7 стандартних + 1 користувача, без дублів")
    ok(cn.execute(text("select count(*) from chat_room_members")).scalar() == 1, "учасники закритої кімнати")

# ---- застосунок працює на перенесеній базі, лічильники id продовжуються ----
os.environ["DATABASE_URL"] = PG
import importlib, app.database
importlib.reload(app.database)
import app.models; importlib.reload(app.models)
import app.main as m2; importlib.reload(m2)
c2 = TestClient(m2.app)
r = c2.post("/auth/login", json={"email": "a@e.com", "password": "secret123"})
ok(r.status_code == 200, "вхід під старим паролем працює на Postgres")
h = {"Authorization": "Bearer " + r.json()["access_token"]}
new = c2.post("/questions", headers=h, json={"title": "Нове питання після переносу", "text": "Текст нового питання", "category": "Двигун"})
ok(new.status_code == 201 and new.json()["id"] == q["id"] + 1, "нові записи отримують наступний id (без конфлікту ключів)")
ok(len(c2.get("/cars?owner=Олег", headers=h).json()) == 1, "приватне авто власник бачить")
ok(c2.get(f"/chat?room={room['slug']}", headers=h).json()[0]["text"] == "Привіт у кімнаті", "повідомлення закритої кімнати на місці")

# ---- повторний запуск у непорожню базу відмовляє ----
try:
    migrate("sqlite:///" + SRC, PG, log=lambda *_: None); refused = False
except SystemExit:
    refused = True
ok(refused, "у базу з користувачами повторно не переносить")

print("\nПІДСУМОК:", "УСЕ ПРОЙШЛО" if fails == 0 else f"ПРОВАЛІВ: {fails}")
sys.exit(1 if fails else 0)
