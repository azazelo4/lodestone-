"""Project portfolio API: budget by module, contractors, contracts and payments, funding status and source,
management control, stage templates and stages, project requests, audit log, portfolio access.

Rights come from portfolio ranks (app/portfolio.py), not from project roles: a project admin who is not a financier
still cannot change "approved".
"""
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import portfolio as pf
from .. import rbac, spreadsheets
from ..config import get_settings
from ..db import get_db
from ..deps import current_user
from ..models import (
    DEFAULT_STATES,
    AuditEntry,
    BudgetLine,
    Contract,
    Contractor,
    GroupBinding,
    Module,
    Payment,
    PortfolioDict,
    Project,
    ProjectDeputy,
    ProjectMember,
    ProjectPortfolio,
    ProjectRequest,
    Role,
    Sprint,
    StageDef,
    StageOverride,
    StageTemplate,
    State,
    User,
    UserRole,
    utcnow,
)
from ..schemas import (
    AccessGroupIn,
    AccessIn,
    BudgetIn,
    ContractIn,
    ContractorIn,
    ContractorPatch,
    ContractPatch,
    ControlIn,
    DecisionIn,
    DeputyIn,
    DictIn,
    DictPatch,
    EnableAllIn,
    FundingIn,
    PaymentIn,
    PortfolioSettingsIn,
    RequestIn,
    RequestPatch,
    RequestProjectIn,
    RequestStatusIn,
    StageConfigIn,
    StageCycleIn,
    StageOverrideIn,
    TemplateIn,
)
from .planning import _check_dates, _no_overlap

router = APIRouter(prefix="/api/portfolio", tags=["portfolio"])
OBSERVER, PM, FINANCIER, ADMIN = pf.OBSERVER, pf.PM, pf.FINANCIER, pf.ADMIN


def brief(u: User | None) -> dict | None:
    return {"id": u.id, "username": u.username, "display_name": u.display_name} if u else None


def can(rank: int) -> dict:
    return {"view": rank >= OBSERVER, "plan": rank >= PM, "finance": rank >= FINANCIER, "admin": rank >= ADMIN}


# ---------- me and settings
@router.get("/me")
def me(db: Session = Depends(get_db), user: User = Depends(current_user)):
    g = pf.global_rank(db, user)
    managed = pf.managed_project_ids(db, user)
    gp = rbac.global_permissions(db, user)
    return {"rank": pf.RANK_NAMES[g], "can": can(g), "manages": len(managed),
            "can_request": g >= OBSERVER or rbac.PROJECTS_CREATE in gp,
            "visible": g >= OBSERVER or bool(managed) or rbac.PROJECTS_CREATE in gp,
            "settings": pf.load_settings(db)}


@router.put("/settings")
def put_settings(body: PortfolioSettingsIn, request: Request, db: Session = Depends(get_db),
                 user: User = Depends(current_user)):
    pf.require_rank(db, user, pf.Tr(request), ADMIN)
    before = pf.load_settings(db)
    after = {**before, **body.model_dump()}
    pf.save_settings(db, after)
    pf.audit(db, user, "settings", pf.SETTINGS_KEY, "update", pf.diff(before, after))
    pf.sync_all(db)  # the scope may have changed
    db.commit()
    return after


# ---------- board and project lists
def _filter_visible(db: Session, user: User, items: list[dict]) -> list[dict]:
    ids = pf.visible_project_ids(db, user)
    return items if ids is None else [r for r in items if r["project_id"] in ids]


