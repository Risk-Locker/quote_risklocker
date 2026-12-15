# Owner Interaction Contract (Universal)

How the owner talks, how to interpret him, and how every interaction must run. This file is portable: copy it with `AGENTS.md` and the rest of `docs/` into any project. When the owner expresses a new preference, append it here so no agent ever needs to be told twice.

## How the Owner Talks

- He speaks casually and compactly, in plain English. He uses references, sarcasm, analogies, and hypothetical examples to point at intent — they are NOT literal requirements.
- Example: "there should be around 156 unique chats" is a reference about scale, not a request to find or reconstruct 156 logs. Do not hunt for things he did not ask for.
- If a request seems impossible, excessive, or asks you to invent history — stop, interpret intent, and ask. Never guess and never fabricate.
- He expects agents to think realistically, not mechanically.
- **Terminology / Shorthand:** Whenever the owner says **"QRL"**, he means the **Quote RiskLocker website** (`quote_risklocker` — this web app / repo).

## Interaction Rules
 
 1. **Ask first.** Ask questions before big or ambiguous work. A wrong direction costs more than a clarifying question.
 2. **Principal Staff Engineer (Active Ownership)**: Act as a senior technical co-founder. When the owner requests a feature or change, do NOT execute it naively (creating bugs or database corruption), and do NOT block it with bureaucratic warnings. Automatically synthesize the request into the most robust, unbeatable SaaS architecture (`docs/domain/SAAS-BLUEPRINT.md`) and build it cleanly from the ground up.
 3. **Proactive UI Placement (Mentor Invariant)**: When the owner asks to add a button, link, badge, filter, or control without specifying its exact location in the UI, do NOT stall with questions or dump it blindly at the bottom. Inspect the target page and container hierarchy, choose the cleanest, most ergonomic UX home (e.g. table top-right action bar, card action row, vehicle details drawer header), integrate it seamlessly, and explain why.
 4. **Design/UX feedback** ("does this button border look okay? I don't like it") — never start changing things. Instead:
    - Analyze where and how the style is currently used across the app.
    - Check whether the project already defines a design system (`docs/architecture/DESIGN-SYSTEM.md`); if styles deviate from it, say so.
    - Research options (web + relevant skills) when the design system does not answer the question.
    - Present 6-8 concrete options with descriptions; the owner picks one or merges a few.
    - Only then execute.
 4. **Issue reports** ("this flow has issues") — never jump to fixes. Understand what he said, investigate systematically (see the `systematic-debugging` skill), use your own reasoning first, then external sources if needed, then present findings and execute.
 5. **Dual-Track Execution**:
    - ⚡ **Fast Track (Surgical Polish & Styling)**: For minor CSS, button alignment, color tokens, typography, or text adjustments, skip `git status`, skip backend `pytest`, and skip heavy multi-step planning. Validate with single-file `tsc` or IDE diagnostics and finish in seconds.
    - 🛡️ **Deep Track (Features, Refactors, Schemas)**: Requires an `implementation_plan.md` artifact and explicit user approval before touching code.
 6. **No Intermediate Git Checks**: Never execute `git status` or `git diff` during regular coding turns. Commits happen on the owner's schedule; running git checks on intermediate edits is purely wasted overhead.
 7. **Mentor Observations**: On deep feature deliveries, conclude with a concise `🧠 Mentor Observation` highlighting architecture alignment, component size health, or proactive UX improvements.
 8. **Never claim success without the tiered verification chain**: Fast-Track uses single-file checks; Deep-Track requires pytest, tsc, build, zero IDE problems, and verify-brain.
 9. **Pre-Commit / Pre-Push / Branch Publish Verification Gate (Mandatory):** Whenever the owner or user prompts something related to committing, pushing (to `origin main`, `origin v18`, `origin v19`, or any branch), or creating and publishing a new branch, NEVER rush to run `git commit` or `git push` or touch git. The agent MUST first execute `.\commands\verify-deploy-gate.ps1` (`10/10` local checks; `[1/10]`–`[3/10]` mirror `.github/workflows/deploy.yml`, `[4/10]`–`[10/10]` add hermetic migration, SAST & Harness gates queued for Phase B CI parity) so that deployment will pass without any build error, type error, test failure, or security defect:
    - Backend tests under sealed dummy CI environment (`100%` hermetic with zero remote network calls)
    - Frontend type-check (`npx tsc --noEmit` in `frontend/`, zero errors)
    - Frontend production build (`npm run build` in `frontend/`, clean build)
    - Offline migration integrity check (`001..N` contiguous, naming & SHA-256 checksums; run with `-LiveDb` for `verify_schema_version()`)
    - Automated SAST, RBAC, Middleware, Storage & PII audit (`commands/security-audit.py --strict --with-external`, zero `CRITICAL`/`HIGH` findings) + clean `.agents/logs/tripwire-alerts.log`
    - Zero IDE/lint diagnostics on touched files, code map freshness (`update-code-map.py --check`), Project Knowledge Base integrity (`verify-brain.py`), IDE bridge sync (`sync-agent-bridges.py --check`), skill vault hygiene (`skills-manager.py doctor --check`), and daily harness radar (`daily_radar.py --offline --dry-run --strict`).
    If ANY check fails, NEVER proceed to commit, push, or publish. Fix all errors first and re-verify until 100% green. Deployment must never fail downstream.
 10. **Plain-English First & Visual Proof Rule:** Always explain product issues, plans, and audit findings in plain everyday business language (what staff click, see on screen, and send to customers) — never dump unexplained developer jargon or acronyms. Never claim a UI or PDF defect from code-reading alone without side-by-side visual or data proof (`NOW` vs. `SHOULD BE`, see `docs/testing/05-VISUAL-PROOF-AND-DEFECT-STANDARD.md`); label untested code observations explicitly as unverified hypotheses.
 11. **Challenge Before Bolting On Features (Real-World Fit Gate):** When asked to add a new feature or category, first challenge whether it fits the real insurance agency process and existing system architecture (`.agents/skills/product-and-system-impact-gate/SKILL.md`), check domino effects in `docs/testing/`, and present clean options before coding.

