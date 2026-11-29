"""Перевірка кімнат чату: список, ізоляція повідомлень, лише читання, непрочитані, старі повідомлення.
Запуск з кореня бекенду: python -m tests.smoke_chat_rooms"""
import os, sys, warnings, tempfile
warnings.filterwarnings("ignore")
os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(tempfile.mkdtemp(), "test.db")
os.environ["AUTOSPILNOTA_ENV"] = "dev"
os.environ["AUTOSPILNOTA_DISABLE_RATELIMIT"] = "1"
from fastapi.testclient import TestClient
from app.main import app
from app.database import SessionLocal
from app import models
from app.chat_rooms import ensure_default_rooms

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

oleg, ivan, boss = reg("Олег", "o@e.com"), reg("Іван", "i@e.com"), reg("Бос", "b@e.com")
db = SessionLocal(); db.query(models.User).filter_by(name="Бос").update({"role": "owner"}); db.commit(); db.close()

rooms = c.get("/chat/rooms").json()
slugs = [r["slug"] for r in rooms]
ok(slugs[0] == "general" and {"vag", "bmw", "diagnostics", "buying", "offtopic", "announcements"} <= set(slugs), "стандартні кімнати створено, «Загальна» перша")
ok([r["slug"] for r in rooms if r["read_only"]] == ["announcements"], "лише «Оголошення» має режим читання")

ok(c.post("/chat", headers=oleg, json={"text": "привіт усім"}).json()["room"] == "general", "без вказівки кімнати пише в «Загальну»")
import time; time.sleep(1.6)   # сервер не пускає повідомлення від одного користувача частіше ніж раз на 1,5 с
ok(c.post("/chat", headers=oleg, json={"text": "що з турбіною?", "room": "vag"}).status_code == 201, "повідомлення у кімнату VAG")
ok(c.post("/chat", headers=ivan, json={"text": "ковтаю", "room": "nope"}).status_code == 404, "невідома кімната -> 404")

gen = c.get("/chat?room=general").json(); vag = c.get("/chat?room=vag").json()
ok([m["text"] for m in gen] == ["привіт усім"] and [m["text"] for m in vag] == ["що з турбіною?"], "повідомлення різних кімнат не змішуються")
ok(len(c.get("/chat").json()) == 1, "GET /chat без room = перша кімната")

ro = c.post("/chat", headers=ivan, json={"text": "оголошення від мене", "room": "announcements"})
ok(ro.status_code == 403, "звичайний користувач не пише в «Оголошення» (403)")
ok(c.post("/chat", headers=boss, json={"text": "Технічні роботи в неділю", "room": "announcements"}).status_code == 201, "власник пише в «Оголошення»")
ok(len(c.get("/chat?room=announcements").json()) == 1, "усі бачать оголошення")

# повторення того самого тексту в іншій кімнаті дозволене, в тій самій нема
import time; time.sleep(1.6)
ok(c.post("/chat", headers=oleg, json={"text": "що з турбіною?", "room": "bmw"}).status_code == 201, "той самий текст в іншій кімнаті дозволений")
time.sleep(1.6)
ok(c.post("/chat", headers=oleg, json={"text": "що з турбіною?", "room": "bmw"}).status_code == 429, "дублікат у тій самій кімнаті блокується")

# непрочитані
r = {x["slug"]: x for x in c.get("/chat/rooms?seen=general:0,vag:0,bmw:0,announcements:0", headers=ivan).json()}
ok(r["general"]["unread"] == 1 and r["vag"]["unread"] == 1 and r["announcements"]["unread"] == 1, "непрочитані рахуються для кімнат із ?seen=")
ok(r["buying"]["unread"] == 0, "кімната без запису в seen: unread = 0")
r2 = {x["slug"]: x for x in c.get(f"/chat/rooms?seen=general:{r['general']['last_id']}", headers=ivan).json()}
ok(r2["general"]["unread"] == 0, "після прочитання unread = 0")
r3 = {x["slug"]: x for x in c.get("/chat/rooms?seen=general:0,vag:0", headers=oleg).json()}
ok(r3["general"]["unread"] == 0 and r3["vag"]["unread"] == 0, "власні повідомлення не рахуються непрочитаними")
ok(c.get("/chat/rooms?seen=%27%3Bdrop%3A%3A%3Aabc,,general:x").status_code == 200, "сміття в ?seen= не ламає запит")

# старі повідомлення без кімнати переходять у «Загальну»
db = SessionLocal()
uid = db.query(models.User).filter_by(name="Олег").first().id
db.add(models.ChatMessage(author_id=uid, text="старе", timestamp=1)); db.commit(); db.close()
ensure_default_rooms()
ok(any(m["text"] == "старе" for m in c.get("/chat?room=general&limit=100").json()), "повідомлення без кімнати потрапляють у «Загальну»")

# модератор видаляє повідомлення з будь-якої кімнати
mid = c.get("/chat?room=vag").json()[0]["id"]
ok(c.delete(f"/admin/content/chat/{mid}", headers=boss).status_code in (200, 204), "модерація видалення працює для кімнат")

print("\nПІДСУМОК:", "УСЕ ПРОЙШЛО" if not fails else f"ПОМИЛОК: {fails}")
sys.exit(1 if fails else 0)
