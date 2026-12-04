import { useCallback, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, AuditRow } from "../../api";
import { timeAgo } from "../../components/bits";
import { TKey, useT } from "../../i18n";

const ENTITIES = ["budget", "funding", "contract", "payment", "contractor", "stage", "stage_config", "template",
  "control", "decision", "baseline", "request", "access", "dict", "settings"];

function show(v: unknown): string {
  if (v === null || v === undefined || v === "") return "∅";
  if (Array.isArray(v)) return v.length ? v.join(", ") : "∅";
  return String(v);
}

export function AuditList({ rows, showProject = true }: { rows: AuditRow[]; showProject?: boolean }) {
  const { t, lang } = useT();
  if (!rows.length) return <p className="hint">{t("pf.journal.empty")}</p>;
  return (
    <div className="pf-audit">
      {rows.map((e) => (
        <div key={e.id} className="pf-audit-row">
          <div className="pf-audit-head">
            <strong>{e.actor?.display_name ?? t("pf.journal.system")}</strong>
            <span className="tag">{t(`pf.entity.${e.entity}` as TKey)}</span>
            <span className="hint">{t(`pf.action.${e.action}` as TKey)}</span>
            {showProject && e.project_key && <Link className="pkey" to={`/portfolio/p/${e.project_key}`}>{e.project_key}</Link>}
            <span className="spacer" />
            <span className="hint" title={new Date(e.created_at).toLocaleString(lang)}>{timeAgo(e.created_at, lang)}</span>
          </div>
          <ul className="pf-diff">
            {Object.entries(e.changes).map(([k, [a, b]]) => (
              <li key={k}><span className="hint">{k}</span>{" "}
                {e.action === "create" ? <b>{show(b)}</b> : e.action === "delete" ? <s>{show(a)}</s>
                  : <><s>{show(a)}</s> → <b>{show(b)}</b></>}
              </li>
            ))}
          </ul>
        </div>
      ))}
    </div>
  );
}

export default function Journal() {
  const { t } = useT();
  const [params, setParams] = useSearchParams();
  const project = params.get("project") ?? "";
  const entity = params.get("entity") ?? "";
  const [rows, setRows] = useState<AuditRow[]>([]);
  const [more, setMore] = useState(false);
  const load = useCallback((before?: number) => {
    api.pfAudit({ project: project || undefined, entity: entity || undefined, before_id: before }).then((r) => {
      setRows((old) => (before ? [...old, ...r] : r));
      setMore(r.length === 200);
    }).catch(() => setRows([]));
  }, [project, entity]);
  useEffect(() => load(), [load]);
  const set = (k: string, v: string) => setParams((p) => { if (v) p.set(k, v); else p.delete(k); return p; });
  return (
    <div className="page" style={{ maxWidth: 1000 }}>
      <div className="toolbar">
        <input className="input" style={{ width: 160 }} placeholder={t("pf.journal.project")} aria-label={t("pf.journal.project")}
               defaultValue={project} onKeyDown={(e) => e.key === "Enter" && set("project", (e.target as HTMLInputElement).value.trim().toUpperCase())}
               onBlur={(e) => set("project", e.target.value.trim().toUpperCase())} />
        <select className="select" style={{ width: 220 }} aria-label={t("pf.journal.entity")} value={entity} onChange={(e) => set("entity", e.target.value)}>
          <option value="">{t("pf.journal.allEntities")}</option>
          {ENTITIES.map((x) => <option key={x} value={x}>{t(`pf.entity.${x}` as TKey)}</option>)}
        </select>
      </div>
      <AuditList rows={rows} />
      {more && <button className="btn" onClick={() => load(rows[rows.length - 1]?.id)}>{t("pf.journal.more")}</button>}
    </div>
  );
}
