import re
import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator

from .models import INLINE_TYPES, IssueType, Priority, StateCategory


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------- users / auth
class UserOut(ORM):
    id: uuid.UUID
    username: str
    display_name: str
    email: str | None
    is_admin: bool
    is_active: bool
    source: str


class UserBrief(ORM):
    id: uuid.UUID
    username: str
    display_name: str


class MeOut(UserOut):
    permissions: list[str] = []


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=150)
    password: str = Field(min_length=1, max_length=512)
    provider: str | None = None  # slug of an LDAP provider when there are several


class ProviderBrief(BaseModel):
    slug: str
    type: str
    name: str


class AuthConfig(BaseModel):
    setup_required: bool
    password: bool  # show the username/password form
    password_providers: list[ProviderBrief]  # local / ldap
    sso: list[ProviderBrief]  # oidc buttons


# ---------- auth providers (admin, setup wizard)
class ProviderIn(BaseModel):
    slug: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,39}$")
    type: str = Field(pattern=r"^(local|ldap|oidc)$")
    name: str = Field(min_length=1, max_length=100)
    enabled: bool = True
    position: int = 0
    config: dict = {}  # secrets (bind_password, client_secret) may be included; they are stored encrypted


class ProviderPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    enabled: bool | None = None
    position: int | None = None
    config: dict | None = None  # replaces non-secret settings
    secrets: dict | None = None  # {"client_secret": "..."}; omitted keys are kept, "" clears


class ProviderOut(ORM):
    id: uuid.UUID
    slug: str
    type: str
    name: str
    enabled: bool
    position: int
    config: dict
    secrets_set: list[str] = []
    redirect_uri: str | None = None  # OIDC: register this in the IdP


class ProviderTest(BaseModel):
    provider: ProviderIn | None = None  # unsaved settings (wizard)
    provider_id: uuid.UUID | None = None  # or a saved provider
    username: str = ""  # LDAP: also look this user up


class TestResult(BaseModel):
    ok: bool
    message: str


# ---------- setup wizard
class SetupAdmin(BaseModel):
    username: str = Field(min_length=2, max_length=150, pattern=r"^[A-Za-z0-9._-]+$")
    display_name: str = Field(min_length=1, max_length=255)
    email: str | None = None
    password: str = Field(min_length=10, max_length=256)


class SetupIn(BaseModel):
    token: str = Field(max_length=200)
    admin: SetupAdmin
    local_mode: str = Field(default="all", pattern=r"^(all|admins)$")  # admins = break-glass only
    providers: list[ProviderIn] = []  # ldap / oidc


class SetupToken(BaseModel):
    token: str = Field(max_length=200)


class SetupStatus(BaseModel):
    required: bool
    base_url: str


# ---------- RBAC
class PermissionInfo(BaseModel):
    key: str
    scope: str


class RoleBrief(ORM):
    id: uuid.UUID
    key: str
    name: str


class RoleOut(RoleBrief):
    description: str
    scope: str
    permissions: list[str]
    builtin: bool
    is_default: bool


class RoleIn(BaseModel):
    key: str = Field(pattern=r"^[a-z][a-z0-9_-]{1,39}$")
    name: str = Field(min_length=1, max_length=80)
    description: str = ""
    scope: str = Field(pattern=r"^(global|project)$")
    permissions: list[str] = []


class RolePatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    description: str | None = None
    permissions: list[str] | None = None
    is_default: bool | None = None


class BindingIn(BaseModel):
    group: str = Field(min_length=1, max_length=500)  # LDAP group DN or IdP group name
    role: str  # role key
    provider: str | None = None  # provider slug; empty = group of that name from any provider


class BindingOut(ORM):
    id: uuid.UUID
    group: str
    role: RoleBrief
    provider: ProviderBrief | None
    project_key: str | None = None


class UserRolesIn(BaseModel):
    roles: list[str]  # global role keys


class UserAdminPatch(BaseModel):
    is_admin: bool | None = None
    is_active: bool | None = None


