"""Кімнати чату за замовчуванням і стартова підготовка (на продакшені кімнати створює міграція 0007)."""
from sqlalchemy import update

from . import models
from .database import SessionLocal

DEFAULT_ROOMS = [
    # (slug, назва, опис, іконка Tabler, лише читання)
    ("general", "Загальна", "Усе про авто й життя спільноти", "ti-messages", False),
    ("vag", "VAG", "Volkswagen, Audi, Škoda, SEAT", "ti-car", False),
    ("bmw", "BMW", "BMW, MINI та їхні хвороби", "ti-steering-wheel", False),
    ("diagnostics", "Діагностика", "Помилки, сканери, ЕБУ, адаптації", "ti-activity", False),
    ("buying", "Купівля авто", "Огляд перед купівлею, ціни, перевірка історії", "ti-shopping-cart", False),
    ("offtopic", "Офтопік", "Розмови не про ремонт", "ti-coffee", False),
    ("announcements", "Оголошення", "Новини й технічні повідомлення від адміністрації", "ti-speakerphone", True),
]


def ensure_default_rooms() -> None:
    """Якщо кімнат ще немає, створює стандартні; повідомлення без кімнати переносить у «Загальну». Безпечно викликати щоразу."""
    db = SessionLocal()
    try:
        if db.query(models.ChatRoom).count() == 0:
            for pos, (slug, title, desc, icon, ro) in enumerate(DEFAULT_ROOMS):
                db.add(models.ChatRoom(slug=slug, title=title, description=desc, icon=icon, position=pos, read_only=ro))
            db.commit()
        general = db.query(models.ChatRoom).order_by(models.ChatRoom.position, models.ChatRoom.id).first()
        if general:
            db.execute(update(models.ChatMessage).where(models.ChatMessage.room_id.is_(None)).values(room_id=general.id))
            db.commit()
    finally:
        db.close()
