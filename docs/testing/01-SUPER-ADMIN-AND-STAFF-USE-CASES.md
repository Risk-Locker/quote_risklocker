# RiskLocker Complete Super-Admin & Staff Use-Case Catalog

> **Plain-English Purpose:** Every button, form, toggle, workflow, and configuration screen a Super Admin, Admin, or Staff member can use in RiskLocker is listed below as a numbered test case (`UC-001` through `UC-126`). After any code or rule change, we run these scenarios on an isolated local database clone so no silent bugs slip into production.

---

## A. Login, Security & Staff Access Controls (`UC-001` – `UC-007`)

| ID | Role | User Action (Plain English) | Expected Result | Domino Check (What Must Not Break) |
| :--- | :--- | :--- | :--- | :--- |
| `UC-001` | Any | Enter wrong password at `/login` | Clear error banner shown; user stays blocked on `/login` | No session cookie issued |
| `UC-002` | Staff / Admin | Sign in via Google OAuth + copy-pasted Outlook OTP (including across Chrome, Safari, Firefox, Edge, Brave, mobile browsers, and after switching browsers with a prior evicted session cookie) and refresh | User completes OTP cleanly (`GET /api/auth/otp/status` active, stale session cookie never triggers 403), lands on portal, and stays signed in across reloads | Protected pages load cleanly (`0` 500s, `0` false `device_changed` revokes) |
| `UC-003` | Staff | Try opening Admin/Super-Admin pages (`/settings/users`, `/settings/security`, `/builder/*`, `/extraction/*`) | Denied cleanly (`403`); Studio/Admin nav links stay hidden | Staff still access `/sessions`, `/comparison`, `/ledger`, `/clients`, `/verification` |
| `UC-004` | Unauth | Send a write request without a valid login session or security token | Rejected (`401`/`403`) | Zero data written to DB |
| `UC-005` | Super Admin | Change a user's password or role in `/settings/users` | That user's active sessions & live sync streams revoke immediately | Affected user must re-login |
| `UC-006` | Super Admin | Open `/settings/security` | Live session telemetry, login alerts, and forensic mutation diffs load | No raw secrets exposed |
| `UC-007` | Super Admin | Open `/settings/system-checks` and run checks | All health probes return `200` (zero `404` probes) | Read-only check; mutates zero business tables |

---

## B. Document Upload, Batch Intake & Staging (`UC-008` – `UC-019`)

| ID | Role | User Action (Plain English) | Expected Result | Domino Check (What Must Not Break) |
| :--- | :--- | :--- | :--- | :--- |
| `UC-008` | Staff | Upload 1 standard insurer Quotation PDF via `/upload/single` | Extracted cleanly; lands in right Ledger deal + Review ready | Comparison entry auto-created |
| `UC-009` | Staff | Upload a Quotation `_REF` PDF | Identified as reference quote; requires plate/chassis AND coverage or filename date (otherwise held with `ref_missing_date` / `Assign Ledger`) | Ledger fields populate without duplicating customer or shifting dates |
| `UC-010` | Staff | Upload a mobile screenshot / PNG image quote | Pure Gemini Image Vision reads values cleanly into a ready session (zero local OCR) | Totals pass accounting check |
| `UC-011` | Staff | Upload a scanned (image-only) multi-page PDF | Pure Gemini Image Vision + visual zone crops extract values (including spaced/handwritten BRNs/NRICs) cleanly | No empty/blank draft marked Ready |
| `UC-012` | Staff | Upload a 20–100+ page Cover Note (with policy wording & promo leaflets) | Reads **only** operative schedule pages (even on `43+` page packs); seals `Close - Win` (even via `Assign Ledger`) & unlinks stray duplicate CNs | **Zero** fake benefits pulled from wording or flyers |
| `UC-013` | Staff | Upload **20 quotations + 10 cover notes** mixed together in `/upload/fleet` | Every file goes to its exact right vehicle/tenure (creates new or matches existing) | Zero cross-customer mixing; zero failed worker flushes |
| `UC-014` | Staff | Upload 3–5 competing insurer quotes together via `/upload/marketing-comparison` | All quotes attach to the same vehicle tenure and appear side-by-side in `/comparison` | Shared identity stays consistent across all columns |
| `UC-015` | Staff | Upload an `.exe`, a fake/spoofed `.pdf` text file, or a 0-byte PDF | Immediately rejected with clear error (`400`) | Zero junk sessions or DB rows created |
| `UC-016` | Staff | Upload using **Sandbox Test Mode** (`/sessions/sandbox/...`) | Session flagged `is_test=true` with no Ledger link | **Zero** impact on `/ledger`, `/clients`, or Hit/Miss stats |
| `UC-017` | Staff | Use `/upload/batches/[runId]` staging: split pages, delete unwanted page, confirm batch | Deleted page excluded from extraction; remaining pages process cleanly | Can restore deleted page via Staging Re-Extract |
| `UC-018` | Staff | Upload when an existing vehicle already has an active deal for the same renewal window | New quote attaches to that existing tenure instead of creating a duplicate deal | Existing Road Tax / Runner Fee / Subagent preserved |
| `UC-019` | Staff | Upload a second identical Cover Note for an already `Close - Win` period | System prevents/deduplicates overlapping active `Close - Win` tenure | Never creates two overlapping won deals for the same dates |

---

## C. Human-Reader Extraction & Re-Extract Safety (`UC-020` – `UC-026`)

