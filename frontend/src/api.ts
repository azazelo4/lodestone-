export type Category = "backlog" | "todo" | "in_progress" | "done" | "cancelled";
export type Priority = "none" | "low" | "medium" | "high" | "urgent";
export type IssueType = "task" | "bug" | "story" | "epic";

export interface User {
  id: string;
  username: string;
  display_name: string;
  email: string | null;
  is_admin: boolean;
  is_active: boolean;
  source: string;
}
export interface Me extends User { permissions: string[] }
export interface UserBrief { id: string; username: string; display_name: string }
export interface State { id: string; name: string; category: Category; position: number }
export interface Label { id: string; name: string; color: string }
export interface Progress {
  total: number; scope: number; done: number; percent: number; by_category: Record<Category, number>;
  points_scope: number; points_done: number; points_percent: number;
}
export type CycleStatus = "draft" | "upcoming" | "active" | "ended" | "completed";
export interface Sprint {
  id: string; name: string; goal: string; start_date: string | null; end_date: string | null; closed: boolean;
  closed_at: string | null; status: CycleStatus; progress: Progress;
}
export type ModuleStatus = "backlog" | "planned" | "in_progress" | "paused" | "completed" | "cancelled";
export interface Module {
  id: string; name: string; description: string; status: ModuleStatus; lead: UserBrief | null;
  start_date: string | null; target_date: string | null; created_at: string; progress: Progress;
}
export interface ModuleIn {
  name: string; description: string; status: ModuleStatus; lead_id: string | null; start_date: string | null; target_date: string | null;
}
export interface BurnPoint { date: string; scope: number | null; done: number | null; points_scope: number | null; points_done: number | null }
export interface ProgressDetail {
  progress: Progress; start: string; end: string; burndown: BurnPoint[];
  people: { user_id: string; name: string; total: number; done: number }[];
}
export interface TimeStats { count: number; median: number | null; p85: number | null }
export interface ProjectAnalytics {
  since: string;
  totals: Progress & { overdue: number; unassigned: number };
  weekly: { week: string; created: number; completed: number }[];
  lead_time: TimeStats; cycle_time: TimeStats;
  people: { user_id: string; name: string; todo: number; in_progress: number; done: number }[];
  priority: Record<Priority, number>;
  flow: ({ date: string } & Record<Category, number>)[];
}
export interface PageBrief { id: string; parent_id: string | null; title: string; position: number; updated_at: string }
export interface Page extends PageBrief { body: string; created_at: string; updated_by: UserBrief | null }
export type ImportKind = "jira" | "plane" | "confluence";
export interface ImportSource { source: ImportKind; url: string; workspace: string; username: string; token: string }
export interface ImportIn extends ImportSource {
  remote: string; target_key: string; target_name: string; include_comments: boolean; include_attachments: boolean;
}
export interface RemoteProject { id: string; key: string; name: string }
export interface ImportJob {
  id: string; source: ImportKind; status: "queued" | "running" | "done" | "failed";
  params: { url: string; workspace?: string; remote: string; include_comments?: boolean };
  stats: Record<string, number> & { unmatched_users?: string[] }; log: string; error: string | null;
  project_key: string | null; created_by: UserBrief | null; created_at: string; started_at: string | null; finished_at: string | null;
}
export interface Project {
  id: string; key: string; name: string; description: string; is_private: boolean; archived: boolean;
  lead: UserBrief | null; states: State[]; my_role: string | null; my_permissions: string[]; open_issues: number;
}
export interface FinanceSettings {
  currency: string; budget: number | null; budget_hours: number | null; default_rate: number | null;
  start_date: string | null; end_date: string | null;
}
export interface Rate { id: string; user: UserBrief; rate: number; valid_from: string }
export interface Worklog {
  id: string; issue_key: string; issue_title: string; user: UserBrief | null; work_date: string; minutes: number;
  note: string; created_at: string; cost: number | null;
}
export interface IssueWorklogs { total_minutes: number; estimate: number | null; currency: string | null; items: Worklog[] }
export interface Expense {
  id: string; spent_on: string; amount: number; category: string; description: string; issue_key: string | null;
  module: { id: string; name: string } | null; created_by: UserBrief | null; created_at: string;
}
export interface ExpenseIn {
  spent_on: string; amount: number; category: string; description: string; issue_key: string | null; module_id: string | null;
}
export interface FinanceBucket {
  id: string | null; name: string; hours: number; cost: number; rate: number | null; estimate: number | null; key: string | null;
}
export interface FinanceSummary {
  settings: FinanceSettings;
  totals: {
    budget: number | null; budget_hours: number | null; hours: number; labor: number; expenses: number; spent: number;
    remaining: number | null; percent: number | null; hours_percent: number | null; unrated_hours: number; forecast: number | null;
  };
  months: { month: string; hours: number; labor: number; expenses: number; actual: number | null; plan: number | null }[];
  people: FinanceBucket[]; modules: FinanceBucket[]; cycles: FinanceBucket[]; issues: FinanceBucket[]; categories: FinanceBucket[];
}
export interface RoleBrief { id: string; key: string; name: string }
export interface Role extends RoleBrief {
  description: string; scope: "global" | "project"; permissions: string[]; builtin: boolean; is_default: boolean;
}
export interface Member { user: UserBrief; role: RoleBrief }
export type ProviderType = "local" | "ldap" | "oidc";
export interface ProviderBrief { slug: string; type: ProviderType; name: string }
export interface AuthConfig {
  setup_required: boolean; password: boolean; password_providers: ProviderBrief[]; sso: ProviderBrief[];
}
export type ProviderConfig = Record<string, string | boolean | number | string[]>;
export interface ProviderIn { slug: string; type: ProviderType; name: string; enabled: boolean; position?: number; config: ProviderConfig }
export interface Provider extends ProviderIn { id: string; position: number; secrets_set: string[]; redirect_uri: string | null }
export interface TestResult { ok: boolean; message: string }
export interface Binding { id: string; group: string; role: RoleBrief; provider: ProviderBrief | null; project_key: string | null }
export type ChannelType = "slack" | "mattermost" | "rocketchat" | "teams" | "discord" | "telegram" | "generic";
export interface ChannelIn {
  name: string; type: ChannelType; enabled: boolean; events: string[]; lang: "en" | "ru";
  config: Record<string, string>; secrets: Record<string, string>;
}
export interface Channel extends Omit<ChannelIn, "secrets"> { id: string; secrets_set: string[]; project_key: string | null }
export interface Smtp { enabled: boolean; host: string; port: number; security: "none" | "starttls" | "ssl"; username: string; from_address: string; password_set: boolean }
export interface NotifyPrefs { email_enabled: boolean; events: string[]; lang: "en" | "ru" | null }
export interface OutboxRow {
  id: number; kind: "email" | "webhook"; recipient: string; subject: string; status: "pending" | "sent" | "failed";
  attempts: number; last_error: string | null; created_at: string; sent_at: string | null; next_attempt_at: string;
}
export interface BindingIn { group: string; role: string; provider?: string | null }
export interface Issue {
  id: string; key: string; number: number; type: IssueType; title: string; priority: Priority; state: State;
  assignees: UserBrief[]; labels: Label[]; parent_key: string | null; sprint_id: string | null;
  module_ids: string[]; start_date: string | null; due_date: string | null; estimate: number | null; position: number;
  created_at: string; updated_at: string; completed_at: string | null;
  subtasks_total: number; subtasks_done: number;
}
export interface IssueDetail extends Issue {
  description: string; reporter: UserBrief | null; project_key: string; started_at: string | null; subtasks: Issue[];
}
export interface Comment { id: string; body: string; author: UserBrief | null; created_at: string; edited_at: string | null }
export interface Attachment {
  id: string; name: string; content_type: string; size: number; is_image: boolean; url: string;
  uploaded_by: UserBrief | null; created_at: string;
}
export interface Activity {
  id: number; field: string; old_value: string | null; new_value: string | null; actor: UserBrief | null; created_at: string;
}

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}


