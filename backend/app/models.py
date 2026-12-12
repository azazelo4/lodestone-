import enum
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Table,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def uuid_pk():
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


class StateCategory(str, enum.Enum):
    backlog = "backlog"
    todo = "todo"
    in_progress = "in_progress"
    done = "done"
    cancelled = "cancelled"


CLOSED = (StateCategory.done, StateCategory.cancelled)


class Priority(str, enum.Enum):
    none = "none"
    low = "low"
    medium = "medium"
    high = "high"
    urgent = "urgent"


class IssueType(str, enum.Enum):
    task = "task"
    bug = "bug"
    story = "story"
    epic = "epic"


def _enum(e, name):
    return Enum(e, name=name, values_callable=lambda x: [i.value for i in x])


class AuthProvider(Base):
    """A way to sign in: local accounts, an LDAP/AD directory or an OpenID Connect identity provider (SSO)."""

    __tablename__ = "auth_providers"
    id: Mapped[uuid.UUID] = uuid_pk()
    slug: Mapped[str] = mapped_column(String(40), unique=True)
    type: Mapped[str] = mapped_column(String(10))  # local | ldap | oidc
    name: Mapped[str] = mapped_column(String(100))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    config: Mapped[dict] = mapped_column(JSONB, default=dict)
    secrets: Mapped[str | None] = mapped_column(Text)  # encrypted JSON, see crypto.py
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AppSetting(Base):
    __tablename__ = "app_settings"
    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[dict] = mapped_column(JSONB)


class User(Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = uuid_pk()
    username: Mapped[str] = mapped_column(String(150), unique=True, index=True)
    email: Mapped[str | None] = mapped_column(String(255))
    display_name: Mapped[str] = mapped_column(String(255))
    source: Mapped[str] = mapped_column(String(10), default="local")  # local | ldap | oidc
    provider_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("auth_providers.id", ondelete="SET NULL"))
    external_id: Mapped[str | None] = mapped_column(String(255))  # OIDC "sub"
    password_hash: Mapped[str | None] = mapped_column(String(255))
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class UserSession(Base):
    """A signed-in browser or API client. The session cookie carries this id (jti), so a session can be ended on
    the server: sign-out, "sign out everywhere", deactivation. A token whose row is gone or revoked is refused."""

    __tablename__ = "user_sessions"
    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ip: Mapped[str] = mapped_column(String(64), default="")
    user_agent: Mapped[str] = mapped_column(String(300), default="")


class Project(Base):
    __tablename__ = "projects"
    id: Mapped[uuid.UUID] = uuid_pk()
    key: Mapped[str] = mapped_column(String(10), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    lead_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    is_private: Mapped[bool] = mapped_column(Boolean, default=True)
    issue_seq: Mapped[int] = mapped_column(Integer, default=0)
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    lead: Mapped[User | None] = relationship()
    states: Mapped[list["State"]] = relationship(order_by="State.position", cascade="all, delete-orphan")
    members: Mapped[list["ProjectMember"]] = relationship(cascade="all, delete-orphan")


class Role(Base):
    """Named set of permissions (see rbac.py). scope: global | project."""

    __tablename__ = "roles"
    id: Mapped[uuid.UUID] = uuid_pk()
    key: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(80))
    description: Mapped[str] = mapped_column(Text, default="")
    scope: Mapped[str] = mapped_column(String(10))
    permissions: Mapped[list[str]] = mapped_column(ARRAY(String(40)), default=list)
    builtin: Mapped[bool] = mapped_column(Boolean, default=False)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)  # global role every user has


class UserRole(Base):
    __tablename__ = "user_roles"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    role_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True)


class UserGroup(Base):
    """Directory/IdP groups of a user, refreshed at every sign-in. name is lower-cased."""

    __tablename__ = "user_groups"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    provider_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("auth_providers.id", ondelete="CASCADE"),
                                                   primary_key=True)
    name: Mapped[str] = mapped_column(String(500), primary_key=True)


