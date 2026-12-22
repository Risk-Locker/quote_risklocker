# Project Knowledge Base Index (`START-HERE.md`)

> Progressive-disclosure entry point for `docs/` (**Project Knowledge Base**), paired with the portable **Agent Harness** (`.agents/`). Read this before inspecting or modifying the application codebase.

External chat tools without workspace access should be given this file plus the needed topic docs before working on the project.

## 1. Working Sequence

1. Read the current request and `AGENTS.md`.
2. Assess whether the active conversation already has accurate, sufficient project context.
3. Read `docs/core/STATE.md` only when current sprint state, active invariants, or recent changes are relevant.
4. Use the routing table below to read only the necessary topic documents and the relevant implementation files. The generated code map (`docs/generated/CODEBASE-MAP.md`) and Graphify AST hub report (`docs/generated/GRAPH_REPORT.md`) are navigation aids, not substitutes for code inspection.
5. Implement or investigate the requested work, then run the narrowest meaningful verification.
6. Before responding, reconcile the documents affected by durable project knowledge. Append a 1-2 line log entry to `docs/core/STATE.md`.

## 2. Prompt Routing Table

| Request area | Read first | Then inspect |
| :--- | :--- | :--- |
| General orientation or unclear scope | `docs/core/STATE.md`, `docs/domain/PROJECT-CONTEXT.md`, `docs/architecture/STRUCTURE.md` | `docs/generated/CODEBASE-MAP.md` |
| SaaS Architecture, Data Integrity & Scalability | `docs/domain/SAAS-BLUEPRINT.md`, `docs/architecture/ARCHITECTURE.md` | models, migrations, services, API contracts |
| Visual whole-project overview | `docs/domain/PROJECT-DIAGRAM.md` | linked topic documents and implementation files |
| Product design intent, personas, UX philosophy | `docs/domain/DESIGN-INTENT.md` | `docs/domain/PROJECT-CONTEXT.md`, `docs/architecture/DESIGN-SYSTEM.md` |
| Product behavior, roles, workflow, accuracy | `docs/domain/BUSINESS-RULES.md` | relevant routes, services, tests |
| Frontend, UX, accessibility, template editor | `docs/architecture/DESIGN-SYSTEM.md`, `docs/architecture/STRUCTURE.md` | relevant Next.js routes and components |
| Backend, API, authentication, authorization | `docs/architecture/ARCHITECTURE.md`, `docs/architecture/API-CONTRACT.md` | routes, services, RBAC, tests |
| Extraction or review values | `docs/domain/BUSINESS-RULES.md`, `docs/architecture/ARCHITECTURE.md` | extraction modules, fixtures, regression tests |
| Templates or PDF generation | `docs/domain/BUSINESS-RULES.md`, `docs/architecture/ARCHITECTURE.md`, `docs/architecture/DESIGN-SYSTEM.md`, `docs/architecture/REFERENCES.md` | renderer, template config, builder, assets |
| Database, Supabase, storage, migrations | `docs/architecture/ARCHITECTURE.md`, `docs/architecture/OPERATIONS.md` | models, migrations, storage services |
| Insurer benefit catalogs, packages, matrix | `docs/domain/benefits/BENEFITS-CONFIGURATION.md`, `docs/domain/benefits/CATALOG-AUDIT-REPORT.md`, `docs/domain/benefits/INSURER-CATALOG-DETAILS.md`, `docs/benefits/concise/all_benefits.md`, `docs/benefits/concise/company_all_benefits-v4.md` | seed scripts, benefit_setup_service, builder |
| Testing, failures, regression coverage | `docs/architecture/TESTING.md` | relevant tests and implementation |
| Non-Motor portal architecture, Vision extraction & benchmark corpus | `docs/non-motor/00-NON-MOTOR-ARCHITECTURE-AND-ISOLATION.md`, `docs/non-motor/01-EXTRACTION-SCHEMA-AND-VISION-RULES.md`, `docs/non-motor/02-SAMPLE-CORPUS-AND-DIFF-BENCHMARK.md` | `backend/app/non_motor/`, `migrations_non_motor/`, `frontend/src/components/non-motor/` |
| Environment, local run, deployment, retention | `docs/architecture/OPERATIONS.md`, `docs/architecture/SETUP.md` | config and command scripts |
| Deployment, VPS, subdomains, infrastructure | `docs/architecture/SETUP.md` | `docs/architecture/OPERATIONS.md` env tables |
| Commit, push, publish branch, or deploy pre-flight | `docs/architecture/TESTING.md`, `docs/core/INSTRUCTIONS.md` | `AGENTS.md`, `.github/workflows/deploy.yml` |
| How the owner talks / how to interpret him | `docs/core/INSTRUCTIONS.md` | `AGENTS.md` interaction rules |
| Recent work, active snapshot | `docs/core/STATE.md` | files cited in the latest entries |
| Enterprise audit & v30.1 freeze planning | `docs/change/00-master-index-and-roadmap/2026-11-10_18-09__master-index-and-roadmap__a-to-z-site-inventory-and-phased-execution-plan.md` | relevant domain/module dossier in `docs/change/` |
| Historical work & past decisions archive | `docs/history/MEMORY-2026-08.md`, `docs/history/CHANGELOG-V6-V26.md` | historical entries by date / version |
| Skill selection, vault tiers, plugins & freshness gates | `docs/core/SKILLS.md`, `docs/generated/SKILLS-INDEX.md` | target `.agents/skills/`, `.agents/plugins/`, or `skills-vault/` |
| SDLC, Core Use Cases & Architecture Analysis | `docs/SDLC/SYSTEM-ANALYSIS-AND-CORE-USECASES.md` | relevant domain routes & services |
| Full-system audit, domino impact, testing & corpus | `docs/testing/00-SYSTEM-MAP-AND-DOMINO-CHAINS.md`, `docs/testing/06-AUDIT-ORCHESTRATION-PROTOCOL.md` | `01-SUPER-ADMIN-AND-STAFF-USE-CASES.md`, `02-INSURER-CORPUS-COMBINATION-MATRIX.md`, `03-GROUND-TRUTH-SCHEMA-AND-REEXTRACT-RULES.md`, `05-VISUAL-PROOF-AND-DEFECT-STANDARD.md` |
| Vehicle value issues / noted wrong comparison values | `docs/testing/07-OPEN-VEHICLE-VALUE-ISSUES-WATCHLIST.md` | `commands/repair-stale-comparison-entries.py` |
| Database constraints & integrity checks | `docs/testing/04-DATABASE-CONSTRAINTS-AND-INTEGRITY-CATALOG.md` | `backend/app/models/tables.py`, `migrations/`, `tests/security/test_postgres_schema_contracts.py` |
| Feature feasibility / "should we add X?" gate | `.agents/skills/product-and-system-impact-gate/SKILL.md`, `docs/testing/00-SYSTEM-MAP-AND-DOMINO-CHAINS.md` | `docs/testing/04-DATABASE-CONSTRAINTS-AND-INTEGRITY-CATALOG.md`, `docs/domain/SAAS-BLUEPRINT.md` |

