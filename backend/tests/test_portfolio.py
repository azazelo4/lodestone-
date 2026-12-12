"""Project portfolio: budget by module, contracts, funding, stages, control. The 12 acceptance checks of the spec
are marked "check N"."""
import io
from datetime import date, datetime, timedelta, timezone

import pytest
from openpyxl import Workbook, load_workbook
from sqlalchemy import text

from app.config import get_settings
from app.db import engine

from .conftest import make_client

TODAY = datetime.now(timezone.utc).date()
RU = {"Accept-Language": "ru"}


def _d(days: int) -> str:
    return (TODAY + timedelta(days=days)).isoformat()


def _local(admin, username):
    r = admin.post("/api/users", json={"username": username, "display_name": username.title(),
                                       "password": f"{username}-password"})
    assert r.status_code == 201, r.text
    return r.json()["id"], make_client(username, f"{username}-password")


@pytest.fixture
def team(admin, nurlan):
    """nurlan leads project OPS (the PM); fin is a financier, obs an observer; admin is the superuser."""
    r = nurlan.post("/api/projects", json={"key": "OPS", "name": "Operations", "is_private": True})
    assert r.status_code == 201, r.text
    fin_id, fin = _local(admin, "fin")
    obs_id, obs = _local(admin, "obs")
    for uid, role in ((fin_id, "financier"), (obs_id, "observer")):
        assert admin.post("/api/portfolio/access", json={"user_id": uid, "role": role}).status_code == 201
    r = admin.patch("/api/portfolio/projects/OPS/stage-config", json={"stage_control": True})
    assert r.status_code == 200 and r.json()["stage_control"], r.text
    return {"pm": nurlan, "fin": fin, "obs": obs, "admin": admin}


def _fin(client, key="OPS"):
    r = client.get(f"/api/portfolio/projects/{key}")
    assert r.status_code == 200, r.text
    return r.json()


def _budget(client, rows, key="OPS", **kw):
    return client.put(f"/api/portfolio/projects/{key}/budget", json={"rows": rows}, **kw)


def _contractor(client, name="Northwind", **extra):
    r = client.post("/api/portfolio/contractors", json={"name": name, **extra})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _contract(client, contractor_id, amount, status="signed", key="OPS", **extra):
    r = client.post(f"/api/portfolio/projects/{key}/contracts", json={
        "contractor_id": contractor_id, "number": extra.pop("number", "K-1"), "amount": str(amount), "status": status,
        **extra})
    assert r.status_code == 201, r.text
    return r.json()


def _stage(card, no):
    return next(s for s in card["stages"] if s["stage_no"] == no)


def _sql(q, **p):
    with engine().begin() as c:
        r = c.execute(text(q), p)
        return r.mappings().all() if r.returns_rows else None


# ---------- money
def test_check1_partial_funding(team):
    assert _budget(team["pm"], [{"module_id": None, "need_amount": "5"}]).status_code == 200
    assert _budget(team["fin"], [{"module_id": None, "need_amount": "5", "approved_amount": "3"}]).status_code == 200
    f = _fin(team["fin"])["fin"]
    assert f["deficit_amount"] == 2 and f["fin_status"] == "partial" and f["fin_source"] == "undefined"
    assert f["is_unfunded"] and f["need_not_approved"] == 2 and not f["has_mismatch"]


def test_check2_contract_overrun(team):
    fin = team["fin"]
    _budget(fin, [{"module_id": None, "need_amount": "338914427", "approved_amount": "338914427"}])
    _contract(fin, _contractor(fin), "456300000")
    f = _fin(fin)["fin"]
    assert f["deficit_amount"] == 117385573 and f["contract_overrun"] == 117385573
    assert f["fin_status"] == "partial" and f["has_mismatch"] and f["fin_overrun"] == 117385573
    assert f["approved_not_contracted"] == 0 and f["actual_need"] == 456300000


def test_check3_draft_contract_does_not_count(team):
    fin = team["fin"]
    _budget(fin, [{"module_id": None, "need_amount": "100", "approved_amount": "100"}])
    k = _contract(fin, _contractor(fin), "500", status="draft")
    f = _fin(fin)["fin"]
    assert f["contracted"] == 0 and f["deficit_amount"] == 0 and f["fin_status"] == "full"
    assert fin.patch(f"/api/portfolio/contracts/{k['contract_id']}", json={"status": "signed"}).status_code == 200
    assert _fin(fin)["fin"]["contracted"] == 500 and _fin(fin)["fin"]["deficit_amount"] == 400


def test_check4_nothing_entered(team):
    f = _fin(team["obs"])["fin"]
    assert (f["fin_status"], f["fin_source"], f["deficit_amount"]) == ("na", "na", 0)
    assert not f["has_finance"] and not f["is_unfunded"]