class GroupBinding(Base):
    """Gives a role to everyone in a directory group: globally (project_id is NULL) or in one project."""

    __tablename__ = "group_bindings"
    id: Mapped[uuid.UUID] = uuid_pk()
    provider_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("auth_providers.id", ondelete="CASCADE"))
    group: Mapped[str] = mapped_column(String(500))
    role_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("roles.id", ondelete="CASCADE"))
    project_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    role: Mapped[Role] = relationship()
    provider: Mapped[AuthProvider | None] = relationship()


class ProjectMember(Base):
    __tablename__ = "project_members"
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    role_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("roles.id", ondelete="RESTRICT"))
    user: Mapped[User] = relationship()
    role: Mapped[Role] = relationship()


class State(Base):
    __tablename__ = "states"
    id: Mapped[uuid.UUID] = uuid_pk()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(60))
    category: Mapped[StateCategory] = mapped_column(_enum(StateCategory, "state_category"))
    position: Mapped[int] = mapped_column(Integer, default=0)
    __table_args__ = (UniqueConstraint("project_id", "name"),)


class Label(Base):
    __tablename__ = "labels"
    id: Mapped[uuid.UUID] = uuid_pk()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(60))
    color: Mapped[str] = mapped_column(String(7), default="#8a8f98")
    __table_args__ = (UniqueConstraint("project_id", "name"),)


class Sprint(Base):
    """A cycle (time box). Called "cycle" in the UI; the table keeps its iteration-1 name."""

    __tablename__ = "sprints"
    id: Mapped[uuid.UUID] = uuid_pk()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    goal: Mapped[str] = mapped_column(Text, default="")
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    closed: Mapped[bool] = mapped_column(Boolean, default=False)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # a cycle kept by Lodestone for a project stage (portfolio.py): external_source = "stage"
    stage_def_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("stage_defs.id", ondelete="SET NULL"))
    external_source: Mapped[str | None] = mapped_column(String(40))


MODULE_STATUSES = ["backlog", "planned", "in_progress", "paused", "completed", "cancelled"]


class Module(Base):
    """A feature or epic-sized piece of work that groups issues across cycles. An issue can be in several."""

    __tablename__ = "modules"
    id: Mapped[uuid.UUID] = uuid_pk()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="planned")
    lead_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    start_date: Mapped[date | None] = mapped_column(Date)
    target_date: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    lead: Mapped[User | None] = relationship()
    __table_args__ = (UniqueConstraint("project_id", "name"),
                      CheckConstraint("status IN ('backlog','planned','in_progress','paused','completed','cancelled')",
                                      name="ck_modules_status"))


issue_assignees = Table(
    "issue_assignees", Base.metadata,
    Column("issue_id", ForeignKey("issues.id", ondelete="CASCADE"), primary_key=True),
    Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True),
)

issue_modules = Table(
    "issue_modules", Base.metadata,
    Column("issue_id", ForeignKey("issues.id", ondelete="CASCADE"), primary_key=True),
    Column("module_id", ForeignKey("modules.id", ondelete="CASCADE"), primary_key=True, index=True),
)

issue_labels = Table(
    "issue_labels", Base.metadata,
    Column("issue_id", ForeignKey("issues.id", ondelete="CASCADE"), primary_key=True),
    Column("label_id", ForeignKey("labels.id", ondelete="CASCADE"), primary_key=True),
)