## 3. Documentation Registry (3-Tier Structure)

### Tier 1: Core Context & Working Memory (`docs/core/`)
| Document | Purpose | Update when |
| :--- | :--- | :--- |
| `docs/core/START-HERE.md` | Progressive-disclosure index & doc registry | Any document is added, moved, or removed |
| `docs/core/INSTRUCTIONS.md` | How the owner talks and how agents must interpret requests | Owner expresses a new interaction preference |
| `docs/core/SKILLS.md` | Agent Skills routing & Cold Archive contract | Skill workflow or vault rules change |
| `docs/core/STATE.md` | Active working memory (<80 lines) & recent sprint log | After every interaction; rotate old logs to `docs/history/` |

### Tier 2: Architecture & Operations (`docs/architecture/`)
| Document | Purpose | Update when |
| :--- | :--- | :--- |
| `docs/architecture/ARCHITECTURE.md` | System boundaries, service architecture & data flows | Services, storage, or integrations change |
| `docs/architecture/API-CONTRACT.md` | HTTP route contracts, auth & file access | API endpoints, payloads, or auth contracts change |
| `docs/architecture/DESIGN-SYSTEM.md` | UI design tokens, typography & canvas layout rules | Visual styling, tokens, or canvas rules change |
| `docs/architecture/OPERATIONS.md` | Runtime configuration, env vars & runbook | Environment variables, scripts, or DB migrations change |
| `docs/architecture/SETUP.md` | Deployment runbook (VPS, Nginx, PM2, DB, SSL) | VPS or infrastructure setup changes |
| `docs/architecture/STRUCTURE.md` | Curated repository guide & ownership map | File or directory additions / deletions occur |
| `docs/architecture/TESTING.md` | Test strategy, test suites & CI/CD gates | Coverage expectations or test commands change |
| `docs/architecture/REFERENCES.md` | Asset policy & runtime reference boundaries | Asset paths or storage rules change |
| `docs/architecture/DYNAMIC-AUTO-FIT-PLAN.md` | Dynamic benefit auto-fit & multi-line title layout plan | Layout engine formulas or benefit grid scaling rules change |