def test_check5_manual_status_and_back_to_auto(team):
    fin = team["fin"]
    _budget(fin, [{"module_id": None, "need_amount": "10", "approved_amount": "10"}])
    r = fin.patch("/api/portfolio/projects/OPS/funding", json={"fin_status": "paused", "fin_status_note": "freeze",
                                                               "fin_source": "invest"})
    assert r.status_code == 200 and r.json()["fin_status"] == "paused" and r.json()["fin_status_manual"]
    assert r.json()["fin_status_auto"] == "full" and r.json()["fin_source"] == "invest"
    r = fin.patch("/api/portfolio/projects/OPS/funding", json={"fin_status": None, "fin_source": None})
    assert r.json()["fin_status"] == "full" and not r.json()["fin_status_manual"]
    assert r.json()["fin_source"] == "undefined" and r.json()["fin_note"] == "freeze"
    # the PM cannot set the status; every change is in the log
    assert team["pm"].patch("/api/portfolio/projects/OPS/funding", json={"fin_status": "stopped"}).status_code == 403
    log = fin.get("/api/portfolio/audit?project=OPS&entity=funding").json()
    assert [e["changes"].get("fin_status") for e in log] == [["paused", None], [None, "paused"]]


def test_check6_contract_with_payments_is_not_deleted(team):
    fin = team["fin"]
    k = _contract(fin, _contractor(fin), "1000")
    r = fin.post(f"/api/portfolio/contracts/{k['contract_id']}/payments",
                 json={"paid_on": _d(-3), "amount": "400", "comment": "PP 17"})
    assert r.status_code == 201, r.text
    fin.post(f"/api/portfolio/contracts/{k['contract_id']}/payments", json={"paid_on": _d(-1), "amount": "700"})
    row = fin.get("/api/portfolio/projects/OPS/contracts").json()[0]
    assert row["paid_amount"] == 1100 and row["unpaid_amount"] == -100 and row["overpaid"]
    assert row["last_pay_date"] == _d(-1)

    r = fin.delete(f"/api/portfolio/contracts/{k['contract_id']}", headers=RU)
    assert r.status_code == 409 and r.json()["detail"] == "По договору есть оплаты (2). Сначала удалите оплаты."
    r = fin.delete(f"/api/portfolio/contracts/{k['contract_id']}")
    assert "has payments (2)" in r.json()["detail"]
    for p in fin.get(f"/api/portfolio/contracts/{k['contract_id']}/payments").json():
        assert fin.delete(f"/api/portfolio/payments/{p['id']}").status_code == 204
    assert fin.delete(f"/api/portfolio/contracts/{k['contract_id']}").status_code == 204


def test_payment_must_be_positive_and_number_not_empty(team):
    fin = team["fin"]
    cid = _contractor(fin)
    r = fin.post("/api/portfolio/projects/OPS/contracts", json={"contractor_id": cid, "number": "  ", "amount": "1"})
    assert r.status_code == 422
    k = _contract(fin, cid, "10")
    r = fin.post(f"/api/portfolio/contracts/{k['contract_id']}/payments", json={"paid_on": _d(0), "amount": "0"})
    assert r.status_code == 422


def test_budget_by_module_and_one_save(team):
    pm, fin = team["pm"], team["fin"]
    mod = pm.post("/api/projects/OPS/modules", json={"name": "Servers"}).json()["id"]
    pm.post("/api/projects/OPS/modules", json={"name": "Empty"})
    card = _fin(pm)
    assert [r["module_name"] for r in card["budget"]] == ["Project as a whole", "Empty", "Servers"]
    # an empty new row is not created; one save writes several rows
    r = _budget(pm, [{"module_id": None, "need_amount": "0"},
                     {"module_id": mod, "need_amount": "300", "comment": "two racks"}])
    assert r.json()["saved"] == 1
    assert _sql("SELECT count(*) AS n FROM budget_lines")[0]["n"] == 1
    # unchanged row is not written again
    r = _budget(pm, [{"module_id": mod, "need_amount": "300.00", "comment": "two racks"}])
    assert r.json()["saved"] == 0
    _budget(fin, [{"module_id": mod, "need_amount": "300", "approved_amount": "200", "comment": "two racks"}])
    _contract(fin, _contractor(fin), "450", module_id=mod)
    servers = next(r for r in _fin(pm)["budget"] if r["module_name"] == "Servers")
    assert (servers["need"], servers["approved"], servers["contracted"], servers["deficit_amount"]) == (
        300, 200, 450, 250)
    # a module of another project is refused
    other = team["admin"].post("/api/projects", json={"key": "OTH", "name": "Other"}).json()
    om = team["admin"].post("/api/projects/OTH/modules", json={"name": "X"}).json()["id"]
    assert other and _budget(pm, [{"module_id": om, "need_amount": "1"}]).status_code == 422