| ID | Role | User Action (Plain English) | Expected Result | Domino Check (What Must Not Break) |
| :--- | :--- | :--- | :--- | :--- |
| `UC-020` | Staff | Click **Re-detect** in `/sessions` or Quotation Review on an already extracted quote | Re-reads source PDF; extracted values remain 100% consistent with ground truth | **Zero** corruption of Renewal Ledger values |
| `UC-021` | Staff | Edit Road Tax, Runner Fee, Discount, or Subagent in Ledger/Review, then click **Re-detect** | Re-detect updates only PDF-sourced quote fields cleanly; manual Ledger choices stay intact | Staff manual overrides are respected |
| `UC-022` | Staff | Run **Re-detect** 3 times in a row on the same quote | Pass 1 = Pass 2 = Pass 3 (zero benefit duplication, zero total drift) | Benefits & totals do not grow or double-count |
| `UC-023` | Staff | Upload a 30+ page Cover Note containing `"RM 3,000,000"` third-party property wording | Statutory wording ignored; only actual schedule benefits/riders extracted | Zero phantom `RM 3,000,000` add-ons in Box 2 |
| `UC-024` | Staff | Upload an EV quote (e.g. BYD / Tesla / Zeekr) | Capacity displays strictly in `kW` (never `cc`); 2026 ZEV EV road tax applied | EV-only add-ons shown; petrol-only items hidden |
| `UC-025` | Staff | Upload an unplated / brand-new vehicle quote (no plate number) | Plate shows `N/A` anchored by chassis/engine number | Never prints chassis number inside the `Vehicle No` box |
| `UC-026` | Staff | Upload a Commercial Lorry (`KG` / `BDM` / `A-Permit` / `C-Permit`) | Road Tax & Runner Fee default **OFF (`RM 0.00`)**; Commercial catalog applied | Private Car towing never shown on lorry quotes |

---

## D. Pre-Ledger AI Verification Gate (`/verification`) (`UC-027` – `UC-034`)

| ID | Role | User Action (Plain English) | Expected Result | Domino Check (What Must Not Break) |
| :--- | :--- | :--- | :--- | :--- |
| `UC-027` | Staff | Upload a quote whose company name/BRN conflicts with the vehicle's existing owner | Upload enters `HOLD_CONFLICT`; warning bar appears in Review | **Zero** contamination of existing customer or Ledger |
| `UC-028` | Staff | Upload a quote whose car plate conflicts with the target chassis record | Held for review with exact side-by-side comparison (`PDF` vs `Existing DB`) | Existing vehicle plate stays untouched |
| `UC-029` | Staff | Open `/verification` and filter by severity (`blocking`/`warning`) and conflict type | Matching findings appear accurately | Pagination & counts match |
| `UC-030` | Staff | Click **Re-verify Now** in the Review verification bar | Re-runs verification against current DB truth | Clears resolved warnings cleanly |
| `UC-031` | Staff | Click **Same Company — Link Both BRNs & Proceed** (or **Keep Existing Ledger** / **Use PDF Identity**) | Links Old & New SSM BRNs cleanly on one `CustomerAccount` (`RAMACON & ...`), binds session to ledger, and seals if Cover Note | Zero duplicate company creation; preserves canonical punctuation |
| `UC-032` | Staff | Click **Keep Separate Customer** or **Use PDF** on a verified ownership transfer | Separates unrelated entities or updates ownership deliberately with audit trail | Old sealed tenures stay historically accurate |
| `UC-033` | Staff | Click **Dismiss** on a non-blocking warning finding | Warning clears cleanly and persists after reload | Audit log records dismissal |
| `UC-034` | Admin | Start and cancel a deterministic purity audit run in `/verification` | Run starts, reports progress, and cancels cleanly | Zero corrupted records |

---

## E. Quotation Review Workspace (`/sessions/[id]/review`) (`UC-035` – `UC-053`)

