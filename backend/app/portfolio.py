"""Project portfolio: money by module, contracts, funding status, stages (stage = cycle), management control.

The numbers that reports need live in SQL views (analytics.fin_* and analytics.project_stage*, migration 0009);
the API reads the same views, so a Power BI report and the Lodestone screen never disagree.

Who may do what is a rank: observer < project manager (the project lead or a deputy) < financier < admin.
"Senior role wins": a financier who also leads a project has the financier's rights there.
"""
import re
import uuid
from datetime import date, datetime
from decimal import Decimal

from fastapi import HTTPException, Request
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from . import rbac
from .config import get_settings
from .models import (
    AppSetting,
    AuditEntry,
    Issue,
    Project,
    ProjectDeputy,
    ProjectPortfolio,
    Sprint,
    StageDef,
    StageTemplate,
    User,
)

NONE, OBSERVER, PM, FINANCIER, ADMIN = 0, 1, 2, 3, 4
RANK_NAMES = {NONE: None, OBSERVER: "observer", PM: "pm", FINANCIER: "financier", ADMIN: "admin"}
SETTINGS_KEY = "portfolio"
STAGE_SOURCE = "stage"


# ---------- texts of errors the UI shows as they are
TEXTS = {
    "en": {
        "no_access": "You have no access to the portfolio of this project",
        "need_rank.pm": "Only the project manager, a deputy, a financier or an admin can change this",
        "need_rank.financier": "Only a financier or an admin can change this",
        "need_rank.admin": "Only a portfolio admin can change this",
        "approved_pm": "Only a financier can change the approved amount",
        "contract_has_payments": "The contract has payments ({n}). Delete the payments first.",
        "stage_dates_pm": "Dates of a stage cycle are the stage plan: only the project manager, a deputy or "
                          "a portfolio admin can change them.",
        "stage_cycle_in_use": "This cycle is a stage of the project template. Remove the stage from the template "
                              "or turn off stage control first.",
        "contractor_has_contracts": "The contractor has contracts ({n}). Make it inactive instead.",
        "template_default": "The default template cannot be deleted. Make another template the default first.",
        "template_in_use": "The template is used by projects on stage control: {projects}",
        "template_need_default": "One template must stay the default",
        "baseline_set": "The baseline date is already fixed ({date})",
        "baseline_no_plan": "Set the planned date of the last stage first",
        "module": "The module must be in this project",
        "contractor": "Unknown contractor",
        "stage": "This stage is not in the project's template",
        "request_status": "A request in status “{status}” cannot be changed this way",
        "request_edit": "Only the author, the project manager or a financier can change the request",
        "request_project": "A project was already created from this request",
        "project_key": "Project key {key} is taken",
        "dict": "Unknown reference value",
        "import_format": "Upload a .xlsx or .csv file with the template's columns",
        "import_row": "Row {row}: {error}",
        "name_required": "name is required",
        "user": "Unknown user",
    },
    "ru": {
        "no_access": "У вас нет доступа к портфелю этого проекта",
        "need_rank.pm": "Менять это могут руководитель проекта, заместитель, финансист или администратор",
        "need_rank.financier": "Менять это могут только финансист или администратор",
        "need_rank.admin": "Менять это может только администратор портфеля",
        "approved_pm": "Сумму «Одобрено» может менять только финансист",
        "contract_has_payments": "По договору есть оплаты ({n}). Сначала удалите оплаты.",
        "stage_dates_pm": "Даты цикла-стадии это план стадии: менять их могут только руководитель проекта, "
                          "заместитель или администратор портфеля.",
        "stage_cycle_in_use": "Этот цикл является стадией шаблона проекта. Сначала уберите стадию из шаблона "
                              "или отключите контроль стадий.",
        "contractor_has_contracts": "У подрядчика есть договоры ({n}). Вместо удаления сделайте его недействующим.",
        "template_default": "Шаблон по умолчанию удалить нельзя. Сначала сделайте шаблоном по умолчанию другой.",
        "template_in_use": "Шаблон используют проекты на контроле стадий: {projects}",
        "template_need_default": "Один шаблон должен оставаться шаблоном по умолчанию",
        "baseline_set": "Базовый срок уже зафиксирован ({date})",
        "baseline_no_plan": "Сначала задайте плановую дату последней стадии",
        "module": "Модуль должен быть из этого проекта",
        "contractor": "Подрядчик не найден",
        "stage": "Этой стадии нет в шаблоне проекта",
        "request_status": "Заявку в статусе «{status}» так изменить нельзя",
        "request_edit": "Менять заявку могут автор, руководитель проекта или финансист",
        "request_project": "Из этой заявки уже создан проект",
        "project_key": "Ключ проекта {key} уже занят",
        "dict": "Неизвестное значение справочника",
        "import_format": "Загрузите файл .xlsx или .csv с колонками шаблона",
        "import_row": "Строка {row}: {error}",
        "name_required": "не заполнено название",
        "user": "Пользователь не найден",
    },
}