def test_check11_decision_needed_in_view_and_log(team):
    pm = team["pm"]
    _budget(pm, [{"module_id": None, "need_amount": "50", "decision_needed": "Approve the vendor"}])
    _budget(pm, [{"module_id": None, "need_amount": "50", "decision_needed": "Approve vendor B instead"}])
    row = _sql("SELECT * FROM analytics.fin_budget WHERE project_key = 'OPS'")[0]
    assert row["decision_needed"] == "Approve vendor B instead" and row["updated_by"] == "Nurlan Tasbolatov"
    assert row["module_name"] == "Project as a whole" and row["is_whole_project"]
    log = pm.get("/api/portfolio/audit?project=OPS&entity=budget").json()
    assert log[0]["action"] == "update"
    assert log[0]["changes"]["decision_needed"] == ["Approve the vendor", "Approve vendor B instead"]
    assert log[1]["action"] == "create" and log[1]["changes"]["need_amount"] == [None, "50"]


def test_check12_roles(team):
    pm, fin, obs = team["pm"], team["fin"], team["obs"]
    r = _budget(pm, [{"module_id": None, "need_amount": "10", "approved_amount": "10"}], headers=RU)
    assert r.status_code == 403 and r.json()["detail"] == "Сумму «Одобрено» может менять только финансист"
    assert _budget(pm, [{"module_id": None, "need_amount": "10"}]).status_code == 200
    # the PM sends the approved amount back unchanged: fine
    assert _budget(fin, [{"module_id": None, "need_amount": "10", "approved_amount": "8"}]).status_code == 200
    assert _budget(pm, [{"module_id": None, "need_amount": "12", "approved_amount": "8"}]).status_code == 200
    assert _fin(obs)["fin"]["approved"] == 8 and _fin(obs)["can"] == {
        "view": True, "plan": False, "finance": False, "admin": False}
    assert _budget(obs, [{"module_id": None, "need_amount": "1"}]).status_code == 403
    assert obs.post("/api/portfolio/contractors", json={"name": "X"}).status_code == 403
    assert obs.put("/api/portfolio/projects/OPS/control", json={"on_control": True}).status_code == 403
    assert obs.patch("/api/portfolio/projects/OPS/decision", json={"blocker": "high"}).status_code == 403
    assert pm.post("/api/portfolio/contractors", json={"name": "X"}).status_code == 403
    # tax ids and contacts of all contractors are not for a PM
    assert pm.get("/api/portfolio/contractors").status_code == 403
    assert obs.get("/api/portfolio/contractors").status_code == 200
    # a project admin role does not make anyone a financier
    assert _fin(pm)["can"]["finance"] is False and _fin(pm)["rank"] == "pm"


def test_deputy_and_outsiders(team, admin):
    pm = team["pm"]
    dep_id, dep = _local(admin, "deputy")
    assert dep.get("/api/portfolio/projects/OPS").status_code == 404
    assert pm.post("/api/portfolio/projects/OPS/deputies", json={"user_id": dep_id}).status_code == 201
    assert _fin(dep)["rank"] == "pm"
    assert _budget(dep, [{"module_id": None, "need_amount": "7"}]).status_code == 200
    assert dep.post("/api/portfolio/projects/OPS/deputies", json={"user_id": dep_id}).status_code == 403
    board = dep.get("/api/portfolio/projects").json()
    assert [r["project_key"] for r in board] == ["OPS"]
    assert pm.delete(f"/api/portfolio/projects/OPS/deputies/{dep_id}").status_code == 204
    assert dep.get("/api/portfolio/projects/OPS").status_code == 404


def test_senior_role_and_config_roles(team, admin, monkeypatch):
    pm = team["pm"]
    nid = pm.get("/api/auth/me").json()["id"]
    # the PM who is also a financier has the financier's rights
    admin.post("/api/portfolio/access", json={"user_id": nid, "role": "financier"})
    assert _fin(pm)["rank"] == "financier"
    admin.delete(f"/api/portfolio/access/{nid}/financier")
    assert _fin(pm)["rank"] == "pm"
    monkeypatch.setattr(get_settings(), "portfolio_admins", "someone, NURLAN")
    assert _fin(pm)["rank"] == "admin"
    sources = {(p["user"]["username"], p["source"]) for p in admin.get("/api/portfolio/access").json()["people"]}
    assert ("nurlan", "config") in sources and ("fin", "direct") in sources


def test_directory_group_gives_portfolio_role(team, admin, nurlan):
    r = admin.post("/api/portfolio/access/groups", json={"group": "cn=tracker-users,ou=groups,dc=corp,dc=local",
                                                         "role": "observer"})
    assert r.status_code == 201
    out = make_client("nurlan", "nu-pass")  # groups are read at sign-in
    assert out.get("/api/portfolio/me").json()["rank"] == "observer"
    assert admin.get("/api/portfolio/access").json()["groups"][0]["role"] == "observer"
    assert nurlan  # fixture used for the LDAP user to exist