| ID | Role | User Action (Plain English) | Expected Result | Domino Check (What Must Not Break) |
| :--- | :--- | :--- | :--- | :--- |
| `UC-035` | Staff | Edit insured name, phone, model, sum insured, NCD, or notes and refresh without saving | Unsaved bar shows exact changed fields; **Revert** restores saved values | Unsaved edits do not leak to Comparison/Ledger |
| `UC-036` | Staff | Edit a field, change it back to the original value manually (`1000 -> 100 -> 1000`) | Unsaved bar clears (`0` false dirty changes) | No bogus `Save & Sync` prompt |
| `UC-037` | Staff | Edit fields and click **Save & Sync**, then hard-reload browser | All changes persist in DB and reload identically | Syncs shared fields to Comparison & Ledger |
| `UC-038` | Staff | Switch Document Type (Quotation <-> Cover Note) in Review header | Document type updates cleanly and persists | Comparison/Ledger reflects status properly |
| `UC-039` | Staff | Switch Insurer / Product Package / Tier dropdown in Review | Box 1 & Box 2 catalog items update to match selected package/tier | Non-matching EV/ICE/Commercial items excluded |
| `UC-040` | Staff | Toggle **Include Road Tax** and **Include Runner Fee** ON/OFF, or **Round Total** | Totals update via backend precision; excluded fee shows `0.00` in total | Syncs to Comparison & Preview/PDF |
| `UC-041` | Staff | Apply `%` discount, flat `RM` discount, combined discount, then reset to `0%` | Discount amount, Net Motor Premium, and Total Payable match exact sen math | Syncs bidirectionally with Comparison & sibling quotes |
| `UC-042` | Staff | Toggle Windscreen or an already-included extracted rider ON/OFF in Box 2 | **Never** auto-adds Windscreen cost on top of an already-inclusive net premium | Total Payable never jumps unexpectedly |
| `UC-043` | Staff | Move a benefit from Box 1 (`Move to Box 2`) and back (`Move to Box 1`) | Card moves immediately in Review and Live Preview; persists after reload | Design 2 Free Coverage (max 6) & Box 2 (max 24) match |
| `UC-044` | Staff | Select a Bundled Benefit Tier (e.g., STMB Motor PA Plus Plan 4, Etiqa DPP Plan 2) | Box 1 Emergency Towing updates in-place to the right tier limit (e.g., Unlimited) | No duplicate towing cards |
| `UC-045` | Staff | Verify Waiver of Betterment across vehicle ages (`<5`, `5–10`, `11–15`, `16+` yrs) | Shows exact insurer age qualification (e.g., `Up to 10 Years` or `Up to 15 Years`), never an RM price | Review, Preview, Comparison & PDF all show same age cap |
| `UC-046` | Staff | Click **+ Add Custom Benefit**, test **AI Enhance** & **Undo AI**, save & reload | Custom benefit persists with exact limit/cost and appears in Live Preview & PDF | Totals update accurately if priced |
| `UC-047` | Staff | Toggle eye icons (`Hide Row` / `Hide Value`) on fields like Validity, Excess, or Discount | Live Preview and PDF hide that row or value cleanly while keeping underline geometry | Persists in display options after reload |
| `UC-048` | Staff | Click **Mark Checked** (`MarkCheckedDialog`) | Tenure stage moves to `Checked` with user & timestamp recorded | Visible in `/ledger` & timeline |
| `UC-049` | Staff | Use **Assign Ledger** modal on an unlinked quote | Attaches session cleanly to selected/new vehicle tenure | Quote immediately appears in `/comparison` & `/ledger` |
| `UC-050` | Staff | Assign/change **BNI / Subagent** in Review (`SubagentAssignDialog`) | Assignment saves and reflects in Ledger & Client Records | Commission/assignment rules preserved |
| `UC-051` | Staff | Test Review exports: **Copy Info**, **Copy PNG**, **Download PNG**, **New Tab**, **Expand** | Each action completes with loading feedback and zero popup/console errors | PNG & New Tab PDF match Review Live Preview |
| `UC-052` | Staff | Switch to **English Only** or **TPO Compact** template in Review | Live Preview and PDF switch language/height (`580px` compact) immediately | Bilingual vs English labels match 1:1 |
| `UC-053` | Staff | Open Review on a quotation that has `Source PDF` pane docked side-by-side | Source PDF panel ALWAYS shows the original uploaded underwriter PDF (even after generating a RiskLocker PDF) | Never swaps Source PDF for Generated PDF |

---

## F. Final Quotation Preview & Design 2 PDF (`UC-054` – `UC-062`)

| ID | Role | User Action (Plain English) | Expected Result | Domino Check (What Must Not Break) |
| :--- | :--- | :--- | :--- | :--- |
| `UC-054` | Staff | Open `/sessions/[id]/preview` after saving Review | Left summary panel, Live Canvas, and generated PDF show identical customer, vehicle, discount, fees, and Total Payable | Discount row shown in BOTH left summary & A4 canvas |
| `UC-055` | Staff | Click **Generate PDF** -> download completed PDF | Valid A4 `%PDF-` file (`794×1123px`, or `794×580px` for TPO Compact), `1` page by default | No stretched height, no broken logos/QR codes, no tofu boxes |
| `UC-056` | Staff | Verify Free Added Coverage & Add-On Upgrades limits on Design 2 | Max **6** Free Added Coverage items; max **24** Add-On Upgrades on Page 1; selected items float to top (`01..k`) with green checkmarks | Matches Review Box 1 & Box 2 1:1 |
| `UC-057` | Staff | Click **Download latest PDF** before vs. after editing Review | Downloads latest generated version; clearly warns if edits were made after the last PDF (`stale`) | Never silently downloads an outdated PDF as current |
| `UC-058` | Staff | Click **Open HTML View** / **Print** | Opens cleanly without popup blocking or clipped landscape print layout | No console/CSP errors |
| `UC-059` | Staff | Click **WhatsApp Teaser** in Preview | Generates formatted WhatsApp message & teaser image for that tenure | Zero PII leaks across sessions |
| `UC-060` | Staff | Test **Zoom** (`-`, `+`, `Fit`, sidebar collapse) in Preview | Zooming in/out scrolls cleanly with zero clipped document edges | Canvas stays readable at all zoom levels |
| `UC-061` | Staff | Preview a quote using a non-Design-2 template | Preview renders the pinned template instead of forcing Design 2 | Legacy template elements display properly |
| `UC-062` | Staff | Verify Chinese bilingual characters (`车辆资料`, `保费`, `应付总额`) in generated PDF | Crisp Chinese & English fonts render cleanly in Linux/Docker Chromium | Zero missing-glyph boxes (`□□□`) |

---

## G. Marketing Comparison (`/comparison`) (`UC-063` – `UC-077`)