class LocalUserIn(BaseModel):
    username: str = Field(min_length=2, max_length=150, pattern=r"^[A-Za-z0-9._-]+$")
    display_name: str = Field(min_length=1, max_length=255)
    email: str | None = None
    password: str = Field(min_length=10, max_length=256)
    is_admin: bool = False


# ---------- projects
KEY_RE = re.compile(r"^[A-Z][A-Z0-9]{1,9}$")


class StateOut(ORM):
    id: uuid.UUID
    name: str
    category: StateCategory
    position: int


class StateIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    category: StateCategory
    position: int | None = None


class StatePatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=60)
    category: StateCategory | None = None
    position: int | None = None


class ProjectIn(BaseModel):
    key: str
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    is_private: bool = True

    @field_validator("key")
    @classmethod
    def _key(cls, v: str) -> str:
        v = v.strip().upper()
        if not KEY_RE.match(v):
            raise ValueError("key: 2-10 Latin letters/digits, starting with a letter")
        return v


class ProjectPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    is_private: bool | None = None
    lead_id: uuid.UUID | None = None
    archived: bool | None = None


class ProjectOut(ORM):
    id: uuid.UUID
    key: str
    name: str
    description: str
    is_private: bool
    archived: bool
    lead: UserBrief | None
    created_at: datetime


class ProjectDetail(ProjectOut):
    states: list[StateOut]
    my_role: str | None = None  # key of the direct membership role
    my_permissions: list[str] = []
    open_issues: int = 0


class MemberOut(ORM):
    user: UserBrief
    role: RoleBrief


class MemberIn(BaseModel):
    user_id: uuid.UUID
    role: str = "member"  # project role key


class MemberPatch(BaseModel):
    role: str


class LabelOut(ORM):
    id: uuid.UUID
    name: str
    color: str


class LabelIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    color: str = Field(default="#8a8f98", pattern=r"^#[0-9a-fA-F]{6}$")


class SprintIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    goal: str = ""
    start_date: date | None = None
    end_date: date | None = None


class SprintPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    goal: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    closed: bool | None = None


class Progress(BaseModel):
    total: int = 0
    scope: int = 0
    done: int = 0
    percent: int = 0
    by_category: dict[str, int] = {}
    points_scope: float = 0
    points_done: float = 0
    points_percent: int = 0


class SprintOut(ORM):
    id: uuid.UUID
    name: str
    goal: str
    start_date: date | None
    end_date: date | None
    closed: bool
    closed_at: datetime | None = None
    status: str = "draft"  # draft (no dates) | upcoming | active | completed
    progress: Progress = Progress()


class SprintComplete(BaseModel):
    move_to: uuid.UUID | None = None  # unfinished issues go to this cycle, or to no cycle


class ModuleIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = ""
    status: str = Field(default="planned", pattern=r"^(backlog|planned|in_progress|paused|completed|cancelled)$")
    lead_id: uuid.UUID | None = None
    start_date: date | None = None
    target_date: date | None = None


class ModulePatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = None
    status: str | None = Field(default=None, pattern=r"^(backlog|planned|in_progress|paused|completed|cancelled)$")
    lead_id: uuid.UUID | None = None
    start_date: date | None = None
    target_date: date | None = None


class ModuleOut(ORM):
    id: uuid.UUID
    name: str
    description: str
    status: str
    lead: UserBrief | None
    start_date: date | None
    target_date: date | None
    created_at: datetime
    progress: Progress = Progress()


class BurnPoint(BaseModel):
    date: date
    scope: int | None
    done: int | None
    points_scope: float | None
    points_done: float | None


class ProgressDetail(BaseModel):
    progress: Progress
    start: date
    end: date
    burndown: list[BurnPoint]
    people: list[dict]


# ---------- issues
class IssueIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    description: str = ""
    type: IssueType = IssueType.task
    state_id: uuid.UUID | None = None
    priority: Priority = Priority.none
    assignee_ids: list[uuid.UUID] = []
    label_ids: list[uuid.UUID] = []
    module_ids: list[uuid.UUID] = []
    parent_key: str | None = None
    sprint_id: uuid.UUID | None = None
    start_date: date | None = None
    due_date: date | None = None
    estimate: float | None = Field(default=None, ge=0)