def test_contractor_import_and_template(team):
    fin = team["fin"]
    r = fin.get("/api/portfolio/contractors/template?format=xlsx", headers=RU)
    ws = load_workbook(io.BytesIO(r.content)).active
    assert [c.value for c in ws[1]] == ["Название", "Tax ID", "Внешний ID", "Контакт", "Примечание", "Действующий"]
    first = fin.post("/api/portfolio/contractors", json={"name": "Old name", "tax_id": "990011223344"}).json()

    wb = Workbook()
    ws = wb.active
    ws.append(["Name", "БИН", "External ID", "Contact", "Active"])
    ws.append(["Acme LLP", "123", "ERP-1", "acme@example.com", "yes"])
    ws.append(["New name", "990011223344", None, None, "no"])
    ws.append([None, "555", None, None, None])
    buf = io.BytesIO()
    wb.save(buf)
    r = fin.post("/api/portfolio/contractors/import?format=xlsx", content=buf.getvalue())
    assert r.status_code == 200, r.text
    assert r.json() | {"errors": []} == {"created": 1, "updated": 1, "unchanged": 0, "errors": []}
    assert r.json()["errors"] == ["Row 4: name is required"]
    by_name = {c["name"]: c for c in fin.get("/api/portfolio/contractors").json()}
    assert by_name["New name"]["id"] == first["id"] and not by_name["New name"]["is_active"]
    assert by_name["Acme LLP"]["source"] == "import"

    csv = "Название;БИН;Внешний ID\nAcme Renamed;123;ERP-1\n".encode("utf-8-sig")
    r = fin.post("/api/portfolio/contractors/import?format=csv", content=csv)
    assert r.json()["updated"] == 1
    assert {c["name"] for c in fin.get("/api/portfolio/contractors").json()} == {"Acme Renamed", "New name"}
    assert fin.post("/api/portfolio/contractors/import?format=csv", content=b"foo,bar\n1,2").status_code == 422
    # a contractor with contracts is not deleted
    cid = by_name["Acme LLP"]["id"]
    _contract(fin, cid, "1")
    assert fin.delete(f"/api/portfolio/contractors/{cid}").status_code == 409


# ---------- stages
def test_stage_cycles_follow_the_template(team, admin):
    pm = team["pm"]
    cycles = [c["name"] for c in pm.get("/api/projects/OPS/sprints").json()]
    assert "1. Technical specification" in cycles and "9. Go-live" in cycles and len(cycles) == 9
    card = _fin(pm)
    assert card["stage_config"]["stage_control"] and len(card["stages"]) == 9
    assert all(c["start_date"] is None for c in pm.get("/api/projects/OPS/sprints").json())

    tpl = next(t for t in admin.get("/api/portfolio/templates").json() if t["is_default"])
    assert tpl["projects"] == ["OPS"]
    stages = tpl["stages"]
    # plan the "Delivery" stage, then rename, reorder and drop stages
    delivery = next(s for s in stages if s["name"] == "Delivery")
    install = next(s for s in stages if s["name"] == "Installation / rollout")
    r = pm.patch(f"/api/portfolio/projects/OPS/stages/{delivery['id']}/cycle",
                 json={"start_date": _d(10), "end_date": _d(20)})
    assert r.status_code == 200, r.text
    kept = [s for s in stages if s["id"] not in (delivery["id"], install["id"])]
    kept[0] = {**kept[0], "name": "Spec"}
    kept[0], kept[1] = kept[1], kept[0]
    r = admin.put(f"/api/portfolio/templates/{tpl['id']}", json={**tpl, "stages": kept})
    assert r.status_code == 200, r.text
    names = sorted(c["name"] for c in pm.get("/api/projects/OPS/sprints").json())
    assert "1. Need entered" in names and "2. Spec" in names and "7. Go-live" in names
    assert "Removed — Delivery" in names  # had dates: kept, renamed
    assert not any("Installation" in n for n in names)  # empty, no dates: deleted
    assert len(names) == 8
    # a live stage cycle cannot be deleted (it would come back without its dates); a removed one can
    by_name = {c["name"]: c["id"] for c in pm.get("/api/projects/OPS/sprints").json()}
    r = pm.delete(f"/api/projects/OPS/sprints/{by_name['2. Spec']}", headers=RU)
    assert r.status_code == 409 and "шаблона" in r.json()["detail"]
    assert pm.delete(f"/api/projects/OPS/sprints/{by_name['Removed — Delivery']}").status_code == 204