### Tier 3: Domain & Business Specs (`docs/domain/`)
| Document | Purpose | Update when |
| :--- | :--- | :--- |
| `docs/domain/BUSINESS-RULES.md` | Mandatory business rules & security invariants | Business logic, compliance, or workflow rules change |
| `docs/domain/DESIGN-INTENT.md` | Product philosophy, staff/customer personas & UX invariants | UX philosophy, user expectations, or design contracts change |
| `docs/domain/SAAS-BLUEPRINT.md` | North Star SaaS blueprint, relational integrity & enterprise standards | Multi-tenancy, entity relations, or API contract standards change |
| `docs/domain/PROJECT-CONTEXT.md` | Product vision, user roles, supported workflows | Product scope or target user requirements change |
| `docs/domain/PROJECT-DIAGRAM.md` | Visual user workflow & system boundary diagram | Major user flows or system integrations change |
| `docs/domain/benefits/BENEFITS-CONFIGURATION.md` | Canonical 51-concept insurer & vehicle matrix | Insurer benefit configurations or seed lists change |
| `docs/domain/benefits/CATALOG-AUDIT-REPORT.md` | Live DB motor catalog, bundle & Design 2 vector icon audit (`v31.2`) | Insurer catalogs, bundles, or benefit icons change |
| `docs/domain/benefits/INSURER-CATALOG-DETAILS.md` | Detailed breakdown per insurer plan and rider | In-depth insurer plan details change |
| `docs/domain/benefits/COMMERCIAL-LORRY-CATALOG-COMPARISON.md` | Commercial lorry/truck vs private car benefit catalog comparison | Commercial vehicle benefit rules change |
| `docs/benefits/concise/all_benefits.md` | Master normalized 79-benefit catalog across all 7 insurers | Expanded benefit catalogs change |
| `docs/benefits/concise/company_all_benefits-v4.md` | Insurer-specific breakdown (Defaults vs Add-ons) across all 7 underwriters | Insurer benefit catalogs change |
| `docs/benefits/concise/current_all_benefits_12092026.md` | Active insurer benefit profile catalog (11/09/2026 snapshot) without OD/TPPD in Comprehensive | Active insurer profile versions change |
| `docs/benefits/concise/amgen.md` | AmAssurance / Liberty detailed tier & defaults breakdown reference | Insurer benefit profiles change |
| `docs/benefits/expanded/` | Full expanded markdown catalogs converted from underwriter DOCX files (AmAssurance.md, BerjayaSompo.md, Etiqa.md, Lonpac.md, QBE.md, STMB.md, TuneProtect.md) | Raw insurer coverage specifications change |

