"""Блокування користувачів і скарги. Запуск з кореня бекенду: python -m tests.smoke_blocks_reports"""
import os, sys, warnings, tempfile, time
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

A, B, C, MOD = reg("Олег", "a@e.com"), reg("Іван", "b@e.com"), reg("Петро", "c@e.com"), reg("Модер", "m@e.com")
# роль модератора напряму в БД
from app.database import SessionLocal
from app import models
with SessionLocal() as s:
    s.query(models.User).filter(models.User.name == "Модер").update({"role": "moderator"}); s.commit()

q = c.post("/questions", headers=A, json={"title": "Тестове питання", "text": "Текст питання тут", "category": "Двигун"}).json()
ans = c.post(f"/questions/{q['id']}/answers", headers=B, json={"text": "Образлива відповідь"}).json()

# ---------- скарги ----------
ok(c.post("/reports", json={"kind": "question", "item_id": q["id"], "reason": "spam"}).status_code == 401, "скарга без входу -> 401")
ok(c.post("/reports", headers=C, json={"kind": "question", "item_id": 9999, "reason": "spam"}).status_code == 404, "скарга на неіснуюче -> 404")
ok(c.post("/reports", headers=A, json={"kind": "question", "item_id": q["id"], "reason": "spam"}).status_code == 400, "на власний контент не можна")
ok(c.post("/reports", headers=C, json={"kind": "answer", "item_id": ans["id"], "reason": "abuse", "note": "Грубо"}).status_code == 201, "скарга на відповідь")
ok(c.post("/reports", headers=C, json={"kind": "answer", "item_id": ans["id"], "reason": "abuse"}).status_code == 409, "дубль скарги -> 409")
ok(c.post("/reports", headers=A, json={"kind": "answer", "item_id": ans["id"], "reason": "spam"}).status_code == 201, "друга скарга іншої людини на те саме")
ok(c.post("/reports", headers=C, json={"kind": "user", "item_id": 2, "reason": "abuse"}).status_code == 201, "скарга на користувача")
ok(c.post("/reports", headers=C, json={"kind": "answer", "item_id": ans["id"], "reason": "виродок"}).status_code == 422, "некоректна причина -> 422")

ok(c.get("/admin/reports", headers=C).status_code == 403, "звичайний користувач не бачить скарг")
rl = c.get("/admin/reports", headers=MOD).json()
ok(len(rl) == 3, "модератор бачить 3 відкриті скарги")
r_ans = [r for r in rl if r["kind"] == "answer"][0]
ok(r_ans["author"] == "Іван" and r_ans["same_target"] == 2 and r_ans["link"] == f"question.html?id={q['id']}" and "Образлива" in r_ans["snippet"], "знімок: автор, кількість скарг на об'єкт, посилання")
ok(c.post(f"/admin/reports/{r_ans['id']}/resolve", headers=C, json={"resolution": "dismissed"}).status_code == 403, "закрити скаргу може лише персонал")
ok(c.post(f"/admin/reports/{r_ans['id']}/resolve", headers=MOD, json={"resolution": "resolved"}).status_code == 204, "модератор закриває скаргу")
ok(len(c.get("/admin/reports", headers=MOD).json()) == 1, "закрились обидві скарги на ту саму відповідь")
closed = c.get("/admin/reports?status=closed", headers=MOD).json()
ok(len(closed) == 2 and closed[0]["resolved_by"] == "Модер" and closed[0]["status"] == "resolved", "архів закритих скарг")
ok(c.post("/reports", headers=C, json={"kind": "answer", "item_id": ans["id"], "reason": "abuse"}).status_code == 201, "після закриття можна скаржитись знову")
ok(c.delete(f"/admin/content/answer/{ans['id']}", headers=MOD).status_code == 204, "видалення контенту окремою дією")
rl2 = c.get("/admin/reports", headers=MOD).json()
ok(any(r["kind"] == "answer" and "Образлива" in r["snippet"] for r in rl2), "знімок лишається, коли оригінал видалено")

# ---------- блокування ----------
code = lambda h: c.get("/friends/code", headers=h).json()["code"]
c.post("/friends/request", headers=A, json={"code": code(B)})
rid = c.get("/friends", headers=B).json()["incoming"][0]["id"]
c.post(f"/friends/{rid}/accept", headers=B)
ok(len(c.get("/friends", headers=A).json()["friends"]) == 1, "A і B друзі")
ok(c.get("/blocks").status_code == 401, "блокування без входу -> 401")
ok(c.put("/blocks/Олег", headers=A).status_code == 400, "себе заблокувати не можна")
ok(c.put("/blocks/Немає", headers=A).status_code == 404, "неіснуючого -> 404")
ok(c.put("/blocks/Іван", headers=A).status_code == 204 and c.put("/blocks/Іван", headers=A).status_code == 204, "блокування (повторне не ламається)")
ok(c.get("/blocks", headers=A).json() == ["Іван"], "список заблокованих")
ok(c.get("/friends", headers=A).json()["friends"] == [] and c.get("/friends", headers=B).json()["friends"] == [], "дружба розірвана в обидва боки")
ok(c.post("/friends/request", headers=B, json={"code": code(A)}).status_code == 404, "заблокований не може надіслати запит")
ok(c.post("/friends/request", headers=A, json={"code": code(B)}).status_code == 404, "і сам блокувальник теж, поки не розблокує")
time.sleep(1.6)
ok(c.post("/chat", headers=B, json={"room": "general", "text": "привіт всім від Івана"}).status_code == 201, "заблокований пише в загальний чат")
ok(len(c.get("/chat?room=general", headers=A).json()) == 0, "блокувальник його повідомлень не бачить")
ok(len(c.get("/chat?room=general", headers=C).json()) == 1 and len(c.get("/chat?room=general").json()) == 1, "інші бачать як зазвичай")
ok(c.delete("/blocks/Іван", headers=A).status_code == 204 and c.get("/blocks", headers=A).json() == [], "розблокування")
ok(len(c.get("/chat?room=general", headers=A).json()) == 1, "після розблокування повідомлення знову видно")
ok(c.post("/friends/request", headers=A, json={"code": code(B)}).status_code == 201, "після розблокування запит у друзі знову можливий")

print("\nПІДСУМОК:", "УСЕ ПРОЙШЛО" if fails == 0 else f"ПРОВАЛІВ: {fails}")
sys.exit(1 if fails else 0)
