import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, Navigate, NavLink, Route, Routes, useParams } from "react-router-dom";
import { api, BoardData, BoardFilter, Health, PfMe, PfProjectRow, StageRow } from "../../api";
import { useSession } from "../../App";
import { Modal } from "../../components/bits";
import { Stat } from "../../components/charts";
import { TKey, useT } from "../../i18n";
import { ControlBadge, HEALTHS, HealthBadge, PfCtx, RagDot, useDay, useMoney, useNames, usePf } from "./common";
import Journal from "./Journal";
import ProjectPortfolio, { stageState } from "./ProjectPortfolio";
import { Access, Settings, Templates } from "./PortfolioAdmin";
import { Contractors, Requests } from "./Registry";

function Cell({ s, currentNo }: { s: StageRow | undefined; currentNo: number | null }) {
  const { t } = useT();
  const day = useDay();
  if (!s) return <td className="pf-cell none" />;
  const st = stageState(s, currentNo);
  const late = (s.delay_days ?? 0) > 0;
  const tip = `${s.stage_no}. ${s.stage_name} — ${t(`pf.cell.${st}` as TKey)}`;
  return (
    <td className={`pf-cell ${st}${late ? " late" : ""}`} title={tip}>
      {st === "done" && <><span aria-hidden="true">✓ </span>{day(s.fact_date)}</>}
      {st === "skipped" && <span>{t("pf.cell.skippedShort")}</span>}
      {st === "current" && <>{s.plan_date ? day(s.plan_date) : t("pf.cell.noPlan")}{late && <div className="pf-late">+{s.delay_days} {t("pf.days")}</div>}</>}
      {st === "ahead" && <span className="hint">{s.plan_date ? day(s.plan_date) : "·"}</span>}
    </td>
  );
}

function BoardCard({ row, onClose }: { row: BoardData["rows"][number]; onClose: () => void }) {
  const { t } = useT();
  const money = useMoney();
  const day = useDay();
  const n = useNames();
  const manual = row.stages.filter((s) => s.plan_manual || s.fact_manual || s.is_skipped || s.note);
  return (
    <Modal title={`${row.project_key} · ${row.project_name}`} onClose={onClose}
           footer={<Link className="btn primary" to={`/portfolio/p/${row.project_key}`}>{t("pf.openCard")}</Link>}>
      <div className="toolbar"><RagDot rag={row.rag} /><HealthBadge health={row.health} /><ControlBadge on={row.on_control} /></div>
      <div className="stats money">
        <Stat value={n.status(row.fin_status)} label={t("pf.finStatus")} sub={row.fin_note || undefined} />
        <Stat value={money(row.fin_deficit)} label={t("pf.deficit")} sub={row.has_mismatch ? t("pf.mismatch", { n: money(row.fin_overrun) }) : undefined} />
        <Stat value={day(row.forecast_end)} label={t("pf.forecastEnd")} sub={t("pf.planEndSub", { d: day(row.plan_end) })} />
      </div>
      {row.on_control && row.control_set_at && <p className="hint">{t("pf.controlSince", { d: day(row.control_set_at) })}</p>}
      <h4 style={{ margin: "4px 0" }}>{t("pf.manualEdits")}</h4>
      {manual.length === 0 ? <p className="hint">{t("pf.noManual")}</p> : (
        <ul className="pf-diff">{manual.map((s) => (
          <li key={s.stage_def_id}>{s.stage_no}. {s.stage_name}: {s.is_skipped ? t("pf.stage.skipped") : ""}
            {s.plan_manual ? ` ${t("pf.stage.plan")} ${day(s.plan_manual)}` : ""}{s.fact_manual ? ` ${t("pf.stage.fact")} ${day(s.fact_manual)}` : ""}
            {s.note ? ` — ${s.note}` : ""}</li>
        ))}</ul>
      )}
    </Modal>
  );
}