class Issue(Base):
    __tablename__ = "issues"
    id: Mapped[uuid.UUID] = uuid_pk()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    number: Mapped[int] = mapped_column(Integer)
    type: Mapped[IssueType] = mapped_column(_enum(IssueType, "issue_type"), default=IssueType.task)
    title: Mapped[str] = mapped_column(String(300))
    description: Mapped[str] = mapped_column(Text, default="")
    state_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("states.id"), index=True)
    priority: Mapped[Priority] = mapped_column(_enum(Priority, "priority"), default=Priority.none)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("issues.id", ondelete="SET NULL"), index=True)
    sprint_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("sprints.id", ondelete="SET NULL"), index=True)
    reporter_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    start_date: Mapped[date | None] = mapped_column(Date)
    due_date: Mapped[date | None] = mapped_column(Date)
    estimate: Mapped[float | None] = mapped_column(Float)
    position: Mapped[float] = mapped_column(Float, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    project: Mapped[Project] = relationship()
    state: Mapped[State] = relationship()
    reporter: Mapped[User | None] = relationship(foreign_keys=[reporter_id])
    assignees: Mapped[list[User]] = relationship(secondary=issue_assignees, order_by=User.display_name)
    labels: Mapped[list[Label]] = relationship(secondary=issue_labels, order_by=Label.name)
    modules: Mapped[list[Module]] = relationship(secondary=issue_modules, order_by=Module.name)
    parent: Mapped["Issue | None"] = relationship(remote_side=[id])
    __table_args__ = (UniqueConstraint("project_id", "number"),)

    @property
    def module_ids(self) -> list[uuid.UUID]:
        return [m.id for m in self.modules]

    @property
    def key(self) -> str:
        return f"{self.project.key}-{self.number}"


# raster images Lodestone recognised by their bytes: the only attachments a browser is allowed to show inline
INLINE_TYPES = ("image/png", "image/jpeg", "image/gif", "image/webp")


class Attachment(Base):
    """A file on an issue. The bytes are in the storage (storage.py) under storage_key, never under the user's name."""

    __tablename__ = "attachments"
    id: Mapped[uuid.UUID] = uuid_pk()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    issue_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("issues.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(127))
    size: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    storage_key: Mapped[str] = mapped_column(String(255))
    uploaded_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    uploaded_by: Mapped[User | None] = relationship()

    @property
    def is_image(self) -> bool:
        return self.content_type in INLINE_TYPES


class Comment(Base):
    __tablename__ = "comments"
    id: Mapped[uuid.UUID] = uuid_pk()
    issue_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("issues.id", ondelete="CASCADE"), index=True)
    author_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    author: Mapped[User | None] = relationship()


class Activity(Base):
    """Field-level change log. state changes keep state ids → lead/cycle time analytics."""

    __tablename__ = "activities"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    issue_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("issues.id", ondelete="CASCADE"), index=True)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    field: Mapped[str] = mapped_column(String(40))
    old_value: Mapped[str | None] = mapped_column(Text)
    new_value: Mapped[str | None] = mapped_column(Text)
    old_ref: Mapped[str | None] = mapped_column(String(64))
    new_ref: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, server_default=func.now())
    actor: Mapped[User | None] = relationship()


class Page(Base):
    """A documentation page of a project (Markdown), in a tree."""

    __tablename__ = "pages"
    id: Mapped[uuid.UUID] = uuid_pk()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("pages.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text, default="")
    position: Mapped[float] = mapped_column(Float, default=0)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_by: Mapped[User | None] = relationship(foreign_keys=[updated_by_id])


class ProjectFinance(Base):
    """Budget and default hourly rate of a project. One row per project, created on first save."""

    __tablename__ = "project_finance"
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    budget: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    budget_hours: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    default_rate: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))  # per hour, for people without a rate
    start_date: Mapped[date | None] = mapped_column(Date)  # with end_date, spreads the budget into a plan line
    end_date: Mapped[date | None] = mapped_column(Date)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class MemberRate(Base):
    """Hourly rate of a person in a project from a date on. The latest rate not after the work date applies."""

    __tablename__ = "member_rates"
    id: Mapped[uuid.UUID] = uuid_pk()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    rate: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    valid_from: Mapped[date] = mapped_column(Date)
    user: Mapped[User] = relationship()
    __table_args__ = (UniqueConstraint("project_id", "user_id", "valid_from"),
                      CheckConstraint("rate >= 0", name="ck_member_rates_rate"))


