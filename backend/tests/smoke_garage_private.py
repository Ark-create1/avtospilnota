"""Приватні авто (бачить лише власник) і підписки на авторів.
Запуск з кореня бекенду: python -m tests.smoke_garage_private"""
import os, sys, warnings, tempfile
warnings.filterwarnings("ignore")
os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(tempfile.mkdtemp(), "test.db")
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

A, B, C = reg("Олег", "a@e.com"), reg("Іван", "b@e.com"), reg("Петро", "c@e.com")

pub = c.post("/cars", headers=A, json={"make": "Audi", "model": "A6", "engine_code": "BRE"}).json()
prv = c.post("/cars", headers=A, json={"make": "BMW", "model": "E90", "is_private": True}).json()
ok(prv["is_private"] and not pub["is_private"], "авто створюється з прапорцем приватності")
for car, t in ((pub, "Публічний запис"), (prv, "Секретний запис")):
    assert c.post(f"/cars/{car['id']}/entries", headers=A, json={"type": "project", "title": t, "text": "x"}).status_code == 201
prv_entry = c.get(f"/cars/{prv['id']}", headers=A).json()["entries"][0]["id"]

# ---- видимість приватного авто ----
ok(c.get(f"/cars/{prv['id']}", headers=A).status_code == 200, "власник бачить своє приватне авто")
ok(c.get(f"/cars/{prv['id']}", headers=B).status_code == 404 and c.get(f"/cars/{prv['id']}").status_code == 404, "інші й гості: 404")
ok(c.get(f"/cars/{pub['id']}", headers=B).status_code == 200, "публічне авто бачать усі")
mk = lambda h=None: [x["make"] for x in c.get("/cars?owner=Олег", headers=h or {}).json()]
ok(sorted(mk(A)) == ["Audi", "BMW"] and mk(B) == ["Audi"] and mk() == ["Audi"], "список авто: власник бачить обидва, інші лише публічне")
titles = lambda h=None: [e["title"] for e in c.get("/garage/feed", headers=h or {}).json()]
ok(titles(A) == ["Публічний запис"] and titles(B) == ["Публічний запис"], "стрічка гаража не містить записів приватного авто (навіть власнику)")
ok(c.get("/garage/stats").json() == {"entries": 1, "cars": 1, "owners": 1}, "статистика гаража рахує лише публічне")
ok(c.post(f"/cars/{prv['id']}/entries/{prv_entry}/vote", headers=B, json={"vote": 1}).status_code == 404, "за запис приватного авто голосувати не можна")
pa, pb = c.get("/users/Олег/profile", headers=A).json(), c.get("/users/Олег/profile", headers=B).json()
ok(len(pa["cars"]) == 2 and pa["stats"]["cars"] == 2 and pa["stats"]["entries"] == 2, "власний профіль показує всі авто й записи")
ok(len(pb["cars"]) == 1 and pb["stats"]["cars"] == 1 and pb["stats"]["entries"] == 1 and "BMW" not in str(pb), "чужий профіль не показує приватне")
ok(c.post("/bookmarks", headers=B, json={"kind": "car", "item_id": prv["id"]}).status_code == 404, "чужу закладку на приватне авто не створити")
ok(c.post("/bookmarks", headers=A, json={"kind": "car", "item_id": prv["id"]}).status_code in (200, 201), "власник може зберегти своє приватне авто")

# ---- перемикач приватності ----
ok(c.patch(f"/cars/{prv['id']}", headers=B, json={"is_private": False}).status_code == 403, "чуже авто змінити не можна")
ok(c.patch(f"/cars/{prv['id']}", headers=A, json={"is_private": False}).json()["is_private"] is False and c.get(f"/cars/{prv['id']}", headers=B).status_code == 200, "власник робить авто публічним")
ok(sorted(titles(B)) == ["Публічний запис", "Секретний запис"], "після цього записи потрапляють у стрічку")
c.patch(f"/cars/{prv['id']}", headers=A, json={"is_private": True})
ok(titles(B) == ["Публічний запис"], "і знову зникають, коли авто знову приватне")

# ---- сторінка допису (блог) ----
pub_entry = c.get(f"/cars/{pub['id']}", headers=A).json()["entries"][0]["id"]
c.post(f"/cars/{pub['id']}/entries", headers=A, json={"type": "repair", "title": "Другий запис", "text": "Абзац 1\n\nАбзац 2"})
d = c.get(f"/garage/entries/{pub_entry}")
ok(d.status_code == 200 and d.json()["car_make"] == "Audi" and d.json()["owner"] == "Олег" and d.json()["owner_is_me"] is False, "допис: запис, авто й автор")
ok(d.json()["next"] and d.json()["next"]["title"] == "Другий запис" and d.json()["prev"] is None, "допис: наступний (новіший) запис є, попереднього нема")
ok([m["title"] for m in d.json()["more"]] == ["Другий запис"], "допис: «ще записи» без поточного")
ok(c.get(f"/garage/entries/{pub_entry}", headers=A).json()["owner_is_me"] is True, "власник бачить owner_is_me")
ok(c.get(f"/garage/entries/{prv_entry}", headers=B).status_code == 404 and c.get(f"/garage/entries/{prv_entry}").status_code == 404, "допис приватного авто для чужих 404")
ok(c.get(f"/garage/entries/{prv_entry}", headers=A).status_code == 200, "допис приватного авто для власника відкривається")
ok(c.get("/garage/entries/999999").status_code == 404, "неіснуючий допис 404")

# ---- підписки ----
ok(c.get("/follows").status_code == 401, "без входу підписки недоступні")
ok(c.put("/follows/Олег", headers=A).status_code == 400, "на себе підписатися не можна")
ok(c.put("/follows/Немає", headers=B).status_code == 404, "неіснуючий автор -> 404")
ok(c.put("/follows/Олег", headers=B).status_code == 204 and c.put("/follows/Олег", headers=B).status_code == 204, "підписка (повторна не ламається)")
ok(c.get("/follows", headers=B).json() == ["Олег"], "список підписок")
fol = lambda h=None: [e["title"] for e in c.get("/garage/feed?following=true", headers=h or {}).json()]
ok(sorted(fol(B)) == ["Другий запис", "Публічний запис"], "стрічка «Підписки» показує записи авторів, на яких підписаний")
ok(fol(C) == [] and fol() == [], "без підписок або без входу вона порожня")
ok(c.delete("/follows/Олег", headers=B).status_code == 204 and c.get("/follows", headers=B).json() == [] and fol(B) == [], "відписка")

print("\nПІДСУМОК:", "УСЕ ПРОЙШЛО" if fails == 0 else f"ПРОВАЛІВ: {fails}")
sys.exit(1 if fails else 0)
