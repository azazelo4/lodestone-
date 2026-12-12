import { Fragment, useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  api, AuditRow, ContractRow, ContractStatus, Contractor, FinSource, FinStatus, PaymentRow, PfCard, PfDict, StageRow,
  StageTemplate,
} from "../../api";
import { Modal } from "../../components/bits";
import { Stat } from "../../components/charts";
import { UserSearch } from "../../components/ProjectSettings";
import { TKey, useT } from "../../i18n";
import {
  ControlBadge, errText, FIN_SOURCES, FIN_STATUSES, HealthBadge, numStr, RagDot, useDay, useMoney, useNames,
} from "./common";
import { AuditList } from "./Journal";

const CONTRACT_STATUSES: ContractStatus[] = ["draft", "review", "signed", "done", "terminated"];
const pct = (a: number, b: number) => (b > 0 ? Math.round((a / b) * 100) : null);

function Tiles({ card }: { card: PfCard }) {
  const { t } = useT();
  const money = useMoney();
  const f = card.fin;
  const pa = pct(f.contracted, f.approved);
  const pp = pct(f.paid, f.contracted);
  const reason = f.deficit_amount > 0
    ? (f.contract_overrun > 0 ? t("pf.tile.deficitOverrun", { n: money(f.contract_overrun) }) : t("pf.tile.deficitNeed"))
    : t("pf.tile.noDeficit");
  return (
    <>
      <div className="stats money">
        <Stat value={money(f.need)} label={t("pf.need")} />
        <Stat value={money(f.approved)} label={t("pf.approved")} />
        <Stat value={money(f.contracted)} label={t("pf.contracted")} sub={pa !== null ? t("pf.tile.ofApproved", { p: pa }) : undefined} />
        <Stat value={money(f.paid)} label={t("pf.paid")}
              sub={f.contracted > 0 ? t("pf.tile.paidSub", { p: pp ?? 0, n: money(f.contracted_not_paid) }) : undefined} />
        <div className={`stat${f.deficit_amount > 0 ? " pf-deficit" : ""}`}>
          <div className="stat-value num">{money(f.deficit_amount)}</div>
          <div className="stat-label">{t("pf.deficit")}</div>
          <div className="hint">{reason}</div>
        </div>
        <Stat value={money(f.approved_not_contracted)} label={t("pf.approvedNotContracted")} />
      </div>
      {f.has_mismatch && <div className="banner" style={{ marginBottom: 16 }}>{t("pf.mismatch", { n: money(f.fin_overrun) })}</div>}
    </>
  );
}

function Funding({ card, onChange }: { card: PfCard; onChange: () => void }) {
  const { t } = useT();
  const n = useNames();
  const f = card.fin;
  const [note, setNote] = useState(f.fin_note);
  const [err, setErr] = useState("");
  const edit = card.can.finance;
  const save = (b: Parameters<typeof api.pfFunding>[1]) => api.pfFunding(card.project.key, b).then(onChange).catch((e) => setErr(errText(e, t("err.generic"))));
  return (
    <section>
      <h3>{t("pf.funding")}</h3>
      <div className="fin-form">
        <label className="field"><span>{t("pf.finStatus")}</span>
          {edit ? (
            <select className="select" value={f.fin_status_manual ? f.fin_status : ""}
                    onChange={(e) => save({ fin_status: (e.target.value || null) as FinStatus | null })}>
              <option value="">{t("pf.auto", { v: n.status(f.fin_status_auto) })}</option>
              {FIN_STATUSES.map((s) => <option key={s} value={s}>{n.status(s)}</option>)}
            </select>
          ) : <div className="pf-value">{n.status(f.fin_status)}{!f.fin_status_manual && <span className="tag">{t("pf.autoTag")}</span>}</div>}
        </label>
        <label className="field"><span>{t("pf.finSource")}</span>
          {edit ? (
            <select className="select" value={f.fin_source_manual ? f.fin_source : ""}
                    onChange={(e) => save({ fin_source: (e.target.value || null) as FinSource | null })}>
              <option value="">{t("pf.auto", { v: n.source(f.fin_source_auto) })}</option>
              {FIN_SOURCES.map((s) => <option key={s} value={s}>{n.source(s)}</option>)}
            </select>
          ) : <div className="pf-value">{n.source(f.fin_source)}{!f.fin_source_manual && <span className="tag">{t("pf.autoTag")}</span>}</div>}
        </label>
        <label className="field wide"><span>{t("pf.statusNote")}</span>
          {edit ? <input className="input" maxLength={500} value={note} onChange={(e) => setNote(e.target.value)}
                         onBlur={() => note !== f.fin_note && save({ fin_status_note: note })} />
            : <div className="pf-value">{f.fin_note || "—"}</div>}
        </label>
      </div>
      {err && <div className="banner" role="alert">{err}</div>}
    </section>
  );
}