class Worklog(Base):
    """Time spent on an issue by a person on a day."""

    __tablename__ = "worklogs"
    id: Mapped[uuid.UUID] = uuid_pk()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    issue_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("issues.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    work_date: Mapped[date] = mapped_column(Date)
    minutes: Mapped[int] = mapped_column(Integer)
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    user: Mapped[User | None] = relationship()
    issue: Mapped["Issue"] = relationship()
    __table_args__ = (CheckConstraint("minutes > 0 AND minutes <= 1440", name="ck_worklogs_minutes"),)


class Expense(Base):
    """Money spent on a project besides people's time: licenses, hardware, contractors, travel."""

    __tablename__ = "expenses"
    id: Mapped[uuid.UUID] = uuid_pk()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    spent_on: Mapped[date] = mapped_column(Date)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    category: Mapped[str] = mapped_column(String(40), default="other")
    description: Mapped[str] = mapped_column(Text, default="")
    issue_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("issues.id", ondelete="SET NULL"))
    module_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("modules.id", ondelete="SET NULL"))
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    issue: Mapped["Issue | None"] = relationship()
    module: Mapped[Module | None] = relationship()
    created_by: Mapped[User | None] = relationship()
    __table_args__ = (CheckConstraint("amount >= 0", name="ck_expenses_amount"),)


class ImportJob(Base):
    """An import from Jira, Plane or Confluence, run in the background. Secrets are wiped when it ends."""

    __tablename__ = "import_jobs"
    id: Mapped[uuid.UUID] = uuid_pk()
    source: Mapped[str] = mapped_column(String(20))  # jira | plane | confluence
    status: Mapped[str] = mapped_column(String(10), default="queued")  # queued | running | done | failed
    params: Mapped[dict] = mapped_column(JSONB, default=dict)
    secrets: Mapped[str | None] = mapped_column(Text)
    stats: Mapped[dict] = mapped_column(JSONB, default=dict)
    log: Mapped[str] = mapped_column(Text, default="")
    error: Mapped[str | None] = mapped_column(Text)
    project_key: Mapped[str | None] = mapped_column(String(10))
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[User | None] = relationship()


class ImportLink(Base):
    """What an external object became, so running the same import again updates instead of duplicating."""

    __tablename__ = "import_links"
    source: Mapped[str] = mapped_column(String(200), primary_key=True)  # e.g. jira:https://jira.corp.local
    kind: Mapped[str] = mapped_column(String(20), primary_key=True)  # issue | comment | page | cycle | module | state
    external_id: Mapped[str] = mapped_column(String(200), primary_key=True)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    local_id: Mapped[str] = mapped_column(String(64))


class LoginAttempt(Base):
    __tablename__ = "login_attempts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(150), index=True)
    ip: Mapped[str] = mapped_column(String(64), index=True)
    ok: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


DEFAULT_STATES = [
    ("Backlog", StateCategory.backlog),
    ("To Do", StateCategory.todo),
    ("In Progress", StateCategory.in_progress),
    ("In Review", StateCategory.in_progress),
    ("Done", StateCategory.done),
    ("Cancelled", StateCategory.cancelled),
]


class NotificationChannel(Base):
    """A messenger webhook: Slack, Mattermost, Rocket.Chat, Teams, Discord, Telegram or generic JSON.
    project_id NULL = events from every project (managed by admins)."""

    __tablename__ = "notification_channels"
    id: Mapped[uuid.UUID] = uuid_pk()
    project_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    type: Mapped[str] = mapped_column(String(20))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    events: Mapped[list[str]] = mapped_column(ARRAY(String(30)), default=list)
    lang: Mapped[str] = mapped_column(String(5), default="en")
    config: Mapped[dict] = mapped_column(JSONB, default=dict)
    secrets: Mapped[str | None] = mapped_column(Text)  # encrypted: url, bot_token, signing_secret
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class NotificationPref(Base):
    """Personal e-mail settings. No row = defaults (e-mail on, every event)."""

    __tablename__ = "notification_prefs"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    email_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    events: Mapped[list[str]] = mapped_column(ARRAY(String(30)), default=list)
    lang: Mapped[str | None] = mapped_column(String(5))


class OutboxMessage(Base):
    """Transactional outbox: written together with the change, sent by the worker with retries."""

    __tablename__ = "notification_outbox"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(10))  # email | webhook
    recipient: Mapped[str] = mapped_column(String(320))  # e-mail address or channel id
    subject: Mapped[str] = mapped_column(String(300), default="")
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    status: Mapped[str] = mapped_column(String(10), default="pending")  # pending | sent | failed
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# ---------- project portfolio: money by module, contracts, funding, stages, management control (portfolio.py)
MONEY = Numeric(16, 2)
CONTRACT_STATUSES = ["draft", "review", "signed", "done", "terminated"]
CONTRACTED = ("signed", "done")  # only these count as "contracted"
FIN_STATUSES = ["na", "review", "planned", "full", "partial", "paused", "stopped"]
FIN_SOURCES = ["na", "budget", "rnd", "invest", "clarify"]  # "undefined" is only ever the automatic value
STAGE_RULES = ["need", "approved", "contract"]
BLOCKERS = ["none", "medium", "high"]
REQUEST_STATUSES = ["draft", "review", "approved", "rejected"]