### Tier 4: Enterprise Forensic Audit & Planning (`docs/change/`)
| Document | Purpose | Update when |
| :--- | :--- | :--- |
| `docs/change/00-git-checkpoint-log.md` | Immutable `v30.1` checkpoint metadata & 6/6 CI gate verification log (`f8c410a`) | Reference baseline; do not mutate |
| `docs/change/00-master-index-and-roadmap/2026-11-10_18-09__master-index-and-roadmap__a-to-z-site-inventory-and-phased-execution-plan.md` | Master A-to-Z codebase inventory, P0–P3 findings ledger & phased remediation roadmap | Scope, priorities, or remediation phase statuses change |
| `docs/change/00-master-index-and-roadmap/2026-11-11_11-32__master-index-and-roadmap__step4-external-agent-repos-and-factory-evaluation.md` | Step 4 live evaluation matrix of 10 external agent frameworks vs local skills & Option 2 blueprint | Agent factory design, repos, or model-agnostic bridges change |
| `docs/change/00-master-index-and-roadmap/2026-11-11_12-59__master-index-and-roadmap__ai-factory-v2-single-vault-and-sacred-root.md` | AI Factory v2.0 upgrade architecture: Sacred Root (`AGENTS.md` only), 100+ Skill Vault, lockfile & local-install guard | Skill vault scaling, IDE bridges, or root contract rules change |
| `docs/change/01-usecases-and-system-design/2026-11-10_18-09__usecases-and-system-design__actors-lifecycles-state-machines-and-invariants.md` | Enterprise actors, end-to-end quotation/tenure/ledger state machines & failure invariants | Actor roles, workflows, or domain invariants change |
| `docs/change/02-database-and-data-models/2026-11-10_18-09__database-and-data-models__enterprise-normalized-schema-erd-and-migrations.md` | Normalized enterprise schema audit, ERD, FK/trigger gaps & migration remediation blueprints | Schema audit findings or target migrations change |
| `docs/change/03-pseudocode-blueprints/2026-11-10_18-09__pseudocode-blueprints__core-domain-engines-pseudocode.md` | Language-agnostic pseudocode specs for road tax, towing, benefits, PDF/storage & ledger engines | Core engine designs are refined prior to coding |
| `docs/change/04-architecture-variants-tournament/2026-11-10_18-10__architecture-variants-tournament__backend-rendering-state-and-api-tradeoffs.md` | Comparative trade-off matrix across rendering, state management, DB & queue architectures | Architectural variant decisions change |
| `docs/change/05-systematic-and-broken-logic/2026-11-10_18-10__systematic-and-broken-logic__backend-and-calculation-root-cause-forensics.md` | Textbook forensics of backend calculation bugs, storage bypasses, N+1 scans & silent failures | Backend root-cause findings or fixes are logged |
| `docs/change/06-ui-ux-and-design-consistency/2026-11-10_18-10__ui-ux-and-design-consistency__enterprise-ui-ux-simplification-and-cognitive-load.md` | Enterprise UI/UX simplification, cognitive-load audit, native modal & visual token alignment | UI/UX audit findings or design standards change |
| `docs/change/07-frontend-architecture/2026-11-10_18-10__frontend-architecture__component-modularity-state-and-route-consolidation.md` | Frontend monolith decomposition, client-side math removal & duplicate route consolidation | Frontend architecture specs change |
| `docs/change/08-security-and-compliance/2026-11-10_18-10__security-and-compliance__appsec-rbac-middleware-csrf-and-pii-audit.md` | AppSec audit: RBAC gaps, proxy middleware coverage, RAM rate limits & leaked PII fallbacks | Security audit findings or mitigations change |
| `docs/change/09-domain-modules/quotation-workspace/2026-11-10_18-12__quotation-workspace__audit-and-architecture-cure.md` | Deep module audit & cure for quotation builder, NRIC/preview bugs & template studio | Quotation workspace designs change |
| `docs/change/09-domain-modules/motor-quotation-comparison/2026-11-10_18-12__motor-quotation-comparison__audit-and-architecture-cure.md` | Deep module audit & cure for motor comparison, towing/NCD evaluators & tenure generation | Comparison engine designs change |
| `docs/change/09-domain-modules/ledger-and-accounting/2026-11-10_18-12__ledger-and-accounting__audit-and-architecture-cure.md` | Deep module audit & cure for ledger triggers, float money columns, runner fees & reconciliation | Ledger/accounting designs change |
| `docs/change/09-domain-modules/ai-and-automation-engine/2026-11-10_18-12__ai-and-automation-engine__audit-and-architecture-cure.md` | Deep module audit & cure for Gemini PDF extraction, AI context overrides, copilot & insights | AI/extraction pipeline designs change |