class IssuePatch(BaseModel):
    """Only fields present in the request are changed (exclude_unset)."""

    title: str | None = Field(default=None, min_length=1, max_length=300)
    description: str | None = None
    type: IssueType | None = None
    state_id: uuid.UUID | None = None
    priority: Priority | None = None
    assignee_ids: list[uuid.UUID] | None = None
    label_ids: list[uuid.UUID] | None = None
    module_ids: list[uuid.UUID] | None = None
    parent_key: str | None = None
    sprint_id: uuid.UUID | None = None
    start_date: date | None = None
    due_date: date | None = None
    estimate: float | None = Field(default=None, ge=0)
    position: float | None = None


class IssueOut(ORM):
    id: uuid.UUID
    key: str
    number: int
    type: IssueType
    title: str
    priority: Priority
    state: StateOut
    assignees: list[UserBrief]
    labels: list[LabelOut]
    parent_key: str | None = None
    sprint_id: uuid.UUID | None
    module_ids: list[uuid.UUID] = []
    start_date: date | None
    due_date: date | None
    estimate: float | None
    position: float
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None
    subtasks_total: int = 0
    subtasks_done: int = 0


class IssueDetail(IssueOut):
    description: str
    reporter: UserBrief | None
    project_key: str = ""
    started_at: datetime | None
    subtasks: list[IssueOut] = []


class CommentIn(BaseModel):
    body: str = Field(min_length=1, max_length=20000)


class CommentOut(ORM):
    id: uuid.UUID
    body: str
    author: UserBrief | None
    created_at: datetime
    edited_at: datetime | None


class AttachmentOut(ORM):
    id: uuid.UUID
    name: str
    content_type: str
    size: int
    uploaded_by: UserBrief | None
    created_at: datetime

    @computed_field
    @property
    def is_image(self) -> bool:
        return self.content_type in INLINE_TYPES

    @computed_field
    @property
    def url(self) -> str:
        return f"/api/attachments/{self.id}"


class ActivityOut(ORM):
    id: int
    field: str
    old_value: str | None
    new_value: str | None
    actor: UserBrief | None
    created_at: datetime


# ---------- notifications
class NotifyPrefs(BaseModel):
    email_enabled: bool = True
    events: list[str] = []
    lang: str | None = Field(default=None, pattern=r"^(en|ru)$")


class SmtpIn(BaseModel):
    enabled: bool = True
    host: str = Field(default="", max_length=255)
    port: int = Field(default=587, ge=1, le=65535)
    security: str = Field(default="starttls", pattern=r"^(none|starttls|ssl)$")
    username: str = ""
    password: str | None = None  # None = keep the stored one
    from_address: str = Field(default="", max_length=320)


class SmtpOut(BaseModel):
    enabled: bool
    host: str
    port: int
    security: str
    username: str
    from_address: str
    password_set: bool


class SmtpTest(BaseModel):
    to: str = Field(min_length=3, max_length=320)


class ChannelIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    type: str = Field(pattern=r"^(slack|mattermost|rocketchat|teams|discord|telegram|generic)$")
    enabled: bool = True
    events: list[str] = ["created", "assigned", "state_changed", "commented"]
    lang: str = Field(default="en", pattern=r"^(en|ru)$")
    config: dict = {}  # telegram: chat_id, thread_id, api_url
    secrets: dict = {}  # url / bot_token / signing_secret; omitted or "" keeps the stored value on update


class ChannelOut(ORM):
    id: uuid.UUID
    name: str
    type: str
    enabled: bool
    events: list[str]
    lang: str
    config: dict
    secrets_set: list[str] = []
    project_key: str | None = None


class OutboxOut(ORM):
    id: int
    kind: str
    recipient: str
    subject: str
    status: str
    attempts: int
    last_error: str | None
    created_at: datetime
    sent_at: datetime | None
    next_attempt_at: datetime


