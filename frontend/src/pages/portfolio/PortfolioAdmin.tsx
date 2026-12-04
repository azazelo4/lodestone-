import { useCallback, useEffect, useState } from "react";
import { api, PfAccess, PfDict, PfSettings, StageDefRow, StageTemplate } from "../../api";
import { Modal } from "../../components/bits";
import { UserSearch } from "../../components/ProjectSettings";
import { TKey, useT } from "../../i18n";
import { errText, usePf } from "./common";

const RULES = ["", "need", "approved", "contract"] as const;

function TemplateForm({ tpl, onClose, onSaved }: { tpl: StageTemplate | null; onClose: () => void; onSaved: () => void }) {
  const { t } = useT();
  const [f, setF] = useState({ name: tpl?.name ?? "", label: tpl?.label ?? "", is_default: tpl?.is_default ?? false, is_active: tpl?.is_active ?? true, position: tpl?.position ?? 0 });
  const [stages, setStages] = useState<StageDefRow[]>(tpl?.stages.map((s) => ({ ...s })) ?? [{ name: "", rule: null, weight: null, is_active: true }]);
  const [err, setErr] = useState("");
  const upd = (i: number, p: Partial<StageDefRow>) => setStages(stages.map((s, j) => (j === i ? { ...s, ...p } : s)));
  const swap = (i: number, j: number) => { if (j < 0 || j >= stages.length) return; const n = [...stages]; [n[i], n[j]] = [n[j], n[i]]; setStages(n); };
  async function save() {
    setErr("");
    const b = { ...f, label: f.label.trim() || null, stages: stages.filter((s) => s.name.trim()) };
    try {
      if (tpl) await api.pfSaveTemplate(tpl.id, b);
      else await api.pfAddTemplate(b);
      onSaved();
    } catch (e) {
      setErr(errText(e, t("err.generic")));
    }
  }
  return (
    <Modal title={tpl ? tpl.name : t("pf.tpl.new")} onClose={onClose} footer={<>
      <button className="btn" onClick={onClose}>{t("issue.cancel")}</button>
      <button className="btn primary" disabled={!f.name.trim()} onClick={save}>{t("pf.save")}</button>
    </>}>
      <div className="modal-scroll" style={{ display: "grid", gap: 12 }}>
        <div className="row2">
          <label className="field"><span>{t("pf.tpl.name")}</span><input className="input" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
          <label className="field"><span>{t("pf.tpl.label")}</span><input className="input" value={f.label} placeholder="hr" onChange={(e) => setF({ ...f, label: e.target.value })} /></label>
        </div>
        <div style={{ display: "flex", gap: 16 }}>
          <label className="check"><input type="checkbox" checked={f.is_default} onChange={(e) => setF({ ...f, is_default: e.target.checked })} />{t("pf.tpl.default")}</label>
          <label className="check"><input type="checkbox" checked={f.is_active} onChange={(e) => setF({ ...f, is_active: e.target.checked })} />{t("pf.tpl.active")}</label>
        </div>
        <div className="field"><span>{t("pf.stages")}</span>
          {stages.map((s, i) => (
            <div key={s.id ?? `new${i}`} className="pf-stage-edit">
              <span className="num hint">{i + 1}.</span>
              <input className="input" aria-label={t("pf.stage")} value={s.name} onChange={(e) => upd(i, { name: e.target.value })} />
              <select className="select" aria-label={t("pf.tpl.rule")} value={s.rule ?? ""} onChange={(e) => upd(i, { rule: (e.target.value || null) as StageDefRow["rule"] })}>
                {RULES.map((r) => <option key={r} value={r}>{r ? t(`pf.rule.${r}` as TKey) : t("pf.tpl.noRule")}</option>)}
              </select>
              <input className="input num" style={{ width: 70 }} inputMode="decimal" aria-label={t("pf.tpl.weight")} placeholder={t("pf.tpl.weight")}
                     value={s.weight ?? ""} onChange={(e) => upd(i, { weight: e.target.value ? Number(e.target.value.replace(",", ".")) : null })} />
              <label className="check" title={t("pf.tpl.stageActive")}><input type="checkbox" checked={s.is_active} onChange={(e) => upd(i, { is_active: e.target.checked })} /></label>
              <button className="btn ghost sm" aria-label={t("pf.tpl.up")} onClick={() => swap(i, i - 1)}>↑</button>
              <button className="btn ghost sm" aria-label={t("pf.tpl.down")} onClick={() => swap(i, i + 1)}>↓</button>
              <button className="btn ghost sm danger" aria-label={t("fin.delete")} onClick={() => setStages(stages.filter((_, j) => j !== i))}>×</button>
            </div>
          ))}
          <button className="btn sm" style={{ justifySelf: "start" }} onClick={() => setStages([...stages, { name: "", rule: null, weight: null, is_active: true }])}>{t("pf.tpl.addStage")}</button>
        </div>
        <p className="hint" style={{ margin: 0 }}>{t("pf.tpl.hint")}</p>
        {err && <div className="banner" role="alert">{err}</div>}
      </div>
    </Modal>
  );
}