def test_check7_templates_that_cannot_be_deleted(team, admin):
    tpls = {t["name"]: t for t in admin.get("/api/portfolio/templates").json()}
    default = tpls["Procurement and rollout"]
    r = admin.delete(f"/api/portfolio/templates/{default['id']}")
    assert r.status_code == 409 and "default template" in r.json()["detail"]
    sw = tpls["Software development"]
    admin.patch("/api/portfolio/projects/OPS/stage-config", json={"template_id": sw["id"]})
    cycles = {c["name"] for c in team["pm"].get("/api/projects/OPS/sprints").json()}
    assert "1. Concept and requirements" in cycles and not any("Go-live" in n for n in cycles)
    r = admin.delete(f"/api/portfolio/templates/{sw['id']}", headers=RU)
    assert r.status_code == 409 and r.json()["detail"] == "Шаблон используют проекты на контроле стадий: OPS"
    # not used by a project on control: deleted; the project falls back to the default template
    admin.patch("/api/portfolio/projects/OPS/stage-config", json={"stage_control": False})
    assert admin.delete(f"/api/portfolio/templates/{sw['id']}").status_code == 204
    admin.patch("/api/portfolio/projects/OPS/stage-config", json={"stage_control": True})
    assert _fin(admin)["stage_config"]["template_id"] == default["id"]
    # the default flag moves, never disappears
    hr = tpls["HR project"]
    assert admin.put(f"/api/portfolio/templates/{default['id']}", json={**default, "is_default": False}).status_code \
        == 422
    assert admin.put(f"/api/portfolio/templates/{hr['id']}", json={**hr, "is_default": True}).status_code == 200
    assert [t["name"] for t in admin.get("/api/portfolio/templates").json() if t["is_default"]] == ["HR project"]


def _close_in_cycle(pm, cycle_id, closed_at):
    issue = pm.post("/api/projects/OPS/issues", json={"title": "work", "sprint_id": cycle_id}).json()
    states = {s["category"]: s["id"] for s in pm.get("/api/projects/OPS/states").json()}
    pm.patch(f"/api/issues/{issue['key']}", json={"state_id": states["done"]})
    _sql("UPDATE issues SET completed_at = :t WHERE id = :i", t=closed_at, i=issue["id"])
    return issue


def test_check8_cycle_and_empty_cycle(team):
    pm = team["pm"]
    card = _fin(pm)
    spec, tender = _stage(card, 1), _stage(card, 4)
    pm.patch(f"/api/portfolio/projects/OPS/stages/{spec['stage_def_id']}/cycle",
             json={"start_date": _d(-60), "end_date": _d(-40)})
    _close_in_cycle(pm, spec["cycle_id"], datetime(2026, 1, 5, 10, tzinfo=timezone.utc))
    last = _close_in_cycle(pm, spec["cycle_id"], datetime(2026, 1, 9, 18, tzinfo=timezone.utc))
    s = _stage(_fin(pm), 1)
    assert s["is_done"] and s["fact_date"] == "2026-01-09" and s["fact_source"] == "cycle"
    # reopening one issue makes the stage not passed again
    states = {x["category"]: x["id"] for x in pm.get("/api/projects/OPS/states").json()}
    pm.patch(f"/api/issues/{last['key']}", json={"state_id": states["todo"]})
    s = _stage(_fin(pm), 1)
    assert not s["is_done"] and s["delay_days"] == 40
    # an empty cycle is passed after its end date
    pm.patch(f"/api/portfolio/projects/OPS/stages/{tender['stage_def_id']}/cycle",
             json={"start_date": _d(-30), "end_date": _d(-20)})
    s = _stage(_fin(pm), 4)
    assert s["is_done"] and s["fact_date"] == _d(-20) and s["delay_days"] == 0
    pm.patch(f"/api/portfolio/projects/OPS/stages/{tender['stage_def_id']}/cycle",
             json={"start_date": _d(-30), "end_date": _d(5)})
    assert not _stage(_fin(pm), 4)["is_done"]


def test_check9_rule_stages(team):
    pm, fin = team["pm"], team["fin"]
    card = _fin(pm)
    assert not _stage(card, 2)["is_done"] and _stage(card, 2)["rule"] == "need"
    _budget(pm, [{"module_id": None, "need_amount": "10"}])
    need = _stage(_fin(pm), 2)
    assert need["is_done"] and need["fact_date"] == TODAY.isoformat() and need["fact_source"] == "rule"
    assert not _stage(_fin(pm), 3)["is_done"]
    _budget(fin, [{"module_id": None, "need_amount": "10", "approved_amount": "10"}])
    assert _stage(_fin(pm), 3)["is_done"]
    cid = _contractor(fin)
    _contract(fin, cid, "5", status="draft", signed_on="2026-02-01", number="D")
    assert not _stage(_fin(pm), 5)["is_done"]
    _contract(fin, cid, "5", signed_on="2026-03-15", number="S2")
    _contract(fin, cid, "5", status="done", signed_on="2026-03-10", number="S1")
    contract = _stage(_fin(pm), 5)
    assert contract["is_done"] and contract["fact_date"] == "2026-03-10" and contract["fact_source"] == "rule"
    # a manual fact beats the rule
    pm.put(f"/api/portfolio/projects/OPS/stages/{contract['stage_def_id']}", json={"fact_date": "2026-03-01"})
    assert _stage(_fin(pm), 5)["fact_date"] == "2026-03-01" and _stage(_fin(pm), 5)["fact_source"] == "manual"