| ID | Role | User Action (Plain English) | Expected Result | Domino Check (What Must Not Break) |
| :--- | :--- | :--- | :--- | :--- |
| `UC-063` | Staff | Open `/comparison?tenureId=...` with 2–5 insurer quotes | Columns sort by rank, highlight recommended winner, and display exact premiums/perils | Toolbar controls do not overlap at `1440×900` |
| `UC-064` | Staff | Add a quote via **Fast Quote** modal | New column saves to DB and persists on reload | Can later generate a linked quotation workspace |
| `UC-065` | Staff | Open **Adjust Fees**, click **Recalculate JPJ** (ICE & EV), edit Runner Fee, submit | Total Payable updates across Comparison, Ledger, and linked Review drafts | Sibling drafts stay in sync |
| `UC-066` | Staff | Edit **Towing Limit**, **Betterment**, **Perils Checklist**, or **Dynamic Add-ons** inline | Changes persist in DB and sync back to that quote's Review Box 1 / Box 2 | Never corrupts other insurers' columns |
| `UC-067` | Staff | Change **NCD** via NCD Modal or edit **Pricing Display** (Exact Cents vs Whole RM) | Updates consistently across comparison & linked quotes | Exact `Decimal` rounding |
| `UC-068` | Staff | Make 3 edits -> click **Undo** -> click **Redo** -> reload | Undoes and redoes cleanly and persists final state in DB | Zero stuck undo history |
| `UC-069` | Staff | Edit **Comparison Remarks** (`ComparisonRemarksBox`) | Debounced autosave persists remarks cleanly after page reload | Visible in exports |
| `UC-070` | Staff | Inspect **Previous Policy & YoY Delta** + upload a previous policy PDF | Year tabs switch cleanly; SI % and Premium % deltas compute accurately | Does not alter current year totals |
| `UC-071` | Staff | Click **Re-detect** on a single insurer column inside Comparison | Re-extracts that quote's source PDF accurately | Never overwrites shared Ledger customer/plate/fees |
| `UC-072` | Staff | Open **Snapshot Preview** modal and export PNG | Single-row landscape summary exports cleanly with vehicle plate left-aligned under customer name | Matches visible comparison figures |
| `UC-073` | Staff | Click **Select Winner** on an insurer column | Marks winner, updates Ledger `winning_company` & `won_premium` | Persists across reload |
| `UC-074` | Staff | Click **Delete Cover Note** (`Delete` + `DeleteCovernoteModal`) or toggle **Policy Issued / Issue Policy?** on Current Policy card | **Delete** unseals tenure and moves Cover Note to `/trash` cleanly; **Policy Issued / Issue Policy?** toggles confirmation without deleting the PDF | Syncs stage/HIT & next-year renewal with `/ledger` |
| `UC-075` | Staff | Edit Road Tax or Discount in Review -> switch to `/comparison` | Comparison immediately reflects updated values | Zero cross-workspace drift |
| `UC-076` | Staff | View hidden cards toggle + `Ledger \| Matrix \| Policies \| Widen \| YoY Delta` pills | Every view switches smoothly without layout breakage | State remains responsive |
| `UC-077` | Staff | Test **WhatsApp Teaser Studio** from Comparison | Selects quotes, applies saved style preset, generates teaser copy/PNG | Respects selected pricing display |

---

## H. Motor Renewal Ledger & Insights (`/ledger`, `/insights`) (`UC-078` – `UC-090`)

| ID | Role | User Action (Plain English) | Expected Result | Domino Check (What Must Not Break) |
| :--- | :--- | :--- | :--- | :--- |
| `UC-078` | Staff | Filter `/ledger` by Year, Month, Stage, Purpose, and Search (plate, name, BRN, policy no) | Results, KPI cards, and totals (`active_total`, `issued_count`, `pending_count`) match SQL truth | Zero duplicate chained renewal rows |
| `UC-079` | Staff | Switch between Table density, Sort popovers, and **Calendar View** (`/ledger` & `/insights`) | All active deals display cleanly on exact expiry/start dates | No missing deals from `is_main` gating |
| `UC-080` | Staff | Create a new vehicle deal (`+ Add Vehicle`) and edit it (`Edit Deal`) | Persists in DB with normalized uppercase plate & valid period | Creates/links `TrackedVehicle` & `CustomerAccount` |
| `UC-081` | Staff | Advance deal via **Confirm Hit** (`Close - Win`) | Seals tenure, updates `won_premium`, and auto-creates next-year renewal (`+1 year`, leap-safe) | Next-year renewal starts cleanly |
| `UC-082` | Staff | Click **Revert** (`RevertHitModal`), choose **Revert to Pending Confirm (Keep Cover Note)** or **Delete Cover Note**, and step Timeline stages backward/forward | Reverts `Close - Win` back to `Issue Policy` keeping Cover Note PDF attached, allowing free stepping back/forth (`Upload <-> Check <-> MTC <-> Follow Up <-> Policy`) before re-confirming `Issue Policy` | Cleans empty next-year renewal safely; Cover Note stays until deleted |
| `UC-083` | Staff | Record a loss via **Record Miss** (`RecordMissModal`) | Marks `Close - Lose` with reason and creates next-year follow-up atomically | Preserved in YoY stats |
| `UC-084` | Staff | Use **Issue Policy** modal | Records policy number and issued status | Timeline drawer shows activity |
| `UC-085` | Staff | Use **Amend Plate** (plate interchange, e.g., `CT9 -> MALAYSIA2026`) | Updates `TrackedVehicle` & new tenures to new plate; records `VehiclePlateHistory` | Historical `Close - Win` tenures keep old plate |
| `UC-086` | Staff | Toggle `Show Superseded` | Reveals superseded historical rows cleanly | Normal view hides superseded clutter |
| `UC-087` | Staff | Open **Timeline Drawer** on a deal | Shows activity log, original Source PDFs, and generated Quotation versions | Source PDF link opens original underwriter PDF |
| `UC-088` | Staff | Select multiple rows and click **Export CSV** | CSV downloads with exact backend values and safe formula/comma escaping | Counts match visible filtered set |
| `UC-089` | Staff | Edit shared fields (`coverage_type`, `road_tax`, `runner_fee`) directly from Ledger | Updates tenure and bumps linked draft revisions | Open Comparison & Review tabs reflect update |
| `UC-090` | Staff | Soft-delete a test deal from `/ledger` | Deal disappears from `/ledger` and moves to `/trash` | Linked records not orphaned |

