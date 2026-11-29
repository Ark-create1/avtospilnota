"""Кімнати користувачів: створення, відкриті/закриті, учасники, пошук видимості, видалення, ліміти.
Запуск з кореня бекенду: python -m tests.smoke_user_rooms"""
import os, sys, warnings, tempfile
warnings.filterwarnings("ignore")
os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(tempfile.mkdtemp(), "test.db")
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

A, B, C = reg("Олег", "a@e.com"), reg("Іван", "b@e.com"), reg("Петро", "c@e.com")
def befriend(h1, h2):
    code = c.get("/friends/code", headers=h2).json()["code"]
    r = c.post("/friends/request", headers=h1, json={"code": code})
    assert r.status_code in (200, 201), r.text
    if r.json()["status"] == "pending":
        rid = c.get("/friends", headers=h2).json()["incoming"][0]["id"]
        assert c.post(f"/friends/{rid}/accept", headers=h2).status_code == 200
befriend(A, B)   # Олег і Іван друзі; Петро ні з ким

# ---- створення ----
ok(c.post("/chat/rooms", json={"title": "Тест"}).status_code == 401, "без входу кімнату не створити")
ok(c.post("/chat/rooms", headers=A, json={"title": "я"}).status_code == 422, "задуга коротка назва -> 422")
pub = c.post("/chat/rooms", headers=A, json={"title": "Skoda клуб", "description": "Для власників", "is_private": False})
ok(pub.status_code == 201 and pub.json()["user_room"] and pub.json()["mine"] and not pub.json()["is_private"] and pub.json()["owner"] == "Олег", "відкрита кімната створена")
prv = c.post("/chat/rooms", headers=A, json={"title": "Тільки свої", "is_private": True})
ok(prv.status_code == 201 and prv.json()["is_private"] and prv.json()["slug"].startswith("u-"), "закрита кімната створена")
ps, vs = pub.json()["slug"], prv.json()["slug"]
c.post("/chat/rooms", headers=A, json={"title": "Третя"})
ok(c.post("/chat/rooms", headers=A, json={"title": "Четверта"}).status_code == 409, "ліміт 3 власні кімнати")

# ---- видимість ----
slugs = lambda h=None: [r["slug"] for r in c.get("/chat/rooms", headers=h or {}).json()]
ok(ps in slugs() and vs not in slugs(), "гість бачить відкриту, але не закриту")
ok(vs in slugs(A) and vs not in slugs(B) and vs not in slugs(C), "закриту бачить лише власник")
ok(c.get(f"/chat?room={vs}", headers=B).status_code == 404, "не-учасник не читає закриту кімнату (404)")
ok(c.get(f"/chat?room={vs}").status_code == 404, "гість теж")
ok(c.post("/chat", headers=B, json={"room": vs, "text": "привіт"}).status_code == 404, "не-учасник не пише в закриту")

# ---- відкрита: пишуть усі увійшлі ----
ok(c.post("/chat", headers=C, json={"room": ps, "text": "привіт всім"}).status_code in (200, 201), "будь-хто пише у відкриту")
ok(len(c.get(f"/chat?room={ps}").json()) == 1, "гість читає відкриту")

# ---- учасники закритої ----
ok(c.post(f"/chat/rooms/{ps}/members", headers=A, json={"name": "Іван"}).status_code == 400, "у відкриту учасників не додають")
ok(c.post(f"/chat/rooms/{vs}/members", headers=B, json={"name": "Петро"}).status_code == 404, "не-учасник не додає")
ok(c.post(f"/chat/rooms/{vs}/members", headers=A, json={"name": "Петро"}).status_code == 403, "додати можна лише друга")
r = c.post(f"/chat/rooms/{vs}/members", headers=A, json={"name": "Іван"})
ok(r.status_code == 201 and r.json()["members"] == ["Олег", "Іван"], "друга додано")
ok(c.post(f"/chat/rooms/{vs}/members", headers=A, json={"name": "Іван"}).status_code == 409, "дубль -> 409")
ok(vs in slugs(B), "тепер Іван бачить закриту кімнату")
time.sleep(1.6)
ok(c.post("/chat", headers=B, json={"room": vs, "text": "Я тут"}).status_code in (200, 201), "учасник пише")
ok(len(c.get(f"/chat?room={vs}", headers=B).json()) == 1, "учасник читає")
ok(c.get(f"/chat/rooms/{vs}/members", headers=C).status_code == 404, "список учасників чужій людині недоступний")
ok(c.delete(f"/chat/rooms/{vs}/members/Олег", headers=A).status_code == 400, "власник не виходить, а видаляє кімнату")
ok(c.delete(f"/chat/rooms/{vs}/members/Олег", headers=B).status_code == 403, "учасник не прибирає власника")
ok(c.delete(f"/chat/rooms/{vs}/members/Іван", headers=B).status_code == 200 and vs not in slugs(B), "учасник виходить сам")
c.post(f"/chat/rooms/{vs}/members", headers=A, json={"name": "Іван"})
ok(c.delete(f"/chat/rooms/{vs}/members/Іван", headers=A).status_code == 200 and vs not in slugs(B), "власник прибирає учасника")

# ---- видалення ----
ok(c.delete(f"/chat/rooms/{ps}", headers=B).status_code == 403, "чужу відкриту кімнату не видалити")
ok(c.delete("/chat/rooms/general", headers=A).status_code == 403, "системну кімнату не видалити з чату")
ok(c.delete(f"/chat/rooms/{ps}", headers=A).status_code == 204 and ps not in slugs(), "власник видаляє кімнату")
ok(c.get(f"/chat?room={ps}").status_code == 404, "після видалення кімнати немає")
ok(c.post("/chat/rooms", headers=A, json={"title": "Нова після видалення"}).status_code == 201, "після видалення можна створити нову")

print("\nПІДСУМОК:", "УСЕ ПРОЙШЛО" if fails == 0 else f"ПРОВАЛІВ: {fails}")
sys.exit(1 if fails else 0)
