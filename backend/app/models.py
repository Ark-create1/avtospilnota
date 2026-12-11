"""SQLAlchemy-моделі для АвтоСпільноти."""
import secrets
import time
from sqlalchemy import Column, Integer, BigInteger, Float, Numeric, String, Text, Boolean, ForeignKey, UniqueConstraint, Index, false
from sqlalchemy.orm import relationship
from sqlalchemy.types import JSON
from .database import Base


def now_ms() -> int:
    return int(time.time() * 1000)


# Без 0/O, 1/I/L, щоб код легко диктувати й не плутати. 31 символ на 8 позицій: близько 40 біт, перебір неможливий.
FRIEND_CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def generate_friend_code() -> str:
    s = "".join(secrets.choice(FRIEND_CODE_ALPHABET) for _ in range(8))
    return f"AS-{s[:4]}-{s[4:]}"


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(120), nullable=False)
    # Ім'я в «згорнутому» вигляді (casefold) з унікальним індексом: профілі, «Додав:» і автори скрізь
    # ідентифікуються за ім'ям, тому два «Олег Коваль» (чи «Адмін» і «адмін») створювали б плутанину й підміну.
    # Рахуємо в Python, а не в базі: SQLite не вміє переводити кирилицю в нижній регістр.
    name_key = Column(String(120), unique=True, index=True, nullable=False)
    email = Column(String(200), unique=True, index=True, nullable=False)
    password_hash = Column(String(255), nullable=False)
    # Роль: user | moderator | owner. Змінюється лише власником (адмінка) або скриптом tools/make_admin.py.
    role = Column(String(20), default="user", nullable=False, server_default="user")
    is_banned = Column(Boolean, default=False, nullable=False, server_default=false())
    # Секретний код друга (видно лише власнику). За ним інші надсилають запит у друзі; можна замінити на новий.
    friend_code = Column(String(16), unique=True, index=True, nullable=True, default=generate_friend_code)
    created_at = Column(BigInteger, default=now_ms)

    # профіль
    city = Column(String(120), default="")
    bio = Column(Text, default="")
    experience = Column(String(120), default="")
    phone = Column(String(60), default="")
    show_phone = Column(Boolean, default=False)
    avatar = Column(Text, default="", server_default="", nullable=False)   # стисле фото профілю (data:image/..., ≤ ~100 КБ)

    @property
    def is_admin(self) -> bool:
        """Сумісність зі старим кодом: «персонал» = модератор або власник."""
        return self.role in ("moderator", "owner")

    questions = relationship("Question", back_populates="author", cascade="all, delete-orphan")
    answers = relationship("Answer", back_populates="author", cascade="all, delete-orphan")
    topics = relationship("Topic", back_populates="author", cascade="all, delete-orphan")
    posts = relationship("Post", back_populates="author", cascade="all, delete-orphan")
    cars = relationship("Car", back_populates="owner", cascade="all, delete-orphan")
    masters = relationship("Master", back_populates="added_by", cascade="all, delete-orphan", foreign_keys="Master.added_by_id")
    chat_messages = relationship("ChatMessage", back_populates="author", cascade="all, delete-orphan")
    votes = relationship("Vote", back_populates="user", cascade="all, delete-orphan")


class Question(Base):
    __tablename__ = "questions"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(Text, nullable=False)
    text = Column(Text, nullable=False)
    category = Column(String(120), default="Без категорії")
    author_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    timestamp = Column(BigInteger, default=now_ms)
    views = Column(Integer, default=0)
    solved = Column(Boolean, default=False)

    author = relationship("User", back_populates="questions")
    answers = relationship("Answer", back_populates="question", cascade="all, delete-orphan")


class Answer(Base):
    __tablename__ = "answers"

    id = Column(Integer, primary_key=True, index=True)
    question_id = Column(Integer, ForeignKey("questions.id"), nullable=False)
    author_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    text = Column(Text, nullable=False)
    timestamp = Column(BigInteger, default=now_ms)

    question = relationship("Question", back_populates="answers")
    author = relationship("User", back_populates="answers")