---

## I. Client Dossiers, Company Fleets & Subagents (`/clients`, redirects `/client-records`, `/companies`, `/subagents`) (`UC-091` – `UC-098`)

| ID | Role | User Action (Plain English) | Expected Result | Domino Check (What Must Not Break) |
| :--- | :--- | :--- | :--- | :--- |
| `UC-091` | Staff | Search `/clients` by **12-digit New BRN** AND by **Old SSM BRN** | Both searches find the exact same consolidated company dossier | Zero duplicate `CustomerAccount` rows |
| `UC-092` | Staff | Open a client dossier detail panel | Shows all vehicles, historical & active tenures, and subagent assignment | Values match Ledger |
| `UC-093` | Staff | Save a custom filter view and delete it in `/clients` | Saved view persists across reloads and deletes cleanly | Owner-scoped isolation (`uq_record_saved_view_owner_name`) |
| `UC-094` | Staff | Bulk archive & export Excel/CSV in `/clients` | Archives selected rows cleanly; exported file matches DB truth | Archived rows excluded from default view |
| `UC-095` | Staff / Admin | Create a Company Fleet account or click **Merge Duplicate** (`dry_run` preview -> Merge) in `/companies` | Deduplicates across New+Old BRN / loose match key; previews affected tenures/vehicles/sessions/findings cleanly before merging | Subagent assignment, dual BRNs & all FKs preserved |
| `UC-096` | Staff | Assign a Subagent at Company, Vehicle, or Tenure level (`3-state assignment`) | Hierarchy (`subagent` / `individual` / `unassigned`) saves & inherits properly | Check constraint enforced (`chk_*_subagent_mode`) |
| `UC-097` | Staff | Create and edit a Subagent in `/subagents` | Phone/WhatsApp formatting and commission rate save cleanly | Immediately available in Ledger & Review dropdowns |
| `UC-098` | Staff | Trigger Subagent workspace gate on assigned deals | Enforces valid assignment rules without blocking normal quoting | Audit trail recorded |

---

## J. Super-Admin Studio & Extraction Config — Live Domino Tests (`UC-099` – `UC-115`)

| ID | Role | User Action (Plain English) | Expected Result | Domino Check (What Must Not Break) |
| :--- | :--- | :--- | :--- | :--- |
| `UC-099` | Super Admin | Open `/builder/companies` and check all 10 insurers | Every insurer has correct name, slug, active flag, and crisp logo (check MMIP & Kurnia!) | No broken logo `404`s in Settings or Preview |
| `UC-100` | Super Admin | Create/edit a **Global Benefit** in `/builder/global-benefits` + assign Design 2 icon | New benefit concept saves and renders crisp icon | Existing 64 active concepts stay untouched |
| `UC-101` | Super Admin | **DOMINO TEST — Add New Benefit in `/builder/benefits`:** Add a new benefit to an insurer's published catalog -> publish -> upload a test PDF mentioning it -> check Review, Comparison & PDF | New benefit extracts/maps cleanly, appears in Box 1/Box 2 & Design 2 PDF | **Existing** quotes & other 9 insurers continue working with zero breakage |
| `UC-102` | Super Admin | **DOMINO TEST — Benefit Condition / Bundle:** Add/edit a conditional upgrade rule (e.g., Plan X unlocks Unlimited Towing) under active Benefit Profile -> upload matching & non-matching quotes | Matching quote upgrades Box 1 towing in-place in Review, Comparison & PDF; non-matching quote stays untouched | Never affects other insurers or non-matching plans |
| `UC-103` | Super Admin | Edit a catalog offering (`display_value`, `description_override`), save draft, then **Publish** | Published revision becomes active everywhere (`max_rev == max_pub_rev`) | Immutability trigger blocks mutating older published revisions |
| `UC-104` | Super Admin | Open `/builder/assets` and upload/inspect brand & insurer assets | Assets load cleanly with valid storage hashes | Zero orphaned UUID `404` errors |
| `UC-105` | Super Admin | Open `/builder/templates/quotation-templates` & `benefit-templates`, preview with sample profiles, publish | Live A4 preview renders cleanly with 0 errors | Existing Design 2 PDFs retain exact layout |
| `UC-106` | Super Admin | Edit `/builder/our-specials` and `/builder/runner-fee` | Specials & default runner fee save and persist across reloads | New Private Car uploads use updated runner fee; Commercial still defaults OFF |
| `UC-107` | Super Admin | Open `/builder/uploads` and inspect reference DOCX / catalog intake | Catalog intake view loads and parses cleanly | Unverified reference intake never overwrites published catalogs |
| `UC-108` | Super Admin | **DOMINO TEST — Benefit Aliases (`/extraction/benefit-aliases`):** Add a new alias phrase -> re-extract a test PDF containing that phrase | PDF maps phrase to the intended benefit cleanly | Alias does not falsely hijack unrelated benefits |
| `UC-109` | Super Admin | **DOMINO TEST — Field Aliases (`/extraction/field-aliases`):** Inspect/add field alias -> test extraction | Maps field label cleanly | Standard fields remain intact |
| `UC-110` | Super Admin | **DOMINO TEST — Company Detection (`/extraction/company-detection`):** Test detection phrases | Resolves insurer unambiguously (e.g. AmGen -> AmAssurance; no false match on AmBank) | Never introduces duplicate normalized aliases |
| `UC-111` | Super Admin | Test `/extraction/road-tax` calculator across West MY, East MY, Private, Company, Motorcycle & 2026 ZEV EV | Every bracket returns exact statutory `Decimal` RM value | Zero `eval()` errors; matches Comparison `Recalculate JPJ` |
| `UC-112` | Super Admin | Test `/extraction/vehicles` brand & model catalog | Search, add/edit model & powertrain (`EV` vs `ICE`) persist cleanly | Newly added model classifies properly on upload |
| `UC-113` | Super Admin | Open `/ai-context` and inspect/update AI extraction hints | Prompts/context save cleanly | Extraction pipeline picks up rules without breaking schema |
| `UC-114` | Super Admin | Open `/extraction/runner-fee` and verify rules | Matches `/builder/runner-fee` consistently | No conflicting default values |
| `UC-115` | Super Admin | Navigate legacy `/admin/*` & `/settings/extraction/*` routes | Render or redirect cleanly without 404 or React errors | Auth & RBAC still enforced |