# ---------- documentation pages
class PageIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    body: str = Field(default="", max_length=2_000_000)
    parent_id: uuid.UUID | None = None


class PagePatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    body: str | None = Field(default=None, max_length=2_000_000)
    parent_id: uuid.UUID | None = None
    position: float | None = None


class PageBrief(ORM):
    id: uuid.UUID
    parent_id: uuid.UUID | None
    title: str
    position: float
    updated_at: datetime


class PageOut(PageBrief):
    body: str
    created_at: datetime
    updated_by: UserBrief | None


# ---------- imports
class ImportSource(BaseModel):
    """Where to import from. Credentials are kept encrypted only while the job runs."""

    source: str = Field(pattern=r"^(jira|plane|confluence)$")
    url: str = Field(min_length=8, max_length=500)
    workspace: str = Field(default="", max_length=100)  # Plane workspace slug
    username: str = Field(default="", max_length=200)  # Jira/Confluence Cloud: account e-mail; Server: login
    token: str = Field(default="", max_length=2000)  # API token / personal access token / password


class ImportIn(ImportSource):
    remote: str = Field(min_length=1, max_length=200)  # Jira project key, Plane project id, Confluence space key
    target_key: str = Field(min_length=2, max_length=10, pattern=r"^[A-Za-z][A-Za-z0-9]{1,9}$")
    target_name: str = Field(default="", max_length=200)  # used when the project is created
    include_comments: bool = True
    include_attachments: bool = True


class RemoteProject(BaseModel):
    id: str
    key: str
    name: str


class ImportJobOut(ORM):
    id: uuid.UUID
    source: str
    status: str
    params: dict
    stats: dict
    log: str
    error: str | None
    project_key: str | None
    created_by: UserBrief | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


# ---------- finance
class FinanceSettingsIn(BaseModel):
    currency: str = Field(default="USD", pattern=r"^[A-Z]{3}$")
    budget: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    budget_hours: Decimal | None = Field(default=None, ge=0, max_digits=10, decimal_places=2)
    default_rate: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    start_date: date | None = None
    end_date: date | None = None


class FinanceSettingsOut(BaseModel):
    currency: str = "USD"
    budget: float | None = None
    budget_hours: float | None = None
    default_rate: float | None = None
    start_date: date | None = None
    end_date: date | None = None


class RateIn(BaseModel):
    user_id: uuid.UUID
    rate: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    valid_from: date


class RateOut(BaseModel):
    id: uuid.UUID
    user: UserBrief
    rate: float
    valid_from: date


class WorklogIn(BaseModel):
    minutes: int = Field(gt=0, le=1440)
    work_date: date | None = None  # today
    note: str = Field(default="", max_length=2000)
    user_id: uuid.UUID | None = None  # someone else's time: needs finance.manage


class WorklogPatch(BaseModel):
    minutes: int | None = Field(default=None, gt=0, le=1440)
    work_date: date | None = None
    note: str | None = Field(default=None, max_length=2000)


class WorklogOut(BaseModel):
    id: uuid.UUID
    issue_key: str
    issue_title: str
    user: UserBrief | None
    work_date: date
    minutes: int
    note: str
    created_at: datetime
    cost: float | None = None  # only for people who may see money


class IssueWorklogs(BaseModel):
    total_minutes: int
    estimate: float | None
    currency: str | None = None  # set when costs are shown
    items: list[WorklogOut]


class ExpenseIn(BaseModel):
    spent_on: date
    amount: Decimal = Field(ge=0, max_digits=14, decimal_places=2)
    category: str = Field(default="other", min_length=1, max_length=40)
    description: str = Field(default="", max_length=2000)
    issue_key: str | None = None
    module_id: uuid.UUID | None = None


class ExpensePatch(BaseModel):
    spent_on: date | None = None
    amount: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    category: str | None = Field(default=None, min_length=1, max_length=40)
    description: str | None = Field(default=None, max_length=2000)
    issue_key: str | None = None
    module_id: uuid.UUID | None = None


class NamedRef(BaseModel):
    id: uuid.UUID
    name: str


