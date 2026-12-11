"""Відгуки на СТО, лайки, відповіді власника, партнерський статус. Запуск: python -m tests.smoke_sto_reviews"""
import os, sys, warnings, tempfile
warnings.filterwarnings("ignore")
os.environ.setdefault("DATABASE_URL", "sqlite:///" + os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ["AUTOSPILNOTA_ENV"] = "dev"
os.environ["AUTOSPILNOTA_DISABLE_RATELIMIT"] = "1"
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

ADD, U1, U2, U3, SITE = reg("Додав", "a@e.com"), reg("Клієнт1", "b@e.com"), reg("Клієнт2", "c@e.com"), reg("Клієнт3", "d@e.com"), reg("Власник", "o@e.com")
from app.database import SessionLocal
from app import models
with SessionLocal() as s:
    s.query(models.User).filter(models.User.name == "Власник").update({"role": "owner"}); s.commit()
OWNER = SITE
m = c.post("/masters", headers=ADD, json={"name": "СТО Тест", "address": "Київ", "lat": 50.4, "lng": 30.5, "specialization": ["Двигун"]}).json()
mid = m["id"]
ok(m["tier"] == "free" and m["rating_avg"] is None and m["rating_count"] == 0 and m["details"] is None, "нове СТО: free, без рейтингу, без розширених даних")

# ---------- відгуки ----------
rv = lambda h, body: c.put(f"/masters/{mid}/review", headers=h, json=body)
ok(c.put(f"/masters/{mid}/review", json={"rating": 5}).status_code == 401, "без входу відгук не залишити")
ok(rv(ADD, {"rating": 5}).status_code == 403, "той, хто додав СТО, не може його оцінювати")
ok(rv(U1, {"rating": 0}).status_code == 422 and rv(U1, {"rating": 6}).status_code == 422, "оцінка лише 1-5")
ok(rv(U1, {"rating": 5, "text": "x" * 1001}).status_code == 422, "текст до 1000 символів")
r1 = rv(U1, {"rating": 5, "text": "Швидко й чесно"}); ok(r1.status_code == 200 and r1.json()["mine"] and r1.json()["rating"] == 5, "відгук створено")
r2 = rv(U2, {"rating": 3, "text": "Нормально"}); r3 = rv(U3, {"rating": 4})
ms = [x for x in c.get("/masters").json() if x["id"] == mid][0]
ok(ms["rating_count"] == 3 and ms["rating_avg"] == 4.0, "середній рейтинг і кількість у списку СТО")
ok(rv(U1, {"rating": 1, "text": "Змінив думку"}).json()["rating"] == 1 and c.get(f"/masters/{mid}/reviews").json()["rating_count"] == 3, "повторний відгук оновлює, а не дублює")
rv(U1, {"rating": 5, "text": "Швидко й чесно"})

page = c.get(f"/masters/{mid}/reviews", headers=U2).json()
ok(page["rating_avg"] == 4.0 and page["distribution"] == {"5": 1, "4": 1, "3": 1, "2": 0, "1": 0}, "розподіл оцінок")
ok(page["my_review"]["rating"] == 3 and page["can_review"] is True, "мій відгук і право писати")
ok(c.get(f"/masters/{mid}/reviews", headers=ADD).json()["can_review"] is False, "автору додавання пояснюють, чому не можна")
ok(c.get(f"/masters/{mid}/reviews").json()["can_review"] is False and c.get(f"/masters/{mid}/reviews").json()["my_review"] is None, "гість читає, але не пише")

# ---------- лайки ----------
id1 = [x for x in page["reviews"] if x["author"] == "Клієнт1"][0]["id"]
ok(c.put(f"/masters/reviews/{id1}/like", headers=U1).status_code == 403, "за власний відгук лайк не ставиться")
ok(c.put(f"/masters/reviews/{id1}/like", headers=U2).status_code == 204 and c.put(f"/masters/reviews/{id1}/like", headers=U2).status_code == 204, "лайк (повторний не дублюється)")
c.put(f"/masters/reviews/{id1}/like", headers=U3)
top = c.get(f"/masters/{mid}/reviews?sort=top", headers=U2).json()["reviews"]
ok(top[0]["id"] == id1 and top[0]["likes"] == 2 and top[0]["liked_by_me"] is True, "відгук із лайками першим у «корисні»; мій лайк видно")
ok([x["rating"] for x in c.get(f"/masters/{mid}/reviews?sort=low").json()["reviews"]] == [3, 4, 5], "сортування «спершу низькі»")
ok(c.delete(f"/masters/reviews/{id1}/like", headers=U2).status_code == 204 and c.get(f"/masters/{mid}/reviews", headers=U2).json()["reviews"][0]["likes"] == 1, "лайк знімається")
ok(c.put("/masters/reviews/99999/like", headers=U2).status_code == 404, "лайк неіснуючого -> 404")

# ---------- відповідь власника і партнерство ----------
ok(c.post(f"/masters/reviews/{id1}/reply", headers=U2, json={"text": "Дякуємо"}).status_code == 403, "відповідати може лише власник закладу")
ok(c.put(f"/masters/{mid}/details", headers=U1, json={"about": "x"}).status_code == 403, "сторінку чужого СТО редагувати не можна")
ok(c.patch(f"/admin/masters/{mid}", headers=U1, json={"tier": "partner"}).status_code == 403, "статус партнера виставляє лише власник сайту")
ok(c.patch(f"/admin/masters/{mid}", headers=OWNER, json={"owner_name": "Немає такого"}).status_code == 404, "невідомий користувач -> 404")
up = c.patch(f"/admin/masters/{mid}", headers=OWNER, json={"tier": "partner", "owner_name": "Клієнт2"}).json()
ok(up["tier"] == "partner" and up["owner"] == "Клієнт2", "власник сайту робить СТО партнерським і призначає власника")
ok(rv(U2, {"rating": 5}).status_code == 403, "власник закладу не оцінює власне СТО")
ok(c.post(f"/masters/reviews/{id1}/reply", headers=U2, json={"text": "Дякуємо за відгук!"}).json()["reply"] == "Дякуємо за відгук!", "власник закладу відповідає на відгук")
ok([x for x in c.get(f"/masters/{mid}/reviews").json()["reviews"] if x["id"] == id1][0]["reply_at"] is not None, "відповідь власника видно всім")
bad = c.put(f"/masters/{mid}/details", headers=U2, json={"website": "javascript:alert(1)"}); ok(bad.status_code == 422, "небезпечний сайт відхиляється")
det = {"about": "Працюємо з 2010", "phones": ["+380501112233", "  ", "+380671112233"], "website": "https://sto.example", "hours": "Пн-Сб 9-19",
       "services": [{"name": "Діагностика", "price": "від 300 ₴"}, {"name": "Заміна ГРМ", "price": "від 2500 ₴"}], "telegram": "@sto_test"}
sv = c.put(f"/masters/{mid}/details", headers=U2, json=det)
ok(sv.status_code == 200 and sv.json()["details"]["phones"] == ["+380501112233", "+380671112233"] and len(sv.json()["details"]["services"]) == 2, "власник зберігає розширену сторінку (порожній номер відкинуто)")
lst = [x for x in c.get("/masters", headers=U2).json() if x["id"] == mid][0]
ok(lst["is_owner"] is True and lst["details"]["hours"] == "Пн-Сб 9-19" and [x for x in c.get("/masters").json() if x["id"] == mid][0]["is_owner"] is False, "is_owner лише для власника; деталі видно всім")
free = c.post("/masters", headers=ADD, json={"name": "Безкоштовне", "address": "Львів", "lat": 49.8, "lng": 24.0}).json()
c.patch(f"/admin/masters/{free['id']}", headers=OWNER, json={"owner_name": "Клієнт3"})
ok(c.put(f"/masters/{free['id']}/details", headers=U3, json={"about": "x"}).status_code == 403, "на безкоштовному СТО розширена сторінка недоступна")
ok(c.patch(f"/admin/masters/{mid}", headers=OWNER, json={"tier": "free"}).json()["tier"] == "free" and [x for x in c.get("/masters").json() if x["id"] == mid][0]["details"] is None, "після зняття партнерства деталі не віддаються")

# ---------- скарги й видалення ----------
ok(c.post("/reports", headers=U3, json={"kind": "review", "item_id": id1, "reason": "abuse"}).status_code == 201, "скарга на відгук")
ok(c.post("/reports", headers=U1, json={"kind": "review", "item_id": id1, "reason": "abuse"}).status_code == 400, "на власний відгук скаржитись не потрібно")
ok(c.delete(f"/admin/content/review/{id1}", headers=OWNER).status_code == 204 and c.get(f"/masters/{mid}/reviews").json()["rating_count"] == 2, "персонал видаляє відгук, рейтинг перераховується")
ok(c.delete(f"/masters/{mid}/review", headers=U2).status_code == 204 and c.get(f"/masters/{mid}/reviews").json()["rating_count"] == 1, "автор видаляє свій відгук")
ok(c.delete(f"/masters/{mid}", headers=ADD).status_code == 204 and c.get(f"/masters/{mid}/reviews").status_code == 404, "видалення СТО прибирає його відгуки")

print("\nПІДСУМОК:", "УСЕ ПРОЙШЛО" if fails == 0 else f"ПРОВАЛІВ: {fails}")
sys.exit(1 if fails else 0)
