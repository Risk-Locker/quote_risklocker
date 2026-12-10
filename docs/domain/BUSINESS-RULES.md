# Business Rules

## Non-Negotiable Constraints

- Use Supabase/Postgres only for application data; SQLite and local persistent data fallbacks are prohibited.
- Source and generated PDFs are stored exclusively in the **private Supabase Storage bucket** (`backend/app/storage/`) using server-only service-role credentials until manual reference-aware purge. Never persist PDF binaries in PostgreSQL `BYTEA` columns, public web/git directories, or ephemeral fallback paths (`/.qc-tmp/stateless_generated/`).
- Never expose service-role keys, backend credentials, storage keys, or provider URLs to the browser.
- Never silently guess an uncertain extracted value. Mark it `Check Needed` for review.
- Generate final PDFs deterministically from reviewed draft data and saved template configuration. Do not use AI-generated layout for final PDFs.
- Do not hardcode fees, roadtax, premium, commission, totals, or other business formulas.
- Preserve Upload -> Check Values -> Generate PDF.
- Accept exactly one PDF for every new upload. Legacy batches remain readable but cannot be created or bulk-generated.
- Companies, brands, products, catalogs, benefits, add-ons, packages, aliases, upgrades, and extraction rules are database data; no insurer count or catalog choice may be hardcoded.
- `coverage_type` is informational and never forces benefits.

## Review and Extraction

- Native PDF extraction uses text and layout data; enhanced reading is optional staff-facing OCR behavior.
- Store full extraction detail separately from the editable draft. Staff sees concise fields, source text, and friendly hints rather than parser internals.
- Clear values can be populated automatically. Missing, conflicting, or ambiguous required values stay `Check Needed`.
- Extracted Final Price (`total_amount`) is the source quotation's Total Payable / Total Contribution (which already includes base premium, taxes, stamp duty, and quotation optional covers). Insurance Premium (`premium`) is the net base insurance premium (`Final Price - Extracted Extras`). When add-ons or extras are added/removed, only the Final Price reactively updates while Insurance Premium remains stable. Road tax is automatically calculated from engine capacity and vehicle type (Malaysian JPJ rates) when absent from the quotation PDF, and is included in the Total Payable unless disabled.
- **Propulsion, Capacity Unit Fidelity & Commercial Default Rules**:
  - For combustion engine passenger cars and motorcycles, capacity is measured in `CC` (plausible ceiling `<= 8,000 CC` for cars and `<= 16,000 CC` overall; unbounded chassis/account numbers such as `411823` or 17-digit serials are rejected cleanly).
  - For Electric Vehicles (`EVSaloonCar`, `EVNonSaloonCar`, `EVMotorcycle`, `EVCommercial`), capacity is measured in `kW` (`>= 1000 W` inputs such as `70000 W` normalize automatically to `70 kW`); road tax follows the official JPJ 2026 ZEV rate structure across Saloon and Non-Saloon EV cars and Electric Motorcycles.
  - For Commercial Heavy / Goods / Permit vehicles (`Lorry`, `'A'`/`'C'` Permit Goods Vehicles, Concrete Mixers, Cranes, Prime Movers, Trailers, Commercial Vans/Buses), laden weight units (`KG` / `TON`) and light-commercial displacement (`CC`) are strictly preserved (never converted to `CC` or coerced to `EVSaloonCar`), and **Road Tax and Runner Fee default OFF** (`include_road_tax = false`, `include_runner_fee = false`, `RM 0.00`, skipping `default_runner_fee` injection) in both Quotation Workspace and Marketing Comparison. Legitimate Company Passenger Cars (`CompanyCar`, e.g., corporate sedans owned by Sdn Bhd) keep standard Company Car Road Tax & Runner Fee enabled by default.
  - **Two-Step Vehicle Classification (`Category` -> `Ownership`):** Extraction, Referee, Grounding, and UI modals resolve physical Vehicle Category (`Car`, `NonSaloonCar`, `EVSaloonCar`, `EVNonSaloonCar`, `Motorcycle`, `EVMotorcycle`, `Lorry`, `EVCommercial`) BEFORE resolving `TrackedVehicle.ownership_type` (`Private` | `Company`). Policy-wording boilerplate (`bus`, `bas`, `goods vehicle`, `trailer`, `cargo`) must never override an explicit motorcycle into `Lorry`. Newly detected `Lorry`/`EVCommercial` defaults ownership to `Company` without locking (`Private` overrides remain editable and persisted).
  - **Motorcycle & Lorry Towing Exclusion:** Towing and roadside assistance do not apply to Motorcycle or Lorry categories. Design 2 PDF / Quotation Workspace show nothing (hidden from Free Coverage & 24-card grid); Marketing Comparison, Cover Notes, Snapshot PNG, and WhatsApp Teaser display `"Not Included"`; winner ranking ignores towing when `is_towing_excluded=True`.
  - Design 2 benefit badges (`★ Detected`) strictly reflect verified PDF extraction provenance (`source_kind == "extracted"` or extracted `source_line_id`), never `"published_base"` DB catalog defaults.
  - Multi-pass `Re-detect` (`engine="deep"`) runs native PDF text + Gemini Vision multimodal verification + domain reconciliation before mutating existing drafts, failing closed atomically without blanking edits on AI outage.