def lang_of(request: Request | None) -> str:
    header = (request.headers.get("accept-language", "") if request else "").lower()
    return "ru" if header.startswith("ru") else "en"


class Tr:
    """Translator of API errors, from the Accept-Language the UI sends (its own language, not the browser's)."""

    def __init__(self, request: Request):
        self.lang = lang_of(request)

    def __call__(self, key: str, **kw) -> str:
        return TEXTS[self.lang].get(key, TEXTS["en"].get(key, key)).format(**kw)

    def fail(self, http_status: int, key: str, **kw):
        raise HTTPException(http_status, self(key, **kw))


# ---------- settings
def default_settings() -> dict:
    ru = get_settings().notify_lang == "ru"
    # by label with no project labelled: an upgrade does not add stage cycles to existing projects by itself
    return {"scope_mode": "label", "scope_label": "stages", "currency": "USD",
            "tax_id_label": "БИН" if ru else "Tax ID", "control_name": "", "review_name": "",
            "report_lang": "ru" if ru else "en"}


def load_settings(db: Session) -> dict:
    row = db.get(AppSetting, SETTINGS_KEY)
    return {**default_settings(), **(row.value if row else {})}


def save_settings(db: Session, value: dict):
    row = db.get(AppSetting, SETTINGS_KEY)
    if row:
        row.value = value
    else:
        db.add(AppSetting(key=SETTINGS_KEY, value=value))


# ---------- ranks
def global_rank(db: Session, user: User, gp: set[str] | None = None) -> int:
    if user.is_admin:
        return ADMIN
    gp = rbac.global_permissions(db, user) if gp is None else gp
    if rbac.PORTFOLIO_ADMIN in gp:
        return ADMIN
    if rbac.PORTFOLIO_FINANCE in gp:
        return FINANCIER
    if rbac.PORTFOLIO_VIEW in gp:
        return OBSERVER
    return NONE


def is_manager(db: Session, project: Project, user: User) -> bool:
    return project.lead_id == user.id or db.get(ProjectDeputy, (project.id, user.id)) is not None


def project_rank(db: Session, project: Project, user: User, grank: int | None = None) -> int:
    r = global_rank(db, user) if grank is None else grank
    if r < PM and is_manager(db, project, user):
        r = PM
    if r == NONE:
        # project members who see the project's money (finance.view) see its portfolio card, read-only
        perms = rbac.project_permissions(db, project, user)
        if rbac.PROJECT_READ in perms and (rbac.FINANCE_VIEW in perms or rbac.FINANCE_MANAGE in perms):
            r = OBSERVER
    return r


def managed_project_ids(db: Session, user: User) -> set[uuid.UUID]:
    lead = select(Project.id).where(Project.lead_id == user.id)
    deputy = select(ProjectDeputy.project_id).where(ProjectDeputy.user_id == user.id)
    return set(db.scalars(lead.union(deputy)))


def visible_project_ids(db: Session, user: User) -> set[uuid.UUID] | None:
    """None = every project (observer and up)."""
    if global_rank(db, user) >= OBSERVER:
        return None
    ids = managed_project_ids(db, user)
    for p in db.scalars(select(Project).where(rbac.visible_projects(db, user), Project.id.notin_(ids))):
        if project_rank(db, p, user, NONE) >= OBSERVER:
            ids.add(p.id)
    return ids


def load_project(db: Session, key: str, user: User, tr: Tr, need: int = OBSERVER) -> tuple[Project, int]:
    project = db.scalar(select(Project).where(Project.key == key.upper()))
    rank = project_rank(db, project, user) if project else NONE
    if not project or rank == NONE:
        raise HTTPException(404, "Project not found")
    if rank < need:
        tr.fail(403, f"need_rank.{RANK_NAMES[need]}")
    return project, rank


def require_rank(db: Session, user: User, tr: Tr, need: int) -> int:
    r = global_rank(db, user)
    if r < need:
        tr.fail(403, f"need_rank.{RANK_NAMES[need]}")
    return r


