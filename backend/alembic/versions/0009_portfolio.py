"""project portfolio: budget by module, contractors, contracts, payments, funding status, stage templates
(stage = cycle), management control, project requests, audit log, analytics views fin_* and project_stage*

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-04 08:00:00
"""
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = '0009'
down_revision = '0008'
branch_labels = None
depends_on = None

MONEY = sa.Numeric(precision=16, scale=2)

# names of codes for reports; the language comes from the portfolio setting report_lang (ru | en)
CODES = [
    ("fin_status", "na", "Не требуется", "Not required"),
    ("fin_status", "review", "На рассмотрении", "Under review"),
    ("fin_status", "planned", "Запланировано", "Planned"),
    ("fin_status", "full", "Полностью обеспечено", "Fully funded"),
    ("fin_status", "partial", "Частично обеспечено", "Partially funded"),
    ("fin_status", "paused", "Приостановлено", "Paused"),
    ("fin_status", "stopped", "Прекращено", "Stopped"),
    ("fin_source", "na", "Не требуется", "Not required"),
    ("fin_source", "budget", "Бюджет", "Budget"),
    ("fin_source", "rnd", "НИОКР", "R&D"),
    ("fin_source", "invest", "Инвестиции", "Investment"),
    ("fin_source", "clarify", "Требует уточнения", "To be clarified"),
    ("fin_source", "undefined", "Не определён", "Not defined"),
    ("contract_status", "draft", "Черновик", "Draft"),
    ("contract_status", "review", "На согласовании", "In approval"),
    ("contract_status", "signed", "Подписан", "Signed"),
    ("contract_status", "done", "Исполнен", "Fulfilled"),
    ("contract_status", "terminated", "Расторгнут", "Terminated"),
    ("health", "done", "Завершён", "Completed"),
    ("health", "no_plan", "Срок не определён", "No planned date"),
    ("health", "overdue", "Со срывом планового срока", "Past the planned date"),
    ("health", "risk", "Под угрозой срыва", "At risk"),
    ("health", "attention", "Требует внимания", "Needs attention"),
    ("health", "on_track", "Идёт по плану", "On track"),
    ("blocker", "none", "Нет", "None"),
    ("blocker", "medium", "Средний", "Medium"),
    ("blocker", "high", "Высокий", "High"),
    ("rag", "red", "Красный", "Red"),
    ("rag", "amber", "Жёлтый", "Amber"),
    ("rag", "green", "Зелёный", "Green"),
    ("fact_source", "manual", "Вручную", "Manual"),
    ("fact_source", "rule", "Правило", "Rule"),
    ("fact_source", "cycle", "Цикл", "Cycle"),
    ("module", "whole", "Проект в целом", "Project as a whole"),
]

SETTING = "(SELECT value ->> '{0}' FROM app_settings WHERE key = 'portfolio')"

FUNCTIONS = f"""
CREATE OR REPLACE FUNCTION portfolio_code_name(p_kind text, p_code text) RETURNS text LANGUAGE sql STABLE AS $$
    SELECT CASE
        WHEN p_kind = 'fin_status' AND p_code = 'review' AND coalesce({SETTING.format('review_name')}, '') <> ''
            THEN {SETTING.format('review_name')}
        WHEN coalesce({SETTING.format('report_lang')}, 'ru') = 'en' THEN c.name_en
        ELSE c.name_ru END
    FROM (SELECT p_kind AS kind, p_code AS code) q
    LEFT JOIN portfolio_codes c ON c.kind = q.kind AND c.code = q.code
$$;
"""

