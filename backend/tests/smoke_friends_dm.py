"""Перевірка друзів і особистих повідомлень: коди, запити, приватність, листування, непрочитані.
Запуск з кореня бекенду: python -m tests.smoke_friends_dm"""
import os, re, sys, time, warnings, tempfile
warnings.filterwarnings("ignore")
os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(tempfile.mkdtemp(), "test.db")
os.environ["AUTOSPILNOTA_ENV"] = "dev"
os.environ["AUTOSPILNOTA_DISABLE_RATELIMIT"] = "1"
from fastapi.testclient import TestClient
from app.main import app
from app.database import SessionLocal
from app import models
from app.friend_codes import ensure_friend_codes, normalize_code

c = TestClient(app)
fails = 0
def ok(cond, msg):
    global fails
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond: fails += 1

def reg(name, email):
    r = c.post("/auth/register", json={"name": name, "email": email, "password": "secret123"})
    assert r.status_code == 201, r.text
    return {"Authorization": "Bearer " + r.json()["access_token"]}, r.json()

olegH, olegR = reg("Олег", "o@e.com"); ivanH, ivanR = reg("Іван", "i@e.com"); petroH, _ = reg("Петро", "p@e.com")
code = lambda h: c.get("/friends/code", headers=h).json()["code"]
oc, ic, pc = code(olegH), code(ivanH), code(petroH)

# ---- коди ----
ok(all(re.fullmatch(r"AS-[A-Z2-9]{4}-[A-Z2-9]{4}", x) for x in (oc, ic, pc)) and len({oc, ic, pc}) == 3, "кожен має унікальний код формату AS-XXXX-XXXX")
ok("friend_code" not in str(olegR) and "friend_code" not in c.get("/auth/me", headers=olegH).text, "код не потрапляє у /auth/me і відповідь реєстрації")
ok(oc.split("-")[1] not in c.get("/users/Олег/profile").text, "код не видно в публічному профілі")
ok(c.get("/friends/code").status_code == 401, "без входу код недоступний")
ok(normalize_code("as abcd efgh") == "AS-ABCD-EFGH" and normalize_code("abcdefgh") == "AS-ABCD-EFGH" and normalize_code("AS-0OIL-1234") == "", "нормалізація коду")

# ---- запити ----
ok(c.post("/friends/request", headers=olegH, json={"code": "Іван"}).status_code == 404, "додати за іменем неможливо")
ok(c.post("/friends/request", headers=olegH, json={"code": "AS-AAAA-AAAA"}).status_code == 404, "неіснуючий код -> 404")
ok(c.post("/friends/request", headers=olegH, json={"code": oc}).status_code == 400, "власний код -> 400")
r = c.post("/friends/request", headers=olegH, json={"code": ic.lower().replace("-", " ")})
ok(r.status_code == 201 and r.json() == {"status": "pending", "name": "Іван"}, "запит за кодом у вільному форматі -> pending")
ok(c.post("/friends/request", headers=olegH, json={"code": ic}).status_code == 409, "повторний запит -> 409")
ov_o, ov_i = c.get("/friends", headers=olegH).json(), c.get("/friends", headers=ivanH).json()
ok([x["name"] for x in ov_o["outgoing"]] == ["Іван"] and not ov_o["incoming"], "в Олега запит вихідний")
ok([x["name"] for x in ov_i["incoming"]] == ["Олег"] and not ov_i["outgoing"], "в Івана запит вхідний")
req_id = ov_i["incoming"][0]["id"]
ok(c.post(f"/friends/{req_id}/accept", headers=olegH).status_code == 404, "прийняти може лише адресат")
ok(c.post(f"/friends/{req_id}/accept", headers=petroH).status_code == 404, "стороння людина не приймає чужий запит")
ok(c.post(f"/friends/{req_id}/accept", headers=ivanH).json()["status"] == "accepted", "Іван приймає запит")
ok([x["name"] for x in c.get("/friends", headers=olegH).json()["friends"]] == ["Іван"] and
   [x["name"] for x in c.get("/friends", headers=ivanH).json()["friends"]] == ["Олег"], "дружба взаємна")
ok(c.post("/friends/request", headers=ivanH, json={"code": oc}).status_code == 409, "уже друзі -> 409")

# зустрічний запит приймається автоматично
ok(c.post("/friends/request", headers=petroH, json={"code": oc}).status_code == 201, "Петро надіслав запит Олегу")
r = c.post("/friends/request", headers=olegH, json={"code": pc})
ok(r.status_code == 200 and r.json()["status"] == "accepted", "зустрічний запит автоматично підтверджує дружбу")

