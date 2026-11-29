"""Коди друзів: нормалізація введеного коду й заповнення для користувачів, які з'явилися до цієї функції."""
import re

from . import models
from .database import SessionLocal


def normalize_code(raw: str) -> str:
    """'as-abcd-efgh', 'ABCDEFGH' чи 'AS ABCD EFGH' -> 'AS-ABCD-EFGH'. Некоректне повертає порожнім."""
    s = re.sub(r"[^A-Za-z0-9]", "", raw or "").upper()
    if len(s) == 10 and s.startswith("AS"):
        s = s[2:]
    if len(s) != 8 or any(ch not in models.FRIEND_CODE_ALPHABET for ch in s):
        return ""
    return f"AS-{s[:4]}-{s[4:]}"


def new_unique_code(db) -> str:
    for _ in range(20):
        code = models.generate_friend_code()
        if not db.query(models.User.id).filter(models.User.friend_code == code).first():
            return code
    raise RuntimeError("Не вдалося згенерувати унікальний код друга")


def ensure_friend_codes() -> None:
    """Видає код кожному користувачеві, у кого його ще немає (стара база). Безпечно викликати щоразу."""
    db = SessionLocal()
    try:
        for u in db.query(models.User).filter(models.User.friend_code.is_(None)).all():
            u.friend_code = new_unique_code(db)
            db.flush()
        db.commit()
    finally:
        db.close()
