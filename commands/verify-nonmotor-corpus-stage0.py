"""Zero-token Stage 0 universal geometry & layout-signature proof across the 79 unique Non-Motor PDFs."""

from __future__ import annotations

import hashlib
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.non_motor.extraction.document_fingerprinter import fingerprint_non_motor_pdf

CORPUS_ROOT = Path(r"C:\Users\mahmud\Desktop\Code\risklocker\NON-Motor")
FOLDERS = ("Burglary", "CAR WC", "EAR", "fire", "machinery")


def main() -> int:
    if not CORPUS_ROOT.exists():
        print(f"[SKIP] Corpus folder not found: {CORPUS_ROOT}")
        return 0

    seen_sha: dict[str, str] = {}
    unique_files: list[tuple[str, Path, bytes]] = []
    dup_count = 0
    for folder in FOLDERS:
        fdir = CORPUS_ROOT / folder
        if not fdir.exists():
            continue
        for pdf_path in sorted(fdir.rglob("*.pdf")):
            data = pdf_path.read_bytes()
            sha = hashlib.sha256(data).hexdigest()
            if sha in seen_sha:
                dup_count += 1
                continue
            seen_sha[sha] = f"{folder}/{pdf_path.name}"
            unique_files.append((folder, pdf_path, data))

    editability_counts: Counter[str] = Counter()
    archetype_counts: Counter[str] = Counter()
    layout_sigs: Counter[str] = Counter()
    total_high_density_pins = 0
    scanned_majority = 0
    missing_sig = 0

    for folder, pdf_path, data in unique_files:
        fp = fingerprint_non_motor_pdf(data, filename=pdf_path.name)
        editability_counts[fp["editability_tier"]] += 1
        archetype_counts[fp["archetype"]] += 1
        sig = fp.get("layout_signature") or ""
        if not sig:
            missing_sig += 1
        layout_sigs[sig] += 1
        total_high_density_pins += len(fp.get("high_density_pages") or [])
        if fp.get("is_scanned_majority"):
            scanned_majority += 1

    print("=== NON-MOTOR STAGE 0 UNIVERSAL GEOMETRY PROOF (ZERO HARDCODED LISTS) ===")
    print(f"Unique PDFs scanned: {len(unique_files)} (SHA-256 duplicates skipped: {dup_count})")
    print(f"Unique layout_signatures discovered: {len(layout_sigs)}")
    print(f"Archetype breakdown: {dict(archetype_counts)}")
    print(f"Editability tiers:   {dict(editability_counts)}")
    print(f"Scanned-majority PDFs: {scanned_majority} | Total high-density pages pinned: {total_high_density_pins}")
    print("\n--- Top 12 Auto-Derived Layout Signatures ---")
    for sig, cnt in layout_sigs.most_common(12):
        print(f"  [{cnt:2d}] {sig}")
    if missing_sig > 0:
        print(f"[ERROR] {missing_sig} PDFs produced empty layout_signature!")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