# ---- листування ----
time.sleep(1.1)
ok(c.post("/dm/Петро", headers=ivanH, json={"text": "привіт"}).status_code == 403, "не другу писати не можна (403)")
ok(c.post("/dm/Хтось", headers=ivanH, json={"text": "привіт"}).status_code == 404, "неіснуючому користувачу -> 404")
ok(c.post("/dm/Іван", headers=ivanH, json={"text": "сам собі"}).status_code == 404, "самому собі -> 404")
m1 = c.post("/dm/Іван", headers=olegH, json={"text": "Привіт, друже!"})
ok(m1.status_code == 201 and m1.json()["sender"] == "Олег" and m1.json()["recipient"] == "Іван" and m1.json()["read"] is False, "друг пише другові")
time.sleep(1.1)
c.post("/dm/Іван", headers=olegH, json={"text": "Як турбіна?"})
th = c.get("/dm/threads", headers=ivanH).json()
ok(len(th) == 1 and th[0]["friend"] == "Олег" and th[0]["unread"] == 2 and th[0]["last_text"] == "Як турбіна?", "в Івана розмова з 2 непрочитаними")
ok(c.get("/dm/unread", headers=ivanH).json()["total"] == 2 and c.get("/dm/unread", headers=olegH).json()["total"] == 0, "лічильник непрочитаних лише в адресата")
ok(c.get("/dm/threads", headers=olegH).json()[0]["unread"] == 0, "власні повідомлення не непрочитані")
hist = c.get("/dm/Олег", headers=ivanH).json()
ok([m["text"] for m in hist] == ["Привіт, друже!", "Як турбіна?"], "історія в хронологічному порядку")
ok([m["text"] for m in c.get(f"/dm/Олег?after_id={hist[0]['id']}", headers=ivanH).json()] == ["Як турбіна?"], "after_id повертає лише нове")
ok(c.get("/dm/Олег", headers=petroH).json() == [], "Петро не бачить листування Олега та Івана")
ok(c.get("/dm/Іван", headers=petroH).status_code == 403, "Петро не читає чужі розмови (не друг Івана)")
ok(c.post("/dm/Олег/read", headers=ivanH).json()["marked"] == 2 and c.get("/dm/unread", headers=ivanH).json()["total"] == 0, "прочитано -> лічильник 0")
ok(all(m["read"] for m in c.get("/dm/Іван", headers=olegH).json()), "відправник бачить, що прочитано")
time.sleep(1.1)
ok(c.post("/dm/Іван", headers=olegH, json={"text": "Як турбіна?"}).status_code == 429, "дубль того самого тексту блокується")
ok(c.post("/dm/Іван", headers=olegH, json={"text": "x" * 1001}).status_code == 422, "задовге повідомлення -> 422")

# ---- видалення з друзів і заміна коду ----
ok(c.delete("/friends/Олег", headers=ivanH).status_code == 204, "Іван видаляє Олега з друзів")
ok([x["name"] for x in c.get("/friends", headers=olegH).json()["friends"]] == ["Петро"], "в Олега лишився лише Петро")
ok(c.post("/dm/Олег", headers=ivanH, json={"text": "ще тут?"}).status_code == 403, "після видалення писати не можна")
ok(c.get("/dm/threads", headers=olegH).json() == [] and c.get("/dm/threads", headers=ivanH).json() == [], "розмова зі скасованим другом зникає зі списків обох")
old = oc
new = c.post("/friends/code/regenerate", headers=olegH).json()["code"]
ok(new != old and code(olegH) == new, "код замінено")
ok(c.post("/friends/request", headers=ivanH, json={"code": old}).status_code == 404, "старий код більше не працює")
ok(c.post("/friends/request", headers=ivanH, json={"code": new}).status_code == 201, "новий код працює")
ok([x["name"] for x in c.get("/friends", headers=olegH).json()["incoming"]] == ["Іван"], "Олег бачить вхідний запит від Івана")
ok(c.delete("/friends/Іван", headers=olegH).status_code == 204 and c.get("/friends", headers=ivanH).json()["outgoing"] == [], "Олег відхиляє запит, у Івана вихідних немає")
ok(c.post("/friends/request", headers=ivanH, json={"code": new}).status_code == 201 and c.delete("/friends/Олег", headers=ivanH).status_code == 204 and c.get("/friends", headers=olegH).json()["incoming"] == [], "Іван скасовує власний вихідний запит")

# ---- добудова кодів для старої бази ----
db = SessionLocal(); db.query(models.User).filter_by(name="Петро").update({"friend_code": None}); db.commit(); db.close()
ensure_friend_codes()
ok(re.fullmatch(r"AS-[A-Z2-9]{4}-[A-Z2-9]{4}", code(petroH)) is not None, "користувач без коду отримує його при запуску")

print("\nПІДСУМОК:", "УСЕ ПРОЙШЛО" if not fails else f"ПОМИЛОК: {fails}")
sys.exit(1 if fails else 0)
