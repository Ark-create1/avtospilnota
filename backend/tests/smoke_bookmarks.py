"""Перевірка «Збереженого»: додавання, видалення, фільтри за типами й медіа, видалені матеріали, приватність.
Запуск з кореня бекенду: python -m tests.smoke_bookmarks"""
import os, sys, warnings, tempfile
warnings.filterwarnings("ignore")
os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(tempfile.mkdtemp(), "test.db")
os.environ["AUTOSPILNOTA_ENV"] = "dev"
os.environ["AUTOSPILNOTA_DISABLE_RATELIMIT"] = "1"
from fastapi.testclient import TestClient
from app.main import app
from app.database import SessionLocal
from app import models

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

oleg, ivan = reg("Олег", "oleg@e.com"), reg("Іван", "ivan@e.com")
q = c.post("/questions", headers=oleg, json={"title": "Стук ходової", "text": "Стукає спереду", "category": "Кузов та підвіска"}).json()
a = c.post(f"/questions/{q['id']}/answers", headers=ivan, json={"text": "Перевір втулки"}).json()
t_photo = c.post("/topics", headers=oleg, json={"title": "Фото двигуна", "text": "ось", "category": "Техніка", "photo_url": "https://example.com/e.jpg"}).json()
t_video = c.post("/topics", headers=oleg, json={"title": "Відео роботи", "text": "дивіться", "category": "Техніка", "youtube_id": "dQw4w9WgXcQ"}).json()
t_plain = c.post("/topics", headers=oleg, json={"title": "Просто тема", "category": "Офтопік"}).json()
car = c.post("/cars", headers=oleg, json={"make": "Audi", "model": "A6 C6", "engine_code": "BRE", "year": 2006, "mileage": 250000}).json()
entry = c.post(f"/cars/{car['id']}/entries", headers=oleg, json={"title": "Заміна ременя", "text": "зробили", "type": "repair", "cover": "https://example.com/c.jpg"})
master = c.post("/masters", headers=oleg, json={"name": "СТО Мотор", "address": "Київ", "lat": 50.4, "lng": 30.5, "specialization": ["Діагностика"]})
entry_id = entry.json().get("id") if entry.status_code < 300 else None
master_id = master.json().get("id") if master.status_code < 300 else None
ok(entry_id and master_id, f"тестові дані створено (entry {entry.status_code}, master {master.status_code})")

# --- фото авто та короткий список (для блоку «Мої авто») ---
cp = c.post("/cars", headers=oleg, json={"make": "BMW", "model": "E46", "photo": "https://example.com/bmw.jpg"})
ok(cp.status_code == 201 and cp.json()["photo"] == "https://example.com/bmw.jpg", "авто зі фото створюється")
ok(c.post("/cars", headers=oleg, json={"make": "BMW", "model": "E39", "photo": "javascript:alert(1)"}).status_code == 422, "небезпечне фото відхиляється")
br = c.get("/cars?owner=Олег&brief=true", headers=oleg).json()
ok(len(br) == 2 and all(x["entries"] == [] for x in br) and sorted(x["entries_count"] for x in br) == [0, 1], "короткий список: без записів, із лічильником")
ok(c.get(f"/cars/{car['id']}").json()["entries_count"] == 1, "повна картка авто має entries_count")

def save(h, kind, item_id): return c.post("/bookmarks", headers=h, json={"kind": kind, "item_id": item_id})
ok(c.get("/bookmarks").status_code == 401 and c.post("/bookmarks", json={"kind": "topic", "item_id": 1}).status_code == 401, "без входу закладки недоступні")
ok(save(ivan, "question", q["id"]).status_code == 201, "зберегти питання -> 201")
ok(save(ivan, "question", q["id"]).status_code == 200, "повторне збереження не дублює (200)")
ok(save(ivan, "question", 9999).status_code == 404, "неіснуючий матеріал -> 404")
ok(c.post("/bookmarks", headers=ivan, json={"kind": "hacker", "item_id": 1}).status_code == 422, "невідомий тип -> 422")
for kind, i in (("answer", a["id"]), ("topic", t_photo["id"]), ("topic", t_video["id"]), ("topic", t_plain["id"]),
                ("car", car["id"]), ("entry", entry_id), ("master", master_id)):
    assert save(ivan, kind, i).status_code == 201, (kind, i)

ids = c.get("/bookmarks/ids", headers=ivan).json()
ok(ids["question"] == [q["id"]] and len(ids["topic"]) == 3 and ids["car"] == [car["id"]], "ids: по типах")
ok(c.get("/bookmarks/ids", headers=oleg).json()["topic"] == [], "закладки приватні: в іншого користувача порожньо")

full = c.get("/bookmarks", headers=ivan).json()
cnt = full["counts"]
ok(cnt["all"] == 8 and cnt["topic"] == 3 and cnt["question"] == 1 and cnt["answer"] == 1 and cnt["master"] == 1, "лічильники вкладок")
ok(cnt["photo"] == 2 and cnt["video"] == 1, "фото: тема з фото + запис гаража; відео: тема з YouTube")
ok(full["items"][0]["kind"] == "master", "найновіше збережене першим")
ph = c.get("/bookmarks?media=photo", headers=ivan).json()
ok(ph["total"] == 2 and all(i["photo"] for i in ph["items"]), "фільтр «Фото»")
vd = c.get("/bookmarks?media=video", headers=ivan).json()
ok(vd["total"] == 1 and "youtube" in vd["items"][0]["thumb"], "фільтр «Відео»: мініатюра з YouTube")
tp = c.get("/bookmarks?kind=topic", headers=ivan).json()
ok(tp["total"] == 3 and all(i["kind"] == "topic" for i in tp["items"]), "фільтр за типом «Теми»")
pg = c.get("/bookmarks?limit=3&offset=0", headers=ivan).json()
ok(len(pg["items"]) == 3 and pg["total"] == 8, "пагінація")
ok(sum(1 for i in pg["items"] if i["thumb"]) == sum(1 for i in pg["items"] if i["photo"] or i["video"]), "мініатюри лише на поточній сторінці")
ok(c.get("/bookmarks?limit=1&offset=7", headers=ivan).json()["items"][0]["kind"] == "question", "остання сторінка: найстаріше збережене (питання)")

ok(c.delete(f"/bookmarks/topic/{t_plain['id']}", headers=ivan).status_code == 204, "видалити закладку -> 204")
ok(c.delete(f"/bookmarks/topic/{t_plain['id']}", headers=ivan).status_code == 204, "повторне видалення безпечне")
ok(c.get("/bookmarks", headers=ivan).json()["counts"]["topic"] == 2, "після видалення лічильник зменшився")

db = SessionLocal(); db.query(models.Topic).filter_by(id=t_video["id"]).delete(); db.commit(); db.close()
after = c.get("/bookmarks", headers=ivan).json()
ok(after["counts"]["topic"] == 1 and after["counts"]["video"] == 0, "видалена тема зникає зі збереженого")
ok(len(c.get("/bookmarks/ids", headers=ivan).json()["topic"]) == 1, "і закладка на неї прибирається з бази")

print("\nПІДСУМОК:", "УСЕ ПРОЙШЛО" if not fails else f"ПОМИЛОК: {fails}")
sys.exit(1 if fails else 0)