function Board() {
  const { t } = useT();
  const day = useDay();
  const money = useMoney();
  const n = useNames();
  const [f, setF] = useState<BoardFilter>({});
  const [q, setQ] = useState("");
  const [data, setData] = useState<BoardData | null>(null);
  const [open, setOpen] = useState<BoardData["rows"][number] | null>(null);
  useEffect(() => {
    let live = true; // a late answer for an older search or filter must not replace the current one
    const id = setTimeout(() => api.pfBoard({ ...f, q: q.trim() || undefined })
      .then((d) => { if (live) setData(d); }).catch(() => { if (live) setData(null); }), q ? 200 : 0);
    return () => { live = false; clearTimeout(id); };
  }, [f, q]);
  const width = Math.max(0, ...(data?.rows ?? []).map((r) => r.stages.length));
  const sameTemplate = data && new Set(data.rows.map((r) => r.template_id)).size === 1;
  const heads = Array.from({ length: width }, (_, i) => (sameTemplate ? data!.rows[0].stages[i]?.stage_name : undefined) ?? `${i + 1}`);
  const toggle = (k: "unfunded" | "mismatch" | "on_control") => setF({ ...f, [k]: !f[k] || undefined });
  return (
    <>
      <div className="filters">
        <input className="input" type="search" placeholder={t("pf.search")} value={q} onChange={(e) => setQ(e.target.value)} />
        <select className="select sm" aria-label={t("pf.health")} value={f.health?.[0] ?? ""} onChange={(e) => setF({ ...f, health: e.target.value ? [e.target.value] : undefined })}>
          <option value="">{t("pf.health")}: {t("filter.any")}</option>
          {HEALTHS.map((h) => <option key={h} value={h}>{n.health(h)} · {data?.counts.health[h] ?? 0}</option>)}
        </select>
        <label className="check"><input type="checkbox" checked={!!f.unfunded} onChange={() => toggle("unfunded")} />{t("pf.f.unfunded")} · {data?.counts.unfunded ?? 0}</label>
        <label className="check"><input type="checkbox" checked={!!f.mismatch} onChange={() => toggle("mismatch")} />{t("pf.f.mismatch")} · {data?.counts.mismatch ?? 0}</label>
        <label className="check"><input type="checkbox" checked={!!f.on_control} onChange={() => toggle("on_control")} />{n.control} · {data?.counts.on_control ?? 0}</label>
        <select className="select sm" aria-label={t("pf.template")} value={f.template_id ?? ""} onChange={(e) => setF({ ...f, template_id: e.target.value || undefined })}>
          <option value="">{t("pf.template")}: {t("filter.any")}</option>
          {data?.templates.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
        </select>
      </div>
      <div className="content">
        {data && data.counts.total === 0 && <div className="empty"><h2>{t("pf.board.empty")}</h2><p>{t("pf.board.emptySub")}</p></div>}
        {data && data.counts.total > 0 && (
          <div className="pf-scroll">
            <table className="table pf-board">
              <thead><tr>
                <th>{t("pf.project")}</th><th>{t("pf.health")}</th>
                {heads.map((h, i) => <th key={i} className="pf-stage-h" title={h}>{sameTemplate ? `${i + 1}. ${h}` : h}</th>)}
                <th>{t("pf.forecastEnd")}</th><th className="r">{t("pf.deficitShort")}</th>
              </tr></thead>
              <tbody>{data.rows.map((r) => (
                <tr key={r.project_id} className="row" onClick={() => setOpen(r)}>
                  <th><RagDot rag={r.rag} /> <span className="pkey">{r.project_key}</span> {r.project_name} {r.on_control && <span title={n.control}>★</span>}
                    <div className="hint">{r.template_name} · {r.stages_done}/{r.stages_total}</div></th>
                  <td><HealthBadge health={r.health} />{r.slip_days > 0 && <div className="hint">+{r.slip_days} {t("pf.days")}</div>}</td>
                  {Array.from({ length: width }, (_, i) => <Cell key={i} s={r.stages[i]} currentNo={r.current_stage_no} />)}
                  <td className="num">{day(r.forecast_end)}</td>
                  <td className={`r num${r.fin_deficit > 0 ? " pf-red" : ""}`}>{money(r.fin_deficit)}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        )}
        <p className="hint" style={{ marginTop: 12 }}>{t("pf.board.legend")}</p>
      </div>
      {open && <BoardCard row={open} onClose={() => setOpen(null)} />}
    </>
  );
}

function Projects() {
  const { t } = useT();
  const money = useMoney();
  const n = useNames();
  const [rows, setRows] = useState<PfProjectRow[]>([]);
  const [archived, setArchived] = useState(false);
  const [onlyFin, setOnlyFin] = useState(true);
  useEffect(() => { api.pfProjects(archived).then(setRows).catch(() => setRows([])); }, [archived]);
  const shown = rows.filter((r) => !onlyFin || r.has_finance);
  const sum = (k: keyof PfProjectRow) => shown.reduce((a, r) => a + (r[k] as number), 0);
  const tot = { need: sum("need"), approved: sum("approved"), contracted: sum("contracted"), paid: sum("paid"), deficit: sum("deficit_amount") };
  const level = tot.approved > 0 ? Math.round((tot.contracted / tot.approved) * 100) : null;
  return (
    <div className="content">
      <div className="stats money">
        <Stat value={money(tot.need)} label={t("pf.need")} />
        <Stat value={money(tot.approved)} label={t("pf.approved")} />
        <Stat value={money(tot.contracted)} label={t("pf.contracted")} sub={level !== null ? t("pf.contractLevel", { p: level }) : undefined} />
        <Stat value={money(tot.paid)} label={t("pf.paid")} sub={t("pf.toPay", { n: money(tot.contracted - tot.paid) })} />
        <div className={`stat${tot.deficit > 0 ? " pf-deficit" : ""}`}><div className="stat-value num">{money(tot.deficit)}</div><div className="stat-label">{t("pf.deficit")}</div>
          <div className="hint">{t("pf.unfundedCount", { n: shown.filter((r) => r.is_unfunded).length })}</div></div>
      </div>
      <div className="toolbar">
        <label className="check"><input type="checkbox" checked={onlyFin} onChange={(e) => setOnlyFin(e.target.checked)} />{t("pf.onlyWithFinance")}</label>
        <label className="check"><input type="checkbox" checked={archived} onChange={(e) => setArchived(e.target.checked)} />{t("pf.withArchived")}</label>
      </div>
      <div className="pf-scroll">
        <table className="table">
          <thead><tr>
            <th>{t("pf.project")}</th><th>{t("pf.finStatus")}</th><th>{t("pf.finSource")}</th><th className="r">{t("pf.need")}</th>
            <th className="r">{t("pf.approved")}</th><th className="r">{t("pf.contracted")}</th><th className="r">{t("pf.paid")}</th>
            <th className="r">{t("pf.deficitShort")}</th><th>{t("pf.health")}</th>
          </tr></thead>
          <tbody>{shown.map((r) => (
            <tr key={r.project_id}>
              <th><RagDot rag={r.rag} /> <Link to={`/portfolio/p/${r.project_key}`}><span className="pkey">{r.project_key}</span> {r.project_name}</Link> {r.on_control && <span title={n.control}>★</span>}</th>
              <td>{n.status(r.fin_status)}{r.has_mismatch && <span className="tag pf-red" title={t("pf.mismatch", { n: money(r.fin_overrun) })}>{t("pf.f.mismatchShort")}</span>}</td>
              <td>{n.source(r.fin_source)}</td>
              <td className="r num">{money(r.need)}</td><td className="r num">{money(r.approved)}</td>
              <td className="r num">{money(r.contracted)}</td><td className="r num">{money(r.paid)}</td>
              <td className={`r num${r.deficit_amount > 0 ? " pf-red" : ""}`}>{money(r.deficit_amount)}</td>
              <td>{r.stage_control ? <HealthBadge health={r.health as Health} /> : <span className="hint">—</span>}</td>
            </tr>
          ))}</tbody>
        </table>
      </div>
      {shown.length === 0 && <p className="hint">{t("pf.noProjects")}</p>}
    </div>
  );
}

/** The portfolio card of a project for people who are not its members (financiers, observers). */
function ProjectPage() {
  const { key = "" } = useParams();
  const { projects } = useSession();
  const { t } = useT();
  const p = projects.find((x) => x.key === key.toUpperCase());
  return (
    <>
      <div className="toolbar" style={{ padding: "12px 24px 0", margin: 0 }}>
        <Link className="btn ghost sm" to="/portfolio/board">← {t("pf.title")}</Link>
        <span className="pkey">{key.toUpperCase()}</span>
        {p && <Link to={`/p/${p.key}`}>{p.name}</Link>}
      </div>
      <ProjectPortfolio projectKey={key.toUpperCase()} />
    </>
  );
}

function Shell() {
  const { t } = useT();
  const { me } = usePf();
  const tab = ({ isActive }: { isActive: boolean }) => (isActive ? "active" : "");
  const can = me?.can;
  const seesAll = !!can?.view;
  return (
    <>
      <div className="topbar">
        <h1>{t("pf.title")}</h1>
        <nav className="tabs" aria-label={t("pf.title")}>
          <NavLink to="/portfolio/board" className={tab}>{t("pf.tab.board")}</NavLink>
          <NavLink to="/portfolio/projects" className={tab}>{t("pf.tab.projects")}</NavLink>
          {me?.can_request && <NavLink to="/portfolio/requests" className={tab}>{t("pf.tab.requests")}</NavLink>}
          {seesAll && <NavLink to="/portfolio/contractors" className={tab}>{t("pf.tab.contractors")}</NavLink>}
          <NavLink to="/portfolio/journal" className={tab}>{t("pf.tab.journal")}</NavLink>
          <NavLink to="/portfolio/templates" className={tab}>{t("pf.tab.templates")}</NavLink>
          {can?.admin && <NavLink to="/portfolio/access" className={tab}>{t("pf.tab.access")}</NavLink>}
          {can?.admin && <NavLink to="/portfolio/settings" className={tab}>{t("pf.tab.settings")}</NavLink>}
        </nav>
        <span className="spacer" />
        {me?.rank && <span className="badge">{t(`pf.rank.${me.rank}` as TKey)}</span>}
      </div>
      <Routes>
        <Route index element={<Navigate to="board" replace />} />
        <Route path="board" element={<Board />} />
        <Route path="p/:key" element={<ProjectPage />} />
        <Route path="projects" element={<Projects />} />
        <Route path="requests" element={<Requests />} />
        <Route path="contractors" element={<Contractors />} />
        <Route path="journal" element={<Journal />} />
        <Route path="templates" element={<Templates />} />
        <Route path="access" element={<Access />} />
        <Route path="settings" element={<Settings />} />
        <Route path="*" element={<Navigate to="board" replace />} />
      </Routes>
    </>
  );
}

/** Portfolio context: who I am in the portfolio and the installation settings (currency, names). */
export function PortfolioProvider({ children }: { children: React.ReactNode }) {
  const [me, setMe] = useState<PfMe | null>(null);
  const reload = useCallback(() => { api.pfMe().then(setMe).catch(() => setMe(null)); }, []);
  useEffect(reload, [reload]);
  const value = useMemo(() => ({ me, reload }), [me, reload]);
  return <PfCtx.Provider value={value}>{children}</PfCtx.Provider>;
}

export default function Portfolio() {
  return <Shell />;
}