class ExpenseOut(BaseModel):
    id: uuid.UUID
    spent_on: date
    amount: float
    category: str
    description: str
    issue_key: str | None
    module: NamedRef | None
    created_by: UserBrief | None
    created_at: datetime


class FinanceTotals(BaseModel):
    budget: float | None
    budget_hours: float | None
    hours: float
    labor: float
    expenses: float
    spent: float
    remaining: float | None
    percent: float | None  # of budget spent
    hours_percent: float | None
    unrated_hours: float  # hours of people with no rate while the project has no default rate
    forecast: float | None  # spend at end_date if the burn rate so far holds


class FinanceMonth(BaseModel):
    month: date
    hours: float
    labor: float
    expenses: float
    actual: float | None  # cumulative spend; None for months in the future
    plan: float | None  # cumulative budget spread evenly from start_date to end_date


class FinanceBucket(BaseModel):
    id: uuid.UUID | None = None
    name: str
    hours: float
    cost: float
    rate: float | None = None
    estimate: float | None = None
    key: str | None = None


class FinanceSummary(BaseModel):
    settings: FinanceSettingsOut
    totals: FinanceTotals
    months: list[FinanceMonth]
    people: list[FinanceBucket]
    modules: list[FinanceBucket]
    cycles: list[FinanceBucket]
    issues: list[FinanceBucket]
    categories: list[FinanceBucket]


# ---------- project portfolio
def _money(**kw):
    return Field(ge=0, max_digits=16, decimal_places=2, **kw)


class BudgetRowIn(BaseModel):
    module_id: uuid.UUID | None = None
    need_amount: Decimal = _money(default=Decimal(0))
    approved_amount: Decimal = _money(default=Decimal(0))
    decision_needed: str = Field(default="", max_length=1000)
    comment: str = Field(default="", max_length=1000)


class BudgetIn(BaseModel):
    rows: list[BudgetRowIn] = Field(max_length=500)


class FundingIn(BaseModel):
    """None = automatic. Fields left out stay as they are."""
    fin_status: str | None = Field(default=None, pattern=r"^(na|review|planned|full|partial|paused|stopped)$")
    fin_status_note: str | None = Field(default=None, max_length=500)
    fin_source: str | None = Field(default=None, pattern=r"^(na|budget|rnd|invest|clarify)$")


class ControlIn(BaseModel):
    on_control: bool


class StageConfigIn(BaseModel):
    stage_control: bool | None = None  # None = by the scope mode
    template_id: uuid.UUID | None = None  # None = by label, else the default
    labels: list[str] | None = Field(default=None, max_length=30)


class StageOverrideIn(BaseModel):
    plan_date: date | None = None
    fact_date: date | None = None
    skipped: bool = False
    note: str = Field(default="", max_length=1000)


class StageCycleIn(BaseModel):
    start_date: date | None = None
    end_date: date | None = None


class DecisionIn(BaseModel):
    blocker: str | None = Field(default=None, pattern=r"^(none|medium|high)$")
    problem: str | None = Field(default=None, max_length=4000)
    decision_needed: str | None = Field(default=None, max_length=4000)
    start_date: date | None = None
    direction_id: uuid.UUID | None = None
    customer_id: uuid.UUID | None = None


class DeputyIn(BaseModel):
    user_id: uuid.UUID


class ContractorIn(BaseModel):
    name: str = Field(min_length=1, max_length=300)
    tax_id: str | None = Field(default=None, max_length=40)
    external_id: str | None = Field(default=None, max_length=100)
    contact: str = Field(default="", max_length=1000)
    note: str = Field(default="", max_length=2000)
    is_active: bool = True


class ContractorPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=300)
    tax_id: str | None = Field(default=None, max_length=40)
    external_id: str | None = Field(default=None, max_length=100)
    contact: str | None = Field(default=None, max_length=1000)
    note: str | None = Field(default=None, max_length=2000)
    is_active: bool | None = None