- Benefit grid cards render a strict 4-tier hierarchy: (1) Title, (2) Coverage amount, (3) Short description, (4) Price or costing (`Cost : MYR XX.XX`). Pure default benefits omit the costing badge, while add-ons always display costing. The extras and coverage table sections dynamically expand their heights to prevent any clipping of extras, road tax, or totals.
- Extras display titles decouple raw quotation PDF codes/descriptions from customer-facing presentation by matching to canonical Global Benefit Titles (English & Chinese) via standard benefit ID and concept code lookup. Explicit manual staff edits made during review are always preserved. Naive machine learning correction memory feedback loops are prohibited.
- Quotation and source benefit lines are suggestions until reviewed. Narrative, PDS, illustrative, not-included, and unmapped lines never become selected benefits automatically.
- Staff-facing copy uses `Review / Edit`, `Please check this value.`, `Enhanced reading`, `PDF Expired`, and the statuses `Ready`, `Check Needed`, `Cannot Read`, and `Generated`.
- Never show OCR, parser, regex, confidence, coordinates, storage keys, provider URLs, or technical stack traces to Staff.
- Quotation reference numbers (`quotation_reference`) are NEVER extracted from insurer quotation PDFs or underwriter documents. Reference numbers are strictly internal system sequences formatted as `RL{YY}{SEQ:07d}` (e.g. `RL260000001`), partitioned and reset by real-time calendar year (`Asia/Kuala_Lumpur` business clock), and managed atomically via database sequence counters.

## Quotation vs Cover Note Policy Separation

- Uploaded PDFs are differentiated as either **Quotations** (price comparison candidates) or **Cover Notes / Policy Schedules** (official issued binding policies) using filename cues (`cn`, `cover note`, `schedule`, `polisi`, `policy`) and text cues.
- **Never Show Cover Notes in Comparison Columns**: A Cover Note is an issued binding policy, not a comparison quote. Cover Note sessions are strictly excluded from `TenureComparisonEntry` creation and matrix comparison columns.
- **Current Policy Binding**: When a Cover Note is uploaded, it directly populates the **Current Policy** box (top right) with its authentic Policy Period (`start_date` to `end_date`), underwriter, sum insured, canonical perils (Comprehensive/TPFT/TPO, windscreen, towing), and final premium.
- **Auto-Transition to Issue Policy**: Linking a Cover Note automatically advances the insurance tenure stage to `Issue Policy`. Quotations can still be uploaded alongside for record-keeping without overwriting the issued Cover Note.
- **Convert and Unlink Ergonomics**: Staff can convert any uploaded quotation into the issued Cover Note ("Mark as Issued Cover Note") or unlink/delete an existing Cover Note, which restores the session as a comparison quotation and allows re-selection.
- **Motor Renewal Ledger Visibility**: The ledger replaces generic placeholder activity with authentic Cover Note data (policy period, underwriter, policy number, perils, and direct link to Policy PDF). Sourced quotes render as individual insurer quick-links (`[Etiqa RM 1,420]`) with `target="_blank"` for native new-tab opening. When stage is `Issue Policy`, a 1-click `[Confirm Hit ✓]` button facilitates instant deal confirmation.

## Catalog Benefit Semantics

- A benefit concept is the stable facility (for example towing or windscreen); `base`, `upgrade`, and `optional` describe how a pinned company/product/tier offers that concept.
- Every new quotation starts from the pinned published catalog's base package even when the insurer PDF does not repeat every included facility.
- An explicit reviewed quotation value overrides the catalog value exactly. Arbitrary typed values such as `999 km`, `1,200 km`, and true `Unlimited` remain exact and are never rounded to a catalog variant.
- A selected upgrade replaces the current value for the same concept. A selected optional new facility adds that concept. Neither path may create duplicate current-benefit cards.
- Removing or customizing a benefit changes only that quotation. The published catalog remains unchanged.
- A company/product/tier with no base offering for a concept does not receive that current benefit. An optional offer appears only in Available Add-ons when a verified catalog defines it.
- Missing or unverified catalog information remains empty. Artwork and filenames never establish coverage by themselves.
- Waiver of Betterment (`betterment-protection`): Strictly applicable to Passenger Car Comprehensive products (`Car`, `CompanyCar`, `NonSaloonCar`, `EVSaloonCar`, `EVNonSaloonCar`) up to 10 completed years; **excluded** (`"Not Applicable"` in Comparison, hidden in Design 2) for Motorcycles, Lorries/Commercial vehicles, 11+ year vehicles, TPO, TPFT, and MMIP. Displays strictly percentage-free status (`"Yes"`, `"No"`, or `"Not Applicable"`; `betterment_rate = None`). In Design 2 PDF & React Live Canvas, Waiver of Betterment renders constant title `"Waiver of Betterment"`, empty value `""`, and constant description `"Replacement with brand-new original parts without paying extra from own pocket."` QBE waives automatically free in Box 1 up to 10 years; Tune Protect, Berjaya Sompo, AmAssurance, Etiqa, Lonpac, and STMB show Box 1 free exemption for 0–4yo cars, Box 2 optional add-on for 5–10yo cars, and hide for 11+ years.