def portfolio_row(db: Session, project: Project) -> ProjectPortfolio:
    pp = db.get(ProjectPortfolio, project.id)
    if pp is None:
        pp = ProjectPortfolio(project_id=project.id, labels=[], fin_status_note="", on_control=False, blocker="none",
                              problem="", decision_needed="")
        db.add(pp)
        db.flush()
    return pp


# ---------- audit
def plain(v):
    if isinstance(v, Decimal):
        out = format(v, "f")
        return out.rstrip("0").rstrip(".") if "." in out else out
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    if isinstance(v, uuid.UUID):
        return str(v)
    if isinstance(v, (list, tuple)):
        return [plain(x) for x in v]
    return v


def snapshot(obj, fields) -> dict:
    return {f: plain(getattr(obj, f)) for f in fields}


def diff(before: dict, after: dict) -> dict:
    """{field: [old, new]} for the fields that changed; numbers compare by value (1 == 1.00)."""
    out = {}
    for k in sorted(set(before) | set(after)):
        a, b = before.get(k), after.get(k)
        same = a == b
        if not same and a is not None and b is not None:
            try:
                same = Decimal(str(a)) == Decimal(str(b))
            except Exception:  # noqa: BLE001 - not numbers
                pass
        if not same:
            out[k] = [a, b]
    return out


def audit(db: Session, user: User | None, entity: str, entity_id, action: str, changes: dict,
          project_id: uuid.UUID | None = None):
    if action == "update" and not changes:
        return
    db.add(AuditEntry(entity=entity, entity_id=str(entity_id), action=action, changes=changes,
                      project_id=project_id, actor_id=user.id if user else None))


# ---------- views
def rows(db: Session, sql: str, **params) -> list[dict]:
    return [dict(r._mapping) for r in db.execute(text(sql), params)]


def fin_project(db: Session, project_id: uuid.UUID) -> dict:
    return rows(db, "SELECT * FROM analytics.fin_project WHERE project_id = :p", p=project_id)[0]


def control_row(db: Session, project_id: uuid.UUID) -> dict:
    return rows(db, "SELECT * FROM analytics.project_control WHERE project_id = :p", p=project_id)[0]


def stage_rows(db: Session, project_id: uuid.UUID) -> list[dict]:
    return rows(db, "SELECT * FROM analytics.project_stage WHERE project_id = :p ORDER BY stage_no", p=project_id)


def stage_summary(db: Session, project_id: uuid.UUID) -> dict | None:
    found = rows(db, "SELECT * FROM analytics.project_stage_summary WHERE project_id = :p", p=project_id)
    return found[0] if found else None


# ---------- stages = cycles
NUMBERED = re.compile(r"^\d+\.\s+")


def retired_prefix(db: Session) -> str:
    return "Снята — " if load_settings(db)["report_lang"] == "ru" else "Removed — "


def _base_name(name: str, prefix: str) -> str:
    if name.startswith(prefix):
        name = name[len(prefix):]
    return NUMBERED.sub("", name)


def sync_project(db: Session, project: Project) -> None:
    """Keeps the cycles "N. Stage" of a project on stage control in line with its template.

    Cycles are created without dates (the project manager plans them). A cycle whose stage left the template is
    deleted only if it is empty and has no dates; otherwise it is renamed "Removed — ..." and kept.
    """
    db.flush()
    ctl = control_row(db, project.id)
    if not ctl["stage_control"] or not ctl["template_id"]:
        return
    defs = db.scalars(select(StageDef).where(StageDef.template_id == ctl["template_id"], StageDef.is_active)
                      .order_by(StageDef.position, StageDef.name)).all()
    cycles = db.scalars(select(Sprint).where(Sprint.project_id == project.id,
                                             Sprint.external_source == STAGE_SOURCE)).all()
    by_def = {c.stage_def_id: c for c in cycles if c.stage_def_id}
    prefix = retired_prefix(db)
    active = set()
    for n, d in enumerate(defs, 1):
        name = f"{n}. {d.name}"[:120]
        active.add(d.id)
        sp = by_def.get(d.id)
        if sp is None:
            db.add(Sprint(project_id=project.id, name=name, goal="", stage_def_id=d.id,
                          external_source=STAGE_SOURCE, closed=False))
        elif sp.name != name:
            sp.name = name
    for sp in cycles:
        if sp.stage_def_id in active:
            continue
        has_issues = db.scalar(select(func.count()).select_from(Issue).where(Issue.sprint_id == sp.id))
        if not has_issues and not sp.start_date and not sp.end_date:
            db.delete(sp)
        elif not sp.name.startswith(prefix):
            sp.name = (prefix + _base_name(sp.name, prefix))[:120]
    db.flush()