### Tier 5: SDLC & Architecture Audits (`docs/SDLC/`)
| Document | Purpose | Update when |
| :--- | :--- | :--- |
| `docs/SDLC/SYSTEM-ANALYSIS-AND-CORE-USECASES.md` | Core use cases, architectural forensic analysis & SDLC review | Core features or SDLC roadmap change |

### Tier 6: Permanent System Blueprint, Testing & Corpus Hub (`docs/testing/`)
| Document | Purpose | Update when |
| :--- | :--- | :--- |
| `docs/testing/00-SYSTEM-MAP-AND-DOMINO-CHAINS.md` | Full screen/router/button map & cross-module domino chains | Any route, button, service, or sync rule changes |
| `docs/testing/01-SUPER-ADMIN-AND-STAFF-USE-CASES.md` | Complete A-to-Z Staff & Super-Admin use-case catalog (`UC-001`..`UC-126`) | Any user flow, Studio setting, or feature changes |
| `docs/testing/02-INSURER-CORPUS-COMBINATION-MATRIX.md` | 10-insurer real PDF combination matrix & coverage tracker | A new insurer, product tier, or scenario is added |
| `docs/testing/03-GROUND-TRUTH-SCHEMA-AND-REEXTRACT-RULES.md` | Human-reader extraction rules, Answer Key schema & 3-pass Re-Detect contract | Extraction rules or scoring criteria change |
| `docs/testing/04-DATABASE-CONSTRAINTS-AND-INTEGRITY-CATALOG.md` | Full DB unique/check/trigger/FK/Numeric/JSONB audit catalog | Any SQL migration or ORM table/constraint changes |
| `docs/testing/05-VISUAL-PROOF-AND-DEFECT-STANDARD.md` | Plain-English defect reporting & mandatory side-by-side visual proof standard | Reporting standards change |
| `docs/testing/06-AUDIT-ORCHESTRATION-PROTOCOL.md` | Model-agnostic Orchestrator <-> Test Runner protocol & isolated clone setup | Audit workflow or environment isolation rules change |
| `docs/testing/07-OPEN-VEHICLE-VALUE-ISSUES-WATCHLIST.md` | Permanent watchlist of open non-Ref vehicles with verified screen vs PDF/rule mismatches | When owner reviews, confirms, or fixes noted vehicles |

*(Dated audit briefs & raw runner reports live in `docs/testing/runs/` and are excluded from strict doc registration; see `docs/testing/runs/README.md`.)*