interface Draft { need: string; approved: string; decision: string; comment: string }

function Budget({ card, onChange }: { card: PfCard; onChange: () => void }) {
  const { t } = useT();
  const money = useMoney();
  const day = useDay();
  const init = () => Object.fromEntries(card.budget.map((r) => [r.module_id ?? "", {
    need: String(r.need), approved: String(r.approved), decision: r.decision_needed, comment: r.comment,
  }])) as Record<string, Draft>;
  const [d, setD] = useState<Record<string, Draft>>(init);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  useEffect(() => setD(init()), [card]); // eslint-disable-line react-hooks/exhaustive-deps
  const plan = card.can.plan;
  const fin = card.can.finance;
  const set = (k: string, f: keyof Draft) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) =>
    setD({ ...d, [k]: { ...d[k], [f]: e.target.value } });
  const n = (v: string) => Number(numStr(v) || 0);
  const live = card.budget.map((r) => {
    const x = d[r.module_id ?? ""] ?? { need: "0", approved: "0", decision: "", comment: "" };
    const need = n(x.need), approved = n(x.approved);
    return { r, x, need, approved, deficit: Math.max(Math.max(need, r.contracted) - approved, 0) };
  });
  const sum = (f: (v: typeof live[number]) => number) => live.reduce((a, v) => a + f(v), 0);
  const dirty = live.some(({ r, x }) => n(x.need) !== r.need || n(x.approved) !== r.approved || x.decision !== r.decision_needed || x.comment !== r.comment);
  async function save() {
    setErr(""); setMsg("");
    try {
      const res = await api.pfSaveBudget(card.project.key, live.map(({ r, x }) => ({
        module_id: r.module_id, need_amount: numStr(x.need) || "0", approved_amount: numStr(x.approved) || "0",
        decision_needed: x.decision, comment: x.comment,
      })));
      setMsg(t("pf.budget.saved", { n: res.saved }));
      onChange();
    } catch (e) {
      setErr(errText(e, t("err.generic")));
    }
  }
  return (
    <section>
      <h3>{t("pf.budget")}</h3>
      <div className="pf-scroll">
        <table className="table pf-budget">
          <thead><tr>
            <th>{t("pf.module")}</th><th className="r">{t("pf.need")}</th><th className="r">{t("pf.approved")}</th>
            <th className="r">{t("pf.deficitShort")}</th><th className="r">{t("pf.contracted")}</th><th className="r">{t("pf.paid")}</th>
            <th>{t("pf.decisionNeeded")}</th><th>{t("pf.comment")}</th>
          </tr></thead>
          <tbody>
            {live.map(({ r, x, deficit }) => {
              const k = r.module_id ?? "";
              return (
                <tr key={k} title={r.updated_at ? t("pf.updated", { d: day(r.updated_at), u: r.updated_by ?? "—" }) : undefined}>
                  <th className={r.module_id ? "" : "pf-whole"}>{r.module_name}</th>
                  <td className="r">{plan ? <input className="input num" inputMode="decimal" aria-label={`${r.module_name}: ${t("pf.need")}`} value={x.need} onChange={set(k, "need")} /> : money(r.need)}</td>
                  <td className="r">{fin ? <input className="input num" inputMode="decimal" aria-label={`${r.module_name}: ${t("pf.approved")}`} value={x.approved} onChange={set(k, "approved")} /> : money(r.approved)}</td>
                  <td className={`r num${deficit > 0 ? " pf-red" : ""}`}>{money(deficit)}</td>
                  <td className="r num">{money(r.contracted)}</td>
                  <td className="r num">{money(r.paid)}</td>
                  <td>{plan ? <textarea className="textarea" rows={1} maxLength={1000} aria-label={`${r.module_name}: ${t("pf.decisionNeeded")}`} value={x.decision} onChange={set(k, "decision")} /> : r.decision_needed}</td>
                  <td>{plan ? <textarea className="textarea" rows={1} maxLength={1000} aria-label={`${r.module_name}: ${t("pf.comment")}`} value={x.comment} onChange={set(k, "comment")} /> : r.comment}</td>
                </tr>
              );
            })}
          </tbody>
          <tfoot><tr>
            <th>{t("pf.total")}</th><td className="r num">{money(sum((v) => v.need))}</td><td className="r num">{money(sum((v) => v.approved))}</td>
            <td className={`r num${sum((v) => v.deficit) > 0 ? " pf-red" : ""}`}>{money(sum((v) => v.deficit))}</td>
            <td className="r num">{money(sum((v) => v.r.contracted))}</td><td className="r num">{money(sum((v) => v.r.paid))}</td><td /><td />
          </tr></tfoot>
        </table>
      </div>
      <p className="hint">{t("pf.budget.hint")}</p>
      {plan && (
        <div style={{ display: "flex", gap: 10, alignItems: "center" }}>
          <button className="btn primary" disabled={!dirty} onClick={save}>{t("pf.save")}</button>
          {msg && <span className="hint" role="status">{msg}</span>}
        </div>
      )}
      {err && <div className="banner" role="alert" style={{ marginTop: 8 }}>{err}</div>}
    </section>
  );
}

