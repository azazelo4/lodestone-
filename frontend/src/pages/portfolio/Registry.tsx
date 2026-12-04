import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, Contractor, PfDict, ProjectRequest, RequestStatus, UserBrief } from "../../api";
import { Modal } from "../../components/bits";
import { UserSearch } from "../../components/ProjectSettings";
import { TKey, useT } from "../../i18n";
import { errText, numStr, useDay, useMoney, usePf } from "./common";

// ---------- project requests
function RequestForm({ req, dicts, onClose, onSaved }: { req: ProjectRequest | null; dicts: PfDict[]; onClose: () => void; onSaved: () => void }) {
  const { t } = useT();
  const [f, setF] = useState({
    title: req?.title ?? "", direction_id: req?.direction_id ?? "", customer_id: req?.customer_id ?? "",
    labels: req?.labels.join(", ") ?? "", justification: req?.justification ?? "",
    need_estimate: req?.need_estimate != null ? String(req.need_estimate) : "",
  });
  const [pm, setPm] = useState<UserBrief | null>(req?.pm ?? null);
  const [err, setErr] = useState("");
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => setF({ ...f, [k]: e.target.value });
  async function save() {
    setErr("");
    const b = { title: f.title.trim(), pm_id: pm?.id ?? null, direction_id: f.direction_id || null, customer_id: f.customer_id || null,
      labels: f.labels.split(",").map((x) => x.trim()).filter(Boolean), justification: f.justification,
      need_estimate: numStr(f.need_estimate) || null };
    try {
      if (req) await api.pfPatchRequest(req.id, b);
      else await api.pfAddRequest(b);
      onSaved();
    } catch (e) {
      setErr(errText(e, t("err.generic")));
    }
  }
  const opts = (kind: string) => dicts.filter((x) => x.kind === kind && x.is_active);
  return (
    <Modal title={req ? req.title : t("pf.req.new")} onClose={onClose} footer={<>
      <button className="btn" onClick={onClose}>{t("issue.cancel")}</button>
      <button className="btn primary" disabled={!f.title.trim()} onClick={save}>{t("pf.save")}</button>
    </>}>
      <div className="modal-scroll" style={{ display: "grid", gap: 12 }}>
        <label className="field"><span>{t("pf.req.title")}</span><input className="input" value={f.title} onChange={set("title")} /></label>
        <div className="field"><span>{t("pf.pm")}</span>
          {pm ? <div className="member-row"><div className="name">{pm.display_name}</div><button className="btn ghost sm" onClick={() => setPm(null)}>{t("fin.delete")}</button></div>
            : <UserSearch exclude={[]} onPick={setPm} />}</div>
        <div className="row2">
          <label className="field"><span>{t("pf.direction")}</span>
            <select className="select" value={f.direction_id} onChange={set("direction_id")}><option value="" />{opts("direction").map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</select></label>
          <label className="field"><span>{t("pf.customer")}</span>
            <select className="select" value={f.customer_id} onChange={set("customer_id")}><option value="" />{opts("customer").map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</select></label>
        </div>
        <div className="row2">
          <label className="field"><span>{t("pf.labels")}</span><input className="input" value={f.labels} placeholder="stages, it" onChange={set("labels")} /></label>
          <label className="field"><span>{t("pf.req.need")}</span><input className="input num" inputMode="decimal" value={f.need_estimate} onChange={set("need_estimate")} /></label>
        </div>
        <label className="field"><span>{t("pf.req.justification")}</span><textarea className="textarea" rows={4} value={f.justification} onChange={set("justification")} /></label>
        <p className="hint" style={{ margin: 0 }}>{t("pf.req.labelsHint")}</p>
        {err && <div className="banner" role="alert">{err}</div>}
      </div>
    </Modal>
  );
}

function CreateProject({ req, onClose, onDone }: { req: ProjectRequest; onClose: () => void; onDone: () => void }) {
  const { t } = useT();
  const [key, setKey] = useState("");
  const [name, setName] = useState(req.title);
  const [err, setErr] = useState("");
  return (
    <Modal title={t("pf.req.createProject")} onClose={onClose} footer={<>
      <button className="btn" onClick={onClose}>{t("issue.cancel")}</button>
      <button className="btn primary" disabled={key.trim().length < 2} onClick={() => api.pfRequestProject(req.id, { key: key.trim().toUpperCase(), name, is_private: true })
        .then(onDone).catch((e) => setErr(errText(e, t("err.generic"))))}>{t("pf.req.create")}</button>
    </>}>
      <label className="field"><span>{t("pf.req.key")}</span><input className="input mono" value={key} maxLength={10} onChange={(e) => setKey(e.target.value.toUpperCase())} /></label>
      <label className="field"><span>{t("pf.req.projectName")}</span><input className="input" value={name} onChange={(e) => setName(e.target.value)} /></label>
      <p className="hint" style={{ margin: 0 }}>{t("pf.req.createHint")}</p>
      {err && <div className="banner" role="alert">{err}</div>}
    </Modal>
  );
}

export function Requests() {
  const { t } = useT();
  const { me } = usePf();
  const money = useMoney();
  const day = useDay();
  const [params, setParams] = useSearchParams();
  const [rows, setRows] = useState<ProjectRequest[]>([]);
  const [dicts, setDicts] = useState<PfDict[]>([]);
  const [edit, setEdit] = useState<ProjectRequest | null | undefined>(undefined);
  const [creating, setCreating] = useState<ProjectRequest | null>(null);
  const [err, setErr] = useState("");
  const load = useCallback(() => { api.pfRequests().then(setRows).catch(() => setRows([])); }, []);
  useEffect(load, [load]);
  useEffect(() => { api.pfDicts().then(setDicts).catch(() => {}); }, []);
  const focus = params.get("id");
  const fin = !!me?.can.finance;
  const move = (r: ProjectRequest, s: RequestStatus) => { setErr(""); api.pfRequestStatus(r.id, s).then(load).catch((e) => setErr(errText(e, t("err.generic")))); };
  return (
    <div className="content">
      <div className="toolbar">
        {me?.can_request && <button className="btn primary" onClick={() => setEdit(null)}>{t("pf.req.new")}</button>}
        <span className="hint">{t("pf.req.flow")}</span>
      </div>
      {err && <div className="banner" role="alert">{err}</div>}
      {rows.length === 0 ? <p className="hint">{t("pf.req.empty")}</p> : (
        <div className="pf-scroll">
          <table className="table">
            <thead><tr>
              <th>{t("pf.req.title")}</th><th>{t("pf.req.status")}</th><th>{t("pf.pm")}</th><th>{t("pf.direction")}</th><th>{t("pf.customer")}</th>
              <th>{t("pf.labels")}</th><th className="r">{t("pf.req.need")}</th><th>{t("pf.req.created")}</th><th />
            </tr></thead>
            <tbody>{rows.map((r) => (
              <tr key={r.id} className={focus === r.id ? "pf-focus" : ""} onClick={() => setParams({ id: r.id })}>
                <th title={r.justification}>{r.title}{r.project && <> · <Link to={`/portfolio/p/${r.project.key}`} className="pkey">{r.project.key}</Link></>}</th>
                <td><span className={`badge pf-r-${r.status}`}>{t(`pf.rstatus.${r.status}` as TKey)}</span></td>
                <td>{r.pm?.display_name ?? "—"}</td><td>{r.direction ?? "—"}</td><td>{r.customer ?? "—"}</td>
                <td>{r.labels.map((l) => <span key={l} className="tag">{l}</span>)}</td>
                <td className="r num">{money(r.need_estimate)}</td><td className="num">{day(r.created_at)}</td>
                <td style={{ whiteSpace: "nowrap" }}>
                  {(r.status === "draft" || fin) && !r.project && <button className="btn ghost sm" onClick={() => setEdit(r)}>{t("pf.edit")}</button>}
                  {r.status === "draft" && <button className="btn ghost sm" onClick={() => move(r, "review")}>{t("pf.req.submit")}</button>}
                  {r.status === "review" && fin && <button className="btn ghost sm" onClick={() => move(r, "approved")}>{t("pf.req.approve")}</button>}
                  {r.status === "review" && fin && <button className="btn ghost sm danger" onClick={() => move(r, "rejected")}>{t("pf.req.reject")}</button>}
                  {(r.status === "review" || r.status === "rejected") && <button className="btn ghost sm" onClick={() => move(r, "draft")}>{t("pf.req.toDraft")}</button>}
                  {r.status === "approved" && !r.project && fin && <button className="btn sm primary" onClick={() => setCreating(r)}>{t("pf.req.createProject")}</button>}
                </td>
              </tr>
            ))}</tbody>
          </table>
        </div>
      )}
      {edit !== undefined && <RequestForm req={edit} dicts={dicts} onClose={() => setEdit(undefined)} onSaved={() => { setEdit(undefined); load(); }} />}
      {creating && <CreateProject req={creating} onClose={() => setCreating(null)} onDone={() => { setCreating(null); load(); }} />}
    </div>
  );
}

// ---------- contractors
function ContractorForm({ c, onClose, onSaved }: { c: Contractor | null; onClose: () => void; onSaved: () => void }) {
  const { t } = useT();
  const { me } = usePf();
  const [f, setF] = useState({ name: c?.name ?? "", tax_id: c?.tax_id ?? "", external_id: c?.external_id ?? "", contact: c?.contact ?? "", note: c?.note ?? "", is_active: c?.is_active ?? true });
  const [err, setErr] = useState("");
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => setF({ ...f, [k]: e.target.value });
  const save = () => (c ? api.pfPatchContractor(c.id, f) : api.pfAddContractor(f)).then(onSaved).catch((e) => setErr(errText(e, t("err.generic"))));
  return (
    <Modal title={c ? c.name : t("pf.ctr.new")} onClose={onClose} footer={<>
      <button className="btn" onClick={onClose}>{t("issue.cancel")}</button>
      <button className="btn primary" disabled={!f.name.trim()} onClick={save}>{t("pf.save")}</button>
    </>}>
      <label className="field"><span>{t("pf.ctr.name")}</span><input className="input" value={f.name} onChange={set("name")} /></label>
      <div className="row2">
        <label className="field"><span>{me?.settings.tax_id_label ?? "Tax ID"}</span><input className="input mono" value={f.tax_id} onChange={set("tax_id")} /></label>
        <label className="field"><span>{t("pf.ctr.external")}</span><input className="input mono" value={f.external_id} onChange={set("external_id")} /></label>
      </div>
      <label className="field"><span>{t("pf.ctr.contact")}</span><input className="input" value={f.contact} onChange={set("contact")} /></label>
      <label className="field"><span>{t("pf.ctr.note")}</span><textarea className="textarea" rows={2} value={f.note} onChange={set("note")} /></label>
      <label className="check"><input type="checkbox" checked={f.is_active} onChange={(e) => setF({ ...f, is_active: e.target.checked })} />{t("pf.ctr.active")}</label>
      {err && <div className="banner" role="alert">{err}</div>}
    </Modal>
  );
}

export function Contractors() {
  const { t } = useT();
  const { me } = usePf();
  const [q, setQ] = useState("");
  const [rows, setRows] = useState<Contractor[]>([]);
  const [edit, setEdit] = useState<Contractor | null | undefined>(undefined);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const file = useRef<HTMLInputElement>(null);
  const seq = useRef(0); // only the latest request may set the rows
  const load = useCallback(() => {
    const n = ++seq.current;
    api.pfContractors(q).then((r) => { if (n === seq.current) setRows(r); }).catch(() => { if (n === seq.current) setRows([]); });
  }, [q]);
  useEffect(() => { const id = setTimeout(load, q ? 200 : 0); return () => clearTimeout(id); }, [load, q]);
  const fin = !!me?.can.finance;
  async function upload(f: File) {
    setErr(""); setMsg("");
    try {
      const r = await api.pfImportContractors(f);
      setMsg(t("pf.ctr.imported", { c: r.created, u: r.updated, s: r.unchanged }));
      if (r.errors.length) setErr(r.errors.join("\n"));
      load();
    } catch (e) {
      setErr(errText(e, t("err.generic")));
    }
  }
  return (
    <div className="content">
      <div className="toolbar">
        <input className="input" style={{ width: 260 }} type="search" placeholder={t("pf.ctr.search")} value={q} onChange={(e) => setQ(e.target.value)} />
        {fin && <button className="btn primary" onClick={() => setEdit(null)}>{t("pf.ctr.new")}</button>}
        {fin && <button className="btn" onClick={() => file.current?.click()}>{t("pf.ctr.import")}</button>}
        {fin && <input ref={file} type="file" hidden accept=".xlsx,.csv" onChange={(e) => { const f = e.target.files?.[0]; if (f) upload(f); e.target.value = ""; }} />}
        <a className="btn ghost sm" href="/api/portfolio/contractors/template?format=xlsx">{t("pf.ctr.template")} .xlsx</a>
        <a className="btn ghost sm" href="/api/portfolio/contractors/template?format=csv">.csv</a>
      </div>
      <p className="hint">{t("pf.ctr.importHint")}</p>
      {msg && <div className="banner info" role="status">{msg}</div>}
      {err && <div className="banner" role="alert" style={{ whiteSpace: "pre-line" }}>{err}</div>}
      <div className="pf-scroll">
        <table className="table">
          <thead><tr><th>{t("pf.ctr.name")}</th><th>{me?.settings.tax_id_label ?? "Tax ID"}</th><th>{t("pf.ctr.external")}</th><th>{t("pf.ctr.contact")}</th>
            <th className="r">{t("pf.contracts")}</th><th>{t("pf.ctr.source")}</th>{fin && <th />}</tr></thead>
          <tbody>{rows.map((c) => (
            <tr key={c.id} className={c.is_active ? "" : "pf-muted"}>
              <th>{c.name}{!c.is_active && <span className="tag">{t("pf.ctr.inactive")}</span>}</th>
              <td className="mono">{c.tax_id ?? ""}</td><td className="mono">{c.external_id ?? ""}</td><td>{c.contact}</td>
              <td className="r num">{c.contracts}</td><td>{t(`pf.ctr.src.${c.source}` as TKey)}</td>
              {fin && <td style={{ whiteSpace: "nowrap" }}>
                <button className="btn ghost sm" onClick={() => setEdit(c)}>{t("pf.edit")}</button>
                {c.contracts === 0 && <button className="btn ghost sm danger" onClick={() => api.pfDeleteContractor(c.id).then(load).catch((e) => setErr(errText(e, t("err.generic"))))}>{t("fin.delete")}</button>}
              </td>}
            </tr>
          ))}</tbody>
        </table>
      </div>
      {rows.length === 0 && <p className="hint">{t("pf.ctr.empty")}</p>}
      {edit !== undefined && <ContractorForm c={edit} onClose={() => setEdit(undefined)} onSaved={() => { setEdit(undefined); load(); }} />}
    </div>
  );
}