def test_check10_current_stage_late(team):
    pm = team["pm"]
    card = _fin(pm)
    first, last = _stage(card, 1), _stage(card, 9)
    pm.patch(f"/api/portfolio/projects/OPS/stages/{first['stage_def_id']}/cycle",
             json={"start_date": _d(-20), "end_date": _d(-10)})
    pm.post("/api/projects/OPS/issues", json={"title": "still open", "sprint_id": first["cycle_id"]})
    pm.patch(f"/api/portfolio/projects/OPS/stages/{last['stage_def_id']}/cycle",
             json={"start_date": _d(90), "end_date": _d(100)})
    s = _fin(pm)["summary"]
    assert s["health"] == "risk" and s["pace"] == 10 and s["plan_end"] == _d(100)
    assert s["forecast_end"] == _d(110) and s["slip_days"] == 10 and s["current_stage_no"] == 1
    assert s["rag"] == "amber"
    # the board filters by health
    rows = pm.get("/api/portfolio/board?health=risk").json()["rows"]
    assert [r["project_key"] for r in rows] == ["OPS"] and len(rows[0]["stages"]) == 9
    assert pm.get("/api/portfolio/board?health=on_track").json()["rows"] == []


def test_health_done_no_plan_overdue_and_skipped(team):
    pm = team["pm"]
    card = _fin(pm)
    assert card["summary"]["health"] == "no_plan"
    for s in card["stages"]:
        if s["stage_no"] < 9:
            pm.put(f"/api/portfolio/projects/OPS/stages/{s['stage_def_id']}",
                   json={"skipped": s["stage_no"] == 4, "plan_date": _d(-30), "fact_date": _d(-28)})
    last = _stage(card, 9)
    pm.put(f"/api/portfolio/projects/OPS/stages/{last['stage_def_id']}", json={"plan_date": _d(-5)})
    s = _fin(pm)["summary"]
    assert s["health"] == "overdue" and s["avg_delay"] == 2 and s["stages_done"] == 8
    pm.put(f"/api/portfolio/projects/OPS/stages/{last['stage_def_id']}",
           json={"plan_date": _d(-5), "fact_date": _d(-1), "note": "late delivery"})
    s = _fin(pm)["summary"]
    assert s["health"] == "done" and s["forecast_end"] == _d(-1) and s["slip_days"] == 4
    stage4 = _stage(_fin(pm), 4)
    assert stage4["is_skipped"] and not stage4["is_done"] and stage4["delay_days"] is None


def test_scope_by_label_manual_switch_and_enable_all(team, admin):
    admin.post("/api/projects", json={"key": "ARC", "name": "Archived"})
    admin.patch("/api/projects/ARC", json={"archived": True})
    admin.post("/api/projects", json={"key": "OFF", "name": "Switched off"})
    admin.post("/api/projects", json={"key": "LAB", "name": "Labelled"})
    r = admin.put("/api/portfolio/settings", json={"scope_mode": "label", "scope_label": "stages", "currency": "KZT",
                                                   "tax_id_label": "БИН", "report_lang": "en"})
    assert r.status_code == 200
    on = {r["project_key"] for r in _sql("SELECT project_key FROM analytics.project_control WHERE stage_control")}
    assert on == {"OPS"}  # switched on by hand in the fixture
    admin.patch("/api/portfolio/projects/OPS/stage-config", json={"stage_control": None})
    on = {r["project_key"] for r in _sql("SELECT project_key FROM analytics.project_control WHERE stage_control")}
    assert on == set()
    admin.patch("/api/portfolio/projects/LAB/stage-config", json={"labels": ["Stages"]})
    admin.patch("/api/portfolio/projects/OFF/stage-config", json={"stage_control": False})
    hr = next(t for t in admin.get("/api/portfolio/templates").json() if t["name"] == "HR project")
    admin.put(f"/api/portfolio/templates/{hr['id']}", json={**hr, "label": "hr"})
    admin.patch("/api/portfolio/projects/OPS/stage-config", json={"labels": ["HR"]})
    ctl = {r["project_key"]: r for r in _sql("SELECT * FROM analytics.project_control")}
    assert ctl["LAB"]["stage_control"] and ctl["OPS"]["stage_control"] and not ctl["OFF"]["stage_control"]
    assert str(ctl["OPS"]["template_id"]) == hr["id"]  # the template label picks the template
    assert "1. Needs analysis" in {c["name"] for c in team["pm"].get("/api/projects/OPS/sprints").json()}

    admin.patch("/api/portfolio/projects/LAB/stage-config", json={"labels": []})
    r = admin.post("/api/portfolio/stage-control/enable-all", json={})
    assert r.json()["enabled"] == ["LAB"]  # archived and switched-off projects are left alone
    assert admin.post("/api/portfolio/stage-control/enable-all", json={}).json()["enabled"] == []