FIN_BUDGET = """
CREATE OR REPLACE VIEW analytics.fin_budget AS
WITH k AS (
    SELECT c.project_id, c.module_id, sum(c.amount) AS contracted, coalesce(sum(pay.paid), 0) AS paid
    FROM contracts c
    LEFT JOIN LATERAL (SELECT sum(pm.amount) AS paid FROM payments pm WHERE pm.contract_id = c.id) pay ON true
    WHERE c.status IN ('signed', 'done')
    GROUP BY c.project_id, c.module_id
), r AS (
    SELECT project_id, module_id FROM budget_lines
    UNION
    SELECT project_id, module_id FROM k
)
SELECT p.id AS project_id, p.key AS project_key, p.name AS project_name,
       r.module_id, coalesce(m.name, portfolio_code_name('module', 'whole')) AS module_name,
       coalesce(b.need_amount, 0) AS need, coalesce(b.approved_amount, 0) AS approved,
       coalesce(k.contracted, 0) AS contracted, coalesce(k.paid, 0) AS paid,
       greatest(greatest(coalesce(b.need_amount, 0), coalesce(k.contracted, 0)) - coalesce(b.approved_amount, 0), 0)
           AS deficit_amount,
       coalesce(b.decision_needed, '') AS decision_needed, coalesce(b.comment, '') AS comment,
       b.updated_at, u.display_name AS updated_by,
       b.id AS budget_line_id, r.module_id IS NULL AS is_whole_project
FROM r
JOIN projects p ON p.id = r.project_id
LEFT JOIN modules m ON m.id = r.module_id
LEFT JOIN budget_lines b ON b.project_id = r.project_id AND b.module_id IS NOT DISTINCT FROM r.module_id
LEFT JOIN k ON k.project_id = r.project_id AND k.module_id IS NOT DISTINCT FROM r.module_id
LEFT JOIN users u ON u.id = b.updated_by_id
"""

FIN_PROJECT = f"""
CREATE OR REPLACE VIEW analytics.fin_project AS
WITH b AS (
    SELECT project_id, sum(need_amount) AS need, sum(approved_amount) AS approved FROM budget_lines GROUP BY project_id
), k AS (
    SELECT c.project_id,
           coalesce(sum(c.amount) FILTER (WHERE c.status IN ('signed', 'done')), 0) AS contracted,
           count(*) FILTER (WHERE c.status IN ('signed', 'done')) AS contracts_count,
           string_agg(DISTINCT ct.name, ', ' ORDER BY ct.name) FILTER (WHERE c.status IN ('signed', 'done'))
               AS contractors
    FROM contracts c JOIN contractors ct ON ct.id = c.contractor_id
    GROUP BY c.project_id
), pay AS (
    SELECT c.project_id, sum(pm.amount) AS paid, max(pm.paid_on) AS last_pay_date
    FROM payments pm JOIN contracts c ON c.id = pm.contract_id
    WHERE c.status IN ('signed', 'done')
    GROUP BY c.project_id
), base AS (
    SELECT p.id AS project_id, p.key AS project_key, p.name AS project_name, p.archived,
           coalesce(b.need, 0) AS need, coalesce(b.approved, 0) AS approved,
           coalesce(k.contracted, 0) AS contracted, coalesce(pay.paid, 0) AS paid,
           coalesce(k.contracts_count, 0) AS contracts_count, k.contractors,
           (b.project_id IS NOT NULL OR k.project_id IS NOT NULL) AS has_finance, pay.last_pay_date,
           pp.fin_status AS manual_status, pp.fin_source AS manual_source, coalesce(pp.fin_status_note, '') AS fin_note,
           coalesce(pp.on_control, false) AS on_control, pp.control_set_at
    FROM projects p
    LEFT JOIN b ON b.project_id = p.id
    LEFT JOIN k ON k.project_id = p.id
    LEFT JOIN pay ON pay.project_id = p.id
    LEFT JOIN project_portfolio pp ON pp.project_id = p.id
), calc AS (
    SELECT base.*, greatest(need, contracted) AS actual_need,
           CASE WHEN greatest(need, contracted) <= 0 THEN 'na'
                WHEN approved = 0 THEN 'planned'
                WHEN approved >= greatest(need, contracted) THEN 'full'
                ELSE 'partial' END AS auto_status,
           CASE WHEN need > 0 OR approved > 0 OR contracted > 0 THEN 'undefined' ELSE 'na' END AS auto_source
    FROM base
)
SELECT project_id, project_key, project_name, need, approved, contracted, paid,
       greatest(approved - contracted, 0) AS approved_not_contracted,
       greatest(need - approved, 0) AS need_not_approved,
       contracted - paid AS contracted_not_paid,
       contracts_count, contractors, has_finance, last_pay_date,
       coalesce(manual_status, auto_status) AS fin_status,
       portfolio_code_name('fin_status', coalesce(manual_status, auto_status)) AS fin_status_name,
       manual_status IS NOT NULL AS fin_status_manual,
       coalesce(manual_source, auto_source) AS fin_source,
       portfolio_code_name('fin_source', coalesce(manual_source, auto_source)) AS fin_source_name,
       manual_source IS NOT NULL AS fin_source_manual,
       greatest(actual_need - approved, 0) AS deficit_amount,
       greatest(contracted - greatest(need, approved), 0) AS contract_overrun,
       actual_need, auto_status AS fin_status_auto, auto_source AS fin_source_auto, fin_note,
       coalesce(manual_status, auto_status) IN ('planned', 'partial') AS is_unfunded,
       contracted > approved AS has_mismatch, contracted - approved AS fin_overrun,
       on_control, control_set_at, archived,
       coalesce({SETTING.format('currency')}, 'USD') AS currency
FROM calc
"""