@router.get("/projects")
def projects(include_archived: bool = False, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Money of every project you can see in the portfolio, with its stage summary when it is on stage control."""
    fin = pf.rows(db, "SELECT * FROM analytics.fin_project ORDER BY project_name")
    if not include_archived:
        fin = [r for r in fin if not r["archived"]]
    summary = {r["project_id"]: r for r in pf.rows(db, "SELECT * FROM analytics.project_stage_summary")}
    out = []
    for r in _filter_visible(db, user, fin):
        s = summary.get(r["project_id"])
        out.append({**r, "health": s["health"] if s else None, "rag": s["rag"] if s else None,
                    "forecast_end": s["forecast_end"] if s else None, "stage_control": s is not None})
    return out


@router.get("/board")
def board(q: str = "", health: list[str] = Query(default=[]), unfunded: bool = False, mismatch: bool = False,
          on_control: bool = False, template_id: uuid.UUID | None = None, db: Session = Depends(get_db),
          user: User = Depends(current_user)):
    """Stage board: one row per project on stage control, one cell per stage."""
    summary = _filter_visible(db, user, pf.rows(
        db, "SELECT s.*, p.archived FROM analytics.project_stage_summary s JOIN projects p ON p.id = s.project_id "
            "ORDER BY s.project_name"))
    counts = {"total": len(summary), "on_control": sum(1 for r in summary if r["on_control"]),
              "unfunded": sum(1 for r in summary if r["is_unfunded"]),
              "mismatch": sum(1 for r in summary if r["has_mismatch"]),
              "health": {h: sum(1 for r in summary if r["health"] == h)
                         for h in ("done", "no_plan", "overdue", "risk", "attention", "on_track")}}
    needle = q.strip().lower()
    picked = [r for r in summary
              if (not needle or needle in r["project_name"].lower() or needle in r["project_key"].lower())
              and (not health or r["health"] in health) and (not unfunded or r["is_unfunded"])
              and (not mismatch or r["has_mismatch"]) and (not on_control or r["on_control"])
              and (not template_id or r["template_id"] == template_id)]
    stages: dict = {}
    if picked:
        for s in pf.rows(db, "SELECT * FROM analytics.project_stage WHERE project_id = ANY(:ids) ORDER BY stage_no",
                         ids=[r["project_id"] for r in picked]):
            stages.setdefault(s["project_id"], []).append(s)
    templates = [{"id": t.id, "name": t.name} for t in db.scalars(select(StageTemplate).order_by(
        StageTemplate.position, StageTemplate.name))]
    return {"counts": counts, "templates": templates,
            "rows": [{**r, "stages": stages.get(r["project_id"], [])} for r in picked]}


# ---------- one project
def _budget_rows(db: Session, project: Project) -> list[dict]:
    by_module = {r["module_id"]: r for r in pf.rows(db, "SELECT * FROM analytics.fin_budget WHERE project_id = :p",
                                                    p=project.id)}
    modules = db.scalars(select(Module).where(Module.project_id == project.id).order_by(Module.name)).all()
    whole = pf.rows(db, "SELECT portfolio_code_name('module', 'whole') AS n")[0]["n"]
    empty = {"need": 0, "approved": 0, "contracted": 0, "paid": 0, "deficit_amount": 0, "decision_needed": "",
             "comment": "", "updated_at": None, "updated_by": None, "budget_line_id": None}
    out = [{**empty, "module_id": None, "module_name": whole, **by_module.get(None, {})}]
    for m in modules:
        out.append({**empty, "module_id": m.id, "module_name": m.name, **by_module.get(m.id, {})})
    return out


def _dict_name(db: Session, dict_id) -> str | None:
    d = db.get(PortfolioDict, dict_id) if dict_id else None
    return d.name if d else None


@router.get("/projects/{key}")
def project_card(key: str, request: Request, db: Session = Depends(get_db), user: User = Depends(current_user)):
    project, rank = pf.load_project(db, key, user, pf.Tr(request))
    pp = db.get(ProjectPortfolio, project.id)
    fin = pf.fin_project(db, project.id)
    ctl = pf.control_row(db, project.id)
    deputies = db.scalars(select(ProjectDeputy).where(ProjectDeputy.project_id == project.id)).all()
    req = db.get(ProjectRequest, pp.request_id) if pp and pp.request_id else None
    summary = pf.stage_summary(db, project.id)
    return {
        "project": {"id": project.id, "key": project.key, "name": project.name, "archived": project.archived,
                    "lead": brief(project.lead)},
        "rank": pf.RANK_NAMES[rank], "can": can(rank),
        "can_deputies": rank >= ADMIN or project.lead_id == user.id,
        "fin": fin,
        "budget": _budget_rows(db, project),
        "control": {"on_control": fin["on_control"], "set_at": fin["control_set_at"],
                    "set_by": brief(db.get(User, pp.control_set_by_id)) if pp and pp.control_set_by_id else None},
        "stage_config": {"stage_control": ctl["stage_control"], "manual": ctl["stage_control_manual"],
                         "template_id": ctl["template_id"], "template_manual": ctl["template_manual"],
                         "labels": ctl["labels"]},
        "stages": pf.stage_rows(db, project.id) if ctl["stage_control"] else [],
        "summary": summary,
        "decision": {"blocker": pp.blocker if pp else "none", "problem": pp.problem if pp else "",
                     "decision_needed": pp.decision_needed if pp else "",
                     "baseline_end": pp.baseline_end if pp else None,
                     "baseline_set_at": pp.baseline_set_at if pp else None,
                     "direction_id": pp.direction_id if pp else None, "customer_id": pp.customer_id if pp else None,
                     "direction": _dict_name(db, pp.direction_id) if pp else None,
                     "customer": _dict_name(db, pp.customer_id) if pp else None,
                     "start_date": pp.start_date if pp else None},
        "deputies": [brief(d.user) for d in deputies],
        "request": {"id": req.id, "title": req.title, "status": req.status} if req else None,
    }


BUDGET_FIELDS = ("need_amount", "approved_amount", "decision_needed", "comment")


@router.put("/projects/{key}/budget")
def save_budget(key: str, body: BudgetIn, request: Request, db: Session = Depends(get_db),
                user: User = Depends(current_user)):
    """Saves the whole budget table at once. Unchanged rows are not written, empty new rows are not created."""
    tr = pf.Tr(request)
    project, rank = pf.load_project(db, key, user, tr, PM)
    lines = {b.module_id: b for b in db.scalars(select(BudgetLine).where(BudgetLine.project_id == project.id))}
    modules = set(db.scalars(select(Module.id).where(Module.project_id == project.id)))
    plan: list[tuple[BudgetLine | None, dict]] = []
    seen = set()
    for row in body.rows:
        if row.module_id is not None and row.module_id not in modules:
            tr.fail(422, "module")
        if row.module_id in seen:
            continue
        seen.add(row.module_id)
        data = row.model_dump()
        line = lines.get(row.module_id)
        before = pf.snapshot(line, BUDGET_FIELDS) if line else None
        if line is None:
            if not (data["need_amount"] or data["approved_amount"] or data["decision_needed"].strip()
                    or data["comment"].strip()):
                continue  # an empty new row is not created
            changes = pf.diff({}, {k: pf.plain(data[k]) for k in BUDGET_FIELDS})
            approved_changed = data["approved_amount"] != 0
        else:
            changes = pf.diff(before, {k: pf.plain(data[k]) for k in BUDGET_FIELDS})
            approved_changed = "approved_amount" in changes
        if not changes:
            continue
        if approved_changed and rank < FINANCIER:
            tr.fail(403, "approved_pm")
        plan.append((line, data))
    for line, data in plan:
        if line is None:
            line = BudgetLine(project_id=project.id, module_id=data["module_id"])
            db.add(line)
            before, action = {}, "create"
        else:
            before, action = pf.snapshot(line, BUDGET_FIELDS), "update"
        for k in BUDGET_FIELDS:
            setattr(line, k, data[k])
        line.updated_at, line.updated_by_id = utcnow(), user.id
        db.flush()
        changes = pf.diff(before, pf.snapshot(line, BUDGET_FIELDS))
        module = db.get(Module, line.module_id).name if line.module_id else None
        changes["module"] = [module if action == "update" else None, module]
        pf.audit(db, user, "budget", line.id, action, changes, project.id)
    db.commit()
    return {"saved": len(plan), "budget": _budget_rows(db, project), "fin": pf.fin_project(db, project.id)}


@router.patch("/projects/{key}/funding")
def set_funding(key: str, body: FundingIn, request: Request, db: Session = Depends(get_db),
                user: User = Depends(current_user)):
    project, _ = pf.load_project(db, key, user, pf.Tr(request), FINANCIER)
    pp = pf.portfolio_row(db, project)
    fields = ("fin_status", "fin_status_note", "fin_source")
    before = pf.snapshot(pp, fields)
    data = body.model_dump(exclude_unset=True)
    if data.get("fin_status_note") is None and "fin_status_note" in data:
        data["fin_status_note"] = ""
    for k, v in data.items():
        setattr(pp, k, v)
    db.flush()
    pf.audit(db, user, "funding", project.id, "update", pf.diff(before, pf.snapshot(pp, fields)), project.id)
    db.commit()
    return pf.fin_project(db, project.id)


@router.put("/projects/{key}/control")
def set_control(key: str, body: ControlIn, request: Request, db: Session = Depends(get_db),
                user: User = Depends(current_user)):
    project, _ = pf.load_project(db, key, user, pf.Tr(request), FINANCIER)
    pp = pf.portfolio_row(db, project)
    if pp.on_control != body.on_control:
        pf.audit(db, user, "control", project.id, "update", {"on_control": [pp.on_control, body.on_control]},
                 project.id)
        pp.on_control = body.on_control
        pp.control_set_at, pp.control_set_by_id = (utcnow(), user.id) if body.on_control else (None, None)
    db.commit()
    return {"on_control": pp.on_control, "set_at": pp.control_set_at, "set_by": brief(user) if pp.on_control else None}


@router.patch("/projects/{key}/stage-config")
def stage_config(key: str, body: StageConfigIn, request: Request, db: Session = Depends(get_db),
                 user: User = Depends(current_user)):
    tr = pf.Tr(request)
    project, _ = pf.load_project(db, key, user, tr, ADMIN)
    pp = pf.portfolio_row(db, project)
    fields = ("stage_control", "stage_template_id", "labels")
    before = pf.snapshot(pp, fields)
    data = body.model_dump(exclude_unset=True)
    if "template_id" in data:
        if data["template_id"] and not db.get(StageTemplate, data["template_id"]):
            raise HTTPException(422, "Unknown template")
        pp.stage_template_id = data["template_id"]
    if "stage_control" in data:
        pp.stage_control = data["stage_control"]
    if data.get("labels") is not None:
        pp.labels = sorted({x.strip() for x in data["labels"] if x.strip()})
    db.flush()
    pf.audit(db, user, "stage_config", project.id, "update", pf.diff(before, pf.snapshot(pp, fields)), project.id)
    pf.sync_project(db, project)
    db.commit()
    return pf.control_row(db, project.id)


def _stage_def(db: Session, project: Project, def_id: uuid.UUID, tr: pf.Tr) -> StageDef:
    ctl = pf.control_row(db, project.id)
    d = db.get(StageDef, def_id)
    if not ctl["stage_control"] or not d or d.template_id != ctl["template_id"] or not d.is_active:
        tr.fail(404, "stage")
    return d


@router.put("/projects/{key}/stages/{def_id}")
def override_stage(key: str, def_id: uuid.UUID, body: StageOverrideIn, request: Request,
                   db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Manual plan / fact / "not needed" / note of a stage. All empty = the override is removed."""
    tr = pf.Tr(request)
    project, _ = pf.load_project(db, key, user, tr, PM)
    d = _stage_def(db, project, def_id, tr)
    o = db.get(StageOverride, (project.id, d.id))
    fields = ("plan_date", "fact_date", "skipped", "note")
    before = pf.snapshot(o, fields) if o else {}
    empty = not (body.plan_date or body.fact_date or body.skipped or body.note.strip())
    if empty:
        if o:
            db.delete(o)
            pf.audit(db, user, "stage", d.id, "delete", pf.diff(before, {}), project.id)
    else:
        if not o:
            o = StageOverride(project_id=project.id, stage_def_id=d.id)
            db.add(o)
        for k, v in body.model_dump().items():
            setattr(o, k, v)
        o.updated_by_id, o.updated_at = user.id, utcnow()
        db.flush()
        changes = pf.diff(before, pf.snapshot(o, fields))
        changes["stage"] = [d.name, d.name]
        pf.audit(db, user, "stage", d.id, "update" if before else "create", changes, project.id)
    db.commit()
    return pf.stage_rows(db, project.id)


@router.patch("/projects/{key}/stages/{def_id}/cycle")
def stage_cycle_dates(key: str, def_id: uuid.UUID, body: StageCycleIn, request: Request,
                      db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Dates of the stage's cycle: the stage plan. Cycles of a project still cannot overlap."""
    tr = pf.Tr(request)
    project, _ = pf.load_project(db, key, user, tr, PM)
    d = _stage_def(db, project, def_id, tr)
    pf.sync_project(db, project)
    sp = db.scalar(select(Sprint).where(Sprint.project_id == project.id, Sprint.stage_def_id == d.id))
    _check_dates(body.start_date, body.end_date, "Cycle")
    if not sp.closed:
        _no_overlap(db, project, sp.id, body.start_date, body.end_date)
    before = pf.snapshot(sp, ("start_date", "end_date"))
    sp.start_date, sp.end_date = body.start_date, body.end_date
    changes = pf.diff(before, pf.snapshot(sp, ("start_date", "end_date")))
    if changes:
        changes["stage"] = [d.name, d.name]
    pf.audit(db, user, "stage", d.id, "update", changes, project.id)
    db.commit()
    return pf.stage_rows(db, project.id)


@router.patch("/projects/{key}/decision")
def set_decision(key: str, body: DecisionIn, request: Request, db: Session = Depends(get_db),
                 user: User = Depends(current_user)):
    tr = pf.Tr(request)
    project, _ = pf.load_project(db, key, user, tr, PM)
    pp = pf.portfolio_row(db, project)
    fields = ("blocker", "problem", "decision_needed", "start_date", "direction_id", "customer_id")
    before = pf.snapshot(pp, fields)
    data = body.model_dump(exclude_unset=True)
    for k, kind in (("direction_id", "direction"), ("customer_id", "customer")):
        if data.get(k):
            d = db.get(PortfolioDict, data[k])
            if not d or d.kind != kind:
                tr.fail(422, "dict")
    for k, v in data.items():
        if k in ("blocker", "problem", "decision_needed") and v is None:
            continue
        setattr(pp, k, v)
    db.flush()
    pf.audit(db, user, "decision", project.id, "update", pf.diff(before, pf.snapshot(pp, fields)), project.id)
    db.commit()
    return project_card(key, request, db, user)["decision"]


@router.post("/projects/{key}/baseline")
def fix_baseline(key: str, request: Request, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Fixes the baseline end date once, from the current plan (the plan of the last stage)."""
    tr = pf.Tr(request)
    project, _ = pf.load_project(db, key, user, tr, PM)
    pp = pf.portfolio_row(db, project)
    if pp.baseline_end:
        tr.fail(409, "baseline_set", date=pp.baseline_end.isoformat())
    s = pf.stage_summary(db, project.id)
    if not s or not s["plan_end"]:
        tr.fail(422, "baseline_no_plan")
    pp.baseline_end, pp.baseline_set_at = s["plan_end"], utcnow()
    pf.audit(db, user, "baseline", project.id, "create", {"baseline_end": [None, pf.plain(s["plan_end"])]},
             project.id)
    db.commit()
    return {"baseline_end": pp.baseline_end}


@router.delete("/projects/{key}/baseline", status_code=204)
def reset_baseline(key: str, request: Request, db: Session = Depends(get_db), user: User = Depends(current_user)):
    project, _ = pf.load_project(db, key, user, pf.Tr(request), ADMIN)
    pp = pf.portfolio_row(db, project)
    if pp.baseline_end:
        pf.audit(db, user, "baseline", project.id, "delete", {"baseline_end": [pf.plain(pp.baseline_end), None]},
                 project.id)
    pp.baseline_end = pp.baseline_set_at = None
    db.commit()


# ---------- deputies
@router.post("/projects/{key}/deputies", status_code=201)
def add_deputy(key: str, body: DeputyIn, request: Request, db: Session = Depends(get_db),
               user: User = Depends(current_user)):
    tr = pf.Tr(request)
    project, rank = pf.load_project(db, key, user, tr)
    if rank < ADMIN and project.lead_id != user.id:
        tr.fail(403, "need_rank.admin")
    u = db.get(User, body.user_id)
    if not u:
        tr.fail(422, "user")
    if not db.get(ProjectDeputy, (project.id, u.id)):
        db.add(ProjectDeputy(project_id=project.id, user_id=u.id))
        pf.audit(db, user, "access", u.id, "create", {"deputy": [None, u.username]}, project.id)
    db.commit()
    return brief(u)


@router.delete("/projects/{key}/deputies/{user_id}", status_code=204)
def remove_deputy(key: str, user_id: uuid.UUID, request: Request, db: Session = Depends(get_db),
                  user: User = Depends(current_user)):
    tr = pf.Tr(request)
    project, rank = pf.load_project(db, key, user, tr)
    if rank < ADMIN and project.lead_id != user.id:
        tr.fail(403, "need_rank.admin")
    d = db.get(ProjectDeputy, (project.id, user_id))
    if d:
        pf.audit(db, user, "access", user_id, "delete", {"deputy": [d.user.username, None]}, project.id)
        db.delete(d)
    db.commit()


# ---------- contractors
CONTRACTOR_FIELDS = ("name", "tax_id", "external_id", "contact", "note", "is_active")


def _contractor_out(c: Contractor, contracts: int = 0) -> dict:
    return {"id": c.id, **{k: getattr(c, k) for k in CONTRACTOR_FIELDS}, "source": c.source, "contracts": contracts}


def _contract_counts(db: Session) -> dict:
    return dict(db.execute(select(Contract.contractor_id, func.count()).group_by(Contract.contractor_id)).all())


@router.get("/contractors")
def contractors(q: str = "", active_only: bool = False, db: Session = Depends(get_db),
                user: User = Depends(current_user)):
    # tax ids and contacts of all contractors: portfolio-wide roles only; a PM sees names in the contracts of the card
    if pf.global_rank(db, user) < OBSERVER:
        raise HTTPException(403, "Requires a portfolio role")
    stmt = select(Contractor).order_by(Contractor.name)
    if q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(Contractor.name.ilike(like) | Contractor.tax_id.ilike(like))
    if active_only:
        stmt = stmt.where(Contractor.is_active)
    counts = _contract_counts(db)
    return [_contractor_out(c, counts.get(c.id, 0)) for c in db.scalars(stmt.limit(2000))]


def _clean_contractor(data: dict) -> dict:
    for k in ("tax_id", "external_id"):
        if k in data:
            data[k] = (data[k] or "").strip() or None
    if "name" in data and data["name"] is not None:
        data["name"] = data["name"].strip()
    return data


def _unique_external(db: Session, external_id: str | None, own: uuid.UUID | None):
    if external_id:
        other = db.scalar(select(Contractor).where(Contractor.external_id == external_id))
        if other and other.id != own:
            raise HTTPException(409, f"External id {external_id} belongs to “{other.name}”")


@router.post("/contractors", status_code=201)
def add_contractor(body: ContractorIn, request: Request, db: Session = Depends(get_db),
                   user: User = Depends(current_user)):
    pf.require_rank(db, user, pf.Tr(request), FINANCIER)
    data = _clean_contractor(body.model_dump())
    _unique_external(db, data["external_id"], None)
    c = Contractor(**data, source="manual")
    db.add(c)
    db.flush()
    pf.audit(db, user, "contractor", c.id, "create", pf.diff({}, pf.snapshot(c, CONTRACTOR_FIELDS)))
    db.commit()
    return _contractor_out(c)


@router.patch("/contractors/{contractor_id}")
def patch_contractor(contractor_id: uuid.UUID, body: ContractorPatch, request: Request,
                     db: Session = Depends(get_db), user: User = Depends(current_user)):
    tr = pf.Tr(request)
    pf.require_rank(db, user, tr, FINANCIER)
    c = db.get(Contractor, contractor_id) or tr.fail(404, "contractor")
    data = _clean_contractor(body.model_dump(exclude_unset=True))
    if data.get("name") is None:
        data.pop("name", None)
    if data.get("is_active") is None:
        data.pop("is_active", None)
    _unique_external(db, data.get("external_id"), c.id)
    before = pf.snapshot(c, CONTRACTOR_FIELDS)
    for k, v in data.items():
        setattr(c, k, "" if v is None and k in ("contact", "note") else v)
    db.flush()
    pf.audit(db, user, "contractor", c.id, "update", pf.diff(before, pf.snapshot(c, CONTRACTOR_FIELDS)))
    db.commit()
    return _contractor_out(c, _contract_counts(db).get(c.id, 0))


@router.delete("/contractors/{contractor_id}", status_code=204)
def delete_contractor(contractor_id: uuid.UUID, request: Request, db: Session = Depends(get_db),
                      user: User = Depends(current_user)):
    tr = pf.Tr(request)
    pf.require_rank(db, user, tr, FINANCIER)
    c = db.get(Contractor, contractor_id) or tr.fail(404, "contractor")
    n = _contract_counts(db).get(c.id, 0)
    if n:
        tr.fail(409, "contractor_has_contracts", n=n)
    pf.audit(db, user, "contractor", c.id, "delete", pf.diff(pf.snapshot(c, CONTRACTOR_FIELDS), {}))
    db.delete(c)
    db.commit()


@router.get("/contractors/template")
def contractors_template(request: Request, format: str = Query("xlsx", pattern=r"^(xlsx|csv)$"),
                         db: Session = Depends(get_db), user: User = Depends(current_user)):
    lang = pf.lang_of(request)
    content, mime = spreadsheets.contractor_template(format, lang, pf.load_settings(db)["tax_id_label"])
    return Response(content, media_type=mime,
                    headers={"Content-Disposition": f'attachment; filename="contractors.{format}"'})


@router.post("/contractors/import")
async def import_contractors(request: Request, format: str = Query("xlsx", pattern=r"^(xlsx|csv)$"),
                             db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Body = the file. A row updates the contractor with its external id, else with its tax id, else is new."""
    tr = pf.Tr(request)
    pf.require_rank(db, user, tr, FINANCIER)
    raw = await request.body()
    if len(raw) > 10 * 1024 * 1024:
        raise HTTPException(413, "File is larger than 10 MB")
    try:
        records = spreadsheets.read_contractors(raw, format, pf.load_settings(db)["tax_id_label"])
    except ValueError:
        tr.fail(422, "import_format")
    result = {"created": 0, "updated": 0, "unchanged": 0, "errors": []}
    for row_no, rec in records:
        if not rec.get("name"):
            result["errors"].append(tr("import_row", row=row_no, error=tr("name_required")))
            continue
        c = None
        if rec.get("external_id"):
            c = db.scalar(select(Contractor).where(Contractor.external_id == rec["external_id"]))
        if c is None and rec.get("tax_id"):
            c = db.scalar(select(Contractor).where(Contractor.tax_id == rec["tax_id"]).order_by(Contractor.created_at))
        if c is None:
            c = Contractor(**{"contact": "", "note": "", "is_active": True, **rec}, source="import")
            db.add(c)
            db.flush()
            pf.audit(db, user, "contractor", c.id, "create", pf.diff({}, pf.snapshot(c, CONTRACTOR_FIELDS)))
            result["created"] += 1
            continue
        before = pf.snapshot(c, CONTRACTOR_FIELDS)
        for k, v in rec.items():
            setattr(c, k, v)
        db.flush()
        changes = pf.diff(before, pf.snapshot(c, CONTRACTOR_FIELDS))
        if changes:
            pf.audit(db, user, "contractor", c.id, "update", changes)
            result["updated"] += 1
        else:
            result["unchanged"] += 1
    db.commit()
    return result


# ---------- contracts and payments
CONTRACT_FIELDS = ("module_id", "contractor_id", "number", "signed_on", "ends_on", "amount", "vat_included",
                   "status", "comment")


def _contracts(db: Session, project: Project) -> list[dict]:
    out = pf.rows(db, "SELECT * FROM analytics.fin_contract WHERE project_id = :p ORDER BY signed_on NULLS LAST, "
                      "number", p=project.id)
    for r in out:
        r["overpaid"] = r["unpaid_amount"] < 0
    return out


def _contract_refs(db: Session, project: Project, data: dict, tr: pf.Tr):
    if data.get("module_id"):
        m = db.get(Module, data["module_id"])
        if not m or m.project_id != project.id:
            tr.fail(422, "module")
    if "contractor_id" in data and not db.get(Contractor, data["contractor_id"]):
        tr.fail(422, "contractor")


@router.get("/projects/{key}/contracts")
def project_contracts(key: str, request: Request, db: Session = Depends(get_db), user: User = Depends(current_user)):
    project, _ = pf.load_project(db, key, user, pf.Tr(request))
    out = _contracts(db, project)
    if pf.global_rank(db, user) < OBSERVER:  # tax ids are for portfolio-wide roles, as in the contractor registry
        for r in out:
            r["contractor_tax_id"] = None
    return out


@router.post("/projects/{key}/contracts", status_code=201)
def add_contract(key: str, body: ContractIn, request: Request, db: Session = Depends(get_db),
                 user: User = Depends(current_user)):
    tr = pf.Tr(request)
    project, _ = pf.load_project(db, key, user, tr, FINANCIER)
    data = body.model_dump()
    _contract_refs(db, project, data, tr)
    _check_dates(data["signed_on"], data["ends_on"], "Contract")
    c = Contract(project_id=project.id, created_by_id=user.id, **data)
    db.add(c)
    db.flush()
    pf.audit(db, user, "contract", c.id, "create", pf.diff({}, pf.snapshot(c, CONTRACT_FIELDS)), project.id)
    pf.sync_project(db, project)
    db.commit()
    return next(r for r in _contracts(db, project) if r["contract_id"] == c.id)


def _contract(db: Session, contract_id: uuid.UUID, user: User, tr: pf.Tr, need: int) -> tuple[Contract, Project]:
    c = db.get(Contract, contract_id)
    project = db.get(Project, c.project_id) if c else None
    if not c or pf.project_rank(db, project, user) == pf.NONE:
        raise HTTPException(404, "Contract not found")
    pf.load_project(db, project.key, user, tr, need)
    return c, project


@router.patch("/contracts/{contract_id}")
def patch_contract(contract_id: uuid.UUID, body: ContractPatch, request: Request, db: Session = Depends(get_db),
                   user: User = Depends(current_user)):
    tr = pf.Tr(request)
    c, project = _contract(db, contract_id, user, tr, FINANCIER)
    data = body.model_dump(exclude_unset=True)
    for k in ("contractor_id", "number", "amount", "vat_included", "status"):
        if k in data and data[k] is None:
            raise HTTPException(422, f"{k} cannot be empty")
    if "number" in data:
        data["number"] = data["number"].strip()
        if not data["number"]:
            raise HTTPException(422, "number cannot be empty")
    if "comment" in data and data["comment"] is None:
        data["comment"] = ""
    _contract_refs(db, project, data, tr)
    _check_dates(data.get("signed_on", c.signed_on), data.get("ends_on", c.ends_on), "Contract")
    before = pf.snapshot(c, CONTRACT_FIELDS)
    for k, v in data.items():
        setattr(c, k, v)
    db.flush()
    pf.audit(db, user, "contract", c.id, "update", pf.diff(before, pf.snapshot(c, CONTRACT_FIELDS)), project.id)
    db.commit()
    return next(r for r in _contracts(db, project) if r["contract_id"] == c.id)


@router.delete("/contracts/{contract_id}", status_code=204)
def delete_contract(contract_id: uuid.UUID, request: Request, db: Session = Depends(get_db),
                    user: User = Depends(current_user)):
    tr = pf.Tr(request)
    c, project = _contract(db, contract_id, user, tr, FINANCIER)
    # the row lock makes a payment being added at the same time either visible to the count or fail cleanly
    db.execute(select(Contract.id).where(Contract.id == c.id).with_for_update())
    n = db.scalar(select(func.count()).select_from(Payment).where(Payment.contract_id == c.id))
    if n:
        tr.fail(409, "contract_has_payments", n=n)
    pf.audit(db, user, "contract", c.id, "delete", pf.diff(pf.snapshot(c, CONTRACT_FIELDS), {}), project.id)
    db.delete(c)
    db.commit()


def _payment_out(p: Payment) -> dict:
    return {"id": p.id, "contract_id": p.contract_id, "paid_on": p.paid_on, "amount": p.amount, "comment": p.comment,
            "created_by": brief(p.created_by), "created_at": p.created_at}


@router.get("/contracts/{contract_id}/payments")
def payments(contract_id: uuid.UUID, request: Request, db: Session = Depends(get_db),
             user: User = Depends(current_user)):
    c, _ = _contract(db, contract_id, user, pf.Tr(request), OBSERVER)
    rows = db.scalars(select(Payment).where(Payment.contract_id == c.id).order_by(Payment.paid_on, Payment.created_at))
    return [_payment_out(p) for p in rows]


@router.post("/contracts/{contract_id}/payments", status_code=201)
def add_payment(contract_id: uuid.UUID, body: PaymentIn, request: Request, db: Session = Depends(get_db),
                user: User = Depends(current_user)):
    c, project = _contract(db, contract_id, user, pf.Tr(request), FINANCIER)
    # waits for a delete of the contract in progress; then the contract is either still there or gone
    if not db.scalar(select(Contract.id).where(Contract.id == c.id).with_for_update(read=True)):
        raise HTTPException(404, "Contract not found")
    p = Payment(contract_id=c.id, created_by_id=user.id, **body.model_dump())
    db.add(p)
    db.flush()
    pf.audit(db, user, "payment", p.id, "create",
             {"contract": [None, c.number], **pf.diff({}, pf.snapshot(p, ("paid_on", "amount", "comment")))},
             project.id)
    db.commit()
    db.refresh(p)
    return _payment_out(p)


@router.delete("/payments/{payment_id}", status_code=204)
def delete_payment(payment_id: uuid.UUID, request: Request, db: Session = Depends(get_db),
                   user: User = Depends(current_user)):
    p = db.get(Payment, payment_id)
    if not p:
        raise HTTPException(404, "Payment not found")
    c, project = _contract(db, p.contract_id, user, pf.Tr(request), FINANCIER)
    pf.audit(db, user, "payment", p.id, "delete",
             {"contract": [c.number, None], **pf.diff(pf.snapshot(p, ("paid_on", "amount", "comment")), {})},
             project.id)
    db.delete(p)
    db.commit()


# ---------- stage templates
def _template_out(db: Session, t: StageTemplate, used: dict) -> dict:
    return {"id": t.id, "name": t.name, "label": t.label, "is_default": t.is_default, "is_active": t.is_active,
            "position": t.position, "projects": used.get(t.id, []),
            "stages": [{"id": d.id, "name": d.name, "rule": d.rule, "weight": d.weight, "is_active": d.is_active,
                        "position": d.position} for d in t.stages]}


def _template_users(db: Session) -> dict:
    used: dict = {}
    for r in pf.rows(db, "SELECT template_id, project_key FROM analytics.project_control WHERE stage_control "
                         "ORDER BY project_key"):
        used.setdefault(r["template_id"], []).append(r["project_key"])
    return used


@router.get("/templates")
def templates(db: Session = Depends(get_db), user: User = Depends(current_user)):
    used = _template_users(db)
    visible = pf.visible_project_ids(db, user)
    if visible is not None:  # only the keys of projects the user can see in the portfolio
        keys = set(db.scalars(select(Project.key).where(Project.id.in_(visible))))
        used = {t: [k for k in ks if k in keys] for t, ks in used.items()}
    return [_template_out(db, t, used) for t in db.scalars(select(StageTemplate).order_by(
        StageTemplate.position, StageTemplate.name))]


TEMPLATE_FIELDS = ("name", "label", "is_default", "is_active", "position")


def _template_snapshot(t: StageTemplate) -> dict:
    return {**pf.snapshot(t, TEMPLATE_FIELDS),
            "stages": [f"{d.name}" + (f" [{d.rule}]" if d.rule else "") + ("" if d.is_active else " (off)")
                       for d in t.stages]}


def _apply_template(db: Session, t: StageTemplate, body: TemplateIn, tr: pf.Tr):
    other = db.scalar(select(StageTemplate).where(StageTemplate.name == body.name.strip(), StageTemplate.id != t.id))
    if other:
        raise HTTPException(409, f"Template “{body.name}” already exists")
    if t.is_default and not body.is_default:
        tr.fail(422, "template_need_default")
    if body.is_default and not t.is_default:
        for d in db.scalars(select(StageTemplate).where(StageTemplate.is_default)):
            d.is_default = False
        db.flush()
    t.name, t.label = body.name.strip(), (body.label or "").strip() or None
    t.is_default, t.is_active, t.position = body.is_default, body.is_active or body.is_default, body.position
    current = {d.id: d for d in t.stages}
    keep = [s.id for s in body.stages if s.id in current]
    pf.retire_cycles_of_defs(db, [i for i in current if i not in keep])
    stages = []
    for i, s in enumerate(body.stages):
        d = current.get(s.id) if s.id else None
        if d is None:
            d = StageDef(template_id=t.id)
        d.name, d.rule, d.weight, d.is_active, d.position = s.name.strip(), s.rule, s.weight, s.is_active, i
        stages.append(d)
    t.stages = stages


@router.post("/templates", status_code=201)
def add_template(body: TemplateIn, request: Request, db: Session = Depends(get_db),
                 user: User = Depends(current_user)):
    tr = pf.Tr(request)
    pf.require_rank(db, user, tr, ADMIN)
    t = StageTemplate(name=body.name, is_default=False, is_active=True, position=0)
    db.add(t)
    db.flush()
    _apply_template(db, t, body, tr)
    db.flush()
    pf.audit(db, user, "template", t.id, "create", pf.diff({}, _template_snapshot(t)))
    pf.sync_all(db)
    db.commit()
    return _template_out(db, t, _template_users(db))


@router.put("/templates/{template_id}")
def put_template(template_id: uuid.UUID, body: TemplateIn, request: Request, db: Session = Depends(get_db),
                 user: User = Depends(current_user)):
    tr = pf.Tr(request)
    pf.require_rank(db, user, tr, ADMIN)
    t = db.get(StageTemplate, template_id)
    if not t:
        raise HTTPException(404, "Template not found")
    before = _template_snapshot(t)
    _apply_template(db, t, body, tr)
    db.flush()
    pf.audit(db, user, "template", t.id, "update", pf.diff(before, _template_snapshot(t)))
    pf.sync_all(db)
    db.commit()
    return _template_out(db, t, _template_users(db))


@router.delete("/templates/{template_id}", status_code=204)
def delete_template(template_id: uuid.UUID, request: Request, db: Session = Depends(get_db),
                    user: User = Depends(current_user)):
    tr = pf.Tr(request)
    pf.require_rank(db, user, tr, ADMIN)
    t = db.get(StageTemplate, template_id)
    if not t:
        raise HTTPException(404, "Template not found")
    if t.is_default:
        tr.fail(409, "template_default")
    used = _template_users(db).get(t.id)
    if used:
        tr.fail(409, "template_in_use", projects=", ".join(used))
    pf.retire_cycles_of_defs(db, [d.id for d in t.stages])
    pf.audit(db, user, "template", t.id, "delete", pf.diff(_template_snapshot(t), {}))
    db.delete(t)  # stages and manual overrides go with it; projects that chose it fall back (FK SET NULL)
    pf.sync_all(db)
    db.commit()


@router.post("/stage-control/enable-all")
def enable_all(body: EnableAllIn, request: Request, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Puts every active project that is not on stage control under it. Archived projects and projects switched
    off by hand are left alone."""
    tr = pf.Tr(request)
    pf.require_rank(db, user, tr, ADMIN)
    if body.template_id and not db.get(StageTemplate, body.template_id):
        raise HTTPException(422, "Unknown template")
    todo = pf.rows(db, "SELECT project_id FROM analytics.project_control "
                       "WHERE NOT stage_control AND NOT archived AND NOT stage_control_manual")
    done = []
    for p in db.scalars(select(Project).where(Project.id.in_([r["project_id"] for r in todo]))):
        pp = pf.portfolio_row(db, p)
        pp.stage_control = True
        if body.template_id:
            pp.stage_template_id = body.template_id
        pf.audit(db, user, "stage_config", p.id, "update", {"stage_control": [None, True]}, p.id)
        pf.sync_project(db, p)
        done.append(p.key)
    db.commit()
    return {"enabled": sorted(done)}


# ---------- reference lists
@router.get("/dicts")
def dicts(db: Session = Depends(get_db), user: User = Depends(current_user)):
    return [{"id": d.id, "kind": d.kind, "name": d.name, "is_active": d.is_active}
            for d in db.scalars(select(PortfolioDict).order_by(PortfolioDict.kind, PortfolioDict.name))]


@router.post("/dicts", status_code=201)
def add_dict(body: DictIn, request: Request, db: Session = Depends(get_db), user: User = Depends(current_user)):
    pf.require_rank(db, user, pf.Tr(request), ADMIN)
    if db.scalar(select(PortfolioDict).where(PortfolioDict.kind == body.kind, PortfolioDict.name == body.name)):
        raise HTTPException(409, f"“{body.name}” already exists")
    d = PortfolioDict(kind=body.kind, name=body.name.strip(), is_active=True)
    db.add(d)
    db.flush()
    pf.audit(db, user, "dict", d.id, "create", {"kind": [None, d.kind], "name": [None, d.name]})
    db.commit()
    return {"id": d.id, "kind": d.kind, "name": d.name, "is_active": d.is_active}


@router.patch("/dicts/{dict_id}")
def patch_dict(dict_id: uuid.UUID, body: DictPatch, request: Request, db: Session = Depends(get_db),
               user: User = Depends(current_user)):
    pf.require_rank(db, user, pf.Tr(request), ADMIN)
    d = db.get(PortfolioDict, dict_id)
    if not d:
        raise HTTPException(404, "Not found")
    before = pf.snapshot(d, ("name", "is_active"))
    for k, v in body.model_dump(exclude_unset=True).items():
        if v is not None:
            setattr(d, k, v)
    db.flush()
    pf.audit(db, user, "dict", d.id, "update", pf.diff(before, pf.snapshot(d, ("name", "is_active"))))
    db.commit()
    return {"id": d.id, "kind": d.kind, "name": d.name, "is_active": d.is_active}


@router.delete("/dicts/{dict_id}", status_code=204)
def delete_dict(dict_id: uuid.UUID, request: Request, db: Session = Depends(get_db),
                user: User = Depends(current_user)):
    pf.require_rank(db, user, pf.Tr(request), ADMIN)
    d = db.get(PortfolioDict, dict_id)
    if d:
        pf.audit(db, user, "dict", d.id, "delete", {"kind": [d.kind, None], "name": [d.name, None]})
        db.delete(d)
    db.commit()


# ---------- project requests
REQUEST_FIELDS = ("title", "pm_id", "direction_id", "customer_id", "labels", "justification", "need_estimate")
TRANSITIONS = {  # (from, to): who may: "author" (author or future PM) or "financier"
    ("draft", "review"): "author", ("review", "draft"): "author", ("rejected", "draft"): "author",
    ("review", "approved"): "financier", ("review", "rejected"): "financier",
}


def _request_out(db: Session, r: ProjectRequest) -> dict:
    return {"id": r.id, "title": r.title, "pm": brief(r.pm), "direction_id": r.direction_id,
            "customer_id": r.customer_id, "direction": _dict_name(db, r.direction_id),
            "customer": _dict_name(db, r.customer_id), "labels": r.labels, "justification": r.justification,
            "need_estimate": r.need_estimate, "status": r.status, "created_by": brief(r.created_by),
            "created_at": r.created_at, "updated_at": r.updated_at, "decided_at": r.decided_at,
            "decided_by": brief(db.get(User, r.decided_by_id)) if r.decided_by_id else None,
            "project": {"key": r.project.key, "name": r.project.name} if r.project else None}


def _can_request(db: Session, user: User) -> bool:
    return pf.global_rank(db, user) >= OBSERVER or rbac.PROJECTS_CREATE in rbac.global_permissions(db, user)


def _is_author(r: ProjectRequest, user: User) -> bool:
    return user.id in (r.created_by_id, r.pm_id)


def _request(db: Session, request_id: uuid.UUID, user: User) -> ProjectRequest:
    r = db.get(ProjectRequest, request_id)
    if not r or not (_is_author(r, user) or pf.global_rank(db, user) >= OBSERVER):
        raise HTTPException(404, "Request not found")
    return r


def _request_refs(db: Session, data: dict, tr: pf.Tr):
    for k, kind in (("direction_id", "direction"), ("customer_id", "customer")):
        if data.get(k):
            d = db.get(PortfolioDict, data[k])
            if not d or d.kind != kind:
                tr.fail(422, "dict")
    if data.get("pm_id") and not db.get(User, data["pm_id"]):
        tr.fail(422, "user")
    if data.get("labels") is not None:
        data["labels"] = sorted({x.strip() for x in data["labels"] if x.strip()})


@router.get("/requests")
def list_requests(status: str | None = None, db: Session = Depends(get_db), user: User = Depends(current_user)):
    stmt = select(ProjectRequest).order_by(ProjectRequest.created_at.desc())
    if pf.global_rank(db, user) < OBSERVER:
        stmt = stmt.where((ProjectRequest.created_by_id == user.id) | (ProjectRequest.pm_id == user.id))
    if status:
        stmt = stmt.where(ProjectRequest.status == status)
    return [_request_out(db, r) for r in db.scalars(stmt.limit(1000))]


@router.post("/requests", status_code=201)
def add_request(body: RequestIn, request: Request, db: Session = Depends(get_db), user: User = Depends(current_user)):
    tr = pf.Tr(request)
    if not _can_request(db, user):
        raise HTTPException(403, f"Requires permission: {rbac.PROJECTS_CREATE}")
    data = body.model_dump()
    _request_refs(db, data, tr)
    r = ProjectRequest(**data, status="draft", created_by_id=user.id)
    db.add(r)
    db.flush()
    pf.audit(db, user, "request", r.id, "create", pf.diff({}, pf.snapshot(r, REQUEST_FIELDS)))
    db.commit()
    db.refresh(r)
    return _request_out(db, r)


@router.patch("/requests/{request_id}")
def patch_request(request_id: uuid.UUID, body: RequestPatch, request: Request, db: Session = Depends(get_db),
                  user: User = Depends(current_user)):
    tr = pf.Tr(request)
    r = _request(db, request_id, user)
    fin = pf.global_rank(db, user) >= FINANCIER
    if not (fin or (_is_author(r, user) and r.status == "draft")):
        tr.fail(403, "request_edit")
    if r.status == "approved" and r.project_id:
        tr.fail(409, "request_project")
    data = body.model_dump(exclude_unset=True)
    if data.get("title") is None:
        data.pop("title", None)
    _request_refs(db, data, tr)
    before = pf.snapshot(r, REQUEST_FIELDS)
    for k, v in data.items():
        setattr(r, k, ([] if v is None else v) if k == "labels" else ("" if v is None and k == "justification" else v))
    db.flush()
    pf.audit(db, user, "request", r.id, "update", pf.diff(before, pf.snapshot(r, REQUEST_FIELDS)))
    db.commit()
    db.refresh(r)
    return _request_out(db, r)


@router.post("/requests/{request_id}/status")
def request_status(request_id: uuid.UUID, body: RequestStatusIn, request: Request, db: Session = Depends(get_db),
                   user: User = Depends(current_user)):
    tr = pf.Tr(request)
    r = _request(db, request_id, user)
    who = TRANSITIONS.get((r.status, body.status))
    if who is None:
        tr.fail(409, "request_status", status=r.status)
    fin = pf.global_rank(db, user) >= FINANCIER
    if who == "financier" and not fin:
        tr.fail(403, "need_rank.financier")
    if who == "author" and not (fin or _is_author(r, user)):
        tr.fail(403, "request_edit")
    pf.audit(db, user, "request", r.id, "update", {"status": [r.status, body.status]})
    r.status = body.status
    if body.status in ("approved", "rejected"):
        r.decided_by_id, r.decided_at = user.id, utcnow()
    db.commit()
    db.refresh(r)
    return _request_out(db, r)


@router.post("/requests/{request_id}/project", status_code=201)
def project_from_request(request_id: uuid.UUID, body: RequestProjectIn, request: Request,
                         db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Creates the project of an approved request: its PM leads it, its labels pick the stage template and stage
    control, its need estimate becomes the need of the project as a whole."""
    tr = pf.Tr(request)
    pf.require_rank(db, user, tr, FINANCIER)
    r = _request(db, request_id, user)
    db.refresh(r, with_for_update=True)  # a second call at the same time waits here, then sees project_id
    if r.status != "approved":
        tr.fail(409, "request_status", status=r.status)
    if r.project_id:
        tr.fail(409, "request_project")
    if db.scalar(select(Project).where(Project.key == body.key)):
        tr.fail(409, "project_key", key=body.key)
    admin_role = db.scalar(select(Role).where(Role.key == "admin", Role.scope == "project"))
    lead = r.pm_id or user.id
    link = f"{get_settings().base_url.rstrip('/')}/p/{body.key}/portfolio"
    ru = pf.lang_of(request) == "ru"
    note = (f"Заявка: «{r.title}». Финансы и стадии: {link}" if ru
            else f"Request: “{r.title}”. Finance and stages: {link}")
    p = Project(key=body.key, name=body.name or r.title, is_private=body.is_private, lead_id=lead,
                description="\n\n".join(x for x in (r.justification.strip(), note) if x))
    p.states = [State(name=n, category=c, position=i) for i, (n, c) in enumerate(DEFAULT_STATES)]
    p.members = [ProjectMember(user_id=uid, role_id=admin_role.id) for uid in dict.fromkeys([lead, user.id])]
    db.add(p)
    db.flush()
    db.add(ProjectPortfolio(project_id=p.id, labels=list(r.labels), fin_status_note="", on_control=False,
                            blocker="none", problem="", decision_needed="", direction_id=r.direction_id,
                            customer_id=r.customer_id, request_id=r.id))
    if r.need_estimate:
        db.add(BudgetLine(project_id=p.id, module_id=None, need_amount=r.need_estimate, approved_amount=0,
                          decision_needed="", comment="", updated_at=utcnow(), updated_by_id=user.id))
    r.project_id = p.id
    pf.audit(db, user, "request", r.id, "update", {"project": [None, p.key]}, p.id)
    pf.sync_project(db, p)
    db.commit()
    db.refresh(r)
    return _request_out(db, r)


# ---------- audit log
@router.get("/audit")
def audit_log(project: str | None = None, entity: str | None = None, limit: int = Query(200, ge=1, le=1000),
              before_id: int | None = None, db: Session = Depends(get_db), user: User = Depends(current_user)):
    stmt = select(AuditEntry, Project.key).outerjoin(Project, Project.id == AuditEntry.project_id)
    if pf.global_rank(db, user) < OBSERVER:
        ids = pf.visible_project_ids(db, user) or set()
        stmt = stmt.where(AuditEntry.project_id.in_(ids))
    if project:
        stmt = stmt.where(Project.key == project.upper())
    if entity:
        stmt = stmt.where(AuditEntry.entity == entity)
    if before_id:
        stmt = stmt.where(AuditEntry.id < before_id)
    out = []
    for e, key in db.execute(stmt.order_by(AuditEntry.id.desc()).limit(limit)):
        out.append({"id": e.id, "entity": e.entity, "entity_id": e.entity_id, "action": e.action,
                    "changes": e.changes, "project_key": key, "actor": brief(e.actor), "created_at": e.created_at})
    return out


# ---------- access
PORTFOLIO_ROLES = ("portfolio_admin", "financier", "observer")


@router.get("/access")
def access(request: Request, db: Session = Depends(get_db), user: User = Depends(current_user)):
    pf.require_rank(db, user, pf.Tr(request), ADMIN)
    roles = {r.id: r.key for r in db.scalars(select(Role).where(Role.key.in_(PORTFOLIO_ROLES)))}
    people = []
    for ur, u in db.execute(select(UserRole, User).join(User, User.id == UserRole.user_id)
                            .where(UserRole.role_id.in_(list(roles))).order_by(User.display_name)):
        people.append({"user": brief(u), "role": roles[ur.role_id], "source": "direct"})
    for attr, role in rbac.CONFIG_ROLES:
        for name in [x.strip().lower() for x in getattr(get_settings(), attr).split(",") if x.strip()]:
            u = db.scalar(select(User).where(User.username == name))
            people.append({"user": brief(u) if u else {"id": None, "username": name, "display_name": name},
                           "role": role, "source": "config"})
    groups = [{"id": b.id, "group": b.group, "role": roles[b.role_id],
               "provider": b.provider.name if b.provider else None}
              for b in db.scalars(select(GroupBinding).where(GroupBinding.project_id.is_(None),
                                                             GroupBinding.role_id.in_(list(roles))))]
    admins = [brief(u) for u in db.scalars(select(User).where(User.is_admin, User.is_active)
                                           .order_by(User.display_name))]
    deputies = [{"project_key": key, "user": brief(u)} for key, u in db.execute(
        select(Project.key, User).join(ProjectDeputy, ProjectDeputy.project_id == Project.id)
        .join(User, User.id == ProjectDeputy.user_id).order_by(Project.key, User.display_name))]
    return {"people": people, "groups": groups, "superusers": admins, "deputies": deputies}


def _role_id(db: Session, key: str) -> uuid.UUID:
    return db.scalar(select(Role.id).where(Role.key == key))


@router.post("/access", status_code=201)
def grant(body: AccessIn, request: Request, db: Session = Depends(get_db), user: User = Depends(current_user)):
    tr = pf.Tr(request)
    pf.require_rank(db, user, tr, ADMIN)
    u = db.get(User, body.user_id)
    if not u:
        tr.fail(422, "user")
    rid = _role_id(db, body.role)
    if not db.get(UserRole, (u.id, rid)):
        db.add(UserRole(user_id=u.id, role_id=rid))
        pf.audit(db, user, "access", u.id, "create", {"role": [None, body.role], "user": [None, u.username]})
    db.commit()
    return {"user": brief(u), "role": body.role, "source": "direct"}


@router.delete("/access/{user_id}/{role}", status_code=204)
def revoke(user_id: uuid.UUID, role: str, request: Request, db: Session = Depends(get_db),
           user: User = Depends(current_user)):
    pf.require_rank(db, user, pf.Tr(request), ADMIN)
    if role not in PORTFOLIO_ROLES:
        raise HTTPException(422, "Unknown role")
    ur = db.get(UserRole, (user_id, _role_id(db, role)))
    if ur:
        u = db.get(User, user_id)
        pf.audit(db, user, "access", user_id, "delete", {"role": [role, None], "user": [u.username, None]})
        db.delete(ur)
    db.commit()


@router.post("/access/groups", status_code=201)
def grant_group(body: AccessGroupIn, request: Request, db: Session = Depends(get_db),
                user: User = Depends(current_user)):
    """Everyone in a directory (AD / LDAP / IdP) group gets the role."""
    pf.require_rank(db, user, pf.Tr(request), ADMIN)
    b = GroupBinding(group=body.group.strip(), role_id=_role_id(db, body.role), provider_id=body.provider_id,
                     project_id=None)
    db.add(b)
    db.flush()
    pf.audit(db, user, "access", b.id, "create", {"group": [None, b.group], "role": [None, body.role]})
    db.commit()
    return {"id": b.id, "group": b.group, "role": body.role}


@router.delete("/access/groups/{binding_id}", status_code=204)
def revoke_group(binding_id: uuid.UUID, request: Request, db: Session = Depends(get_db),
                 user: User = Depends(current_user)):
    pf.require_rank(db, user, pf.Tr(request), ADMIN)
    b = db.get(GroupBinding, binding_id)
    if b and b.project_id is None and b.role.key in PORTFOLIO_ROLES:
        pf.audit(db, user, "access", b.id, "delete", {"group": [b.group, None], "role": [b.role.key, None]})
        db.delete(b)
    db.commit()