def test_control_flag_decision_block_rag_and_baseline(team, admin):
    pm, fin = team["pm"], team["fin"]
    assert pm.put("/api/portfolio/projects/OPS/control", json={"on_control": True}).status_code == 403
    r = fin.put("/api/portfolio/projects/OPS/control", json={"on_control": True})
    assert r.json()["on_control"] and r.json()["set_by"]["username"] == "fin"
    board = pm.get("/api/portfolio/board?on_control=true").json()
    assert board["counts"]["on_control"] == 1 and len(board["rows"]) == 1
    d = admin.post("/api/portfolio/dicts", json={"kind": "direction", "name": "IT"}).json()
    r = pm.patch("/api/portfolio/projects/OPS/decision", json={
        "blocker": "medium", "problem": "Vendor is late", "decision_needed": "Pick a second vendor",
        "direction_id": d["id"], "start_date": "2026-01-10"})
    assert r.status_code == 200 and r.json()["direction"] == "IT"
    assert pm.patch("/api/portfolio/projects/OPS/decision", json={"customer_id": d["id"]}).status_code == 422
    assert _fin(pm)["summary"]["rag"] == "amber"
    _budget(pm, [{"module_id": None, "need_amount": "5"}])
    assert _fin(pm)["summary"]["rag"] == "red"  # deficit > 0

    assert pm.post("/api/portfolio/projects/OPS/baseline").status_code == 422
    last = _stage(_fin(pm), 9)
    pm.put(f"/api/portfolio/projects/OPS/stages/{last['stage_def_id']}", json={"plan_date": _d(60)})
    assert pm.post("/api/portfolio/projects/OPS/baseline").json()["baseline_end"] == _d(60)
    pm.put(f"/api/portfolio/projects/OPS/stages/{last['stage_def_id']}", json={"plan_date": _d(75)})
    r = pm.post("/api/portfolio/projects/OPS/baseline")
    assert r.status_code == 409
    s = _fin(pm)["summary"]
    assert s["baseline_end"] == _d(60) and s["baseline_shift"] == 15 and s["direction"] == "IT"
    entities = {e["entity"] for e in admin.get("/api/portfolio/audit?project=OPS").json()}
    assert {"control", "decision", "baseline", "budget", "stage"} <= entities


def test_request_to_project(team, admin, nurlan):
    nid = nurlan.get("/api/auth/me").json()["id"]
    hr = next(t for t in admin.get("/api/portfolio/templates").json() if t["name"] == "HR project")
    admin.put(f"/api/portfolio/templates/{hr['id']}", json={**hr, "label": "hr"})
    cust = admin.post("/api/portfolio/dicts", json={"kind": "customer", "name": "HR department"}).json()
    r = nurlan.post("/api/portfolio/requests", json={
        "title": "Onboarding programme", "pm_id": nid, "customer_id": cust["id"], "labels": ["hr", " "],
        "justification": "New hires leave in 3 months", "need_estimate": "120000"})
    assert r.status_code == 201, r.text
    req = r.json()
    assert req["labels"] == ["hr"] and req["status"] == "draft"
    assert team["fin"].post(f"/api/portfolio/requests/{req['id']}/status", json={"status": "approved"}).status_code \
        == 409  # not yet submitted
    assert nurlan.post(f"/api/portfolio/requests/{req['id']}/status", json={"status": "review"}).status_code == 200
    assert nurlan.post(f"/api/portfolio/requests/{req['id']}/status", json={"status": "approved"}).status_code == 403
    assert team["fin"].post(f"/api/portfolio/requests/{req['id']}/status", json={"status": "approved"}).json()[
        "status"] == "approved"
    assert team["obs"].get("/api/portfolio/requests").json()[0]["id"] == req["id"]
    r = team["fin"].post(f"/api/portfolio/requests/{req['id']}/project", json={"key": "ONB"})
    assert r.status_code == 201, r.text
    assert r.json()["project"]["key"] == "ONB"
    p = nurlan.get("/api/projects/ONB").json()
    assert p["lead"]["username"] == "nurlan" and "/p/ONB/portfolio" in p["description"]
    card = _fin(nurlan, "ONB")
    assert card["fin"]["need"] == 120000 and card["request"]["title"] == "Onboarding programme"
    assert card["stage_config"]["template_id"] == hr["id"] and card["rank"] == "pm"
    assert team["fin"].post(f"/api/portfolio/requests/{req['id']}/project", json={"key": "ON2"}).status_code == 409