FIN_CONTRACT = """
CREATE OR REPLACE VIEW analytics.fin_contract AS
SELECT c.id AS contract_id, p.id AS project_id, p.key AS project_key, p.name AS project_name,
       c.module_id, coalesce(m.name, portfolio_code_name('module', 'whole')) AS module_name,
       c.contractor_id, ct.name AS contractor_name, ct.tax_id AS contractor_tax_id,
       c.number, c.signed_on, c.ends_on, c.amount, c.vat_included,
       c.status, portfolio_code_name('contract_status', c.status) AS status_name,
       c.status IN ('signed', 'done') AS is_contracted,
       coalesce(pay.paid, 0) AS paid_amount, c.amount - coalesce(pay.paid, 0) AS unpaid_amount, pay.last_pay_date,
       c.comment, c.created_at
FROM contracts c
JOIN projects p ON p.id = c.project_id
JOIN contractors ct ON ct.id = c.contractor_id
LEFT JOIN modules m ON m.id = c.module_id
LEFT JOIN LATERAL (SELECT sum(pm.amount) AS paid, max(pm.paid_on) AS last_pay_date
                   FROM payments pm WHERE pm.contract_id = c.id) pay ON true
"""

FIN_PAYMENT = """
CREATE OR REPLACE VIEW analytics.fin_payment AS
SELECT pm.id AS payment_id, c.id AS contract_id, c.number AS contract_number, p.id AS project_id,
       p.key AS project_key, c.module_id, coalesce(m.name, portfolio_code_name('module', 'whole')) AS module_name,
       pm.paid_on, pm.amount, pm.comment, ct.name AS contractor_name, c.status AS contract_status,
       u.display_name AS created_by, pm.created_at
FROM payments pm
JOIN contracts c ON c.id = pm.contract_id
JOIN projects p ON p.id = c.project_id
JOIN contractors ct ON ct.id = c.contractor_id
LEFT JOIN modules m ON m.id = c.module_id
LEFT JOIN users u ON u.id = pm.created_by_id
"""

# Which projects are on stage control and with which template. Manual on/off beats the scope mode; the template
# is the manual one, else the first active template whose label the project has, else the default one.
PROJECT_CONTROL = f"""
CREATE OR REPLACE VIEW analytics.project_control AS
WITH s AS (
    SELECT coalesce({SETTING.format('scope_mode')}, 'all') AS mode,
           lower(coalesce({SETTING.format('scope_label')}, '')) AS label
), pl AS (
    SELECT p.id AS project_id, ARRAY(SELECT lower(x) FROM unnest(coalesce(pp.labels, '{{}}')) x) AS labels
    FROM projects p LEFT JOIN project_portfolio pp ON pp.project_id = p.id
)
SELECT p.id AS project_id, p.key AS project_key, p.name AS project_name, p.archived,
       coalesce(pp.labels, '{{}}') AS labels,
       CASE WHEN pp.stage_control IS NOT NULL THEN pp.stage_control
            WHEN p.archived THEN false
            WHEN s.mode = 'all' THEN true
            ELSE (s.label <> '' AND s.label = ANY(pl.labels))
                 OR EXISTS (SELECT 1 FROM stage_templates t
                            WHERE t.is_active AND t.label IS NOT NULL AND lower(t.label) = ANY(pl.labels)) END
           AS stage_control,
       pp.stage_control IS NOT NULL AS stage_control_manual,
       coalesce(pp.stage_template_id,
                (SELECT t.id FROM stage_templates t
                 WHERE t.is_active AND t.label IS NOT NULL AND lower(t.label) = ANY(pl.labels)
                 ORDER BY t.position, t.name LIMIT 1),
                (SELECT t.id FROM stage_templates t WHERE t.is_default LIMIT 1)) AS template_id,
       pp.stage_template_id IS NOT NULL AS template_manual,
       coalesce(pp.on_control, false) AS on_control, pp.control_set_at
FROM projects p
CROSS JOIN s
JOIN pl ON pl.project_id = p.id
LEFT JOIN project_portfolio pp ON pp.project_id = p.id
"""

