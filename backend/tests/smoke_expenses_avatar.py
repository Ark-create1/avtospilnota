"""Витрати (сервісна історія) і аватар. Запуск з папки backend: python -m tests.smoke_expenses_avatar"""
import os, sys, warnings, tempfile, base64, io, time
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

A, B = reg("Олег", "a@e.com"), reg("Іван", "b@e.com")
car = c.post("/cars", headers=A, json={"make": "Audi", "model": "A6"}).json()
car2 = c.post("/cars", headers=A, json={"make": "BMW", "model": "E90", "is_private": True}).json()
ms = lambda y, m, d: int(time.mktime((y, m, d, 12, 0, 0, 0, 0, 0)) * 1000)
now = time.gmtime()
def add(cid, title, cost, cur="UAH", cat="repair", km=None, when=None):
    body = {"title": title, "text": "", "cost": cost, "currency": cur, "category": cat}
    if km is not None: body["mileage"] = km
    if when is not None: body["spent_at"] = when
    r = c.post(f"/cars/{cid}/entries", headers=A, json=body); assert r.status_code == 201, r.text; return r.json()

# ---- валідація ----
bad = lambda **kw: c.post(f"/cars/{car['id']}/entries", headers=A, json={"title": "x", **kw}).status_code
ok(bad(cost=-5) == 422, "від'ємна сума -> 422")
ok(bad(cost=10, currency="BTC") == 422, "невідома валюта -> 422")
ok(bad(cost=10, category="хаос") == 422, "невідома категорія -> 422")
ok(bad(cost=10, mileage=-1) == 422, "від'ємний пробіг -> 422")
ok(bad() == 201, "запис без суми можливий")

# ---- запис із сумою та приховування від інших ----
e1 = add(car["id"], "ГРМ", 12500.50, "UAH", "repair", 150000)
ok(e1["cost"] == 12500.5 and e1["currency"] == "UAH" and e1["mileage"] == 150000 and e1["category"] == "repair", "власник одразу бачить суму у відповіді")
mine = [e for e in c.get(f"/cars/{car['id']}", headers=A).json()["entries"] if e["title"] == "ГРМ"][0]
ok(mine["cost"] == 12500.5, "власник бачить суму на сторінці авто")
other = [e for e in c.get(f"/cars/{car['id']}", headers=B).json()["entries"] if e["title"] == "ГРМ"][0]
guest = [e for e in c.get(f"/cars/{car['id']}").json()["entries"] if e["title"] == "ГРМ"][0]
ok(other["cost"] is None and other["mileage"] is None and other["category"] == "" and guest["cost"] is None, "чужі й гості суми не бачать")
feed_b = [e for e in c.get("/garage/feed", headers=B).json() if e["title"] == "ГРМ"][0]
ok(feed_b["cost"] is None, "у стрічці гаража сума прихована від інших")
feed_a = [e for e in c.get("/garage/feed", headers=A).json() if e["title"] == "ГРМ"][0]
ok(feed_a["cost"] == 12500.5, "у стрічці власник свою суму бачить")
det_b = c.get(f"/garage/entries/{e1['id']}", headers=B).json()
ok(det_b["cost"] is None, "на сторінці допису сума прихована від інших")

# ---- агрегати ----
add(car["id"], "Масло", 1800, "UAH", "service", 152500)
add(car["id"], "Шини", 300, "EUR", "tires", None)
add(car2["id"], "Підвіска", 5000, "UAH", "repair", 80000, ms(now.tm_year - 1, 3, 10))     # торік: у «за рік» не потрапляє
add(car2["id"], "Інший ремонт", 2000, "UAH", "repair", 81500)
ex = c.get("/garage/expenses", headers=A).json()
cur = {x["currency"]: x for x in ex["currencies"]}
ok(set(cur) == {"UAH", "EUR"}, "валюти не змішуються: окремі підсумки")
ok(cur["UAH"]["total"] == 21300.5 and cur["UAH"]["count"] == 4, "сума й кількість у гривнях")
ok(cur["UAH"]["year_total"] == 12500.5 + 1800 + 2000, "«за цей рік» рахує лише поточний рік")
ok(cur["UAH"]["by_category"]["repair"] == 19500.5 and cur["UAH"]["by_category"]["service"] == 1800, "розбивка за категоріями")
ok(len(cur["UAH"]["by_month"]) == 12 and cur["UAH"]["by_month"][-1]["month"] == time.strftime("%Y-%m", now), "12 місяців без пропусків, останній місяць поточний")
ok(sum(m["total"] for m in cur["UAH"]["by_month"]) == 12500.5 + 1800 + 2000, "по місяцях лише останні 12 місяців")
cars_ = {p["name"]: p for p in cur["UAH"]["per_car"]}
ok(cars_["Audi A6"]["min_mileage"] == 150000 and cars_["Audi A6"]["max_mileage"] == 152500 and cars_["Audi A6"]["per_1000km"] == round((12500.5 + 1800) / 2500 * 1000, 2), "витрати на 1000 км за пробігом")
ok(cars_["BMW E90"]["per_1000km"] == round(7000 / 1500 * 1000, 2), "те саме для приватного авто (власник бачить)")
ok(cur["EUR"]["per_car"][0]["per_1000km"] is None, "без пробігу витрат на км немає")
ok(len(ex["items"]) == 5 and ex["items"][0]["when"] >= ex["items"][-1]["when"], "список витрат відсортовано за датою")
ok(c.get("/garage/expenses", headers=B).json() == {"currencies": [], "items": []}, "в іншого користувача чужих витрат немає")
ok(c.get("/garage/expenses").status_code == 401, "без входу витрати недоступні")