function Payments({ contract, canEdit, onChange }: { contract: ContractRow; canEdit: boolean; onChange: () => void }) {
  const { t } = useT();
  const money = useMoney();
  const day = useDay();
  const [rows, setRows] = useState<PaymentRow[]>([]);
  const [f, setF] = useState({ paid_on: new Date().toISOString().slice(0, 10), amount: "", comment: "" });
  const [err, setErr] = useState("");
  const load = useCallback(() => { api.pfPayments(contract.contract_id).then(setRows).catch(() => setRows([])); }, [contract.contract_id]);
  useEffect(load, [load]);
  const changed = () => { load(); onChange(); };
  return (
    <div className="pf-payments">
      {rows.length === 0 && <p className="hint">{t("pf.noPayments")}</p>}
      {rows.map((p) => (
        <div key={p.id} className="member-row">
          <span className="num" style={{ width: 120 }}>{day(p.paid_on)}</span>
          <span className="num" style={{ width: 140 }}>{money(p.amount, 2)}</span>
          <span className="name">{p.comment}</span>
          {canEdit && <button className="btn ghost sm danger" onClick={() => api.pfDeletePayment(p.id).then(changed)}>{t("fin.delete")}</button>}
        </div>
      ))}
      {canEdit && (
        <form className="member-row" onSubmit={(e) => {
          e.preventDefault(); setErr("");
          api.pfAddPayment(contract.contract_id, { ...f, amount: numStr(f.amount) }).then(() => { setF({ ...f, amount: "", comment: "" }); changed(); })
            .catch((x) => setErr(errText(x, t("err.generic"))));
        }}>
          <input className="input" type="date" style={{ width: 160 }} aria-label={t("pf.payDate")} value={f.paid_on} onChange={(e) => setF({ ...f, paid_on: e.target.value })} />
          <input className="input num" style={{ width: 140 }} inputMode="decimal" placeholder={t("fin.amount")} aria-label={t("fin.amount")} value={f.amount} onChange={(e) => setF({ ...f, amount: e.target.value })} />
          <input className="input" placeholder={t("pf.payComment")} aria-label={t("pf.payComment")} value={f.comment} onChange={(e) => setF({ ...f, comment: e.target.value })} />
          <button className="btn" disabled={!numStr(f.amount)}>{t("pf.addPayment")}</button>
        </form>
      )}
      {err && <div className="banner" role="alert">{err}</div>}
    </div>
  );
}