# Fact of a stage, by priority: manual; date of the auto rule; closing of the last issue of the cycle (all closed);
# an empty cycle counts as passed after its end date; an auto rule met without a date -> today.
PROJECT_STAGE = """
CREATE OR REPLACE VIEW analytics.project_stage AS
WITH st AS (
    SELECT c.project_id, c.project_key, c.project_name, t.id AS template_id, t.name AS template_name,
           d.id AS stage_def_id, d.name AS stage_name, d.rule, coalesce(d.weight, 1) AS weight,
           row_number() OVER (PARTITION BY c.project_id ORDER BY d.position, d.name)::int AS stage_no,
           sp.id AS cycle_id, sp.name AS cycle_name, sp.start_date AS cycle_start, sp.end_date AS cycle_end,
           coalesce(o.plan_date, sp.end_date) AS plan_date, o.plan_date AS plan_manual, o.fact_date AS fact_manual,
           coalesce(o.skipped, false) AS is_skipped, coalesce(o.note, '') AS note,
           c.on_control, c.control_set_at,
           CASE d.rule
               WHEN 'need' THEN (SELECT coalesce(sum(b.need_amount), 0) > 0
                                 FROM budget_lines b WHERE b.project_id = c.project_id)
               WHEN 'approved' THEN (SELECT coalesce(sum(b.need_amount), 0) > 0
                                            AND coalesce(sum(b.approved_amount), 0) >= coalesce(sum(b.need_amount), 0)
                                     FROM budget_lines b WHERE b.project_id = c.project_id)
               WHEN 'contract' THEN EXISTS (SELECT 1 FROM contracts k
                                            WHERE k.project_id = c.project_id AND k.status IN ('signed', 'done'))
               ELSE false END AS rule_met,
           CASE WHEN d.rule = 'contract' THEN (SELECT min(k.signed_on) FROM contracts k
                                               WHERE k.project_id = c.project_id AND k.status IN ('signed', 'done'))
                END AS rule_date,
           ci.issues_total, ci.issues_open, ci.last_closed
    FROM analytics.project_control c
    JOIN stage_templates t ON t.id = c.template_id
    JOIN stage_defs d ON d.template_id = t.id AND d.is_active
    LEFT JOIN sprints sp ON sp.project_id = c.project_id AND sp.stage_def_id = d.id
    LEFT JOIN stage_overrides o ON o.project_id = c.project_id AND o.stage_def_id = d.id
    LEFT JOIN LATERAL (
        SELECT count(i.id) AS issues_total,
               count(i.id) FILTER (WHERE s.category NOT IN ('done', 'cancelled')) AS issues_open,
               (max(coalesce(i.completed_at, i.updated_at)) AT TIME ZONE 'UTC')::date AS last_closed
        FROM issues i JOIN states s ON s.id = i.state_id WHERE i.sprint_id = sp.id
    ) ci ON true
    WHERE c.stage_control
), f AS (
    SELECT st.*,
           CASE WHEN is_skipped THEN NULL
                WHEN fact_manual IS NOT NULL THEN fact_manual
                WHEN rule_met AND rule_date IS NOT NULL THEN rule_date
                WHEN issues_total > 0 AND issues_open = 0 THEN last_closed
                WHEN cycle_id IS NOT NULL AND issues_total = 0 AND cycle_end < current_date THEN cycle_end
                WHEN rule_met THEN current_date END AS fact_date,
           CASE WHEN is_skipped THEN NULL
                WHEN fact_manual IS NOT NULL THEN 'manual'
                WHEN rule_met AND rule_date IS NOT NULL THEN 'rule'
                WHEN issues_total > 0 AND issues_open = 0 THEN 'cycle'
                WHEN cycle_id IS NOT NULL AND issues_total = 0 AND cycle_end < current_date THEN 'cycle'
                WHEN rule_met THEN 'rule' END AS fact_source
    FROM st
)
SELECT project_id, project_key, stage_no, stage_name, template_id, template_name, plan_date, fact_date,
       fact_date IS NOT NULL AS is_done, is_skipped, fact_source,
       CASE WHEN is_skipped THEN NULL
            WHEN fact_date IS NOT NULL AND plan_date IS NOT NULL THEN fact_date - plan_date
            WHEN fact_date IS NULL AND plan_date < current_date THEN current_date - plan_date END AS delay_days,
       note, cycle_id, cycle_name, on_control,
       stage_def_id, rule, weight, cycle_start, cycle_end, plan_manual, fact_manual, project_name,
       portfolio_code_name('fact_source', fact_source) AS fact_source_name, issues_total, issues_open
FROM f
"""