### Tier 7: Non-Motor Portal (`docs/non-motor/`)
| Document | Purpose | Update when |
| :--- | :--- | :--- |
| `docs/non-motor/00-NON-MOTOR-ARCHITECTURE-AND-ISOLATION.md` | Isolated `rl_nonmotor` DB, `risklocker-nonmotor-pdfs` bucket, `non_motor_only` AI key & Sessions/3-column flow | Non-Motor DB, storage, AI scope, or UI routes change |
| `docs/non-motor/01-EXTRACTION-SCHEMA-AND-VISION-RULES.md` | Pure Gemini Vision schema, checkbox peril grid rules, e-Invoice `Decimal` math & semantic clause normalization | Non-Motor extraction prompt or diff logic changes |
| `docs/non-motor/02-SAMPLE-CORPUS-AND-DIFF-BENCHMARK.md` | Ground-truth benchmark from real commercial Non-Motor PDFs & expected cross-column diffs | New sample PDFs or regression benchmarks are added |

### Active & Reference Implementation Plans (`docs/plans/`)
| Document | Purpose | Update when |
| :--- | :--- | :--- |
| `docs/plans/ENTERPRISE-LEVEL-Extraction-2026-11-16-1830.md` | Master field rationalization, workspace schema unification & 3-Tier Multi-Level AI loop vision | Master enterprise architecture reference |
| `docs/plans/2026-11-17-principal-fintech-audit-and-master-roadmap.md` | Principal Fintech 7-pillar architectural audit & remaining M6 operational lifecycle roadmap | Operational recovery / slicing tasks change |
| `docs/plans/2026-11-18-v30.6-premium-box1-covernote-typography-batch-plan.md` | v30.6 premium integrity, bidirectional workspace/comparison sync, Box 1 <-> Design 2 1:1 parity, cover note editing & 100-PDF batch scaling | v30.6 execution & verification |
| `docs/plans/2026-12-01-core-issues-and-ledger-verification.md` | Root-cause forensics, P0 remediation roadmap (Ledger, Betterment, Realtime/502) & live ledger verification matrix | After each P0 fix or Audit Wave verification pass |
| `docs/plans/2026-12-08-enterprise-auth-soc-master-plan.md` | Enterprise Auth v2.0 (Mandatory GPS + Google OAuth PKCE + 8-digit 60s Outlook OTP + 3-role RBAC + WAF + Leaflet Live Map SOC) | Enterprise auth or SOC design changes |
| `docs/plans/2026-12-10-master-universal-sync-rounding-brn-ledger-plan.md` | Fresh-chat A-to-Z execution plan: 4-surface field sync, Motorcycle & Cover Note editability, 5-sen ceiling Round Off + Design 2 parity, Forward-Only Dual-BRN + Assign Ledger, and Ledger Filter UI repair | Until Stage 1–6 execution completes |
| `docs/plans/agent-system-reset/00-master-plan.md` | Multi-tier agent harness reset master plan (`deep` / `balanced` / `flash` profiles & task-size routing) | Agent harness updates |
| `docs/plans/agent-system-reset/01-audit-findings.md` | Empirical token and rule audit of `.agents/` and `AGENTS.md` | Reference audit |
| `docs/plans/agent-system-reset/02-core-contract-and-model-profiles.md` | Model-tier operating contract and profile specifications (`Argon`, `Hydrogen`, `Claude`, `3.8 Flash`) | Agent harness updates |
| `docs/plans/agent-system-reset/03-prune-and-migration-spec.md` | Rule and skill vault pruning specification | Agent harness updates |
| `docs/plans/non-motor-overhaul/00-master-audit-and-roadmap.md` | Non-Motor Portal overhaul master audit, folder separation & 6-plan roadmap | Non-Motor overhaul milestones |
| `docs/plans/non-motor-overhaul/01-build-fix-dead-code-purge-and-folder-separation.md` | Plan 01: Build fix, dead code purge, `app.shared` & Non-Motor sub-package split | Plan 01 updates |
| `docs/plans/non-motor-overhaul/02-extraction-clause-rules-and-unified-diff-engine.md` | Plan 02: Extraction sub-package, chargeable peril rules & unified diff engine | Plan 02 updates |
| `docs/plans/non-motor-overhaul/03-policy-no-renewal-ledger-and-verification-gates.md` | Plan 03: Policy-No Renewal Ledger, flexible durations & verification warnings | Plan 03 updates |
| `docs/plans/non-motor-overhaul/04-workspace-ui-ux-slim-toolbar-and-subgrid-alignment.md` | Plan 04: Slim 2-row workspace toolbar & 37-track CSS Subgrid alignment | Plan 04 updates |
| `docs/plans/non-motor-overhaul/05-shared-copilot-ui-non-motor-agent-and-artifacts.md` | Plan 05: Shared Copilot UI, isolated Non-Motor Copilot & `.md`/`.pdf` artifacts | Plan 05 updates |
| `docs/plans/non-motor-overhaul/06-portal-navigation-settings-trash-inbox-and-final-gate.md` | Plan 06: Settings/Trash decomposition, sticky portal nav, scoped Inbox & Strict Readiness Gate | Plan 06 updates |
| `docs/plans/non-motor-overhaul/07-phase2-and-phase3-master-handoff.md` | Master handoff dossier: Phase 1 complete (`nm_v5_hybrid_grounded`), live session forensics, Phase 2 semantic diff & Phase 3 editorial UI redesign | Phase 2 & Phase 3 execution |
| `docs/plans/2026-12-16-v34-3-full-stabilization-and-release-plan.md` | Full v34.3 stabilization, NUL-byte & AI Fleet fixes, 29 RBAC/CI gate remediations, E2E/test cleanup & release plan | Until v34.3 stabilization & release completes |
| `docs/plans/non-motor-universal-studio-master-plan.md` | Master 6-phase plan for Non-Motor Studio (`/non-motor/studio`), 81-PDF forensic taxonomy, instant PDF jump, 6-state markers & gated typed-PDF editor | Until Phases 1–6 complete |
| `docs/plans/non-motor-v36-lifecycle-and-ux-master-plan.md` | Master v36 plan: 100% zoom fit, visible Re-detect, Green Light bar, Ctrl+Scroll PDF zoom, Quick Settings drawer, Plain-English Studio, Detection Hardening & Bulk Mixed-PDF AMS Intake / Archive / Client Timeline | Until v36 Milestones 1–3 complete |