def test_views_for_reports(team):
    fin = team["fin"]
    mod = team["pm"].post("/api/projects/OPS/modules", json={"name": "Servers"}).json()["id"]
    _budget(fin, [{"module_id": mod, "need_amount": "100", "approved_amount": "80"}])
    cid = _contractor(fin, "Acme")
    k = _contract(fin, cid, "90", module_id=mod)
    fin.post(f"/api/portfolio/contracts/{k['contract_id']}/payments", json={"paid_on": "2026-05-01", "amount": "30"})
    p = _sql("SELECT * FROM analytics.fin_project WHERE project_key = 'OPS'")[0]
    assert (p["need"], p["approved"], p["contracted"], p["paid"], p["contracted_not_paid"]) == (100, 80, 90, 30, 60)
    assert p["contractors"] == "Acme" and p["contracts_count"] == 1 and p["last_pay_date"] == date(2026, 5, 1)
    assert p["fin_status_name"] == "Partially funded"
    c = _sql("SELECT * FROM analytics.fin_contract")[0]
    assert c["module_name"] == "Servers" and c["unpaid_amount"] == 60 and c["status_name"] == "Signed"
    pay = _sql("SELECT * FROM analytics.fin_payment")[0]
    assert pay["project_key"] == "OPS" and pay["module_name"] == "Servers" and pay["amount"] == 30
    st = _sql("SELECT * FROM analytics.project_stage WHERE project_key = 'OPS' ORDER BY stage_no")
    assert len(st) == 9 and st[4]["fact_source"] == "rule" and st[0]["cycle_name"] == "1. Technical specification"
    s = _sql("SELECT * FROM analytics.project_stage_summary")[0]
    assert s["fin_deficit"] == 20 and s["is_unfunded"] and s["stages_total"] == 9
    # report names follow the report language; the "under review" name can be renamed
    team["admin"].put("/api/portfolio/settings", json={"scope_mode": "all", "currency": "KZT", "tax_id_label": "БИН",
                                                       "report_lang": "ru", "review_name": "На рассмотрении ИК"})
    fin.patch("/api/portfolio/projects/OPS/funding", json={"fin_status": "review"})
    p = _sql("SELECT fin_status_name, currency FROM analytics.fin_project WHERE project_key = 'OPS'")[0]
    assert p["fin_status_name"] == "На рассмотрении ИК" and p["currency"] == "KZT"
    assert _sql("SELECT module_name FROM analytics.fin_budget")[0]["module_name"] == "Servers"


def test_audit_visibility(team, admin):
    admin.post("/api/projects", json={"key": "SEC", "name": "Secret"})
    admin.put("/api/portfolio/projects/SEC/control", json={"on_control": True})
    _budget(team["pm"], [{"module_id": None, "need_amount": "1"}])
    assert {e["project_key"] for e in team["pm"].get("/api/portfolio/audit").json()} == {"OPS"}
    assert {e["project_key"] for e in team["obs"].get("/api/portfolio/audit").json()} >= {"OPS", "SEC"}
    access = [e for e in admin.get("/api/portfolio/audit?entity=access").json()]
    assert {tuple(e["changes"]["role"]) for e in access} == {(None, "financier"), (None, "observer")}


def test_project_admin_is_not_a_pm_for_stages_and_tax_ids(team, admin):
    pm, fin = team["pm"], team["fin"]
    uid, padm = _local(admin, "padm")
    assert pm.post("/api/projects/OPS/members", json={"user_id": uid, "role": "admin"}).status_code == 201
    stage = next(c for c in pm.get("/api/projects/OPS/sprints").json() if c["name"].startswith("1. "))
    # a project admin manages cycles, but the dates of a stage cycle are the stage plan of the PM
    r = padm.patch(f"/api/projects/OPS/sprints/{stage['id']}", json={"start_date": _d(1), "end_date": _d(5)},
                   headers=RU)
    assert r.status_code == 403 and "руководитель проекта" in r.json()["detail"]
    assert padm.patch(f"/api/projects/OPS/sprints/{stage['id']}", json={"goal": "Spec"}).status_code == 200
    r = pm.patch(f"/api/projects/OPS/sprints/{stage['id']}", json={"start_date": _d(1), "end_date": _d(5)})
    assert r.status_code == 200, r.text
    entry = admin.get("/api/portfolio/audit?project=OPS&entity=stage").json()[0]
    assert entry["changes"]["end_date"] == [None, _d(5)]
    # contractor tax ids in the contracts of a project: portfolio-wide roles only
    c = _contractor(fin, tax_id="123456789012")
    _contract(fin, c, "100")
    assert fin.get("/api/portfolio/projects/OPS/contracts").json()[0]["contractor_tax_id"] == "123456789012"
    for who in (pm, padm):
        rows = who.get("/api/portfolio/projects/OPS/contracts").json()
        assert rows[0]["contractor_name"] and rows[0]["contractor_tax_id"] is None


def test_templates_show_only_visible_project_keys(team, admin):
    _, stranger = _local(admin, "stranger")
    tpl = next(t for t in stranger.get("/api/portfolio/templates").json() if t["is_default"])
    assert tpl["projects"] == []  # OPS is private and stranger has no portfolio role
    for who in (team["pm"], team["obs"]):
        assert next(t for t in who.get("/api/portfolio/templates").json() if t["is_default"])["projects"] == ["OPS"]