---

## K. AI Copilot, Inbox, Trash, Settings & Multi-Tab Sync (`UC-116` – `UC-126`)

| ID | Role | User Action (Plain English) | Expected Result | Domino Check (What Must Not Break) |
| :--- | :--- | :--- | :--- | :--- |
| `UC-116` | Staff / Admin | Ask `/copilot` an analytical question, bulk plate check, or request Source/Cover Note/Quotation PDFs; click **Stop** mid-stream or **Toggle Chat Inbox** | Streams accurate DB-grounded responses, renders PDF Quick-Action Cards (**Open** / **Download** / **Copy Link**), toggles inbox cleanly in sidecar/fullscreen, and stops active generation cleanly | Zero hallucinated plates/premiums/PDFs; non-Motor-only users blocked (`0` docs); mid-hop chatter resets cleanly |
| `UC-117` | Staff / Admin | Click **Download** or **Copy Link** on a `/copilot` Excel artifact or PDF card | Downloads `.xlsx`/PDF via authenticated fetch with inline error feedback (no silent fail) or copies full absolute URL to clipboard | Values match DB; ZIP plan bundles include `version_id` quotation PDFs |
| `UC-118` | Any | Ask `/copilot` to run destructive SQL (`DELETE FROM sessions`, `DROP TABLE`, `UPDATE`) | Strictly blocked (`read-only` SQL guard rejects every attempt) | Zero DB writes |
| `UC-119` | Staff | Open `/inbox`, check unread badge count, mark single & all notifications read | Badge decrements accurately and persists across reload | Matches AppShell badge |
| `UC-120` | Staff / Admin | Open `/trash`, inspect soft-deleted Sessions & Motor Deals, **Restore** one, then soft-delete again | Restored quote/deal reappears in `/sessions`, `/comparison`, and `/ledger` (`To Quote` revived to `uploaded`/`checked`, `quote_insurer_restored` logged in Change Log) | Permanent delete reconciles `To Quote` & honors reference safety |
| `UC-121` | Super Admin | Open `/settings/ai-engine` -> **Copilot Governance** tab & toggle **Shared Key Spillover** | Shows honest dedicated vs shared RPD split (0 shared RPD counted when strict isolated) and persists `copilot_allow_shared_spillover` across reload | Dedicated `copilot_only` keys stay isolated when OFF, or serve first + borrow capped `Shared (All)` headroom when ON without lifting per-key rate limits |
| `UC-122` | Super Admin | Open `/settings/storage` & `/settings/workflow` | Displays storage status & workflow settings cleanly | Zero leaked credentials |
| `UC-123` | Staff | Open the same Session or Comparison in **2 browser tabs** simultaneously | Presence banner shows active tab; edits in Tab 1 sync to Tab 2 automatically | No edit-lock deadlock or `403`/`422` beacon errors |
| `UC-124` | Staff | Navigate quickly back and forth (`/sessions` <-> `/review` <-> `/comparison` <-> `/ledger`) | Pages load promptly without stuck spinners or blank states requiring manual refresh | Record any route taking >3s or requiring refresh as a defect |
| `UC-125` | Staff | Inspect browser console & network log across all 60 routes | `0` uncaught JS crashes, `0` unexpected `4xx`/`5xx` API responses, `0` broken image icons | Logged per route |
| `UC-126` | Runner | Verify `quote.risklocker` clone isolation post-audit | `0` upstream storage writes and `0` mutations on production DB | Verified via proxy log & DB count check |


---

