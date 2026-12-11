"""Pydantic-схеми запитів/відповідей."""
import re
from typing import Optional, List, Literal
from pydantic import BaseModel, EmailStr, Field, ConfigDict, field_validator, model_validator

# Допустиме посилання на зображення: http(s) або data:image (поки фото зберігаються як base64).
# Це серверна перевірка: фронтенд теж перевіряє, але довіряти лише йому не можна.
MAX_IMAGE_FIELD = 1_500_000
_IMG_URL_RE = re.compile(r"^(https?://|data:image/)", re.IGNORECASE)
_YT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")


def _check_image(v: Optional[str]) -> str:
    v = (v or "").strip()
    if not v:
        return ""
    if len(v) > MAX_IMAGE_FIELD:
        raise ValueError("Зображення завелике")
    if not _IMG_URL_RE.match(v):
        raise ValueError("Посилання на фото має починатися з http://, https:// або data:image/")
    return v


def _check_youtube(v: Optional[str]) -> str:
    v = (v or "").strip()
    if v and not _YT_ID_RE.match(v):
        raise ValueError("Некоректний id відео YouTube")
    return v


# ---------- Users / Auth ----------
class UserRegister(BaseModel):
    name: str = Field(max_length=120)
    email: EmailStr
    password: str = Field(min_length=6, max_length=100)

    @field_validator("name")
    @classmethod
    def _clean_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Вкажіть ім'я")
        return v


class UserLogin(BaseModel):
    email: EmailStr
    password: str


class UserPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    email: EmailStr
    is_admin: bool
    role: str = "user"
    city: str = ""
    bio: str = ""
    experience: str = ""
    phone: str = ""
    show_phone: bool = False
    avatar: str = ""


class UserProfile(BaseModel):
    """Те, що бачать усі: без email, телефон лише якщо власник дозволив показ."""
    role: str = "user"
    id: int
    name: str
    is_admin: bool = False
    city: str = ""
    bio: str = ""
    experience: str = ""
    phone: str = ""
    avatar: str = ""


class ProfileStats(BaseModel):
    cars: int = 0
    entries: int = 0
    questions: int = 0
    answers: int = 0
    topics: int = 0
    reputation: int = 0


class ProfileCar(BaseModel):
    id: int
    make: str
    model: str
    engine_code: str = ""
    year: Optional[int] = None
    mileage: int = 0
    entries_count: int = 0
    created_at: int


class ProfileEntry(BaseModel):
    id: int
    car_id: int
    car_name: str
    type: str
    title: str
    text: str = ""
    cover: str = ""
    tags: List[str] = []
    timestamp: int
    score: int = 0


class ProfileQuestion(BaseModel):
    id: int
    title: str
    category: str = ""
    timestamp: int
    views: int = 0
    solved: bool = False
    likes: int = 0
    answers_count: int = 0


class ProfileAnswer(BaseModel):
    id: int
    text: str
    timestamp: int
    question_id: int
    question_title: str


class ProfileTopic(BaseModel):
    id: int
    title: str
    text: str = ""
    category: str = ""
    subcategory: str = ""
    timestamp: int
    views: int = 0
    pinned: bool = False
    closed: bool = False
    posts_count: int = 0
    score: int = 0


class ProfilePage(BaseModel):
    """Усе, що потрібно сторінці профілю, одним запитом (списки — до 50 останніх елементів)."""
    user: "UserProfile"
    stats: ProfileStats
    cars: List[ProfileCar] = []
    entries: List[ProfileEntry] = []
    questions: List[ProfileQuestion] = []
    answers: List[ProfileAnswer] = []
    topics: List[ProfileTopic] = []


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserPublic


class ProfileUpdate(BaseModel):
    city: Optional[str] = Field(default=None, max_length=120)
    bio: Optional[str] = Field(default=None, max_length=2000)
    experience: Optional[str] = Field(default=None, max_length=120)
    phone: Optional[str] = Field(default=None, max_length=60)
    show_phone: Optional[bool] = None


