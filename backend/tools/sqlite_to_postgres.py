"""Перенос даних із SQLite у PostgreSQL.

Порядок дій:
  1. Створіть порожню базу PostgreSQL і накатайте схему:   alembic upgrade head   (з DATABASE_URL = адреса Postgres)
  2. Зробіть КОПІЮ app.db (бажано разом з app.db-wal і app.db-shm), старий файл не чіпається, лише читається.
  3. Запустіть з папки backend:
         python -m tools.sqlite_to_postgres app.db "postgresql://user:pass@host:5432/dbname"
     Додайте --dry-run, щоб лише порахувати рядки, нічого не записуючи.

Скрипт відмовиться працювати, якщо в Postgres уже є користувачі (щоб нічого не перезаписати).
Після копіювання він вирівнює лічильники id (sequences) і порівнює кількість рядків у кожній таблиці.
"""
import os
import sys

os.environ.setdefault("AUTOSPILNOTA_ENV", "dev")     # імпорт моделей не потребує секретного ключа

from sqlalchemy import create_engine, func, select, text, inspect, Boolean  # noqa: E402

BATCH = 500
SKIP_TABLES = {"alembic_version"}
# таблиці, які схема вже заповнила стандартними даними (їх замінюємо даними з SQLite)
SEEDED_TABLES = ["chat_rooms"]


def _norm(url: str) -> str:
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql://", 1)
    if url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+psycopg2://", 1)
    return url


def migrate(src_url: str, dst_url: str, dry_run: bool = False, log=print) -> dict:
    from app.database import Base
    from app import models  # noqa: F401  (реєструє всі таблиці)

    src = create_engine(src_url)
    dst = create_engine(_norm(dst_url))
    if dst.dialect.name != "postgresql":
        raise SystemExit("Друге значення має бути адресою PostgreSQL.")

    src_tables = set(inspect(src).get_table_names())
    dst_tables = set(inspect(dst).get_table_names())
    missing = [t.name for t in Base.metadata.sorted_tables if t.name not in dst_tables]
    if missing:
        raise SystemExit("У Postgres немає таблиць: " + ", ".join(missing) + ". Спершу виконайте: alembic upgrade head")

    with dst.connect() as c:
        if c.execute(select(func.count()).select_from(Base.metadata.tables["users"])).scalar():
            raise SystemExit("У Postgres уже є користувачі, перенос скасовано (нічого не змінено).")

    report = {}
    with src.connect() as sc, dst.begin() as dc:
        if not dry_run:
            for name in SEEDED_TABLES:
                # стандартні дані схеми замінюємо лише коли в SQLite є така таблиця з рядками (стара база її не має:
                # тоді лишаються стандартні кімнати, які створила міграція)
                if name in dst_tables and name in src_tables and sc.execute(text(f"SELECT COUNT(*) FROM {name}")).scalar():
                    dc.execute(text(f"DELETE FROM {name}"))
        for table in Base.metadata.sorted_tables:       # від батьківських таблиць до залежних
            if table.name in SKIP_TABLES:
                continue
            if table.name not in src_tables:
                report[table.name] = (0, 0)
                log(f"  {table.name}: у SQLite немає, пропущено")
                continue
            src_cols = {c["name"] for c in inspect(src).get_columns(table.name)}
            cols = [c for c in table.columns if c.name in src_cols]
            bool_cols = {c.name for c in cols if isinstance(c.type, Boolean)}
            total = sc.execute(text(f"SELECT COUNT(*) FROM {table.name}")).scalar() or 0
            copied = 0
            if not dry_run and total:
                result = sc.execute(select(*cols).order_by(table.c.id) if "id" in table.c else select(*cols))
                while True:
                    rows = result.fetchmany(BATCH)
                    if not rows:
                        break
                    payload = []
                    for r in rows:
                        d = dict(r._mapping)
                        for b in bool_cols:
                            if d[b] is not None:
                                d[b] = bool(d[b])
                        payload.append(d)
                    dc.execute(table.insert(), payload)
                    copied += len(payload)
            report[table.name] = (total, copied)
            log(f"  {table.name}: {total} рядків" + ("" if dry_run else f", перенесено {copied}"))
        if not dry_run and "chat_messages" in src_tables:
            # у старих базах повідомлення були без кімнат: як і міграція 0007, відправляємо їх у першу кімнату («Загальну»)
            if "room_id" not in {c["name"] for c in inspect(src).get_columns("chat_messages")}:
                first = dc.execute(text("SELECT id FROM chat_rooms ORDER BY position, id LIMIT 1")).scalar()
                if first is None:
                    raise SystemExit("У Postgres немає жодної кімнати чату: перевірте, що виконано alembic upgrade head")
                dc.execute(text("UPDATE chat_messages SET room_id = :r WHERE room_id IS NULL"), {"r": first})
                log(f"  chat_messages: повідомлення без кімнати віднесено до першої кімнати (id {first})")
        if not dry_run:
            for table in Base.metadata.sorted_tables:
                if table.name in SKIP_TABLES or "id" not in table.c:
                    continue
                dc.execute(text(
                    f"SELECT setval(pg_get_serial_sequence('{table.name}', 'id'), "
                    f"COALESCE((SELECT MAX(id) FROM {table.name}), 1), (SELECT MAX(id) FROM {table.name}) IS NOT NULL)"))

    if not dry_run:       # перевірка: скільки рядків у цільовій базі
        with dst.connect() as c:
            bad = []
            for name, (total, _) in report.items():
                n = c.execute(text(f"SELECT COUNT(*) FROM {name}")).scalar()
                if n != total:
                    bad.append(f"{name}: було {total}, стало {n}")
            if bad:
                raise SystemExit("Кількість рядків не збігається: " + "; ".join(bad))
        log("Перевірка пройшла: кількість рядків у всіх таблицях збігається.")
    return report


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) != 2:
        print(__doc__)
        raise SystemExit(2)
    path = args[0]
    if not os.path.exists(path):
        raise SystemExit(f"Файл {path} не знайдено.")
    migrate("sqlite:///" + os.path.abspath(path), args[1], dry_run="--dry-run" in sys.argv)