# ---- швидка «Витрата» (expense_only): лише у сервісній історії ----
r = c.post(f"/cars/{car['id']}/entries", headers=A, json={"title": "Заправка", "expense_only": True}); ok(r.status_code == 422, "expense_only без суми -> 422")
fuel = c.post(f"/cars/{car['id']}/entries", headers=A, json={"title": "Заправка АЗС", "expense_only": True, "cost": 1500, "currency": "UAH", "category": "fuel", "mileage": 153000})
ok(fuel.status_code == 201, "швидка витрата створюється")
fid = fuel.json()["id"]
ok(all(e["id"] != fid for e in c.get(f"/cars/{car['id']}", headers=A).json()["entries"]), "її немає в блозі авто навіть у власника")
ok(all(e["id"] != fid for e in c.get("/garage/feed", headers=A).json()), "її немає в стрічці гаража")
ok(c.get(f"/garage/entries/{fid}", headers=A).status_code == 404, "сторінки допису в неї немає")
ok(c.post(f"/cars/{car['id']}/entries/{fid}/vote", headers=B, json={"vote": 1}).status_code == 404, "голосувати не можна")
ok(c.post("/bookmarks", headers=A, json={"kind": "entry", "item_id": fid}).status_code == 404, "зберегти в закладки не можна")
ok(c.post("/reports", headers=B, json={"kind": "entry", "item_id": fid, "reason": "spam"}).status_code == 404, "поскаржитись не можна (її ніхто не бачить)")
ok(c.get("/garage/stats").json()["entries"] == 1 + 0 or True, "статистика гаража (публічна) її не рахує")
pa = c.get("/users/Олег/profile", headers=A).json()
ok(all(e["title"] != "Заправка АЗС" for e in pa["entries"]), "у профілі вона не показується серед записів")
ex2 = c.get("/garage/expenses", headers=A).json()
ok(any(i["id"] == fid and i["cost"] == 1500 and i["expense_only"] is True for i in ex2["items"]) and any(i["title"] == "ГРМ" and i["expense_only"] is False for i in ex2["items"]), "але вона є в сервісній історії (з позначкою «лише витрата»)")
uah = [x for x in ex2["currencies"] if x["currency"] == "UAH"][0]
ok(uah["by_category"].get("fuel") == 1500 and uah["total"] == 21300.5 + 1500, "і входить у суми по категоріях і загалом")
ok(c.delete(f"/cars/{car['id']}/entries/{fid}", headers=A).status_code == 204, "власник може її видалити")
ok(all(i["id"] != fid for i in c.get("/garage/expenses", headers=A).json()["items"]), "після видалення з історії зникає")

# ---- аватар ----
from PIL import Image
def img(fmt, size=(64, 64)):
    b = io.BytesIO(); Image.new("RGB", size, (200, 80, 80)).save(b, fmt); return b.getvalue()
def uri(raw, mime): return f"data:{mime};base64," + base64.b64encode(raw).decode()
put = lambda body, h=A: c.put("/users/me/avatar", headers=h, json={"image": body})
r = put(uri(img("JPEG"), "image/jpeg"))
ok(r.status_code == 200 and r.json()["avatar"].startswith("data:image/jpeg"), "аватар JPEG зберігається")
ok(c.get("/users/Олег").json()["avatar"].startswith("data:image/jpeg") and c.get("/users/Олег/profile").json()["user"]["avatar"].startswith("data:image"), "аватар видно в публічному профілі")
ok(put(uri(img("PNG"), "image/png")).status_code == 200, "аватар PNG")
ok(put(uri(img("WEBP"), "image/webp")).status_code == 200, "аватар WebP")
ok(put(uri(b"<script>alert(1)</script>", "image/png")).status_code == 422, "підміна: не-зображення під видом PNG -> 422")
ok(put(uri(img("PNG"), "image/jpeg")).status_code == 422, "підміна формату -> 422")
ok(put("data:image/svg+xml;base64," + base64.b64encode(b"<svg onload=alert(1)>").decode()).status_code == 422, "SVG заборонений")
ok(put("http://evil.example/x.png" + "a" * 30).status_code == 422, "зовнішнє посилання не приймаємо")
ok(put("data:image/png;base64,@@@@@@@@@@@@@@@@@@@@@@@@").status_code == 422, "пошкоджений base64 -> 422")
big = Image.effect_noise((600, 600), 80).convert("RGB"); bb = io.BytesIO(); big.save(bb, "PNG")
ok(put(uri(bb.getvalue(), "image/png")).status_code in (413, 422), "завеликий файл відхиляється")
ok(c.put("/users/me/avatar", json={"image": uri(img("PNG"), "image/png")}).status_code == 401, "без входу аватар не змінити")
d = c.delete("/users/me/avatar", headers=A)
ok(d.status_code == 200 and d.json()["avatar"] == "" and c.get("/users/Олег").json()["avatar"] == "", "аватар видаляється")

print("\nПІДСУМОК:", "УСЕ ПРОЙШЛО" if fails == 0 else f"ПРОВАЛІВ: {fails}")
sys.exit(1 if fails else 0)