// ---------- project portfolio
export type PfRank = "observer" | "pm" | "financier" | "admin" | null;
export interface PfCan { view: boolean; plan: boolean; finance: boolean; admin: boolean }
export interface PfSettings {
  scope_mode: "all" | "label"; scope_label: string; currency: string; tax_id_label: string; control_name: string;
  review_name: string; report_lang: "en" | "ru";
}
export interface PfMe { rank: PfRank; can: PfCan; manages: number; can_request: boolean; visible: boolean; settings: PfSettings }
export type FinStatus = "na" | "review" | "planned" | "full" | "partial" | "paused" | "stopped";
export type FinSource = "na" | "budget" | "rnd" | "invest" | "clarify" | "undefined";
export type Health = "done" | "no_plan" | "overdue" | "risk" | "attention" | "on_track";
export type Rag = "red" | "amber" | "green";
export interface FinProject {
  project_id: string; project_key: string; project_name: string; need: number; approved: number; contracted: number;
  paid: number; approved_not_contracted: number; need_not_approved: number; contracted_not_paid: number;
  contracts_count: number; contractors: string | null; has_finance: boolean; last_pay_date: string | null;
  fin_status: FinStatus; fin_status_manual: boolean; fin_source: FinSource; fin_source_manual: boolean;
  deficit_amount: number; contract_overrun: number; actual_need: number; fin_status_auto: FinStatus;
  fin_source_auto: FinSource; fin_note: string; is_unfunded: boolean; has_mismatch: boolean; fin_overrun: number;
  on_control: boolean; control_set_at: string | null; archived: boolean; currency: string;
}
export interface PfProjectRow extends FinProject { health: Health | null; rag: Rag | null; forecast_end: string | null; stage_control: boolean }
export interface BudgetRow {
  module_id: string | null; module_name: string; need: number; approved: number; contracted: number; paid: number;
  deficit_amount: number; decision_needed: string; comment: string; updated_at: string | null; updated_by: string | null;
}
export interface StageRow {
  project_id: string; project_key: string; stage_no: number; stage_name: string; template_id: string; plan_date: string | null;
  fact_date: string | null; is_done: boolean; is_skipped: boolean; fact_source: "manual" | "rule" | "cycle" | null;
  delay_days: number | null; note: string; cycle_id: string | null; cycle_name: string | null; stage_def_id: string;
  rule: "need" | "approved" | "contract" | null; cycle_start: string | null; cycle_end: string | null;
  plan_manual: string | null; fact_manual: string | null; issues_total: number; issues_open: number;
}
export interface StageSummary {
  project_id: string; project_key: string; project_name: string; template_id: string; template_name: string;
  stages_total: number; stages_done: number; current_stage_no: number | null; current_stage: string | null;
  current_plan: string | null; plan_end: string | null; avg_delay: number; pace: number; forecast_end: string | null;
  slip_days: number; health: Health; fin_status: FinStatus; fin_status_manual: boolean; fin_note: string;
  is_unfunded: boolean; fin_deficit: number; need: number; approved: number; contracted: number; fin_overrun: number;
  has_mismatch: boolean; fin_source: FinSource; on_control: boolean; control_set_at: string | null;
  blocker: "none" | "medium" | "high" | null; problem: string; decision_needed: string; baseline_end: string | null;
  baseline_shift: number | null; direction: string | null; customer: string | null; start_date: string | null;
  spi: number | null; readiness: number | null; rag: Rag;
}
export interface PfDecision {
  blocker: "none" | "medium" | "high"; problem: string; decision_needed: string; baseline_end: string | null;
  baseline_set_at: string | null; direction_id: string | null; customer_id: string | null; direction: string | null;
  customer: string | null; start_date: string | null;
}
export interface PfCard {
  project: { id: string; key: string; name: string; archived: boolean; lead: UserBrief | null };
  rank: PfRank; can: PfCan; can_deputies: boolean; fin: FinProject; budget: BudgetRow[];
  control: { on_control: boolean; set_at: string | null; set_by: UserBrief | null };
  stage_config: { stage_control: boolean; manual: boolean; template_id: string | null; template_manual: boolean; labels: string[] };
  stages: StageRow[]; summary: StageSummary | null; decision: PfDecision; deputies: UserBrief[];
  request: { id: string; title: string; status: string } | null;
}
export type ContractStatus = "draft" | "review" | "signed" | "done" | "terminated";
export interface ContractRow {
  contract_id: string; module_id: string | null; module_name: string; contractor_id: string; contractor_name: string;
  contractor_tax_id: string | null; number: string; signed_on: string | null; ends_on: string | null; amount: number;
  vat_included: boolean; status: ContractStatus; is_contracted: boolean; paid_amount: number; unpaid_amount: number;
  last_pay_date: string | null; comment: string; overpaid: boolean;
}
export interface PaymentRow { id: string; contract_id: string; paid_on: string; amount: number; comment: string; created_by: UserBrief | null }
export interface Contractor {
  id: string; name: string; tax_id: string | null; external_id: string | null; contact: string; note: string;
  is_active: boolean; source: "manual" | "import"; contracts: number;
}
export interface StageDefRow { id?: string; name: string; rule: "need" | "approved" | "contract" | null; weight: number | null; is_active: boolean }
export interface StageTemplate {
  id: string; name: string; label: string | null; is_default: boolean; is_active: boolean; position: number;
  projects: string[]; stages: StageDefRow[];
}
export interface PfDict { id: string; kind: "direction" | "customer"; name: string; is_active: boolean }
export type RequestStatus = "draft" | "review" | "approved" | "rejected";
export interface ProjectRequest {
  id: string; title: string; pm: UserBrief | null; direction_id: string | null; customer_id: string | null;
  direction: string | null; customer: string | null; labels: string[]; justification: string; need_estimate: number | null;
  status: RequestStatus; created_by: UserBrief | null; created_at: string; decided_at: string | null;
  decided_by: UserBrief | null; project: { key: string; name: string } | null;
}
export interface AuditRow {
  id: number; entity: string; entity_id: string; action: "create" | "update" | "delete";
  changes: Record<string, [unknown, unknown]>; project_key: string | null; actor: UserBrief | null; created_at: string;
}
export interface BoardData {
  counts: { total: number; on_control: number; unfunded: number; mismatch: number; health: Record<Health, number> };
  templates: { id: string; name: string }[];
  rows: (StageSummary & { stages: StageRow[] })[];
}
export interface PfAccess {
  people: { user: UserBrief | { id: null; username: string; display_name: string }; role: string; source: "direct" | "config" }[];
  groups: { id: string; group: string; role: string; provider: string | null }[];
  superusers: UserBrief[]; deputies: { project_key: string; user: UserBrief }[];
}
export interface BoardFilter { q?: string; health?: string[]; unfunded?: boolean; mismatch?: boolean; on_control?: boolean; template_id?: string }