class BudgetLine(Base):
    """Money a project needs and got approved, per module; module_id NULL is the project as a whole."""

    __tablename__ = "budget_lines"
    id: Mapped[uuid.UUID] = uuid_pk()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    module_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("modules.id", ondelete="CASCADE"))
    need_amount: Mapped[Decimal] = mapped_column(MONEY, default=0)
    approved_amount: Mapped[Decimal] = mapped_column(MONEY, default=0)
    decision_needed: Mapped[str] = mapped_column(Text, default="")
    comment: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    __table_args__ = (CheckConstraint("need_amount >= 0 AND approved_amount >= 0", name="ck_budget_lines_amounts"),)


class Contractor(Base):
    __tablename__ = "contractors"
    id: Mapped[uuid.UUID] = uuid_pk()
    name: Mapped[str] = mapped_column(String(300))
    tax_id: Mapped[str | None] = mapped_column(String(40), index=True)  # BIN / INN / VAT number
    external_id: Mapped[str | None] = mapped_column(String(100), unique=True)  # id in the accounting system
    contact: Mapped[str] = mapped_column(Text, default="")
    note: Mapped[str] = mapped_column(Text, default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    source: Mapped[str] = mapped_column(String(10), default="manual")  # manual | import
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Contract(Base):
    __tablename__ = "contracts"
    id: Mapped[uuid.UUID] = uuid_pk()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    module_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("modules.id", ondelete="SET NULL"))
    contractor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("contractors.id", ondelete="RESTRICT"), index=True)
    number: Mapped[str] = mapped_column(String(100))
    signed_on: Mapped[date | None] = mapped_column(Date)
    ends_on: Mapped[date | None] = mapped_column(Date)
    amount: Mapped[Decimal] = mapped_column(MONEY, default=0)
    vat_included: Mapped[bool] = mapped_column(Boolean, default=True)
    status: Mapped[str] = mapped_column(String(12), default="draft")
    comment: Mapped[str] = mapped_column(Text, default="")
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    contractor: Mapped[Contractor] = relationship()
    module: Mapped[Module | None] = relationship()
    __table_args__ = (CheckConstraint("amount >= 0", name="ck_contracts_amount"),
                      CheckConstraint("length(trim(number)) > 0", name="ck_contracts_number"),
                      CheckConstraint("status IN ('draft','review','signed','done','terminated')",
                                      name="ck_contracts_status"))


class Payment(Base):
    __tablename__ = "payments"
    id: Mapped[uuid.UUID] = uuid_pk()
    contract_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("contracts.id", ondelete="CASCADE"), index=True)
    paid_on: Mapped[date] = mapped_column(Date)
    amount: Mapped[Decimal] = mapped_column(MONEY)
    comment: Mapped[str] = mapped_column(Text, default="")
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    created_by: Mapped[User | None] = relationship()
    __table_args__ = (CheckConstraint("amount > 0", name="ck_payments_amount"),)


class PortfolioDict(Base):
    """Reference lists of the portfolio: kind = direction (IT, industrial safety...) | customer (a department)."""

    __tablename__ = "portfolio_dicts"
    id: Mapped[uuid.UUID] = uuid_pk()
    kind: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(200))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    __table_args__ = (UniqueConstraint("kind", "name"),)


class StageTemplate(Base):
    __tablename__ = "stage_templates"
    id: Mapped[uuid.UUID] = uuid_pk()
    name: Mapped[str] = mapped_column(String(120), unique=True)
    label: Mapped[str | None] = mapped_column(String(60))  # projects with this label get this template
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    stages: Mapped[list["StageDef"]] = relationship(order_by="StageDef.position", cascade="all, delete-orphan",
                                                    passive_deletes=True)