function ContractForm({ card, contract, onClose, onSaved }: { card: PfCard; contract: ContractRow | null; onClose: () => void; onSaved: () => void }) {
  const { t } = useT();
  const [contractors, setContractors] = useState<Contractor[]>([]);
  const [f, setF] = useState({
    module_id: contract?.module_id ?? "", contractor_id: contract?.contractor_id ?? "", number: contract?.number ?? "",
    signed_on: contract?.signed_on ?? "", ends_on: contract?.ends_on ?? "", amount: contract ? String(contract.amount) : "",
    vat_included: contract?.vat_included ?? true, status: contract?.status ?? "draft" as ContractStatus, comment: contract?.comment ?? "",
  });
  const [err, setErr] = useState("");
  useEffect(() => { api.pfContractors("", true).then(setContractors).catch(() => {}); }, []);
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => setF({ ...f, [k]: e.target.value });
  async function save() {
    setErr("");
    const b = { ...f, module_id: f.module_id || null, signed_on: f.signed_on || null, ends_on: f.ends_on || null, amount: numStr(f.amount) || "0" };
    try {
      if (contract) await api.pfPatchContract(contract.contract_id, b);
      else await api.pfAddContract(card.project.key, b);
      onSaved();
    } catch (e) {
      setErr(errText(e, t("err.generic")));
    }
  }
  const modules = card.budget.filter((r) => r.module_id);
  return (
    <Modal title={contract ? t("pf.editContract") : t("pf.newContract")} onClose={onClose} footer={<>
      <button className="btn" onClick={onClose}>{t("issue.cancel")}</button>
      <button className="btn primary" disabled={!f.contractor_id || !f.number.trim()} onClick={save}>{t("pf.save")}</button>
    </>}>
      <div className="row2">
        <label className="field"><span>{t("pf.contractNo")}</span><input className="input" value={f.number} onChange={set("number")} /></label>
        <label className="field"><span>{t("pf.contractStatus")}</span>
          <select className="select" value={f.status} onChange={set("status")}>
            {CONTRACT_STATUSES.map((s) => <option key={s} value={s}>{t(`pf.cstatus.${s}` as TKey)}</option>)}
          </select></label>
      </div>
      <label className="field"><span>{t("pf.contractor")}</span>
        <select className="select" value={f.contractor_id} onChange={set("contractor_id")}>
          <option value="" />
          {contractors.map((c) => <option key={c.id} value={c.id}>{c.name}{c.tax_id ? ` · ${c.tax_id}` : ""}</option>)}
        </select></label>
      <div className="row2">
        <label className="field"><span>{t("pf.module")}</span>
          <select className="select" value={f.module_id} onChange={set("module_id")}>
            <option value="">{card.budget[0]?.module_name}</option>
            {modules.map((m) => <option key={m.module_id} value={m.module_id ?? ""}>{m.module_name}</option>)}
          </select></label>
        <label className="field"><span>{t("fin.amount")}</span><input className="input num" inputMode="decimal" value={f.amount} onChange={set("amount")} /></label>
      </div>
      <div className="row2">
        <label className="field"><span>{t("pf.signedOn")}</span><input className="input" type="date" value={f.signed_on} onChange={set("signed_on")} /></label>
        <label className="field"><span>{t("pf.endsOn")}</span><input className="input" type="date" value={f.ends_on} onChange={set("ends_on")} /></label>
      </div>
      <label className="check"><input type="checkbox" checked={f.vat_included} onChange={(e) => setF({ ...f, vat_included: e.target.checked })} />{t("pf.vat")}</label>
      <label className="field"><span>{t("pf.comment")}</span><textarea className="textarea" rows={2} value={f.comment} onChange={set("comment")} /></label>
      <p className="hint">{t("pf.contractHint")}</p>
      {err && <div className="banner" role="alert">{err}</div>}
    </Modal>
  );
}