let onUnauthorized: () => void = () => {};
export function setUnauthorizedHandler(fn: () => void) {
  onUnauthorized = fn;
}

function detail(body: unknown, status: number): string {
  if (body && typeof body === "object" && "detail" in body) {
    const d = (body as { detail: unknown }).detail;
    if (typeof d === "string") return d;
    if (Array.isArray(d)) return d.map((e) => (e as { msg?: string }).msg ?? "").filter(Boolean).join("; ");
  }
  return `Request failed (${status})`;
}

async function request<T>(method: string, path: string, body?: unknown, extraHeaders?: Record<string, string>): Promise<T> {
  const res = await fetch(`/api${path}`, {
    method,
    credentials: "same-origin",
    // the UI language, so API errors come back in it (portfolio texts are translated on the server)
    headers: { "Accept-Language": document.documentElement.lang || "en",
               ...(body !== undefined ? { "Content-Type": "application/json" } : {}), ...extraHeaders },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (res.status === 204) return undefined as T;
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    if (res.status === 401 && path !== "/auth/login") onUnauthorized();
    throw new ApiError(res.status, detail(data, res.status));
  }
  return data as T;
}

function qs(params: Record<string, string | string[] | boolean | undefined>): string {
  const u = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === "" || v === false) continue;
    if (Array.isArray(v)) v.forEach((x) => u.append(k, x));
    else u.append(k, String(v));
  }
  const s = u.toString();
  return s ? `?${s}` : "";
}