class Topic(Base):
    __tablename__ = "topics"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(Text, nullable=False)
    text = Column(Text, default="")
    category = Column(String(120), default="")
    subcategory = Column(String(120), default="")
    photo_url = Column(Text, default="")
    youtube_id = Column(String(60), default="")
    author_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    timestamp = Column(BigInteger, default=now_ms)
    views = Column(Integer, default=0)
    pinned = Column(Boolean, default=False)
    closed = Column(Boolean, default=False)

    author = relationship("User", back_populates="topics")
    posts = relationship("Post", back_populates="topic", cascade="all, delete-orphan")


class Post(Base):
    __tablename__ = "posts"

    id = Column(Integer, primary_key=True, index=True)
    topic_id = Column(Integer, ForeignKey("topics.id"), nullable=False)
    author_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    text = Column(Text, default="")
    quote_author = Column(String(120), default="")
    quote_text = Column(Text, default="")
    photo_url = Column(Text, default="")
    youtube_id = Column(String(60), default="")
    timestamp = Column(BigInteger, default=now_ms)

    topic = relationship("Topic", back_populates="posts")
    author = relationship("User", back_populates="posts")


class Car(Base):
    __tablename__ = "cars"

    id = Column(Integer, primary_key=True, index=True)
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    make = Column(String(120), nullable=False)
    model = Column(String(120), nullable=False)
    engine_code = Column(String(60), default="")
    year = Column(Integer, nullable=True)
    mileage = Column(Integer, default=0)
    photo = Column(Text, default="")   # головне фото авто (URL або стиснене зображення data:image/)
    created_at = Column(BigInteger, default=now_ms)
    is_private = Column(Boolean, default=False, server_default=false(), nullable=False)   # приватне авто бачить лише власник

    owner = relationship("User", back_populates="cars")
    entries = relationship("CarEntry", back_populates="car", cascade="all, delete-orphan")


class CarEntry(Base):
    __tablename__ = "car_entries"

    id = Column(Integer, primary_key=True, index=True)
    car_id = Column(Integer, ForeignKey("cars.id"), nullable=False)
    type = Column(String(30), default="repair")
    title = Column(Text, nullable=False)
    text = Column(Text, default="")
    cover = Column(Text, default="")
    tags = Column(JSON, default=list)
    timestamp = Column(BigInteger, default=now_ms)
    # Витрати (сервісна історія). Суму бачить лише власник авто.
    cost = Column(Numeric(12, 2), nullable=True)
    currency = Column(String(3), default="UAH", server_default="UAH", nullable=False)
    mileage = Column(Integer, nullable=True)                 # пробіг на момент роботи, км
    category = Column(String(20), default="", server_default="", nullable=False)
    spent_at = Column(BigInteger, nullable=True)             # дата роботи, яку вказав власник (мс); інакше timestamp
    # Швидка «Витрата» (заправка, страховка): видно лише у вкладці «Сервісна історія» власника, не в блозі й не в стрічці
    expense_only = Column(Boolean, default=False, server_default=false(), nullable=False)

    car = relationship("Car", back_populates="entries")


class Master(Base):
    __tablename__ = "masters"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(200), nullable=False)
    address = Column(String(300), nullable=False)
    phone = Column(String(60), default="")
    specialization = Column(JSON, default=list)
    description = Column(Text, default="")
    lat = Column(Float, nullable=False)
    lng = Column(Float, nullable=False)
    added_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(BigInteger, default=now_ms)
    # Партнерське СТО: розширена сторінка (послуги, години, контакти). Статус виставляє лише власник сайту.
    tier = Column(String(10), default="free", server_default="free", nullable=False)       # free | partner
    owner_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)  # підтверджений власник закладу
    details = Column(JSON, default=dict)

    added_by = relationship("User", back_populates="masters", foreign_keys=[added_by_id])
    owner = relationship("User", foreign_keys=[owner_id])


