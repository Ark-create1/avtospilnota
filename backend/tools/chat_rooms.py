"""Керування кімнатами чату (локально або на сервері, де є доступ до бази).

Запуск з папки backend (у cmd спершу: set AUTOSPILNOTA_ENV=dev):
    python -m tools.chat_rooms list
    python -m tools.chat_rooms add slug "Назва" "Опис" [--readonly] [--icon ti-car]
    python -m tools.chat_rooms edit slug [--title "Нова назва"] [--desc "Новий опис"] [--icon ti-car] [--readonly | --writable]
    python -m tools.chat_rooms order slug1 slug2 slug3 ...      (порядок кімнат у списку; решта лишається в кінці)
    python -m tools.chat_rooms remove slug                       (повідомлення цієї кімнати переходять у першу кімнату)
slug це короткий ключ латиницею (a-z, 0-9, дефіс).
"""
import re
import sys

from app import models
from app.database import SessionLocal

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,38}$")


def _opt(args, name, default=None):
    if name in args:
        i = args.index(name)
        if i + 1 < len(args):
            return args[i + 1]
    return default


def _positional(args):
    out, skip = [], False
    for i, a in enumerate(args):
        if skip:
            skip = False
        elif a in ("--icon", "--title", "--desc"):
            skip = True
        elif not a.startswith("--"):
            out.append(a)
    return out


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    cmd, args = sys.argv[1], sys.argv[2:]
    db = SessionLocal()
    try:
        rooms = db.query(models.ChatRoom).order_by(models.ChatRoom.position, models.ChatRoom.id).all()
        by_slug = {r.slug: r for r in rooms}

        if cmd == "list":
            for r in rooms:
                n = db.query(models.ChatMessage).filter_by(room_id=r.id).count()
                print(f"{r.position:>2}  {r.slug:<14} {r.title:<16} {'[лише читання] ' if r.read_only else ''}повідомлень: {n}")
            return 0

        pos = _positional(args)
        if cmd == "add":
            if len(pos) < 2:
                print(__doc__); return 2
            slug, title = pos[0].lower(), pos[1]
            if not SLUG_RE.match(slug):
                print("slug: лише a-z, 0-9 і дефіс, до 39 символів."); return 2
            if slug in by_slug:
                print(f"Кімната {slug} вже існує."); return 1
            db.add(models.ChatRoom(slug=slug, title=title[:60], description=(pos[2] if len(pos) > 2 else "")[:200],
                                   icon=_opt(args, "--icon", "ti-hash"), read_only="--readonly" in args,
                                   position=(max((r.position or 0) for r in rooms) + 1) if rooms else 0))
            db.commit(); print(f"Кімнату {slug} додано."); return 0

        if cmd in ("edit", "remove"):
            if not pos or pos[0] not in by_slug:
                print("Вкажіть існуючий slug. Кімнати:", ", ".join(by_slug) or "(немає)"); return 1
            r = by_slug[pos[0]]
            if cmd == "edit":
                if _opt(args, "--title"): r.title = _opt(args, "--title")[:60]
                if _opt(args, "--desc") is not None: r.description = _opt(args, "--desc")[:200]
                if _opt(args, "--icon"): r.icon = _opt(args, "--icon")
                if "--readonly" in args: r.read_only = True
                if "--writable" in args: r.read_only = False
                db.commit(); print(f"Кімнату {r.slug} оновлено."); return 0
            others = [x for x in rooms if x.id != r.id]
            if not others:
                print("Це остання кімната, її не можна видалити."); return 1
            moved = db.query(models.ChatMessage).filter_by(room_id=r.id).update({"room_id": others[0].id})
            db.delete(r); db.commit()
            print(f"Кімнату {r.slug} видалено, повідомлень перенесено в «{others[0].title}»: {moved}."); return 0

        if cmd == "order":
            unknown = [s for s in args if s not in by_slug]
            if unknown:
                print("Немає кімнат:", ", ".join(unknown)); return 1
            ordered = [by_slug[s] for s in args] + [r for r in rooms if r.slug not in args]
            for i, r in enumerate(ordered):
                r.position = i
            db.commit(); print("Порядок оновлено."); return 0

        print(__doc__); return 2
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