export interface IssueFilter {
  q?: string; assignee?: string[]; priority?: string[]; open_only?: boolean; label_id?: string[]; type?: string[];
  sprint_id?: string; module_id?: string;
}

export const api = {
  authConfig: () => request<AuthConfig>("GET", "/auth/config"),
  login: (username: string, password: string, provider?: string) =>
    request<Me>("POST", "/auth/login", { username, password, provider: provider || null }),
  logout: () => request<void>("POST", "/auth/logout"),
  me: () => request<Me>("GET", "/auth/me"),
  searchUsers: (q: string) => request<UserBrief[]>("GET", `/users${qs({ q })}`),

  setupStatus: () => request<{ required: boolean; base_url: string }>("GET", "/setup"),
  setupVerify: (token: string) => request<void>("POST", "/setup/verify", { token }),
  setupTest: (token: string, provider: ProviderIn, username = "") =>
    request<TestResult>("POST", "/setup/test", { provider, username }, { "X-Setup-Token": token }),
  setupComplete: (b: { token: string; admin: Record<string, string>; local_mode: "all" | "admins"; providers: ProviderIn[] }) =>
    request<Me>("POST", "/setup", b),

  providers: () => request<Provider[]>("GET", "/admin/auth-providers"),
  createProvider: (b: ProviderIn) => request<Provider>("POST", "/admin/auth-providers", b),
  patchProvider: (id: string, b: { name?: string; enabled?: boolean; position?: number; config?: ProviderConfig; secrets?: Record<string, string> }) =>
    request<Provider>("PATCH", `/admin/auth-providers/${id}`, b),
  deleteProvider: (id: string) => request<void>("DELETE", `/admin/auth-providers/${id}`),
  testProvider: (b: { provider?: ProviderIn; provider_id?: string; username?: string }) =>
    request<TestResult>("POST", "/admin/auth-providers/test", b),

  permissions: () => request<{ key: string; scope: "global" | "project" }[]>("GET", "/permissions"),
  roles: (scope?: "global" | "project") => request<Role[]>("GET", `/roles${qs({ scope })}`),
  createRole: (b: { key: string; name: string; description?: string; scope: string; permissions: string[] }) =>
    request<Role>("POST", "/roles", b),
  patchRole: (id: string, b: { name?: string; description?: string; permissions?: string[]; is_default?: boolean }) =>
    request<Role>("PATCH", `/roles/${id}`, b),
  deleteRole: (id: string) => request<void>("DELETE", `/roles/${id}`),
  bindings: () => request<Binding[]>("GET", "/admin/group-bindings"),
  addBinding: (b: BindingIn) => request<Binding>("POST", "/admin/group-bindings", b),
  deleteBinding: (id: string) => request<void>("DELETE", `/admin/group-bindings/${id}`),

  myNotifications: () => request<NotifyPrefs>("GET", "/me/notifications"),
  setMyNotifications: (b: NotifyPrefs) => request<NotifyPrefs>("PUT", "/me/notifications", b),
  smtp: () => request<Smtp>("GET", "/admin/notifications/smtp"),
  setSmtp: (b: Omit<Smtp, "password_set"> & { password?: string | null }) => request<Smtp>("PUT", "/admin/notifications/smtp", b),
  testSmtp: (to: string) => request<TestResult>("POST", "/admin/notifications/smtp/test", { to }),
  outbox: (status?: string) => request<OutboxRow[]>("GET", `/admin/notifications/outbox${qs({ status, limit: "50" })}`),
  retryOutbox: (id: number) => request<OutboxRow>("POST", `/admin/notifications/outbox/${id}/retry`),
  channels: (projectKey?: string) =>
    request<Channel[]>("GET", projectKey ? `/projects/${projectKey}/notification-channels` : "/admin/notification-channels"),
  addChannel: (projectKey: string | undefined, b: ChannelIn) =>
    request<Channel>("POST", projectKey ? `/projects/${projectKey}/notification-channels` : "/admin/notification-channels", b),
  updateChannel: (projectKey: string | undefined, id: string, b: ChannelIn) =>
    request<Channel>("PUT", `${projectKey ? `/projects/${projectKey}` : "/admin"}/notification-channels/${id}`, b),
  deleteChannel: (projectKey: string | undefined, id: string) =>
    request<void>("DELETE", `${projectKey ? `/projects/${projectKey}` : "/admin"}/notification-channels/${id}`),
  testChannel: (projectKey: string | undefined, id: string) =>
    request<TestResult>("POST", `${projectKey ? `/projects/${projectKey}` : "/admin"}/notification-channels/${id}/test`),

  allUsers: () => request<User[]>("GET", "/users/all"),
  createUser: (b: { username: string; display_name: string; email?: string; password: string; is_admin?: boolean }) =>
    request<User>("POST", "/users", b),
  patchUser: (id: string, b: { is_admin?: boolean; is_active?: boolean }) => request<User>("PATCH", `/users/${id}`, b),
  signOutUser: (id: string) => request<void>("POST", `/users/${id}/sign-out`),
  logoutAll: () => request<void>("POST", "/auth/logout-all"),
  userRoles: (id: string) => request<RoleBrief[]>("GET", `/users/${id}/roles`),
  setUserRoles: (id: string, roles: string[]) => request<RoleBrief[]>("PUT", `/users/${id}/roles`, { roles }),
  userGroups: (id: string) => request<string[]>("GET", `/users/${id}/groups`),

  finance: (key: string) => request<FinanceSummary>("GET", `/projects/${key}/finance`),
  saveFinance: (key: string, b: FinanceSettings) => request<FinanceSettings>("PUT", `/projects/${key}/finance/settings`, b),
  rates: (key: string) => request<Rate[]>("GET", `/projects/${key}/finance/rates`),
  setRate: (key: string, b: { user_id: string; rate: number; valid_from: string }) =>
    request<Rate>("POST", `/projects/${key}/finance/rates`, b),
  deleteRate: (key: string, id: string) => request<void>("DELETE", `/projects/${key}/finance/rates/${id}`),
  expenses: (key: string) => request<Expense[]>("GET", `/projects/${key}/finance/expenses`),
  addExpense: (key: string, b: ExpenseIn) => request<Expense>("POST", `/projects/${key}/finance/expenses`, b),
  deleteExpense: (key: string, id: string) => request<void>("DELETE", `/projects/${key}/finance/expenses/${id}`),
  worklogs: (issueKey: string) => request<IssueWorklogs>("GET", `/issues/${issueKey}/worklogs`),
  logTime: (issueKey: string, b: { minutes: number; work_date: string; note: string }) =>
    request<Worklog>("POST", `/issues/${issueKey}/worklogs`, b),
  deleteWorklog: (id: string) => request<void>("DELETE", `/worklogs/${id}`),
  attachments: (issueKey: string) => request<Attachment[]>("GET", `/issues/${issueKey}/attachments`),
  uploadAttachment: async (issueKey: string, file: Blob, name: string): Promise<Attachment> => {
    // the raw file is the body: the server checks the size limit while it arrives
    const res = await fetch(`/api/issues/${issueKey}/attachments${qs({ name })}`, {
      method: "POST", credentials: "same-origin", body: file,
      headers: { "Content-Type": file.type || "application/octet-stream" },
    });
    const data = await res.json().catch(() => null);
    if (!res.ok) {
      if (res.status === 401) onUnauthorized();
      throw new ApiError(res.status, detail(data, res.status));
    }
    return data as Attachment;
  },
  deleteAttachment: (id: string) => request<void>("DELETE", `/attachments/${id}`),

  projects: () => request<Project[]>("GET", "/projects"),
  project: (key: string) => request<Project>("GET", `/projects/${key}`),
  createProject: (b: { key: string; name: string; description?: string; is_private: boolean }) =>
    request<Project>("POST", "/projects", b),
  patchProject: (key: string, b: Partial<Pick<Project, "name" | "description" | "is_private">>) =>
    request<Project>("PATCH", `/projects/${key}`, b),
  members: (key: string) => request<Member[]>("GET", `/projects/${key}/members`),
  addMember: (key: string, user_id: string, role: string) =>
    request<Member>("POST", `/projects/${key}/members`, { user_id, role }),
  setRole: (key: string, user_id: string, role: string) =>
    request<Member>("PATCH", `/projects/${key}/members/${user_id}`, { role }),
  removeMember: (key: string, user_id: string) => request<void>("DELETE", `/projects/${key}/members/${user_id}`),
  projectBindings: (key: string) => request<Binding[]>("GET", `/projects/${key}/group-bindings`),
  addProjectBinding: (key: string, b: BindingIn) => request<Binding>("POST", `/projects/${key}/group-bindings`, b),
  deleteProjectBinding: (key: string, id: string) => request<void>("DELETE", `/projects/${key}/group-bindings/${id}`),
  addState: (key: string, name: string, category: Category) =>
    request<State>("POST", `/projects/${key}/states`, { name, category }),
  patchState: (key: string, id: string, b: Partial<Pick<State, "name" | "category" | "position">>) =>
    request<State>("PATCH", `/projects/${key}/states/${id}`, b),
  deleteState: (key: string, id: string, moveTo?: string) =>
    request<void>("DELETE", `/projects/${key}/states/${id}${qs({ move_to: moveTo })}`),
  labels: (key: string) => request<Label[]>("GET", `/projects/${key}/labels`),
  addLabel: (key: string, name: string, color: string) =>
    request<Label>("POST", `/projects/${key}/labels`, { name, color }),

  cycles: (key: string) => request<Sprint[]>("GET", `/projects/${key}/sprints`),
  addCycle: (key: string, b: { name: string; goal: string; start_date: string | null; end_date: string | null }) =>
    request<Sprint>("POST", `/projects/${key}/sprints`, b),
  patchCycle: (key: string, id: string, b: Partial<Pick<Sprint, "name" | "goal" | "start_date" | "end_date" | "closed">>) =>
    request<Sprint>("PATCH", `/projects/${key}/sprints/${id}`, b),
  deleteCycle: (key: string, id: string) => request<void>("DELETE", `/projects/${key}/sprints/${id}`),
  completeCycle: (key: string, id: string, moveTo: string | null) =>
    request<Sprint>("POST", `/projects/${key}/sprints/${id}/complete`, { move_to: moveTo }),
  cycleProgress: (key: string, id: string) => request<ProgressDetail>("GET", `/projects/${key}/sprints/${id}/progress`),
  modules: (key: string) => request<Module[]>("GET", `/projects/${key}/modules`),
  addModule: (key: string, b: ModuleIn) => request<Module>("POST", `/projects/${key}/modules`, b),
  patchModule: (key: string, id: string, b: Partial<ModuleIn>) => request<Module>("PATCH", `/projects/${key}/modules/${id}`, b),
  deleteModule: (key: string, id: string) => request<void>("DELETE", `/projects/${key}/modules/${id}`),
  moduleProgress: (key: string, id: string) => request<ProgressDetail>("GET", `/projects/${key}/modules/${id}/progress`),
  pages: (key: string) => request<PageBrief[]>("GET", `/projects/${key}/pages`),
  page: (key: string, id: string) => request<Page>("GET", `/projects/${key}/pages/${id}`),
  addPage: (key: string, b: { title: string; body: string; parent_id: string | null }) => request<Page>("POST", `/projects/${key}/pages`, b),
  patchPage: (key: string, id: string, b: Partial<{ title: string; body: string; parent_id: string | null; position: number }>) =>
    request<Page>("PATCH", `/projects/${key}/pages/${id}`, b),
  deletePage: (key: string, id: string) => request<void>("DELETE", `/projects/${key}/pages/${id}`),
  importRemote: (b: ImportSource) => request<RemoteProject[]>("POST", "/imports/remote", b),
  startImport: (b: ImportIn) => request<ImportJob>("POST", "/imports", b),
  imports: () => request<ImportJob[]>("GET", "/imports"),
  analytics: (key: string, weeks: number) => request<ProjectAnalytics>("GET", `/projects/${key}/analytics?weeks=${weeks}`),

  issues: (key: string, f: IssueFilter = {}) =>
    request<Issue[]>("GET", `/projects/${key}/issues${qs(f as Record<string, string | string[] | boolean>)}`),
  myIssues: () => request<Issue[]>("GET", "/my/issues"),
  issue: (key: string) => request<IssueDetail>("GET", `/issues/${key}`),
  createIssue: (projectKey: string, b: Record<string, unknown>) =>
    request<IssueDetail>("POST", `/projects/${projectKey}/issues`, b),
  patchIssue: (key: string, b: Record<string, unknown>) => request<IssueDetail>("PATCH", `/issues/${key}`, b),
  deleteIssue: (key: string) => request<void>("DELETE", `/issues/${key}`),
  comments: (key: string) => request<Comment[]>("GET", `/issues/${key}/comments`),
  addComment: (key: string, body: string) => request<Comment>("POST", `/issues/${key}/comments`, { body }),
  editComment: (id: string, body: string) => request<Comment>("PATCH", `/comments/${id}`, { body }),
  deleteComment: (id: string) => request<void>("DELETE", `/comments/${id}`),
  activity: (key: string) => request<Activity[]>("GET", `/issues/${key}/activity`),

  pfMe: () => request<PfMe>("GET", "/portfolio/me"),
  pfSaveSettings: (b: PfSettings) => request<PfSettings>("PUT", "/portfolio/settings", b),
  pfProjects: (includeArchived = false) => request<PfProjectRow[]>("GET", `/portfolio/projects${qs({ include_archived: includeArchived })}`),
  pfBoard: (f: BoardFilter) => request<BoardData>("GET", `/portfolio/board${qs(f as Record<string, string | string[] | boolean>)}`),
  pfCard: (key: string) => request<PfCard>("GET", `/portfolio/projects/${key}`),
  pfSaveBudget: (key: string, rows: { module_id: string | null; need_amount: string; approved_amount: string; decision_needed: string; comment: string }[]) =>
    request<{ saved: number; budget: BudgetRow[]; fin: FinProject }>("PUT", `/portfolio/projects/${key}/budget`, { rows }),
  pfFunding: (key: string, b: { fin_status?: FinStatus | null; fin_status_note?: string; fin_source?: FinSource | null }) =>
    request<FinProject>("PATCH", `/portfolio/projects/${key}/funding`, b),
  pfControl: (key: string, on_control: boolean) => request<unknown>("PUT", `/portfolio/projects/${key}/control`, { on_control }),
  pfStageConfig: (key: string, b: { stage_control?: boolean | null; template_id?: string | null; labels?: string[] }) =>
    request<unknown>("PATCH", `/portfolio/projects/${key}/stage-config`, b),
  pfOverride: (key: string, defId: string, b: { plan_date: string | null; fact_date: string | null; skipped: boolean; note: string }) =>
    request<StageRow[]>("PUT", `/portfolio/projects/${key}/stages/${defId}`, b),
  pfStageCycle: (key: string, defId: string, b: { start_date: string | null; end_date: string | null }) =>
    request<StageRow[]>("PATCH", `/portfolio/projects/${key}/stages/${defId}/cycle`, b),
  pfDecision: (key: string, b: Partial<PfDecision>) => request<PfDecision>("PATCH", `/portfolio/projects/${key}/decision`, b),
  pfBaseline: (key: string) => request<{ baseline_end: string }>("POST", `/portfolio/projects/${key}/baseline`),
  pfResetBaseline: (key: string) => request<void>("DELETE", `/portfolio/projects/${key}/baseline`),
  pfAddDeputy: (key: string, user_id: string) => request<UserBrief>("POST", `/portfolio/projects/${key}/deputies`, { user_id }),
  pfRemoveDeputy: (key: string, user_id: string) => request<void>("DELETE", `/portfolio/projects/${key}/deputies/${user_id}`),
  pfContracts: (key: string) => request<ContractRow[]>("GET", `/portfolio/projects/${key}/contracts`),
  pfAddContract: (key: string, b: Record<string, unknown>) => request<ContractRow>("POST", `/portfolio/projects/${key}/contracts`, b),
  pfPatchContract: (id: string, b: Record<string, unknown>) => request<ContractRow>("PATCH", `/portfolio/contracts/${id}`, b),
  pfDeleteContract: (id: string) => request<void>("DELETE", `/portfolio/contracts/${id}`),
  pfPayments: (contractId: string) => request<PaymentRow[]>("GET", `/portfolio/contracts/${contractId}/payments`),
  pfAddPayment: (contractId: string, b: { paid_on: string; amount: string; comment: string }) =>
    request<PaymentRow>("POST", `/portfolio/contracts/${contractId}/payments`, b),
  pfDeletePayment: (id: string) => request<void>("DELETE", `/portfolio/payments/${id}`),
  pfContractors: (q = "", activeOnly = false) => request<Contractor[]>("GET", `/portfolio/contractors${qs({ q, active_only: activeOnly })}`),
  pfAddContractor: (b: Partial<Contractor>) => request<Contractor>("POST", "/portfolio/contractors", b),
  pfPatchContractor: (id: string, b: Partial<Contractor>) => request<Contractor>("PATCH", `/portfolio/contractors/${id}`, b),
  pfDeleteContractor: (id: string) => request<void>("DELETE", `/portfolio/contractors/${id}`),
  pfImportContractors: async (file: File) => {
    const format = file.name.toLowerCase().endsWith(".csv") ? "csv" : "xlsx";
    const res = await fetch(`/api/portfolio/contractors/import?format=${format}`, {
      method: "POST", credentials: "same-origin", body: file,
      headers: { "Accept-Language": document.documentElement.lang || "en", "Content-Type": "application/octet-stream" },
    });
    if (res.status === 401) onUnauthorized();
    const data = await res.json().catch(() => null);
    if (!res.ok) throw new ApiError(res.status, detail(data, res.status));
    return data as { created: number; updated: number; unchanged: number; errors: string[] };
  },
  pfTemplates: () => request<StageTemplate[]>("GET", "/portfolio/templates"),
  pfAddTemplate: (b: Omit<StageTemplate, "id" | "projects">) => request<StageTemplate>("POST", "/portfolio/templates", b),
  pfSaveTemplate: (id: string, b: Omit<StageTemplate, "id" | "projects">) => request<StageTemplate>("PUT", `/portfolio/templates/${id}`, b),
  pfDeleteTemplate: (id: string) => request<void>("DELETE", `/portfolio/templates/${id}`),
  pfEnableAll: (template_id: string | null) => request<{ enabled: string[] }>("POST", "/portfolio/stage-control/enable-all", { template_id }),
  pfDicts: () => request<PfDict[]>("GET", "/portfolio/dicts"),
  pfAddDict: (kind: string, name: string) => request<PfDict>("POST", "/portfolio/dicts", { kind, name }),
  pfPatchDict: (id: string, b: Partial<PfDict>) => request<PfDict>("PATCH", `/portfolio/dicts/${id}`, b),
  pfDeleteDict: (id: string) => request<void>("DELETE", `/portfolio/dicts/${id}`),
  pfRequests: () => request<ProjectRequest[]>("GET", "/portfolio/requests"),
  pfAddRequest: (b: Record<string, unknown>) => request<ProjectRequest>("POST", "/portfolio/requests", b),
  pfPatchRequest: (id: string, b: Record<string, unknown>) => request<ProjectRequest>("PATCH", `/portfolio/requests/${id}`, b),
  pfRequestStatus: (id: string, status: RequestStatus) => request<ProjectRequest>("POST", `/portfolio/requests/${id}/status`, { status }),
  pfRequestProject: (id: string, b: { key: string; name?: string; is_private: boolean }) =>
    request<ProjectRequest>("POST", `/portfolio/requests/${id}/project`, b),
  pfAudit: (f: { project?: string; entity?: string; before_id?: number }) =>
    request<AuditRow[]>("GET", `/portfolio/audit${qs({ project: f.project, entity: f.entity, before_id: f.before_id ? String(f.before_id) : undefined })}`),
  pfAccess: () => request<PfAccess>("GET", "/portfolio/access"),
  pfGrant: (user_id: string, role: string) => request<unknown>("POST", "/portfolio/access", { user_id, role }),
  pfRevoke: (user_id: string, role: string) => request<void>("DELETE", `/portfolio/access/${user_id}/${role}`),
  pfGrantGroup: (group: string, role: string) => request<unknown>("POST", "/portfolio/access/groups", { group, role }),
  pfRevokeGroup: (id: string) => request<void>("DELETE", `/portfolio/access/groups/${id}`),
};