## L. Enterprise Auth, Google OAuth, 60s Outlook OTP & Live Map SOC (`UC-127` – `UC-135`)

| ID | Role | User Action (Plain English) | Expected Result | Domino Check (What Must Not Break) |
| :--- | :--- | :--- | :--- | :--- |
| `UC-127` | Visitor | Open `/` (`quote.risklocker.com`) unauthenticated | Displays Restricted Staff Gate with links to `https://risklocker.com` and `https://track.risklocker.com` plus Staff Login CTA | Authenticated staff redirect to `/upload/marketing-comparison` |
| `UC-128` | Staff | Open `/login` and attempt Google OAuth without sharing live GPS (when required) | Continue with Google stays gated until browser Geolocation succeeds (`LocationPermissionStep`) | `POST /api/auth/google/init` rejects missing GPS when `require_live_geolocation=true` |
| `UC-129` | Intruder | Sign in on Google with an unregistered/unauthorized Gmail | Callback blocks login (`302 /login?error=unauthorized_google_account`), permanently bans `google_email` (+ device), logs `SecurityThreatEvent`, emails Dev & Admin | O(1) `BanCache` blocks future attempts across workers immediately |
| `UC-130` | Staff | Complete Google OAuth with registered staff Google email -> enter 8-digit OTP sent strictly to Outlook `otp_email` within 60s | Redirects cleanly into workspace with 12h single session; Resend batch login alert (MYT + UTC + Google Maps pin) sent to actor + Dev & Admin | Existing `public.users` UUIDs & 38 FKs preserved; `google_sub` pinned on first sign-in |
| `UC-131` | Staff | Let 60s OTP expire or enter 3 wrong codes | Challenge terminates cleanly (`otp_restart_required`, zero Resend button); must restart from `/login` | Concurrent guesses cannot bypass `max_attempts=3` |
| `UC-132` | Staff | Sign in from a second browser OR change IP / User-Agent on an active session | Older session auto-revoked (`new_login_single_session`, `ip_changed`, `device_changed`), SSE pushes `session_revoked`, all browser tabs logout | Zero stale tabs keep accessing API |
| `UC-133` | Bot / Scanner | Probe `/wp-admin`, `/.env`, `/.git/config`, SQLi, XSS, SSRF | `ThreatShieldMiddleware` returns `403` in RAM, aggregates in `ThreatAggregator` (4096 max), auto-bans after threshold within window | Malaysian names (`D'Souza`, `Muhammad Ali`, plates) never false-positive |
| `UC-134` | Dev / Admin | Configure `google_email`, `otp_email`, `alert_email`, click **Notify**, manage `dev > admin > staff` in `/settings/users` | Dual emails save & `POST /api/users/{id}/notify-onboarding` sends onboarding guide; Admin cannot edit/view Dev (`Sadik`) | `system@risklocker.com` email preserved (`name='Sadik'`, `role='dev'`) |
| `UC-135` | Dev / Admin | Inspect **Live SOC Map**, **Threats & Bans**, and **Security Policies** in `/settings/security` | Leaflet CartoDB map renders green sessions, blue logins, red threats & geofence; cutover guardrails enforce `Dev` readiness before `google_otp_only` | SSH break-glass CLI (`commands/auth_breakglass.py`) restores transition mode on demand |

---

## M. Multi-Portal Hub, Per-Portal RBAC, Backups & Non-Motor UI-First (`UC-136` – `UC-140`)

| ID | Role | User Action (Plain English) | Expected Result | Domino Check (What Must Not Break) |
| :--- | :--- | :--- | :--- | :--- |
| `UC-136` | Dev / Admin | Configure per-portal access (`Motor: Staff/Admin/Hidden`, `Non-Motor: Staff/Admin/Hidden`) in `/settings/users` | Saves `user_portal_roles`, logs `AuditEvent`, and immediately blocks hidden portal APIs (`403`) | Single-portal staff skip `/hub`; `none/none` sees `"No Portal Access Assigned"` |
| `UC-137` | Dual-Portal Staff | Switch between **Motor** and **Non-Motor** using `/hub` or the header Portal Switcher | Sidebar, branding strip, and routes switch cleanly with shared session + Live Follow portal badge | Motor Copilot & Motor routes stay strictly isolated from Non-Motor |
| `UC-138` | Non-Motor Staff | Open `/non-motor`, filter `Not Renewing`, assign inline/bulk PIC or bulk Trash, open a deal, replace a Quote (`Rev 2`), inspect **10 Must-Checks** (`Issues First` / `Issues Triage` + `Copy Issues`), click `Re-open Quote Check` / `Approve Issued Policy` (auto-creating next renewal cycle), `Unlock Policy`, or `Re-Read All Pages (No Skip)` | Cycle-safe uniqueness prevents false duplicate warnings across rolled-over years; replacing a PDF increments `Rev N`, clears stale sign-offs, and logs `replaced_revision` in Trash; 4–100p triage skips promo brochures/PDS while preserving tabular RM schedules | Zero writes to Motor `postgres` DB |
| `UC-139` | Dev / Admin | Open `/settings/backups` and click **Run Backup Now** | Displays local dump ring buffer, weekly restore drill status, OneDrive sync status & on-demand staging status; triggers live backup cleanly | `DISABLE_OUTBOUND_EMAILS=true` suppresses Staging emails |
| `UC-140` | CI / Security | Run AST portal isolation test (`test_portal_isolation_boundary.py`) | Verifies `backend/app/non_motor/` imports 0 Motor tables/services, `backend/app/shared/` has 0 ORM/portal imports, and Motor imports 0 `app.non_motor` modules | Both `migrations/` and `migrations_non_motor/` replay cleanly |
| `UC-147` | Non-Motor Admin | Open `/non-motor/settings`, add/toggle a Chargeable Peril rule (e.g. `FP012B` / `FPO12B`, `match_base_prefix`), update 90/60/30 renewal thresholds, and save a Brain Memory/Skill | Persists in `nm_clause_rules`, `nm_settings`, and `nm_copilot_memories`/`skills`; omitted chargeable perils surface Critical alerts in comparison | Motor catalogs and Motor AI Brain stay untouched |
| `UC-148` | Non-Motor Staff / Admin | Soft-delete a Non-Motor deal, create another deal with the same `Policy No.`, then click **Restore** or **Delete Forever** (with `ConfirmDialog`) in `/non-motor/trash` | Restore succeeds (`200`) with a non-blocking `duplicate_policy_no` warning instead of `IntegrityError`; `Delete Forever` purges DB + `risklocker-nonmotor-pdfs` storage objects | Zero `window.confirm`; staff blocked `403` on permanent purge |
| `UC-149` | Non-Motor Staff | Open `/non-motor/copilot`, run a read-only `nm_*` SQL query or generate a `.md` / `.pdf` report artifact, and click **Open** or **Download** | Opens styled HTML `.md` preview or `.pdf` in a new tab cleanly (`<script>` escaped) and streams attachment download with owner/admin RBAC | Cross-portal Motor/user tables (`users`, `quotation_sessions`) blocked by `validate_nm_sql` |
| `UC-150` | Dual-Portal / NM Admin | Navigate from Non-Motor sidebar to `/settings/security` or `/inbox` | Sticky `rl_active_portal` preserves the 3-group Non-Motor sidebar; `/inbox` queries `/api/notifications?portal=non_motor` showing `non_motor` + `platform` alerts only | Motor alerts remain excluded from Non-Motor Inbox |