function Contracts({ card, onChange }: { card: PfCard; onChange: () => void }) {
  const { t } = useT();
  const money = useMoney();
  const day = useDay();
  const [rows, setRows] = useState<ContractRow[]>([]);
  const [open, setOpen] = useState<string | null>(null);
  const [edit, setEdit] = useState<ContractRow | null | undefined>(undefined);
  const [err, setErr] = useState("");
  const load = useCallback(() => { api.pfContracts(card.project.key).then(setRows).catch(() => setRows([])); }, [card.project.key]);
  useEffect(load, [load, card]);
  const changed = () => { load(); onChange(); };
  const fin = card.can.finance;
  return (
    <section>
      <h3>{t("pf.contracts")} {fin && <button className="btn sm" onClick={() => setEdit(null)}>{t("pf.newContract")}</button>}</h3>
      {rows.length === 0 ? <p className="hint">{t("pf.noContracts")}</p> : (
        <div className="pf-scroll">
          <table className="table">
            <thead><tr>
              <th>{t("pf.contractNo")}</th><th>{t("pf.contractor")}</th><th>{t("pf.module")}</th><th>{t("pf.contractStatus")}</th>
              <th>{t("pf.signedOn")}</th><th className="r">{t("fin.amount")}</th><th className="r">{t("pf.paid")}</th>
              <th className="r">{t("pf.unpaid")}</th><th>{t("pf.lastPay")}</th><th />
            </tr></thead>
            <tbody>{rows.map((c) => (
              <Fragment key={c.contract_id}>
                <tr className={c.is_contracted ? "" : "pf-muted"}>
                  <td className="num">{c.number}</td><td>{c.contractor_name}</td><td>{c.module_name}</td>
                  <td><span className={`badge pf-c-${c.status}`}>{t(`pf.cstatus.${c.status}` as TKey)}</span></td>
                  <td className="num">{day(c.signed_on)}</td><td className="r num">{money(c.amount, 2)}{c.vat_included ? "" : <span className="tag">{t("pf.noVat")}</span>}</td>
                  <td className="r num">{money(c.paid_amount, 2)}</td>
                  <td className={`r num${c.overpaid ? " pf-red" : ""}`} title={c.overpaid ? t("pf.overpaid") : undefined}>{money(c.unpaid_amount, 2)}{c.overpaid && " ⚠"}</td>
                  <td className="num">{day(c.last_pay_date)}</td>
                  <td style={{ whiteSpace: "nowrap" }}>
                    <button className="btn ghost sm" aria-expanded={open === c.contract_id} onClick={() => setOpen(open === c.contract_id ? null : c.contract_id)}>{t("pf.payments")}</button>
                    {fin && <button className="btn ghost sm" onClick={() => setEdit(c)}>{t("pf.edit")}</button>}
                    {fin && <button className="btn ghost sm danger" onClick={() => { setErr(""); api.pfDeleteContract(c.contract_id).then(changed).catch((e) => setErr(errText(e, t("err.generic")))); }}>{t("fin.delete")}</button>}
                  </td>
                </tr>
                {open === c.contract_id && <tr><td colSpan={10}><Payments contract={c} canEdit={fin} onChange={changed} /></td></tr>}
              </Fragment>
            ))}</tbody>
          </table>
        </div>
      )}
      {err && <div className="banner" role="alert">{err}</div>}
      {edit !== undefined && <ContractForm card={card} contract={edit} onClose={() => setEdit(undefined)} onSaved={() => { setEdit(undefined); changed(); }} />}
    </section>
  );
}

function StageEdit({ card, stage, onClose, onSaved }: { card: PfCard; stage: StageRow; onClose: () => void; onSaved: () => void }) {
  const { t } = useT();
  const [f, setF] = useState({
    start: stage.cycle_start ?? "", end: stage.cycle_end ?? "", plan: stage.plan_manual ?? "", fact: stage.fact_manual ?? "",
    skipped: stage.is_skipped, note: stage.note,
  });
  const [err, setErr] = useState("");
  async function save() {
    setErr("");
    try {
      if ((f.start || null) !== stage.cycle_start || (f.end || null) !== stage.cycle_end) {
        await api.pfStageCycle(card.project.key, stage.stage_def_id, { start_date: f.start || null, end_date: f.end || null });
      }
      await api.pfOverride(card.project.key, stage.stage_def_id, { plan_date: f.plan || null, fact_date: f.fact || null, skipped: f.skipped, note: f.note });
      onSaved();
    } catch (e) {
      setErr(errText(e, t("err.generic")));
    }
  }
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => setF({ ...f, [k]: e.target.value });
  return (
    <Modal title={`${stage.stage_no}. ${stage.stage_name}`} onClose={onClose} footer={<>
      <button className="btn" onClick={onClose}>{t("issue.cancel")}</button>
      <button className="btn primary" onClick={save}>{t("pf.save")}</button>
    </>}>
      <p className="hint" style={{ margin: 0 }}>{t("pf.stage.cycleHint")}</p>
      <div className="row2">
        <label className="field"><span>{t("pf.stage.start")}</span><input className="input" type="date" value={f.start} onChange={set("start")} /></label>
        <label className="field"><span>{t("pf.stage.end")}</span><input className="input" type="date" value={f.end} onChange={set("end")} /></label>
      </div>
      <p className="hint" style={{ margin: 0 }}>{t("pf.stage.manualHint")}</p>
      <div className="row2">
        <label className="field"><span>{t("pf.stage.planManual")}</span><input className="input" type="date" value={f.plan} onChange={set("plan")} /></label>
        <label className="field"><span>{t("pf.stage.factManual")}</span><input className="input" type="date" value={f.fact} onChange={set("fact")} /></label>
      </div>
      <label className="check"><input type="checkbox" checked={f.skipped} onChange={(e) => setF({ ...f, skipped: e.target.checked })} />{t("pf.stage.skip")}</label>
      <label className="field"><span>{t("pf.stage.note")}</span><textarea className="textarea" rows={2} value={f.note} onChange={set("note")} /></label>
      {err && <div className="banner" role="alert">{err}</div>}
    </Modal>
  );
}