class ContractIn(BaseModel):
    module_id: uuid.UUID | None = None
    contractor_id: uuid.UUID
    number: str = Field(min_length=1, max_length=100)
    signed_on: date | None = None
    ends_on: date | None = None
    amount: Decimal = _money(default=Decimal(0))
    vat_included: bool = True
    status: str = Field(default="draft", pattern=r"^(draft|review|signed|done|terminated)$")
    comment: str = Field(default="", max_length=2000)

    @field_validator("number")
    @classmethod
    def _number(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("number cannot be empty")
        return v.strip()


class ContractPatch(BaseModel):
    module_id: uuid.UUID | None = None
    contractor_id: uuid.UUID | None = None
    number: str | None = Field(default=None, min_length=1, max_length=100)
    signed_on: date | None = None
    ends_on: date | None = None
    amount: Decimal | None = _money(default=None)
    vat_included: bool | None = None
    status: str | None = Field(default=None, pattern=r"^(draft|review|signed|done|terminated)$")
    comment: str | None = Field(default=None, max_length=2000)


class PaymentIn(BaseModel):
    paid_on: date
    amount: Decimal = Field(gt=0, max_digits=16, decimal_places=2)
    comment: str = Field(default="", max_length=500)


class StageDefIn(BaseModel):
    id: uuid.UUID | None = None
    name: str = Field(min_length=1, max_length=100)
    rule: str | None = Field(default=None, pattern=r"^(need|approved|contract)$")
    weight: Decimal | None = Field(default=None, gt=0, max_digits=6, decimal_places=3)
    is_active: bool = True


class TemplateIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    label: str | None = Field(default=None, max_length=60)
    is_default: bool = False
    is_active: bool = True
    position: int = 0
    stages: list[StageDefIn] = Field(default=[], max_length=50)


class EnableAllIn(BaseModel):
    template_id: uuid.UUID | None = None


class PortfolioSettingsIn(BaseModel):
    scope_mode: str = Field(pattern=r"^(all|label)$")
    scope_label: str = Field(default="", max_length=60)
    currency: str = Field(default="USD", pattern=r"^[A-Z]{3}$")
    tax_id_label: str = Field(default="Tax ID", min_length=1, max_length=30)
    control_name: str = Field(default="", max_length=100)
    review_name: str = Field(default="", max_length=100)
    report_lang: str = Field(default="en", pattern=r"^(en|ru)$")


class DictIn(BaseModel):
    kind: str = Field(pattern=r"^(direction|customer)$")
    name: str = Field(min_length=1, max_length=200)


class DictPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    is_active: bool | None = None


class RequestIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    pm_id: uuid.UUID | None = None
    direction_id: uuid.UUID | None = None
    customer_id: uuid.UUID | None = None
    labels: list[str] = Field(default=[], max_length=30)
    justification: str = Field(default="", max_length=10000)
    need_estimate: Decimal | None = _money(default=None)


class RequestPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    pm_id: uuid.UUID | None = None
    direction_id: uuid.UUID | None = None
    customer_id: uuid.UUID | None = None
    labels: list[str] | None = Field(default=None, max_length=30)
    justification: str | None = Field(default=None, max_length=10000)
    need_estimate: Decimal | None = _money(default=None)


class RequestStatusIn(BaseModel):
    status: str = Field(pattern=r"^(draft|review|approved|rejected)$")


class RequestProjectIn(BaseModel):
    key: str
    name: str | None = Field(default=None, min_length=1, max_length=200)
    is_private: bool = True

    @field_validator("key")
    @classmethod
    def _key(cls, v: str) -> str:
        v = v.strip().upper()
        if not KEY_RE.match(v):
            raise ValueError("key: 2-10 Latin letters/digits, starting with a letter")
        return v


class AccessIn(BaseModel):
    user_id: uuid.UUID
    role: str = Field(pattern=r"^(portfolio_admin|financier|observer)$")


class AccessGroupIn(BaseModel):
    group: str = Field(min_length=1, max_length=500)
    role: str = Field(pattern=r"^(portfolio_admin|financier|observer)$")
    provider_id: uuid.UUID | None = None