def is_live_stage_cycle(db: Session, sp: Sprint) -> bool:
    """A stage cycle that sync_project would create again (without its dates) if it were deleted."""
    if sp.external_source != STAGE_SOURCE or not sp.stage_def_id:
        return False
    ctl = control_row(db, sp.project_id)
    if not ctl["stage_control"] or not ctl["template_id"]:
        return False
    return bool(db.scalar(select(func.count()).select_from(StageDef).where(
        StageDef.id == sp.stage_def_id, StageDef.template_id == ctl["template_id"], StageDef.is_active)))


def sync_all(db: Session) -> None:
    db.flush()
    ids = [r["project_id"] for r in rows(db, "SELECT project_id FROM analytics.project_control WHERE stage_control")]
    for p in db.scalars(select(Project).where(Project.id.in_(ids))):
        sync_project(db, p)


def retire_cycles_of_defs(db: Session, def_ids: list[uuid.UUID]) -> None:
    """Before stages are deleted: their cycles go the same way as stages removed from a template."""
    if not def_ids:
        return
    prefix = retired_prefix(db)
    for sp in db.scalars(select(Sprint).where(Sprint.stage_def_id.in_(def_ids))).all():
        has_issues = db.scalar(select(func.count()).select_from(Issue).where(Issue.sprint_id == sp.id))
        if not has_issues and not sp.start_date and not sp.end_date:
            db.delete(sp)
        else:
            if not sp.name.startswith(prefix):
                sp.name = (prefix + _base_name(sp.name, prefix))[:120]
            sp.stage_def_id = None
    db.flush()


# ---------- builtin templates
TEMPLATES = {
    "ru": [
        ("Закупка и внедрение", [
            ("Техническая спецификация", None), ("Потребность внесена", "need"), ("Одобрение", "approved"),
            ("Закупка / тендер", None), ("Договор", "contract"), ("Поставка", None),
            ("Монтаж / внедрение", None), ("Испытания", None), ("Ввод в эксплуатацию", None)]),
        ("Разработка ПО", [
            ("Концепция и требования", None), ("Потребность внесена", "need"), ("Одобрение бюджета", "approved"),
            ("Проектирование", None), ("Разработка", None), ("Тестирование", None),
            ("Опытная эксплуатация", None), ("Промышленная эксплуатация", None)]),
        ("HR-проект", [
            ("Анализ потребности", None), ("Потребность внесена", "need"), ("Одобрение", "approved"),
            ("Разработка программы", None), ("Пилот", None), ("Внедрение", None), ("Оценка результатов", None)]),
    ],
    "en": [
        ("Procurement and rollout", [
            ("Technical specification", None), ("Need entered", "need"), ("Approval", "approved"),
            ("Procurement / tender", None), ("Contract", "contract"), ("Delivery", None),
            ("Installation / rollout", None), ("Testing", None), ("Go-live", None)]),
        ("Software development", [
            ("Concept and requirements", None), ("Need entered", "need"), ("Budget approval", "approved"),
            ("Design", None), ("Development", None), ("Testing", None), ("Pilot operation", None),
            ("Production", None)]),
        ("HR project", [
            ("Needs analysis", None), ("Need entered", "need"), ("Approval", "approved"),
            ("Programme design", None), ("Pilot", None), ("Rollout", None), ("Results review", None)]),
    ],
}


def bootstrap(db: Session) -> None:
    """First start: portfolio settings and the builtin stage templates (in LODESTONE_NOTIFY_LANG). Every start:
    cycles of the stages for projects on stage control (projects from before the upgrade get them here)."""
    db.execute(text("SELECT pg_advisory_xact_lock(7354213)"))  # several workers start at once
    if db.get(AppSetting, SETTINGS_KEY) is not None:
        sync_all(db)
        db.commit()
        return
    save_settings(db, default_settings())
    if not db.scalar(select(func.count()).select_from(StageTemplate)):
        lang = "ru" if get_settings().notify_lang == "ru" else "en"
        for i, (name, stages) in enumerate(TEMPLATES[lang]):
            t = StageTemplate(name=name, is_default=i == 0, is_active=True, position=i)
            t.stages = [StageDef(position=j, name=n, rule=r, is_active=True) for j, (n, r) in enumerate(stages)]
            db.add(t)
    sync_all(db)
    db.commit()
