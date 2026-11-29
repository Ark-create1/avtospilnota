"""Задає новий пароль користувачу. ЛИШЕ для локальної розробки: на справжньому сервері так паролі не міняють.

Запуск з папки backend, у активованому venv:
    python -m tools.set_password email@приклад.com НовийПароль123
Пароль має містити щонайменше 6 символів (так само, як при реєстрації).
"""
import sys

from app import auth, models
from app.database import SessionLocal


def main() -> int:
    if len(sys.argv) != 3:
        print(__doc__)
        return 2
    email, password = sys.argv[1].strip().lower(), sys.argv[2]
    if len(password) < 6:
        print("Пароль занадто короткий (мінімум 6 символів).")
        return 2
    db = SessionLocal()
    try:
        user = db.query(models.User).filter(models.User.email == email).first()
        if not user:
            names = ", ".join(f"{u.name} <{u.email}>" for u in db.query(models.User).order_by(models.User.id).limit(20))
            print(f"Користувача з email {email} не знайдено.\nЄ в базі: {names or '(порожньо)'}")
            return 1
        user.password_hash = auth.hash_password(password)
        db.commit()
        print(f"Пароль користувача {user.name} ({email}) змінено.")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
