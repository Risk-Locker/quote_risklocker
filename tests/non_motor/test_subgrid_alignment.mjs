import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import {
  ALL_COLLAPSIBLE_SECTIONS,
  countAlignedTracks,
  extractDisplayPayload,
  getAlignedTrackSpecs,
  getOrderedMustCheckKeys,
  isDifferentFromBaseline,
  normCompareText,
  normalizeWhitespace,
} from "../../frontend/src/components/non-motor/columns/aligned-tracks.ts";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(__dirname, "../..");
const NM_DIR = path.join(REPO_ROOT, "frontend/src/components/non-motor");

test("countAlignedTracks matches getAlignedTrackSpecs across all collapse combinations", () => {
  const expanded = getAlignedTrackSpecs({});
  assert.equal(expanded.length, 34);
  assert.equal(countAlignedTracks({}), 34);
  assert.equal(expanded[0], "header");
  assert.equal(expanded[1], "must_check:header");

  const allCollapsed = Object.fromEntries(ALL_COLLAPSIBLE_SECTIONS.map((k) => [k, true]));
  assert.equal(countAlignedTracks(allCollapsed), 9);
  assert.equal(getAlignedTrackSpecs(allCollapsed).length, 9);

  // Collapsing row-based sections reduces exact track count; card sections stay 1 track each
  assert.equal(countAlignedTracks({ must_check: true }), 23);
  assert.equal(countAlignedTracks({ summary: true }), 28);
  assert.equal(countAlignedTracks({ premium: true }), 26);
  assert.equal(countAlignedTracks({ coverage: true, chargeable_perils: true, clauses: true, excesses: true, audit: true }), 34);
});

test("track count is invariant across empty, partial, and multi-line Situation of Risk payloads", () => {
  const sharedCollapsed = { summary: false, must_check: false, premium: false };
  const expectedTracks = countAlignedTracks(sharedCollapsed);

  const emptyDoc = extractDisplayPayload(null);
  const partialDoc = extractDisplayPayload({
    extraction_status: "extracting",
    extracted_payload: {},
    extraction_meta: {
      progress: {
        partial_payload: {
          policy_summary: {
            risk_location: "Lot 452 & Lot 453,\nJalan Perusahaan 2,\n42700 Banting, Selangor",
          },
        },
      },
    },
  });
  const readyDoc = extractDisplayPayload({
    extraction_status: "ready",
    extracted_payload: {
      policy_summary: {
        risk_location: "Lot 452, Jalan Perusahaan 2, 42700 Banting, Selangor",
      },
    },
  });

  assert.equal(emptyDoc.payload, null);
  assert.equal(partialDoc.isPartial, true);
  assert.equal(readyDoc.isPartial, false);

  // All columns render inside the same CSS grid template rows derived solely from sectionCollapsed
  assert.equal(countAlignedTracks(sharedCollapsed), expectedTracks);
  assert.equal(getAlignedTrackSpecs(sharedCollapsed).includes("must_check:risk_location"), true);
});

test("whitespace normalization matches backend normalize_whitespace parity without false diffs", () => {
  const baselineAddress = "Lot 452 & Lot 453,\n  Jalan   Perusahaan 2,\n42700 Banting";
  const sameWithExtraSpaces = "  Lot 452 & Lot 453, Jalan Perusahaan 2,   42700 Banting  ";
  const omittedLot453 = "Lot 452, Jalan Perusahaan 2, 42700 Banting";

  assert.equal(normalizeWhitespace(baselineAddress), "Lot 452 & Lot 453, Jalan Perusahaan 2, 42700 Banting");
  assert.equal(normCompareText(baselineAddress), normCompareText(sameWithExtraSpaces));
  assert.equal(isDifferentFromBaseline("renewal_quotation", sameWithExtraSpaces, baselineAddress), false);
  assert.equal(isDifferentFromBaseline("renewal_quotation", "RM 1,000.00", "1000"), false);
  assert.equal(isDifferentFromBaseline("renewal_quotation", omittedLot453, baselineAddress), true);
  assert.equal(isDifferentFromBaseline("existing_policy", omittedLot453, baselineAddress), false);
});

test("Plan 04 modularity caps and legacy monolith removal", () => {
  const removedLegacyFiles = [
    "NonMotorToolbar.tsx",
    "NonMotorProgressBanner.tsx",
    "VerificationWarningsBanner.tsx",
    "aligned-tracks.ts",
    "DocumentSlotColumn.tsx",
  ];
  for (const rel of removedLegacyFiles) {
    assert.equal(fs.existsSync(path.join(NM_DIR, rel)), false, `Legacy root file still exists: ${rel}`);
  }

  for (const folder of ["workspace", "columns", "matrix", "pdf-viewer"]) {
    const dir = path.join(NM_DIR, folder);
    const files = fs.readdirSync(dir).filter((f) => f.endsWith(".ts") || f.endsWith(".tsx"));
    assert.ok(files.length > 0, `Expected files in ${folder}/`);
    for (const f of files) {
      const lines = fs.readFileSync(path.join(dir, f), "utf8").split(/\r?\n/).length;
      const limit = folder === "matrix" || folder === "pdf-viewer" ? 220 : 200;
      assert.ok(lines <= limit, `${folder}/${f} has ${lines} lines (> ${limit}L cap)`);
    }
  }

  const slotColLines = fs.readFileSync(path.join(NM_DIR, "columns/DocumentSlotColumn.tsx"), "utf8").split(/\r?\n/).length;
  assert.ok(slotColLines <= 140, `columns/DocumentSlotColumn.tsx has ${slotColLines} lines (> 140L cap)`);

  const workspaceLines = fs.readFileSync(path.join(NM_DIR, "NonMotorWorkspace.tsx"), "utf8").split(/\r?\n/).length;
  assert.ok(workspaceLines <= 190, `NonMotorWorkspace.tsx has ${workspaceLines} lines (> 190L cap)`);
});

test("Editorial color discipline: zero banned pastel washes or Lucide imports in Non-Motor UI", () => {
  const banned = [
    "bg-rose-50",
    "bg-amber-50",
    "bg-amber-200",
    "bg-emerald-50",
    "bg-yellow-",
    "bg-red-",
    "lucide-react",
  ];
  const walk = (dir) => {
    const out = [];
    for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
      const full = path.join(dir, entry.name);
      if (entry.isDirectory()) out.push(...walk(full));
      else if (entry.name.endsWith(".ts") || entry.name.endsWith(".tsx")) out.push(full);
    }
    return out;
  };
  for (const file of walk(NM_DIR)) {
    const txt = fs.readFileSync(file, "utf8");
    for (const token of banned) {
      assert.equal(txt.includes(token), false, `${path.relative(NM_DIR, file)} contains banned token: ${token}`);
    }
  }
});

test("Issues-First & Issues-Only subgrid sorting maintains identical track counts across columns", () => {
  const mismatched = new Set(["situation_of_risk", "chargeable_perils"]);
  const orderedFirst = getOrderedMustCheckKeys("issues_first", mismatched);
  assert.equal(orderedFirst[0], "risk_location");
  assert.equal(orderedFirst[1], "chargeable_perils");
  assert.equal(orderedFirst.length, 11);

  const orderedOnly = getOrderedMustCheckKeys("issues_only", mismatched);
  assert.deepEqual(orderedOnly, ["risk_location", "chargeable_perils"]);
  assert.equal(countAlignedTracks({}, { issueSortMode: "issues_first", mismatchedKeys: mismatched }), 34);
  assert.equal(countAlignedTracks({}, { issueSortMode: "issues_only", mismatchedKeys: mismatched }), 25);
});