export function Templates() {
  const { t } = useT();
  const { me } = usePf();
  const [rows, setRows] = useState<StageTemplate[]>([]);
  const [edit, setEdit] = useState<StageTemplate | null | undefined>(undefined);
  const [tplAll, setTplAll] = useState("");
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const load = useCallback(() => { api.pfTemplates().then(setRows).catch(() => setRows([])); }, []);
  useEffect(load, [load]);
  const admin = !!me?.can.admin;
  return (
    <div className="content">
      {admin && (
        <div className="toolbar">
          <button className="btn primary" onClick={() => setEdit(null)}>{t("pf.tpl.new")}</button>
          <span className="spacer" />
          <select className="select sm" style={{ width: 240 }} aria-label={t("pf.template")} value={tplAll} onChange={(e) => setTplAll(e.target.value)}>
            <option value="">{t("pf.tpl.byRule")}</option>
            {rows.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
          </select>
          <button className="btn" onClick={() => { setErr(""); api.pfEnableAll(tplAll || null).then((r) => { setMsg(r.enabled.length ? t("pf.tpl.enabled", { p: r.enabled.join(", ") }) : t("pf.tpl.enabledNone")); load(); })
            .catch((e) => setErr(errText(e, t("err.generic")))); }}>{t("pf.tpl.enableAll")}</button>
        </div>
      )}
      {admin && <p className="hint">{t("pf.tpl.enableAllHint")}</p>}
      {msg && <div className="banner info" role="status">{msg}</div>}
      {err && <div className="banner" role="alert">{err}</div>}
      <div className="pf-templates">
        {rows.map((x) => (
          <section key={x.id} className="chart-card">
            <div className="chart-head">
              <h3>{x.name} {x.is_default && <span className="tag">{t("pf.tpl.default")}</span>} {!x.is_active && <span className="tag">{t("pf.tpl.inactive")}</span>}
                {x.label && <span className="tag">#{x.label}</span>}</h3>
              {admin && <div>
                <button className="btn ghost sm" onClick={() => setEdit(x)}>{t("pf.edit")}</button>
                <button className="btn ghost sm danger" onClick={() => { setErr(""); api.pfDeleteTemplate(x.id).then(load).catch((e) => setErr(errText(e, t("err.generic")))); }}>{t("fin.delete")}</button>
              </div>}
            </div>
            <ol className="pf-tpl-stages">{x.stages.map((s) => (
              <li key={s.id} className={s.is_active ? "" : "pf-muted"}>{s.name}{s.rule && <span className="tag">{t(`pf.rule.${s.rule}` as TKey)}</span>}</li>
            ))}</ol>
            <p className="hint">{x.projects.length ? t("pf.tpl.usedBy", { p: x.projects.join(", ") }) : t("pf.tpl.unused")}</p>
          </section>
        ))}
      </div>
      {edit !== undefined && <TemplateForm tpl={edit} onClose={() => setEdit(undefined)} onSaved={() => { setEdit(undefined); load(); }} />}
    </div>
  );
}

const ROLES = ["portfolio_admin", "financier", "observer"];

export function Access() {
  const { t } = useT();
  const [a, setA] = useState<PfAccess | null>(null);
  const [role, setRole] = useState("financier");
  const [group, setGroup] = useState("");
  const [groupRole, setGroupRole] = useState("observer");
  const [err, setErr] = useState("");
  const load = useCallback(() => { api.pfAccess().then(setA).catch((e) => setErr(errText(e, t("err.generic")))); }, [t]);
  useEffect(load, [load]);
  const run = (p: Promise<unknown>) => { setErr(""); p.then(load).catch((e) => setErr(errText(e, t("err.generic")))); };
  if (!a) return err ? <div className="content"><div className="banner">{err}</div></div> : null;
  return (
    <div className="content">
      <div className="settings-grid" style={{ maxWidth: 900 }}>
        <section>
          <h3>{t("pf.acc.people")}</h3>
          <p className="hint" style={{ marginTop: -6 }}>{t("pf.acc.hint")}</p>
          {a.superusers.map((u) => <div className="member-row" key={`su${u.id}`}><div className="name">{u.display_name}</div><span className="hint">{t("pf.rank.admin")} · {t("pf.acc.superuser")}</span></div>)}
          {a.people.map((p, i) => (
            <div className="member-row" key={`${p.user.username}${p.role}${i}`}>
              <div className="name">{p.user.display_name} <span className="hint">{p.user.username}</span></div>
              <span className="hint">{t(`pf.role.${p.role}` as TKey)}{p.source === "config" && ` · ${t("pf.acc.config")}`}</span>
              {p.source === "direct" && p.user.id && <button className="btn ghost sm danger" onClick={() => run(api.pfRevoke(p.user.id as string, p.role))}>{t("fin.delete")}</button>}
            </div>
          ))}
          <div className="member-row">
            <select className="select" style={{ width: 200 }} aria-label={t("pf.acc.role")} value={role} onChange={(e) => setRole(e.target.value)}>
              {ROLES.map((r) => <option key={r} value={r}>{t(`pf.role.${r}` as TKey)}</option>)}
            </select>
            <UserSearch exclude={[]} onPick={(u) => run(api.pfGrant(u.id, role))} />
          </div>
        </section>
        <section>
          <h3>{t("pf.acc.groups")}</h3>
          <p className="hint" style={{ marginTop: -6 }}>{t("pf.acc.groupsHint")}</p>
          {a.groups.map((g) => (
            <div className="member-row" key={g.id}>
              <div className="name mono">{g.group}</div><span className="hint">{t(`pf.role.${g.role}` as TKey)}{g.provider ? ` · ${g.provider}` : ""}</span>
              <button className="btn ghost sm danger" onClick={() => run(api.pfRevokeGroup(g.id))}>{t("fin.delete")}</button>
            </div>
          ))}
          <form className="member-row" onSubmit={(e) => { e.preventDefault(); run(api.pfGrantGroup(group, groupRole)); setGroup(""); }}>
            <input className="input mono" placeholder="CN=Finance,OU=Groups,DC=corp,DC=local" aria-label={t("pf.acc.group")} value={group} onChange={(e) => setGroup(e.target.value)} />
            <select className="select" style={{ width: 200 }} aria-label={t("pf.acc.role")} value={groupRole} onChange={(e) => setGroupRole(e.target.value)}>
              {ROLES.map((r) => <option key={r} value={r}>{t(`pf.role.${r}` as TKey)}</option>)}
            </select>
            <button className="btn" disabled={!group.trim()}>{t("pf.acc.add")}</button>
          </form>
        </section>
        <section>
          <h3>{t("pf.acc.deputies")}</h3>
          <p className="hint" style={{ marginTop: -6 }}>{t("pf.acc.deputiesHint")}</p>
          {a.deputies.length === 0 && <p className="hint">—</p>}
          {a.deputies.map((d) => <div className="member-row" key={`${d.project_key}${d.user.id}`}><span className="pkey">{d.project_key}</span><div className="name">{d.user.display_name}</div></div>)}
        </section>
        {err && <div className="banner" role="alert">{err}</div>}
      </div>
    </div>
  );
}

function Dicts() {
  const { t } = useT();
  const [rows, setRows] = useState<PfDict[]>([]);
  const [names, setNames] = useState({ direction: "", customer: "" });
  const [err, setErr] = useState("");
  const load = useCallback(() => { api.pfDicts().then(setRows).catch(() => setRows([])); }, []);
  useEffect(load, [load]);
  const run = (p: Promise<unknown>) => { setErr(""); p.then(load).catch((e) => setErr(errText(e, t("err.generic")))); };
  return (
    <>
      {(["direction", "customer"] as const).map((kind) => (
        <section key={kind}>
          <h3>{t(`pf.dict.${kind}` as TKey)}</h3>
          {rows.filter((d) => d.kind === kind).map((d) => (
            <div key={d.id} className="member-row">
              <div className={`name${d.is_active ? "" : " pf-muted"}`}>{d.name}</div>
              <label className="check"><input type="checkbox" checked={d.is_active} onChange={(e) => run(api.pfPatchDict(d.id, { is_active: e.target.checked }))} />{t("pf.tpl.active")}</label>
              <button className="btn ghost sm danger" onClick={() => run(api.pfDeleteDict(d.id))}>{t("fin.delete")}</button>
            </div>
          ))}
          <form className="member-row" onSubmit={(e) => { e.preventDefault(); run(api.pfAddDict(kind, names[kind].trim())); setNames({ ...names, [kind]: "" }); }}>
            <input className="input" aria-label={t(`pf.dict.${kind}` as TKey)} value={names[kind]} onChange={(e) => setNames({ ...names, [kind]: e.target.value })} />
            <button className="btn" disabled={!names[kind].trim()}>{t("pf.acc.add")}</button>
          </form>
        </section>
      ))}
      {err && <div className="banner" role="alert">{err}</div>}
    </>
  );
}

export function Settings() {
  const { t } = useT();
  const { me, reload } = usePf();
  const [f, setF] = useState<PfSettings | null>(me?.settings ?? null);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  useEffect(() => { if (me && !f) setF(me.settings); }, [me, f]);
  if (!f) return null;
  const set = (k: keyof PfSettings) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value });
  return (
    <div className="content">
      <div className="settings-grid" style={{ maxWidth: 900 }}>
        <section>
          <h3>{t("pf.set.scope")}</h3>
          <div className="fin-form">
            <label className="field"><span>{t("pf.set.mode")}</span>
              <select className="select" value={f.scope_mode} onChange={set("scope_mode")}>
                <option value="all">{t("pf.set.mode.all")}</option><option value="label">{t("pf.set.mode.label")}</option>
              </select></label>
            <label className="field"><span>{t("pf.set.label")}</span><input className="input" value={f.scope_label} disabled={f.scope_mode === "all"} onChange={set("scope_label")} /></label>
          </div>
          <p className="hint">{t("pf.set.scopeHint")}</p>
          <h3 style={{ marginTop: 20 }}>{t("pf.set.install")}</h3>
          <div className="fin-form">
            <label className="field"><span>{t("fin.currency")}</span><input className="input mono" maxLength={3} value={f.currency} onChange={(e) => setF({ ...f, currency: e.target.value.toUpperCase() })} /></label>
            <label className="field"><span>{t("pf.set.taxLabel")}</span><input className="input" value={f.tax_id_label} onChange={set("tax_id_label")} /></label>
            <label className="field"><span>{t("pf.set.controlName")}</span><input className="input" value={f.control_name} placeholder={t("pf.control")} onChange={set("control_name")} /></label>
            <label className="field"><span>{t("pf.set.reviewName")}</span><input className="input" value={f.review_name} placeholder={t("pf.status.review")} onChange={set("review_name")} /></label>
            <label className="field"><span>{t("pf.set.reportLang")}</span>
              <select className="select" value={f.report_lang} onChange={set("report_lang")}><option value="ru">Русский</option><option value="en">English</option></select></label>
          </div>
          <p className="hint">{t("pf.set.installHint")}</p>
          <div style={{ display: "flex", gap: 10, alignItems: "center" }}>
            <button className="btn primary" onClick={() => { setErr(""); setMsg(""); api.pfSaveSettings(f).then(() => { setMsg(t("fin.saved")); reload(); }).catch((e) => setErr(errText(e, t("err.generic")))); }}>{t("pf.save")}</button>
            {msg && <span className="hint" role="status">{msg}</span>}
          </div>
          {err && <div className="banner" role="alert">{err}</div>}
        </section>
        <Dicts />
      </div>
    </div>
  );
}