PROJECT_STAGE_SUMMARY = """
CREATE OR REPLACE VIEW analytics.project_stage_summary AS
WITH st AS (SELECT * FROM analytics.project_stage),
agg AS (
    SELECT project_id, count(*)::int AS stages_total,
           count(*) FILTER (WHERE is_done OR is_skipped)::int AS stages_done,
           round(avg(fact_date - plan_date) FILTER (WHERE is_done AND plan_date IS NOT NULL))::int AS avg_delay,
           bool_or(NOT is_done AND NOT is_skipped AND plan_date IS NULL) AS has_unplanned,
           sum(weight) FILTER (WHERE NOT is_skipped) AS w_total,
           sum(weight) FILTER (WHERE is_done) AS w_done,
           sum(weight) FILTER (WHERE NOT is_skipped AND plan_date <= current_date) AS w_planned
    FROM st GROUP BY project_id
), cur AS (
    SELECT DISTINCT ON (project_id) project_id, stage_no AS current_stage_no, stage_name AS current_stage,
           plan_date AS current_plan
    FROM st WHERE NOT is_done AND NOT is_skipped ORDER BY project_id, stage_no
), lst AS (
    SELECT DISTINCT ON (project_id) project_id, plan_date AS plan_end, fact_date AS last_fact
    FROM st WHERE NOT is_skipped ORDER BY project_id, stage_no DESC
), base AS (
    SELECT c.project_id, c.project_key, c.project_name, c.template_id, t.name AS template_name,
           coalesce(a.stages_total, 0) AS stages_total, coalesce(a.stages_done, 0) AS stages_done,
           cur.current_stage_no, cur.current_stage, cur.current_plan, lst.plan_end,
           coalesce(a.avg_delay, 0) AS avg_delay,
           greatest(0, coalesce(a.avg_delay, 0), coalesce(current_date - cur.current_plan, 0)) AS pace,
           coalesce(a.stages_total, 0) > 0 AND cur.project_id IS NULL AS all_done,
           coalesce(a.has_unplanned, false) AS has_unplanned, lst.last_fact,
           CASE WHEN a.w_planned > 0 THEN round(coalesce(a.w_done, 0) / a.w_planned, 2) END AS spi,
           CASE WHEN a.w_total > 0 THEN round(coalesce(a.w_done, 0) / a.w_total, 3) END AS readiness,
           c.on_control, c.control_set_at
    FROM analytics.project_control c
    JOIN stage_templates t ON t.id = c.template_id
    LEFT JOIN agg a ON a.project_id = c.project_id
    LEFT JOIN cur ON cur.project_id = c.project_id
    LEFT JOIN lst ON lst.project_id = c.project_id
    WHERE c.stage_control
), h AS (
    SELECT base.*,
           CASE WHEN all_done THEN last_fact WHEN plan_end IS NOT NULL THEN plan_end + pace END AS forecast_end,
           CASE WHEN all_done THEN greatest(0, coalesce(last_fact - plan_end, 0)) ELSE pace END AS slip_days,
           CASE WHEN all_done THEN 'done'
                WHEN plan_end IS NULL THEN 'no_plan'
                WHEN current_date > plan_end THEN 'overdue'
                WHEN pace > 0 THEN 'risk'
                WHEN has_unplanned OR current_plan <= current_date + 7 THEN 'attention'
                ELSE 'on_track' END AS health
    FROM base
)
SELECT h.project_id, h.project_key, h.project_name, h.template_id, h.template_name,
       h.stages_total, h.stages_done, h.current_stage_no, h.current_stage, h.current_plan, h.plan_end,
       h.avg_delay, h.pace, h.forecast_end, h.slip_days, h.health, portfolio_code_name('health', h.health) AS health_name,
       f.fin_status, f.fin_status_name, f.fin_status_manual, f.fin_note, f.is_unfunded,
       f.deficit_amount AS fin_deficit, f.need, f.approved, f.contracted, f.fin_overrun, f.has_mismatch,
       f.fin_source, f.fin_source_name, h.on_control, h.control_set_at,
       pp.blocker, coalesce(pp.problem, '') AS problem, coalesce(pp.decision_needed, '') AS decision_needed,
       pp.baseline_end, h.forecast_end - pp.baseline_end AS baseline_shift,
       dir.name AS direction, cust.name AS customer, pp.start_date, h.spi, h.readiness,
       CASE WHEN pp.blocker = 'high' OR f.deficit_amount > 0 OR h.slip_days > 30 THEN 'red'
            WHEN pp.blocker = 'medium' OR f.fin_status = 'review' OR f.fin_source = 'clarify'
                 OR h.slip_days BETWEEN 1 AND 30 THEN 'amber'
            ELSE 'green' END AS rag
FROM h
JOIN analytics.fin_project f ON f.project_id = h.project_id
LEFT JOIN project_portfolio pp ON pp.project_id = h.project_id
LEFT JOIN portfolio_dicts dir ON dir.id = pp.direction_id
LEFT JOIN portfolio_dicts cust ON cust.id = pp.customer_id
"""