class StageDef(Base):
    __tablename__ = "stage_defs"
    id: Mapped[uuid.UUID] = uuid_pk()
    template_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("stage_templates.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    name: Mapped[str] = mapped_column(String(100))
    rule: Mapped[str | None] = mapped_column(String(10))  # need | approved | contract
    weight: Mapped[Decimal | None] = mapped_column(Numeric(6, 3))  # share of the work for SPI; NULL = equal
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class ProjectPortfolio(Base):
    """Portfolio attributes of a project. NULL in fin_status / fin_source / stage_control means "automatic"."""

    __tablename__ = "project_portfolio"
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    labels: Mapped[list[str]] = mapped_column(ARRAY(String(60)), default=list)
    fin_status: Mapped[str | None] = mapped_column(String(10))
    fin_status_note: Mapped[str] = mapped_column(String(500), default="")
    fin_source: Mapped[str | None] = mapped_column(String(10))
    on_control: Mapped[bool] = mapped_column(Boolean, default=False)
    control_set_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    control_set_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    stage_control: Mapped[bool | None] = mapped_column(Boolean)
    stage_template_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("stage_templates.id", ondelete="SET NULL"))
    blocker: Mapped[str] = mapped_column(String(10), default="none")
    problem: Mapped[str] = mapped_column(Text, default="")
    decision_needed: Mapped[str] = mapped_column(Text, default="")
    baseline_end: Mapped[date | None] = mapped_column(Date)
    baseline_set_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    direction_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("portfolio_dicts.id", ondelete="SET NULL"))
    customer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("portfolio_dicts.id", ondelete="SET NULL"))
    start_date: Mapped[date | None] = mapped_column(Date)
    request_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("project_requests.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class StageOverride(Base):
    """Manual correction of a project stage: plan, fact, "not needed" (skipped), note."""

    __tablename__ = "stage_overrides"
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    stage_def_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("stage_defs.id", ondelete="CASCADE"), primary_key=True)
    plan_date: Mapped[date | None] = mapped_column(Date)
    fact_date: Mapped[date | None] = mapped_column(Date)
    skipped: Mapped[bool] = mapped_column(Boolean, default=False)
    note: Mapped[str] = mapped_column(Text, default="")
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    updated_by: Mapped[User | None] = relationship()


class ProjectDeputy(Base):
    """Deputy project manager: has the project manager's portfolio rights in one project."""

    __tablename__ = "project_deputies"
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    user: Mapped[User] = relationship()


class ProjectRequest(Base):
    """A request for a new project. Once approved, a project is created from it."""

    __tablename__ = "project_requests"
    id: Mapped[uuid.UUID] = uuid_pk()
    title: Mapped[str] = mapped_column(String(200))
    pm_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    direction_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("portfolio_dicts.id", ondelete="SET NULL"))
    customer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("portfolio_dicts.id", ondelete="SET NULL"))
    labels: Mapped[list[str]] = mapped_column(ARRAY(String(60)), default=list)
    justification: Mapped[str] = mapped_column(Text, default="")
    need_estimate: Mapped[Decimal | None] = mapped_column(MONEY)
    status: Mapped[str] = mapped_column(String(10), default="draft")
    project_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"))
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    decided_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    pm: Mapped[User | None] = relationship(foreign_keys=[pm_id])
    created_by: Mapped[User | None] = relationship(foreign_keys=[created_by_id])
    project: Mapped[Project | None] = relationship()
    __table_args__ = (CheckConstraint("status IN ('draft','review','approved','rejected')",
                                      name="ck_project_requests_status"),)


class AuditEntry(Base):
    """Who changed what in the portfolio: changes = {field: [old, new]}."""

    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    entity: Mapped[str] = mapped_column(String(30))
    entity_id: Mapped[str] = mapped_column(String(64))
    project_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"), index=True)
    action: Mapped[str] = mapped_column(String(10))  # create | update | delete
    changes: Mapped[dict] = mapped_column(JSONB, default=dict)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    actor: Mapped[User | None] = relationship()