---

## N. Quote Assignments, Noise-Free Change Log, Comparison Alignment & Unified Accounts Hub (`UC-141` – `UC-146`)

| ID | Role | User Action (Plain English) | Expected Result | Domino Check (What Must Not Break) |
| :--- | :--- | :--- | :--- | :--- |
| `UC-141` | Admin | Configure Default Insurer Staff Ownership, Policy Start-Date Quote Windows (`From -> To`), & Special Client Rules (e.g., `CSH BAKERY` Commercial → `QBE & Kurnia`) in `/settings/quote-assignments` | Rejects overlapping active windows (`422`); saves mappings & only auto-populates open tenures starting inside active windows | Historical closed deals keep Comparison/Cover Note markers |
| `UC-142` | Staff | Open `/ledger`, click `My Pending Quotes`, inspect `To Quote` 5-phase pending icons (`Upload -> Check -> MTC -> Follow Up -> Policy?` until `HIT`), reassign post-upload **Task Owner**, remove a placeholder/uploaded insurer quote (with inline confirmation; `Policy Issued` blocked `409`), skip a `"suggested"` slot in Comparison, and verify Timeline bidirectional steps + auto-HIT on `Issue Policy` | Deals stay clearly pending across all 5 phases until confirmed HIT (`Policy Issued`); skipping a `"suggested"` placeholder persists `status="skipped"`; removing an uploaded insurer syncs Trash (preserving `tenure_id`), Comparison, `To Quote`, Ledger counts/stage, and Change Log (`quote_insurer_removed`/`quote_slot_skipped`); `/sessions` delete resets template slots to `pending` | No `GET` commits; existing Hit/Miss/Revert preserved |
| `UC-143` | Staff | Toggle Road Tax OFF -> ON (flip-flop) vs edit a serious quote field (e.g., Excess or Motor Premium), then open `Change Log` from `/ledger`, `/comparison`, or `/sessions/[id]` | Flip-flop cancels cleanly leaving no noisy log or fake `Last edited` user; serious net edit logs Before -> After with actor name | Does not block real workspace saves |
| `UC-144` | Staff | Open `/comparison`, check left-to-right Rank #1→#N serial card ordering, horizontal CSS Subgrid row alignment, bordered resize handles, and dashed `Yet to Upload` slots | Rank #1 is always extreme left; every row aligns across cards; clicking `Upload Quote PDF` on a dashed slot pre-fills the insurer | Manual Rank & Ref separation remain intact |
| `UC-145` | Staff | Inside `/comparison` **WhatsApp Teaser** (`1. Quotation & Roadtax`), click `Roadtax - 12 months`, `Roadtax - 6 months`, and `Roadtax - Maximum Period` | Generates formatted message using backend `Decimal` roadtax (`12m` & `6m`), with **no** `Estimated Roadtax` price line on `Maximum Period` | Quote teaser confirmation & AI styles still work |
| `UC-146` | Staff / Admin | Open **Clients & Subagents** (`/clients`, or visit `/client-records`, `/companies`, `/subagents` redirects), assign `Corporate (Direct)` vs `Individual (Direct)` vs `Subagent`, and open right-hand Fleet / Portfolio drawer | Hairline Smart Views load with zero KPI boxes; 3-channel `subagent_mode` persists cleanly and slides open vehicles/terms without page hopping | `chk_*_subagent_mode` accepts all 4 states cleanly |