## Benefit Packs (Bundled Add-on Plans)

- A benefit pack is an `addon_bundle` package with plan levels (A/B/C/D); each higher plan is an upgrade of the previous one. Packs are add-ons only and are never auto-added on catalog pin.
- Staff may add any plan level directly (no forced ladder climb). Adding a higher/lower plan of the same pack replaces the previous level in place — it never creates a duplicate grid of cards.
- A plan member upgrades an untouched catalog default in place (e.g. Towing 50 km -> 200 km -> Unlimited); the upgraded card moves inside the pack's group border. A staff- or AI-customized value is preserved and only adopted into the group.
- One current selection per concept is enforced; a benefit already present cannot be added again.
- In the final template, pack members render as normal grid cards wrapped in a red border with a corner badge showing the plan name. The grid never paginates or clips.
- Removing a pack removes its members and restores the superseded defaults.
- Packs carry no price of their own. Pricing comes from the quotation PDF; per-plan description changes are carried via the member's typed-value `display_text`.
- AI extraction detects purchased packs from cost-summary lines (e.g. "DPA pack A -> 288.05 RM") with tolerant description matching; confident detections auto-apply with a detection marker, uncertain ones stay `Check Needed`.
- Staff-added custom add-ons may carry a price (optional RM). Priced extras appear in an Extras block above the Coverage Premium in the bilingual master template and are added to the Total Premium. PDF-embedded add-ons stay inside the coverage premium and are not listed as extras.

## Templates and Versions

- Templates are insurer-independent fixed-page revisions. A4 is the default; longer pages are separate explicit page profiles, never automatic canvas extension.
- Builder edits remain mutable drafts. Publishing validates the complete fixed-page config and creates an immutable, content-hashed revision; quotations select and pin only published revisions.
- Dynamic benefit grids recompute rows/columns and uniformly shrink all card content inside fixed bounds. They never clip, paginate, drop cards, or extend the page.
- A new template may contain at most one Current Benefits grid and one Available Add-ons grid. Scenario counts are editor-only and must never enter saved template JSON.
- Customer-facing Builder scenarios are 0, 1, 6, 12, 15, and 20 cards. Larger counts are internal renderer stress cases and are not selectable product scenarios.
- Legacy manual benefit sections/cards remain readable for compatibility but cannot be published as new v7 benefit content.
- The Benefits grid contains confirmed base benefits and selected paid/FOC add-ons. An explicit upgrade replaces its current concept value; Available Add-ons shows only explicit next/branch choices.
- Broad-cover marketing facets are allowed only when the pinned verified source supports them; facets do not create extra entitlements.
- Missing required benefit variables and unknown add-on costs remain `Check Needed` and block generation.
- Generated versions snapshot reviewed fields, typed benefits, catalog/template revisions, layout, assets, and renderer version; existing versions are never overwritten.

## Roles

- Staff share access to all quotation/customer records and approved business-domain setup, including companies, catalogs, assets, and templates.
- Admins add user/security/audit/IP/operational administration to Staff capabilities.
- Exactly one Primary Admin (`super_admin`) exclusively controls Admin promotion/demotion, ownership transfer, and emergency recovery.
- Production prohibits the `dev` role. Server-issued capabilities guide the UI; backend authorization remains authoritative.
- Enforce authorization in backend routes and services.

## Security and Retention

- Uploads are PDF-only, size-limited, validated, quarantined in the OS temporary directory, malware-scanned when required, extraction-limited, and always cleaned up after processing.
- Source (`source/{year}/{month}/{session_id}/{file_id}.pdf`) and generated (`generated/{year}/{month}/{draft_id}/{version_id}.pdf`) PDFs live strictly inside the **private Supabase Storage bucket** via backend service-role credentials, and render workers must fail closed if private storage is unconfigured (never falling back to `.qc-tmp/stateless_generated/` or exposing public URLs).
- Auto-expiry and automatic Trash purges are disabled; deletion uses reference-aware manual staff/admin purge workflows cleanly across DB metadata and private storage objects.
- Referenced legacy data/assets remain hidden and immutable until compatibility/reference checks prove physical deletion safe.
- SharePoint/OneDrive archive support is optional, backend-only, and requires Microsoft Entra credentials, checksum verification, and object metadata before activation.