class MasterReview(Base):
    """Відгук на СТО: 1-5 зірок і текст, один відгук від людини. Відгуки й рейтинг безкоштовні для всіх СТО."""
    __tablename__ = "master_reviews"
    __table_args__ = (UniqueConstraint("master_id", "user_id", name="uq_master_review"),)

    id = Column(Integer, primary_key=True)
    master_id = Column(Integer, ForeignKey("masters.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    rating = Column(Integer, nullable=False)
    text = Column(Text, default="")
    created_at = Column(BigInteger, default=now_ms)
    updated_at = Column(BigInteger, default=now_ms)
    reply = Column(Text, default="")                 # відповідь власника закладу
    reply_at = Column(BigInteger, nullable=True)

    user = relationship("User", foreign_keys=[user_id])


class MasterReviewLike(Base):
    __tablename__ = "master_review_likes"
    __table_args__ = (UniqueConstraint("review_id", "user_id", name="uq_review_like"),)

    id = Column(Integer, primary_key=True)
    review_id = Column(Integer, ForeignKey("master_reviews.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    created_at = Column(BigInteger, default=now_ms)


class ChatRoom(Base):
    """Кімната чату (канал за темою). Список кімнат живе в базі: керується через tools/chat_rooms.py."""
    __tablename__ = "chat_rooms"

    id = Column(Integer, primary_key=True)
    slug = Column(String(40), unique=True, nullable=False, index=True)   # короткий ключ в URL і localStorage: general, vag, bmw
    title = Column(String(60), nullable=False)
    description = Column(String(200), default="")
    icon = Column(String(40), default="ti-hash")                         # назва іконки Tabler
    position = Column(Integer, default=0)                                # порядок у списку
    read_only = Column(Boolean, default=False, server_default=false(), nullable=False)   # писати можуть лише модератори й власник
    created_at = Column(BigInteger, default=now_ms)
    # Кімнати користувачів: owner_id заповнений (системні кімнати мають NULL). Закрита кімната видна лише учасникам.
    owner_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    is_private = Column(Boolean, default=False, server_default=false(), nullable=False)

    owner = relationship("User", foreign_keys=[owner_id])


class ChatRoomMember(Base):
    """Учасники закритої кімнати (власник теж записаний тут)."""
    __tablename__ = "chat_room_members"
    __table_args__ = (UniqueConstraint("room_id", "user_id", name="uq_chat_room_member"),)

    id = Column(Integer, primary_key=True)
    room_id = Column(Integer, ForeignKey("chat_rooms.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    created_at = Column(BigInteger, default=now_ms)

    user = relationship("User", foreign_keys=[user_id])


class AuthorFollow(Base):
    """Підписка на автора: стрічка гаража «Підписки» показує записи тих, на кого підписаний користувач."""
    __tablename__ = "author_follows"
    __table_args__ = (UniqueConstraint("follower_id", "author_id", name="uq_author_follow"),)

    id = Column(Integer, primary_key=True)
    follower_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    author_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    created_at = Column(BigInteger, default=now_ms)


class UserBlock(Base):
    """Користувач blocker заблокував blocked: дружба видаляється, запитів у друзі більше немає,
    повідомлень blocked у чатах blocker не бачить."""
    __tablename__ = "user_blocks"
    __table_args__ = (UniqueConstraint("blocker_id", "blocked_id", name="uq_user_block"),)

    id = Column(Integer, primary_key=True)
    blocker_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    blocked_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    created_at = Column(BigInteger, default=now_ms)


class Report(Base):
    """Скарга на контент або користувача. Знімок (автор, уривок, посилання) зберігається, бо оригінал можуть видалити."""
    __tablename__ = "reports"

    id = Column(Integer, primary_key=True)
    reporter_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = Column(String(20), nullable=False)        # question|answer|topic|post|chat|entry|master|car|user
    item_id = Column(Integer, nullable=False)
    reason = Column(String(20), nullable=False)      # spam|abuse|illegal|misinfo|other
    note = Column(Text, default="")
    status = Column(String(12), default="open", nullable=False, index=True)   # open | resolved | dismissed
    author_id = Column(Integer, nullable=True)       # автор контенту на момент скарги (без FK, знімок)
    author_name = Column(String(60), default="")
    snippet = Column(String(300), default="")
    link = Column(String(160), default="")
    created_at = Column(BigInteger, default=now_ms)
    resolved_by = Column(String(60), default="")
    resolved_at = Column(BigInteger, nullable=True)

    reporter = relationship("User", foreign_keys=[reporter_id])


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id = Column(Integer, primary_key=True, index=True)
    author_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    room_id = Column(Integer, ForeignKey("chat_rooms.id"), nullable=True, index=True)
    text = Column(Text, nullable=False)
    timestamp = Column(BigInteger, default=now_ms)

    author = relationship("User", back_populates="chat_messages")
    room = relationship("ChatRoom")


class Vote(Base):
    """Один голос користувача за одну ціль. Унікальність (користувач, ціль) гарантує база даних,
    тому «один користувач — один голос» не можна обійти ні гонкою запитів, ні подвійним кліком."""
    __tablename__ = "votes"
    __table_args__ = (
        UniqueConstraint("user_id", "target_type", "target_id", name="uq_vote_user_target"),
        Index("ix_votes_target", "target_type", "target_id"),
    )

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    target_type = Column(String(20), nullable=False)   # topic | post | entry
    target_id = Column(Integer, nullable=False)
    value = Column(Integer, nullable=False)            # +1 або -1
    timestamp = Column(BigInteger, default=now_ms)

    user = relationship("User", back_populates="votes")


class AuditLog(Base):
    """Журнал дій персоналу: хто, що і з чим зробив. Записи не видаляються й не редагуються через API."""
    __tablename__ = "audit_log"

    id = Column(Integer, primary_key=True)
    actor_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    actor_name = Column(String(120), nullable=False)      # копія імені на момент дії
    action = Column(String(40), nullable=False)           # ban | unban | set_role | delete
    target_type = Column(String(20), nullable=False)      # user | question | answer | topic | post | chat | entry | master
    target_id = Column(Integer, nullable=False)
    detail = Column(Text, default="")
    timestamp = Column(BigInteger, default=now_ms, index=True)


class Bookmark(Base):
    """Збережене: універсальна закладка користувача на питання, відповідь, тему, допис, авто, запис гаража чи СТО."""
    __tablename__ = "bookmarks"
    __table_args__ = (UniqueConstraint("user_id", "kind", "item_id", name="uq_bookmark"),)

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = Column(String(20), nullable=False)      # question | answer | topic | post | car | entry | master
    item_id = Column(Integer, nullable=False)
    created_at = Column(BigInteger, default=now_ms, index=True)


class Friendship(Base):
    """Запит у друзі й дружба. pending: requester надіслав addressee; accepted: вони друзі (в обидва боки)."""
    __tablename__ = "friendships"
    __table_args__ = (UniqueConstraint("requester_id", "addressee_id", name="uq_friendship_pair"),)

    id = Column(Integer, primary_key=True)
    requester_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    addressee_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    status = Column(String(10), default="pending", nullable=False)   # pending | accepted
    created_at = Column(BigInteger, default=now_ms)
    responded_at = Column(BigInteger, nullable=True)

    requester = relationship("User", foreign_keys=[requester_id])
    addressee = relationship("User", foreign_keys=[addressee_id])


class DirectMessage(Base):
    """Особисте повідомлення між двома друзями. Розмова це всі повідомлення між парою користувачів."""
    __tablename__ = "direct_messages"
    __table_args__ = (Index("ix_dm_pair", "sender_id", "recipient_id", "id"),)

    id = Column(Integer, primary_key=True)
    sender_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    recipient_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    text = Column(Text, nullable=False)
    timestamp = Column(BigInteger, default=now_ms, index=True)
    read_at = Column(BigInteger, nullable=True)      # коли одержувач прочитав; NULL = ще ні

    sender = relationship("User", foreign_keys=[sender_id])
    recipient = relationship("User", foreign_keys=[recipient_id])
