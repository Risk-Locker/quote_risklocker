from __future__ import annotations

from typing import Any
from sqlalchemy import select, or_
from sqlalchemy.orm import Session

from app.models.tables import (
    BenefitPackage,
    BenefitPackagePlan,
    BenefitProfile,
    CompanyBenefitBundle,
    CompanyBenefitBundleTier,
    CorrectionMemory,
)

def get_db_packs(db: Session) -> list[dict[str, Any]]:
    """Get egress-optimized benefit packages and active company bundles for Gemini context."""
    packs = db.scalars(
        select(BenefitPackage)
        .where(BenefitPackage.status == "active")
    ).all()
    
    plans = db.scalars(
        select(BenefitPackagePlan)
        .where(BenefitPackagePlan.status == "active")
    ).all()
    
    plans_by_pack: dict[str, list[str]] = {}
    for plan in plans:
        plans_by_pack.setdefault(plan.package_id, []).append(plan.name)
        
    result: list[dict[str, Any]] = []
    by_name_lower: dict[str, dict[str, Any]] = {}
    for pack in packs:
        entry = {
            "name": pack.name,
            "plans": list(plans_by_pack.get(pack.id, [])),
        }
        result.append(entry)
        if pack.name:
            by_name_lower[pack.name.strip().lower()] = entry

    # Also ground active CompanyBenefitBundle definitions and their tiers (e.g. Bronze-Diamond, Plans 1-4)
    active_prof_id = db.scalars(
        select(BenefitProfile.id).where(BenefitProfile.is_active.is_(True))
    ).first()
    bundle_stmt = (
        select(CompanyBenefitBundle)
        .where(CompanyBenefitBundle.is_active.is_(True))
        .order_by(CompanyBenefitBundle.sort_order, CompanyBenefitBundle.name)
    )
    if active_prof_id:
        bundle_stmt = bundle_stmt.where(
            or_(
                CompanyBenefitBundle.profile_id == active_prof_id,
                CompanyBenefitBundle.profile_id.is_(None),
            )
        )
    bundles = db.scalars(bundle_stmt).all()
    if bundles:
        bundle_ids = [b.id for b in bundles]
        tiers = db.scalars(
            select(CompanyBenefitBundleTier)
            .where(CompanyBenefitBundleTier.bundle_id.in_(bundle_ids))
            .order_by(CompanyBenefitBundleTier.sort_order, CompanyBenefitBundleTier.label)
        ).all()
        tiers_by_bundle: dict[str, list[str]] = {}
        for t in tiers:
            if t.label and t.label.strip().lower() != "default":
                tiers_by_bundle.setdefault(t.bundle_id, []).append(t.label.strip())
        for b in bundles:
            b_name = (b.name or "").strip()
            if not b_name:
                continue
            b_plans = tiers_by_bundle.get(b.id, [])
            key = b_name.lower()
            if key in by_name_lower:
                existing = by_name_lower[key]["plans"]
                seen = {p.lower() for p in existing}
                for p in b_plans:
                    if p.lower() not in seen:
                        existing.append(p)
                        seen.add(p.lower())
            else:
                entry = {"name": b_name, "plans": list(b_plans)}
                result.append(entry)
                by_name_lower[key] = entry
    return result

def get_correction_memory(db: Session, insurance_company_id: str | None) -> list[dict[str, Any]]:
    """Decommissioned: returns empty list to prevent ungrounded value-swapping in LLM prompts.
    // RL-DISABLED correction_memory — disabled 2026-09-08; restore when semantic provenance and context-aware learning are implemented
    """
    return []