VIEWS = ["project_stage_summary", "project_stage", "project_control", "fin_payment", "fin_contract", "fin_project",
         "fin_budget"]


def upgrade() -> None:
    op.create_table('portfolio_codes',
    sa.Column('kind', sa.String(length=20), nullable=False),
    sa.Column('code', sa.String(length=20), nullable=False),
    sa.Column('name_ru', sa.String(length=100), nullable=False),
    sa.Column('name_en', sa.String(length=100), nullable=False),
    sa.PrimaryKeyConstraint('kind', 'code'),
    )
    op.bulk_insert(sa.table('portfolio_codes', sa.column('kind'), sa.column('code'), sa.column('name_ru'),
                            sa.column('name_en')),
                   [dict(kind=k, code=c, name_ru=ru, name_en=en) for k, c, ru, en in CODES])
    op.create_table('budget_lines',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('project_id', sa.UUID(), nullable=False),
    sa.Column('module_id', sa.UUID(), nullable=True),
    sa.Column('need_amount', MONEY, nullable=False),
    sa.Column('approved_amount', MONEY, nullable=False),
    sa.Column('decision_needed', sa.Text(), nullable=False),
    sa.Column('comment', sa.Text(), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_by_id', sa.UUID(), nullable=True),
    sa.CheckConstraint('need_amount >= 0 AND approved_amount >= 0', name='ck_budget_lines_amounts'),
    sa.ForeignKeyConstraint(['module_id'], ['modules.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['updated_by_id'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_budget_lines_project_id'), 'budget_lines', ['project_id'], unique=False)
    # one line per (project, module) where NULL ("project as a whole") is one value; works on PostgreSQL 14 too
    op.execute("CREATE UNIQUE INDEX uq_budget_lines_project_module ON budget_lines "
               "(project_id, coalesce(module_id, '00000000-0000-0000-0000-000000000000'::uuid))")
    op.create_table('contractors',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('name', sa.String(length=300), nullable=False),
    sa.Column('tax_id', sa.String(length=40), nullable=True),
    sa.Column('external_id', sa.String(length=100), nullable=True),
    sa.Column('contact', sa.Text(), nullable=False),
    sa.Column('note', sa.Text(), nullable=False),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('source', sa.String(length=10), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('external_id'),
    )
    op.create_index(op.f('ix_contractors_tax_id'), 'contractors', ['tax_id'], unique=False)
    op.create_table('contracts',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('project_id', sa.UUID(), nullable=False),
    sa.Column('module_id', sa.UUID(), nullable=True),
    sa.Column('contractor_id', sa.UUID(), nullable=False),
    sa.Column('number', sa.String(length=100), nullable=False),
    sa.Column('signed_on', sa.Date(), nullable=True),
    sa.Column('ends_on', sa.Date(), nullable=True),
    sa.Column('amount', MONEY, nullable=False),
    sa.Column('vat_included', sa.Boolean(), nullable=False),
    sa.Column('status', sa.String(length=12), nullable=False),
    sa.Column('comment', sa.Text(), nullable=False),
    sa.Column('created_by_id', sa.UUID(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint('amount >= 0', name='ck_contracts_amount'),
    sa.CheckConstraint('length(trim(number)) > 0', name='ck_contracts_number'),
    sa.CheckConstraint("status IN ('draft','review','signed','done','terminated')", name='ck_contracts_status'),
    sa.ForeignKeyConstraint(['contractor_id'], ['contractors.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['module_id'], ['modules.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_contracts_contractor_id'), 'contracts', ['contractor_id'], unique=False)
    op.create_index(op.f('ix_contracts_project_id'), 'contracts', ['project_id'], unique=False)
    op.create_table('payments',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('contract_id', sa.UUID(), nullable=False),
    sa.Column('paid_on', sa.Date(), nullable=False),
    sa.Column('amount', MONEY, nullable=False),
    sa.Column('comment', sa.Text(), nullable=False),
    sa.Column('created_by_id', sa.UUID(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint('amount > 0', name='ck_payments_amount'),
    # a project can be deleted with its contracts; deleting one contract with payments is refused by the API
    sa.ForeignKeyConstraint(['contract_id'], ['contracts.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_payments_contract_id'), 'payments', ['contract_id'], unique=False)
    op.create_table('portfolio_dicts',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('kind', sa.String(length=20), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('kind', 'name'),
    )
    op.create_table('stage_templates',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('name', sa.String(length=120), nullable=False),
    sa.Column('label', sa.String(length=60), nullable=True),
    sa.Column('is_default', sa.Boolean(), nullable=False),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('position', sa.Integer(), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('name'),
    )
    op.execute("CREATE UNIQUE INDEX uq_stage_templates_default ON stage_templates (is_default) WHERE is_default")
    op.create_table('stage_defs',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('template_id', sa.UUID(), nullable=False),
    sa.Column('position', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=100), nullable=False),
    sa.Column('rule', sa.String(length=10), nullable=True),
    sa.Column('weight', sa.Numeric(precision=6, scale=3), nullable=True),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.CheckConstraint("rule IS NULL OR rule IN ('need','approved','contract')", name='ck_stage_defs_rule'),
    sa.ForeignKeyConstraint(['template_id'], ['stage_templates.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_stage_defs_template_id'), 'stage_defs', ['template_id'], unique=False)
    op.add_column('sprints', sa.Column('stage_def_id', sa.UUID(), nullable=True))
    op.add_column('sprints', sa.Column('external_source', sa.String(length=40), nullable=True))
    op.create_foreign_key('fk_sprints_stage_def_id', 'sprints', 'stage_defs', ['stage_def_id'], ['id'],
                          ondelete='SET NULL')
    op.execute("CREATE UNIQUE INDEX uq_sprints_project_stage ON sprints (project_id, stage_def_id) "
               "WHERE stage_def_id IS NOT NULL")
    op.create_table('project_requests',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('title', sa.String(length=200), nullable=False),
    sa.Column('pm_id', sa.UUID(), nullable=True),
    sa.Column('direction_id', sa.UUID(), nullable=True),
    sa.Column('customer_id', sa.UUID(), nullable=True),
    sa.Column('labels', postgresql.ARRAY(sa.String(length=60)), nullable=False),
    sa.Column('justification', sa.Text(), nullable=False),
    sa.Column('need_estimate', MONEY, nullable=True),
    sa.Column('status', sa.String(length=10), nullable=False),
    sa.Column('project_id', sa.UUID(), nullable=True),
    sa.Column('created_by_id', sa.UUID(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('decided_by_id', sa.UUID(), nullable=True),
    sa.Column('decided_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("status IN ('draft','review','approved','rejected')", name='ck_project_requests_status'),
    sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['customer_id'], ['portfolio_dicts.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['decided_by_id'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['direction_id'], ['portfolio_dicts.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['pm_id'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id'),
    )
    op.create_table('project_portfolio',
    sa.Column('project_id', sa.UUID(), nullable=False),
    sa.Column('labels', postgresql.ARRAY(sa.String(length=60)), nullable=False),
    sa.Column('fin_status', sa.String(length=10), nullable=True),
    sa.Column('fin_status_note', sa.String(length=500), nullable=False),
    sa.Column('fin_source', sa.String(length=10), nullable=True),
    sa.Column('on_control', sa.Boolean(), nullable=False),
    sa.Column('control_set_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('control_set_by_id', sa.UUID(), nullable=True),
    sa.Column('stage_control', sa.Boolean(), nullable=True),
    sa.Column('stage_template_id', sa.UUID(), nullable=True),
    sa.Column('blocker', sa.String(length=10), nullable=False),
    sa.Column('problem', sa.Text(), nullable=False),
    sa.Column('decision_needed', sa.Text(), nullable=False),
    sa.Column('baseline_end', sa.Date(), nullable=True),
    sa.Column('baseline_set_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('direction_id', sa.UUID(), nullable=True),
    sa.Column('customer_id', sa.UUID(), nullable=True),
    sa.Column('start_date', sa.Date(), nullable=True),
    sa.Column('request_id', sa.UUID(), nullable=True),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("fin_status IS NULL OR fin_status IN ('na','review','planned','full','partial','paused',"
                       "'stopped')", name='ck_project_portfolio_status'),
    sa.CheckConstraint("fin_source IS NULL OR fin_source IN ('na','budget','rnd','invest','clarify')",
                       name='ck_project_portfolio_source'),
    sa.CheckConstraint("blocker IN ('none','medium','high')", name='ck_project_portfolio_blocker'),
    sa.ForeignKeyConstraint(['control_set_by_id'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['customer_id'], ['portfolio_dicts.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['direction_id'], ['portfolio_dicts.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['request_id'], ['project_requests.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['stage_template_id'], ['stage_templates.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('project_id'),
    )
    op.create_table('stage_overrides',
    sa.Column('project_id', sa.UUID(), nullable=False),
    sa.Column('stage_def_id', sa.UUID(), nullable=False),
    sa.Column('plan_date', sa.Date(), nullable=True),
    sa.Column('fact_date', sa.Date(), nullable=True),
    sa.Column('skipped', sa.Boolean(), nullable=False),
    sa.Column('note', sa.Text(), nullable=False),
    sa.Column('updated_by_id', sa.UUID(), nullable=True),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['stage_def_id'], ['stage_defs.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['updated_by_id'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('project_id', 'stage_def_id'),
    )
    op.create_table('project_deputies',
    sa.Column('project_id', sa.UUID(), nullable=False),
    sa.Column('user_id', sa.UUID(), nullable=False),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('project_id', 'user_id'),
    )
    op.create_table('audit_log',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('entity', sa.String(length=30), nullable=False),
    sa.Column('entity_id', sa.String(length=64), nullable=False),
    sa.Column('project_id', sa.UUID(), nullable=True),
    sa.Column('action', sa.String(length=10), nullable=False),
    sa.Column('changes', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('actor_id', sa.UUID(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['actor_id'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_audit_log_created_at'), 'audit_log', ['created_at'], unique=False)
    op.create_index(op.f('ix_audit_log_project_id'), 'audit_log', ['project_id'], unique=False)

    op.execute(FUNCTIONS)
    for sql in (FIN_BUDGET, FIN_PROJECT, FIN_CONTRACT, FIN_PAYMENT, PROJECT_CONTROL, PROJECT_STAGE,
                PROJECT_STAGE_SUMMARY):
        op.execute(sql)


def downgrade() -> None:
    for v in VIEWS:
        op.execute(f"DROP VIEW IF EXISTS analytics.{v}")
    op.execute("DROP FUNCTION IF EXISTS portfolio_code_name(text, text)")
    op.execute("DELETE FROM roles WHERE builtin AND key IN ('portfolio_admin', 'financier', 'observer')")
    op.drop_index(op.f('ix_audit_log_project_id'), table_name='audit_log')
    op.drop_index(op.f('ix_audit_log_created_at'), table_name='audit_log')
    op.drop_table('audit_log')
    op.drop_table('project_deputies')
    op.drop_table('stage_overrides')
    op.drop_table('project_portfolio')
    op.drop_table('project_requests')
    op.execute("DROP INDEX IF EXISTS uq_sprints_project_stage")
    op.drop_constraint('fk_sprints_stage_def_id', 'sprints', type_='foreignkey')
    op.drop_column('sprints', 'external_source')
    op.drop_column('sprints', 'stage_def_id')
    op.drop_index(op.f('ix_stage_defs_template_id'), table_name='stage_defs')
    op.drop_table('stage_defs')
    op.drop_table('stage_templates')
    op.drop_table('portfolio_dicts')
    op.drop_index(op.f('ix_payments_contract_id'), table_name='payments')
    op.drop_table('payments')
    op.drop_index(op.f('ix_contracts_project_id'), table_name='contracts')
    op.drop_index(op.f('ix_contracts_contractor_id'), table_name='contracts')
    op.drop_table('contracts')
    op.drop_index(op.f('ix_contractors_tax_id'), table_name='contractors')
    op.drop_table('contractors')
    op.execute("DROP INDEX IF EXISTS uq_budget_lines_project_module")
    op.drop_index(op.f('ix_budget_lines_project_id'), table_name='budget_lines')
    op.drop_table('budget_lines')
    op.drop_table('portfolio_codes')