export function stageState(s: StageRow, currentNo: number | null): "done" | "skipped" | "current" | "ahead" {
  if (s.is_skipped) return "skipped";
  if (s.is_done) return "done";
  return s.stage_no === currentNo ? "current" : "ahead";
}

function Stages({ card, templates, onChange }: { card: PfCard; templates: StageTemplate[]; onChange: () => void }) {
  const { t } = useT();
  const day = useDay();
  const [edit, setEdit] = useState<StageRow | null>(null);
  const [labels, setLabels] = useState(card.stage_config.labels.join(", "));
  const [err, setErr] = useState("");
  const sum = card.summary;
  const cfg = card.stage_config;
  const admin = card.can.admin;
  const conf = (b: Parameters<typeof api.pfStageConfig>[1]) => api.pfStageConfig(card.project.key, b).then(onChange).catch((e) => setErr(errText(e, t("err.generic"))));
  const tplName = templates.find((x) => x.id === cfg.template_id)?.name ?? "—";
  return (
    <section>
      <h3>{t("pf.stages")} {sum && <HealthBadge health={sum.health} />}</h3>
      {admin ? (
        <div className="fin-form">
          <label className="field"><span>{t("pf.stageControl")}</span>
            <select className="select" value={cfg.manual ? String(cfg.stage_control) : ""}
                    onChange={(e) => conf({ stage_control: e.target.value === "" ? null : e.target.value === "true" })}>
              <option value="">{t("pf.auto", { v: cfg.stage_control ? t("pf.on") : t("pf.off") })}</option>
              <option value="true">{t("pf.on")}</option><option value="false">{t("pf.off")}</option>
            </select></label>
          <label className="field"><span>{t("pf.template")}</span>
            <select className="select" value={cfg.template_manual ? cfg.template_id ?? "" : ""} onChange={(e) => conf({ template_id: e.target.value || null })}>
              <option value="">{t("pf.auto", { v: cfg.template_manual ? "…" : tplName })}</option>
              {templates.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
            </select></label>
          <label className="field wide"><span>{t("pf.labels")}</span>
            <input className="input" value={labels} placeholder="stages, hr" onChange={(e) => setLabels(e.target.value)}
                   onBlur={() => labels !== cfg.labels.join(", ") && conf({ labels: labels.split(",").map((x) => x.trim()).filter(Boolean) })} /></label>
        </div>
      ) : (
        <p className="hint">{cfg.stage_control ? t("pf.stage.onTemplate", { t: tplName }) : t("pf.stage.off")}
          {cfg.labels.length > 0 && <> · {t("pf.labels")}: {cfg.labels.join(", ")}</>}</p>
      )}
      {err && <div className="banner" role="alert">{err}</div>}
      {sum && (
        <div className="stats">
          <Stat value={`${sum.stages_done} / ${sum.stages_total}`} label={t("pf.stage.done")} sub={sum.current_stage ? t("pf.stage.current", { s: sum.current_stage }) : undefined} />
          <Stat value={day(sum.plan_end)} label={t("pf.planEnd")} sub={sum.baseline_end ? t("pf.baselineSub", { d: day(sum.baseline_end), n: sum.baseline_shift ?? 0 }) : undefined} />
          <Stat value={day(sum.forecast_end)} label={t("pf.forecastEnd")} sub={sum.slip_days > 0 ? t("pf.slip", { n: sum.slip_days }) : t("pf.noSlip")} />
          <Stat value={sum.spi === null ? "—" : String(sum.spi)} label="SPI" sub={sum.readiness === null ? undefined : t("pf.readiness", { p: Math.round(sum.readiness * 100) })} />
        </div>
      )}
      {cfg.stage_control && (
        <div className="pf-scroll">
          <table className="table">
            <thead><tr>
              <th>№</th><th>{t("pf.stage")}</th><th>{t("pf.stage.cycle")}</th><th>{t("pf.stage.plan")}</th><th>{t("pf.stage.fact")}</th>
              <th className="r">{t("pf.stage.delay")}</th><th>{t("pf.stage.note")}</th>{card.can.plan && <th />}
            </tr></thead>
            <tbody>{card.stages.map((s) => {
              const st = stageState(s, sum?.current_stage_no ?? null);
              return (
                <tr key={s.stage_def_id} className={`pf-stage ${st}`}>
                  <td className="num">{s.stage_no}</td>
                  <td>{s.stage_name}{s.rule && <span className="tag" title={t(`pf.rule.${s.rule}.hint` as TKey)}>{t(`pf.rule.${s.rule}` as TKey)}</span>}</td>
                  <td className="num">{s.cycle_start || s.cycle_end ? `${day(s.cycle_start)} – ${day(s.cycle_end)}` : <span className="hint">{t("pf.stage.noDates")}</span>}
                    {s.issues_total > 0 && <span className="hint"> · {t("pf.stage.issues", { d: s.issues_total - s.issues_open, n: s.issues_total })}</span>}</td>
                  <td className="num">{day(s.plan_date)}{s.plan_manual && <span className="tag">{t("pf.src.manual")}</span>}</td>
                  <td className="num">{st === "skipped" ? t("pf.stage.skipped") : day(s.fact_date)}{s.fact_source && <span className="tag">{t(`pf.src.${s.fact_source}` as TKey)}</span>}</td>
                  <td className={`r num${(s.delay_days ?? 0) > 0 ? " pf-red" : ""}`}>{s.delay_days ?? "—"}</td>
                  <td>{s.note}</td>
                  {card.can.plan && <td><button className="btn ghost sm" onClick={() => setEdit(s)}>{t("pf.edit")}</button></td>}
                </tr>
              );
            })}</tbody>
          </table>
        </div>
      )}
      {edit && <StageEdit card={card} stage={edit} onClose={() => setEdit(null)} onSaved={() => { setEdit(null); onChange(); }} />}
    </section>
  );
}

function Decision({ card, dicts, onChange }: { card: PfCard; dicts: PfDict[]; onChange: () => void }) {
  const { t } = useT();
  const day = useDay();
  const d = card.decision;
  const [f, setF] = useState({ blocker: d.blocker, problem: d.problem, decision_needed: d.decision_needed, start_date: d.start_date ?? "",
    direction_id: d.direction_id ?? "", customer_id: d.customer_id ?? "" });
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  const edit = card.can.plan;
  const sum = card.summary;
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => setF({ ...f, [k]: e.target.value });
  const run = (p: Promise<unknown>) => { setErr(""); setMsg(""); p.then(() => { setMsg(t("fin.saved")); onChange(); }).catch((e) => setErr(errText(e, t("err.generic")))); };
  const opts = (kind: string) => dicts.filter((x) => x.kind === kind && (x.is_active || x.id === f.direction_id || x.id === f.customer_id));
  return (
    <section>
      <h3>{t("pf.decision")} {sum && <RagDot rag={sum.rag} />}</h3>
      <p className="hint" style={{ marginTop: -6 }}>{t("pf.ragHint")}</p>
      <div className="fin-form">
        <label className="field"><span>{t("pf.blocker")}</span>
          <select className="select" disabled={!edit} value={f.blocker} onChange={set("blocker")}>
            {(["none", "medium", "high"] as const).map((b) => <option key={b} value={b}>{t(`pf.blocker.${b}` as TKey)}</option>)}
          </select></label>
        <label className="field"><span>{t("pf.direction")}</span>
          <select className="select" disabled={!edit} value={f.direction_id} onChange={set("direction_id")}>
            <option value="" />{opts("direction").map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
          </select></label>
        <label className="field"><span>{t("pf.customer")}</span>
          <select className="select" disabled={!edit} value={f.customer_id} onChange={set("customer_id")}>
            <option value="" />{opts("customer").map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
          </select></label>
        <label className="field"><span>{t("pf.startDate")}</span><input className="input" type="date" disabled={!edit} value={f.start_date} onChange={set("start_date")} /></label>
        <label className="field wide"><span>{t("pf.problem")}</span><textarea className="textarea" rows={2} disabled={!edit} value={f.problem} onChange={set("problem")} /></label>
        <label className="field wide"><span>{t("pf.mgmtDecision")}</span><textarea className="textarea" rows={2} disabled={!edit} value={f.decision_needed} onChange={set("decision_needed")} /></label>
      </div>
      <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
        {edit && <button className="btn primary" onClick={() => run(api.pfDecision(card.project.key, {
          ...f, start_date: f.start_date || null, direction_id: f.direction_id || null, customer_id: f.customer_id || null }))}>{t("pf.save")}</button>}
        <span className="hint">{d.baseline_end ? t("pf.baselineFixed", { d: day(d.baseline_end) }) : t("pf.noBaseline")}</span>
        {edit && !d.baseline_end && <button className="btn" disabled={!sum?.plan_end} onClick={() => run(api.pfBaseline(card.project.key))}>{t("pf.fixBaseline")}</button>}
        {card.can.admin && d.baseline_end && <button className="btn ghost sm danger" onClick={() => run(api.pfResetBaseline(card.project.key))}>{t("pf.resetBaseline")}</button>}
        {msg && <span className="hint" role="status">{msg}</span>}
      </div>
      {err && <div className="banner" role="alert" style={{ marginTop: 8 }}>{err}</div>}
    </section>
  );
}

function Deputies({ card, onChange }: { card: PfCard; onChange: () => void }) {
  const { t } = useT();
  return (
    <section>
      <h3>{t("pf.team")}</h3>
      <div className="member-row"><div className="name">{card.project.lead?.display_name ?? "—"}</div><span className="hint">{t("pf.pm")}</span></div>
      {card.deputies.map((u) => (
        <div className="member-row" key={u.id}>
          <div className="name">{u.display_name}</div><span className="hint">{t("pf.deputy")}</span>
          {card.can_deputies && <button className="btn ghost sm danger" onClick={() => api.pfRemoveDeputy(card.project.key, u.id).then(onChange)}>{t("fin.delete")}</button>}
        </div>
      ))}
      {card.can_deputies && <UserSearch exclude={[card.project.lead?.id ?? "", ...card.deputies.map((u) => u.id)]}
                                        onPick={(u) => api.pfAddDeputy(card.project.key, u.id).then(onChange)} />}
    </section>
  );
}

export default function ProjectPortfolio({ projectKey }: { projectKey: string }) {
  const { t } = useT();
  const day = useDay();
  const [card, setCard] = useState<PfCard | null>(null);
  const [missing, setMissing] = useState(false);
  const [templates, setTemplates] = useState<StageTemplate[]>([]);
  const [dicts, setDicts] = useState<PfDict[]>([]);
  const [log, setLog] = useState<AuditRow[]>([]);
  const [err, setErr] = useState("");
  const load = useCallback(() => {
    api.pfCard(projectKey).then((c) => { setCard(c); setMissing(false); }).catch(() => setMissing(true));
    api.pfAudit({ project: projectKey }).then((r) => setLog(r.slice(0, 30))).catch(() => setLog([]));
  }, [projectKey]);
  useEffect(load, [load]);
  useEffect(() => {
    api.pfTemplates().then(setTemplates).catch(() => {});
    api.pfDicts().then(setDicts).catch(() => {});
  }, []);
  if (missing) return <div className="empty"><h2>{t("pf.noAccess")}</h2><p>{t("pf.noAccess.sub")}</p></div>;
  if (!card) return null;
  const n = card.control;
  return (
    <div className="page pf-page">
      <h2 style={{ marginBottom: 8 }}>{card.project.name}</h2>
      <div className="toolbar">
        <ControlBadge on={n.on_control} />
        {card.summary && <RagDot rag={card.summary.rag} />}
        {card.summary && <HealthBadge health={card.summary.health} />}
        <span className="hint">{n.on_control && n.set_by ? t("pf.controlBy", { u: n.set_by.display_name, d: day(n.set_at) }) : ""}</span>
        <span className="spacer" />
        {card.request && <Link className="btn ghost sm" to={`/portfolio/requests?id=${card.request.id}`}>{t("pf.fromRequest", { r: card.request.title })}</Link>}
        {card.can.finance && (
          <button className="btn sm" onClick={() => { setErr(""); api.pfControl(card.project.key, !n.on_control).then(load).catch((e) => setErr(errText(e, t("err.generic")))); }}>
            {n.on_control ? t("pf.controlOff") : t("pf.controlOn")}
          </button>
        )}
      </div>
      {err && <div className="banner" role="alert">{err}</div>}
      <Tiles card={card} />
      <div className="settings-grid">
        <Funding key={`f${card.fin.fin_note}`} card={card} onChange={load} />
        <Budget card={card} onChange={load} />
        <Contracts card={card} onChange={load} />
        <Stages key={`s${card.stage_config.labels.join()}`} card={card} templates={templates} onChange={load} />
        <Decision key={JSON.stringify(card.decision)} card={card} dicts={dicts} onChange={load} />
        <Deputies card={card} onChange={load} />
        <section>
          <h3>{t("pf.journal")} <Link className="btn ghost sm" to={`/portfolio/journal?project=${card.project.key}`}>{t("pf.journal.all")}</Link></h3>
          <AuditList rows={log} showProject={false} />
        </section>
      </div>
    </div>
  );
}
