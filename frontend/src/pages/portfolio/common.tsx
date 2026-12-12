import { createContext, useContext } from "react";
import type { FinSource, FinStatus, Health, PfMe, Rag } from "../../api";
import { TKey, useT } from "../../i18n";

export const FIN_STATUSES: FinStatus[] = ["na", "review", "planned", "full", "partial", "paused", "stopped"];
export const FIN_SOURCES: FinSource[] = ["na", "budget", "rnd", "invest", "clarify"];
export const HEALTHS: Health[] = ["overdue", "risk", "attention", "on_track", "no_plan", "done"];

export const PfCtx = createContext<{ me: PfMe | null; reload: () => void }>({ me: null, reload: () => {} });
export const usePf = () => useContext(PfCtx);

/** Money in the installation currency, without decimals unless asked. */
export function useMoney() {
  const { lang } = useT();
  const { me } = usePf();
  const currency = me?.settings.currency ?? "USD";
  return (v: number | null | undefined, digits = 0) => (v === null || v === undefined ? "—" : new Intl.NumberFormat(lang, {
    style: "currency", currency, minimumFractionDigits: digits, maximumFractionDigits: digits,
  }).format(v));
}

export function useDay() {
  const { lang } = useT();
  const f = new Intl.DateTimeFormat(lang, { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
  return (iso: string | null | undefined) => (iso ? f.format(new Date(`${iso.slice(0, 10)}T00:00:00Z`)) : "—");
}

/** Names that the installation can rename: "under review" and "on management control". */
export function useNames() {
  const { t } = useT();
  const { me } = usePf();
  const s = me?.settings;
  return {
    status: (c: FinStatus) => (c === "review" && s?.review_name ? s.review_name : t(`pf.status.${c}` as TKey)),
    source: (c: FinSource) => t(`pf.source.${c}` as TKey),
    health: (h: Health) => t(`pf.health.${h}` as TKey),
    control: s?.control_name || t("pf.control"),
  };
}

export function HealthBadge({ health }: { health: Health | null }) {
  const n = useNames();
  if (!health) return null;
  return <span className={`badge pf-health ${health}`}>{n.health(health)}</span>;
}

export function RagDot({ rag }: { rag: Rag | null | undefined }) {
  const { t } = useT();
  if (!rag) return null;
  const label = t(`pf.rag.${rag}` as TKey);
  return <span className={`pf-rag ${rag}`} title={label} aria-label={label} role="img" />;
}

export function ControlBadge({ on }: { on: boolean }) {
  const n = useNames();
  return on ? <span className="badge pf-control" title={n.control}>★ {n.control}</span> : null;
}

export const errText = (e: unknown, fallback: string) => (e instanceof Error ? e.message : fallback);

/** Decimal input as typed (comma or dot), "" stays "" so an empty field can mean zero. */
export const numStr = (v: string) => v.replace(/\s/g, "").replace(",", ".");