### History & Generated Tooling
| Document | Purpose | Update when |
| :--- | :--- | :--- |
| `docs/history/MEMORY-YYYY-MM.md` | Monthly archive of past interaction log entries | Monthly or when `docs/core/STATE.md` is rotated |
| `docs/history/CHANGELOG-V6-V26.md` | Historical architectural additions and versioned changelogs (v6-v26) | Historical archive reference |
| `docs/history/USER-CHRONICLE-IDEA-SPEC.md` | Historical user discussions and serial chronicles | Reference archive |
| `docs/generated/CODEBASE-MAP.md` | AST-generated symbol, route, and line map | Run `python commands/update-code-map.py --write` |
| `docs/generated/GRAPH_REPORT.md` | Graphify AST community, god-node & dependency hub report (`--code-only`) | Re-run Graphify `extract` + `cluster-only` after major refactors |
| `docs/generated/SKILLS-INDEX.md` | Auto-generated Active vs Cold Skill Vault catalog, scope & boot token summary | Run `python commands/skills-manager.py index` (or `install`/`mount`/`unmount`) |

## 4. Documentation Maintenance Rules

1. **Keep `STATE.md` Lean**: When `docs/core/STATE.md` grows beyond ~80 lines, archive older entries into `docs/history/MEMORY-YYYY-MM.md`.
2. **Never Let Docs Drift**: Run `python commands/verify-brain.py` to confirm that all doc links and registry entries are valid.
3. **No Stray Markdown Files**: Every markdown document must reside in its designated subfolder and be registered in this table.
4. **Preserve Invariants**: Non-negotiable business rules in `docs/domain/BUSINESS-RULES.md` and `AGENTS.md` must never be overridden without explicit owner approval.