# ---------- Questions ----------
class QuestionCreate(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    text: str = Field(min_length=1, max_length=10000)
    category: Optional[str] = Field(default="Без категорії", max_length=120)

    @field_validator("title", "text")
    @classmethod
    def _strip_required(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Поле не може бути порожнім")
        return v


class AnswerCreate(BaseModel):
    text: str = Field(min_length=1, max_length=10000)

    @field_validator("text")
    @classmethod
    def _strip_required(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Відповідь не може бути порожньою")
        return v


class AnswerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    author: str
    text: str
    timestamp: int


class QuestionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    title: str
    text: str
    category: str
    author: str
    timestamp: int
    views: int
    likes: int = 0
    liked_by_me: bool = False
    solved: bool
    answers_count: int = 0
    answers: List[AnswerOut] = []   # у списку питань порожній (достатньо answers_count), у питанні — повний


class QuestionStats(BaseModel):
    total: int
    solved_percent: int
    users: int


class MyStats(BaseModel):
    questions: int
    answers: int


# ---------- Forum (Topics/Posts) ----------
class TopicCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    text: Optional[str] = Field(default="", max_length=20000)
    category: Optional[str] = Field(default="", max_length=120)
    subcategory: Optional[str] = Field(default="", max_length=120)
    photo_url: Optional[str] = ""
    youtube_id: Optional[str] = ""

    _v_photo = field_validator("photo_url")(lambda cls, v: _check_image(v))
    _v_yt = field_validator("youtube_id")(lambda cls, v: _check_youtube(v))


class PostCreate(BaseModel):
    text: Optional[str] = Field(default="", max_length=10000)
    quote_author: Optional[str] = Field(default="", max_length=120)
    quote_text: Optional[str] = Field(default="", max_length=500)
    photo_url: Optional[str] = ""
    youtube_id: Optional[str] = ""

    _v_photo = field_validator("photo_url")(lambda cls, v: _check_image(v))
    _v_yt = field_validator("youtube_id")(lambda cls, v: _check_youtube(v))


class VoteRequest(BaseModel):
    vote: int = Field(ge=-1, le=1)


class PostOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    author: str
    text: str
    quote_author: str = ""
    quote_text: str = ""
    photo_url: str = ""
    youtube_id: str = ""
    timestamp: int
    likes_count: int = 0
    liked_by_me: bool = False


class GarageStats(BaseModel):
    entries: int
    cars: int
    owners: int


class VoteResult(BaseModel):
    score: int
    my_vote: int = 0   # -1, 0 або 1


class TopicModerate(BaseModel):
    pinned: Optional[bool] = None
    closed: Optional[bool] = None


class TopicOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    title: str
    text: str
    category: str
    subcategory: str
    photo_url: str
    youtube_id: str
    author: str
    timestamp: int
    views: int
    pinned: bool
    closed: bool
    score: int = 0
    my_vote: int = 0
    posts_count: int = 0
    # для стрічки тем: прев'ю останньої відповіді та учасники (автор теми + до двох останніх)
    last_post_author: str = ""
    last_post_text: str = ""
    participants: List[str] = []
    posts: List[PostOut] = []


# ---------- Garage (Cars/Entries) ----------
class CarCreate(BaseModel):
    make: str = Field(min_length=1, max_length=120)
    model: str = Field(min_length=1, max_length=120)
    engine_code: Optional[str] = Field(default="", max_length=60)
    year: Optional[int] = Field(default=None, ge=1900, le=2100)
    mileage: Optional[int] = Field(default=0, ge=0, le=5_000_000)
    photo: Optional[str] = ""
    is_private: bool = False

    _v_photo = field_validator("photo")(lambda cls, v: _check_image(v))


class CarUpdate(BaseModel):
    is_private: bool


ExpenseCategory = Literal["", "service", "repair", "parts", "tires", "fuel", "insurance", "tuning", "other"]
ExpenseCurrency = Literal["UAH", "EUR", "USD", "CZK", "PLN"]


class CarEntryCreate(BaseModel):
    type: Literal["repair", "tuning", "project"] = "repair"
    title: str = Field(min_length=1, max_length=200)
    text: Optional[str] = Field(default="", max_length=10000)
    cover: Optional[str] = ""
    tags: Optional[List[str]] = Field(default_factory=list, max_length=10)
    # витрати (необов'язково): сума видна лише власнику авто
    cost: Optional[float] = Field(default=None, ge=0, le=100_000_000)
    currency: ExpenseCurrency = "UAH"
    mileage: Optional[int] = Field(default=None, ge=0, le=5_000_000)
    category: ExpenseCategory = ""
    spent_at: Optional[int] = Field(default=None, ge=0)      # дата роботи, мс від 1970
    expense_only: bool = False                               # швидка витрата: не показувати як допис у блозі/стрічці

    @model_validator(mode="after")
    def _expense_needs_cost(self):
        if self.expense_only and self.cost is None:
            raise ValueError("Для витрати потрібна сума")
        return self

    _v_cover = field_validator("cover")(lambda cls, v: _check_image(v))

    @field_validator("tags")
    @classmethod
    def _clean_tags(cls, v):
        return [t.strip().lower()[:40] for t in (v or []) if t and t.strip()]


class CarEntryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    type: str
    title: str
    text: str
    cover: str
    tags: List[str] = []
    timestamp: int
    score: int = 0
    my_vote: int = 0
    liked_by_me: bool = False
    disliked_by_me: bool = False
    # лише для власника авто (інакше None/порожньо)
    cost: Optional[float] = None
    currency: str = "UAH"
    mileage: Optional[int] = None
    category: str = ""
    spent_at: Optional[int] = None


class MonthTotal(BaseModel):
    month: str          # YYYY-MM
    total: float = 0


class CarExpenseOut(BaseModel):
    car_id: int
    name: str
    total: float
    count: int
    min_mileage: Optional[int] = None
    max_mileage: Optional[int] = None
    per_1000km: Optional[float] = None      # витрати на 1000 км (за записами з пробігом, якщо проїхано ≥ 1000 км)


class ExpenseCurrencyOut(BaseModel):
    currency: str
    total: float
    year_total: float
    count: int
    by_category: dict
    by_month: List[MonthTotal]               # останні 12 місяців, без пропусків
    per_car: List[CarExpenseOut]


class ExpenseItemOut(BaseModel):
    id: int
    car_id: int
    car_name: str
    title: str
    cost: float
    currency: str
    category: str
    mileage: Optional[int] = None
    when: int
    expense_only: bool = False      # швидка витрата (можна видалити тут), а не допис у блозі


class ExpensesOut(BaseModel):
    currencies: List[ExpenseCurrencyOut]
    items: List[ExpenseItemOut]


class AvatarUpdate(BaseModel):
    image: str = Field(min_length=20, max_length=160_000)


class EntryNavOut(BaseModel):
    """Короткий вигляд сусіднього запису (для переходів «попередній/наступний» і «ще записи»)."""
    id: int
    title: str
    cover: str = ""
    type: str = "repair"
    timestamp: int


class FeedEntryOut(CarEntryOut):
    """Запис бортжурналу разом із даними авто — для стрічки гаража."""
    car_id: int
    car_make: str
    car_model: str
    engine_code: str = ""
    owner: str


class EntryDetailOut(FeedEntryOut):
    """Сторінка допису: запис + дані авто + сусідні записи того ж авто."""
    car_photo: str = ""
    car_year: Optional[int] = None
    owner_is_me: bool = False
    prev: Optional[EntryNavOut] = None      # старіший запис цього авто
    next: Optional[EntryNavOut] = None      # новіший запис цього авто
    more: List[EntryNavOut] = []            # ще кілька записів цього авто


class CarOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    owner: str
    make: str
    model: str
    engine_code: str
    year: Optional[int]
    mileage: int
    photo: str = ""
    created_at: int
    entries_count: int = 0
    is_private: bool = False
    entries: List[CarEntryOut] = []


# ---------- Masters ----------
class MasterCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    address: str = Field(min_length=1, max_length=300)
    phone: Optional[str] = Field(default="", max_length=60)
    specialization: Optional[List[str]] = Field(default_factory=list, max_length=15)
    description: Optional[str] = Field(default="", max_length=2000)
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)


class ServiceItem(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    price: str = Field("", max_length=40)


class MasterDetails(BaseModel):
    """Розширена сторінка партнерського СТО."""
    about: str = Field("", max_length=1500)
    phones: List[str] = Field(default_factory=list, max_length=5)
    website: str = Field("", max_length=200)
    hours: str = Field("", max_length=300)
    services: List[ServiceItem] = Field(default_factory=list, max_length=30)
    telegram: str = Field("", max_length=60)
    viber: str = Field("", max_length=60)
    whatsapp: str = Field("", max_length=60)

    @field_validator("phones")
    @classmethod
    def _phones(cls, v):
        out = []
        for p in v:
            p = " ".join(str(p).split())
            if p:
                if len(p) > 40:
                    raise ValueError("Номер надто довгий")
                out.append(p)
        return out

    @field_validator("website")
    @classmethod
    def _site(cls, v):
        v = (v or "").strip()
        if v and not re.match(r"^https?://[^\s<>\"']+$", v):
            raise ValueError("Сайт має починатися з http:// або https://")
        return v


class MasterOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    address: str
    phone: str
    specialization: List[str] = []
    description: str
    lat: float
    lng: float
    added_by: Optional[str] = None
    created_at: int
    tier: str = "free"
    rating_avg: Optional[float] = None
    rating_count: int = 0
    is_owner: bool = False                      # поточний користувач підтверджений власник цього закладу
    owner: Optional[str] = None
    details: Optional[MasterDetails] = None     # лише у партнерських СТО


class ReviewCreate(BaseModel):
    rating: int = Field(ge=1, le=5)
    text: str = Field("", max_length=1000)


class ReviewOut(BaseModel):
    id: int
    master_id: int
    author: str
    rating: int
    text: str
    created_at: int
    updated_at: int
    likes: int = 0
    liked_by_me: bool = False
    mine: bool = False
    reply: str = ""
    reply_at: Optional[int] = None


class ReviewsPage(BaseModel):
    rating_avg: Optional[float] = None
    rating_count: int = 0
    distribution: dict = {}                     # {"5": n, ..., "1": n}
    can_review: bool = True
    cant_review_reason: str = ""
    my_review: Optional[ReviewOut] = None
    reviews: List[ReviewOut] = []


class ReviewReply(BaseModel):
    text: str = Field(min_length=1, max_length=800)


class AdminMasterUpdate(BaseModel):
    tier: Optional[Literal["free", "partner"]] = None
    owner_name: Optional[str] = Field(default=None, max_length=60)      # "" знімає власника


# ---------- Chat ----------
class ChatMessageCreate(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    room: Optional[str] = Field(default=None, max_length=40)   # slug кімнати; без нього пишемо в першу («Загальну»)


class ChatMessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    author: str
    text: str
    timestamp: int
    room: str = ""


class ChatRoomOut(BaseModel):
    id: int
    slug: str
    title: str
    description: str = ""
    icon: str = "ti-hash"
    read_only: bool = False
    last_id: int = 0       # id останнього повідомлення в кімнаті
    last_ts: int = 0
    unread: int = 0        # непрочитані (лише для кімнат, що передані в ?seen=)
    user_room: bool = False   # створена користувачем (не системна)
    is_private: bool = False  # закрита: бачать лише учасники
    mine: bool = False        # поточний користувач її власник
    owner: str = ""           # ім'я власника (для кімнат користувачів)


class UserRoomCreate(BaseModel):
    title: str = Field(min_length=2, max_length=40)
    description: str = Field("", max_length=120)
    is_private: bool = False


class RoomMemberAdd(BaseModel):
    name: str = Field(min_length=1, max_length=60)


class RoomMembersOut(BaseModel):
    owner: str = ""
    is_private: bool = False
    members: List[str] = []


class RoomCreate(BaseModel):
    slug: str = Field(min_length=1, max_length=39)
    title: str = Field(min_length=1, max_length=60)
    description: str = Field("", max_length=200)
    icon: str = Field("ti-hash", max_length=40)
    read_only: bool = False


class RoomUpdate(BaseModel):
    title: Optional[str] = Field(None, min_length=1, max_length=60)
    description: Optional[str] = Field(None, max_length=200)
    icon: Optional[str] = Field(None, max_length=40)
    read_only: Optional[bool] = None


class RoomOrder(BaseModel):
    slugs: List[str] = Field(max_length=100)


# ---------- Адмінка ----------
class AdminStats(BaseModel):
    users_total: int
    users_24h: int
    users_7d: int
    banned: int
    questions_total: int
    questions_24h: int
    questions_unanswered: int
    answers_total: int
    answers_24h: int
    topics_total: int
    topics_24h: int
    posts_total: int
    chat_total: int
    chat_24h: int
    cars_total: int
    entries_total: int
    masters_total: int
    top_categories: List[dict]


class AdminDaily(BaseModel):
    days: List[dict]          # [{date: "YYYY-MM-DD" (UTC), users, questions, answers, topics, posts, chat}, ...] від старого до нового
    active_24h: int           # унікальних авторів контенту (питання, відповіді, теми, повідомлення, чат) за добу
    active_7d: int


class AdminUserOut(BaseModel):
    id: int
    name: str
    email: str          # порожній для модератора: персональні дані бачить лише власник
    role: str
    is_banned: bool
    created_at: int


class BanRequest(BaseModel):
    reason: str = Field(default="", max_length=300)


class RoleRequest(BaseModel):
    role: Literal["user", "moderator"]


class AdminContentItem(BaseModel):
    id: int
    kind: str
    title: str
    text: str
    author: str
    author_id: int
    timestamp: int


class AuditOut(BaseModel):
    id: int
    actor: str
    action: str
    target_type: str
    target_id: int
    detail: str
    timestamp: int


# ---------- Скарги й блокування ----------
ReportKind = Literal["question", "answer", "topic", "post", "chat", "entry", "master", "car", "user", "review"]
ReportReason = Literal["spam", "abuse", "illegal", "misinfo", "other"]


class ReportCreate(BaseModel):
    kind: ReportKind
    item_id: int = Field(ge=1)
    reason: ReportReason
    note: str = Field("", max_length=500)


class ReportOut(BaseModel):
    id: int
    kind: str
    item_id: int
    reason: str
    note: str
    status: str
    reporter: str
    author: str
    snippet: str
    link: str
    created_at: int
    resolved_by: str = ""
    resolved_at: Optional[int] = None
    same_target: int = 1     # скільки відкритих скарг на цей самий об'єкт


class ReportResolve(BaseModel):
    resolution: Literal["resolved", "dismissed"]


# ---------- Збережене ----------
BookmarkKind = Literal["question", "answer", "topic", "post", "car", "entry", "master"]


class BookmarkIn(BaseModel):
    kind: BookmarkKind
    item_id: int = Field(ge=1)


class BookmarkItem(BaseModel):
    kind: BookmarkKind
    item_id: int
    title: str
    snippet: str = ""
    url: str
    author: str = ""
    tag: str = ""              # категорія питання/теми, тип запису гаража тощо
    timestamp: int = 0         # коли створено сам матеріал
    saved_at: int = 0          # коли користувач його зберіг
    photo: bool = False
    video: bool = False
    thumb: str = ""            # мініатюра: URL або невелике зображення (лише для поточної сторінки)


class BookmarkList(BaseModel):
    items: List[BookmarkItem]
    total: int                 # скільки всього під поточним фільтром
    counts: dict               # лічильники вкладок: all, question, answer, topic, post, car, entry, master, photo, video


# ---------- Друзі й особисті повідомлення ----------
class FriendCodeOut(BaseModel):
    code: str


class FriendRequestIn(BaseModel):
    code: str = Field(min_length=1, max_length=40)


class FriendOut(BaseModel):
    name: str
    since: int = 0


class FriendRequestOut(BaseModel):
    id: int
    name: str
    created_at: int


class FriendsOverview(BaseModel):
    friends: List[FriendOut]
    incoming: List[FriendRequestOut]     # мені надіслали
    outgoing: List[FriendRequestOut]     # я надіслав


class DirectMessageCreate(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


class DirectMessageOut(BaseModel):
    id: int
    sender: str
    recipient: str
    text: str
    timestamp: int
    read: bool = False


class DirectThreadOut(BaseModel):
    friend: str
    last_id: int
    last_text: str
    last_ts: int
    unread: int = 0
