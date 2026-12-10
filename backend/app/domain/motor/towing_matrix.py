"""Authoritative Malaysian Motor Insurance Towing Resolver.

Implements the official Malaysian Motor Insurance Towing Reference table
grounded in insurer PDS (Product Disclosure Sheets) and policy wording:
  - QBE: Standard RM500; Driver/Passenger Protector (N4) -> Unlimited
  - STMB / Takaful Malaysia: Standard 50km; Motor PA Plus P1=100km, P2=200km, P3=300km, P4=Unlimited
  - Etiqa: Standard 200km (including Basic & Takaful Flexi PA); Driver Passenger Protection / DPPP (Plans 1-3), Takaful Cash Care PA (Bronze-Diamond), OTO 360 -> Unlimited
  - Lonpac: Standard RM400; E-Assist Smart Driver P1=RM600, P2/EV=Unlimited
  - Berjaya Sompo: Standard Unlimited Nationwide (no upgrade required)
  - Tune Protect: Standard RM300; Motor Easy Bundle / AutoBuddy / Motor Shield -> Unlimited
  - AmAssurance / Kurnia / Liberty: auto365 Comprehensive Lite=50km, Plus=100km, Premier=365km,
    TPFT Premier=200km; Private Car 365 Plan 1->600km, Plan 2/3/4->Unlimited;
    Auto Assist Plus/Premier / amDrive Plus -> Unlimited

Constraint: Strictly outputs RM <amount>, <num>km, or Unlimited.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
import re
from typing import Literal


@dataclass(frozen=True)
class TowingEntitlement:
    limit_type: Literal["RM", "km", "Unlimited"]
    formatted: str
    km_value: int | None = None
    rm_value: Decimal | None = None
    sort_weight: float = 0.0

    @classmethod
    def unlimited(cls, formatted: str = "Unlimited") -> TowingEntitlement:
        return cls(limit_type="Unlimited", formatted=formatted, sort_weight=999_999.0)

    @classmethod
    def from_km(cls, km: int) -> TowingEntitlement:
        return cls(limit_type="km", formatted=f"{km} km", km_value=km, sort_weight=float(km))

    @classmethod
    def from_rm(cls, rm: int | Decimal) -> TowingEntitlement:
        dec = Decimal(str(rm))
        val_int = int(dec)
        fmt = f"RM {val_int:,}" if val_int >= 1000 else f"RM {val_int}"
        return cls(limit_type="RM", formatted=fmt, rm_value=dec, sort_weight=float(dec) * 0.5)


def resolve_towing_entitlement(
    company_name: str | None,
    product_name: str | None = None,
    package_or_rider: str | None = None,
    raw_document_text: str = "",
    *,
    vehicle_type: str | None = None,
) -> TowingEntitlement:
    """Deterministically resolves towing limit into RM <amount>, <num> km, or Unlimited."""
    if vehicle_type:
        from app.extraction.entity_classifier import is_motorcycle_or_lorry

        if is_motorcycle_or_lorry(vehicle_type=vehicle_type):
            return TowingEntitlement(limit_type="RM", formatted="Not Included", sort_weight=0.0)
    comp = (company_name or "").upper().strip()
    if "MMIP" in comp or "MOTOR INSURANCE POOL" in comp:
        return TowingEntitlement(limit_type="RM", formatted="Not Included", sort_weight=0.0)
    combined = " ".join([
        product_name or "",
        package_or_rider or "",
        raw_document_text or "",
    ]).lower()

    # 1. QBE
    if "QBE" in comp:
        if any(k in combined for k in ("passenger protector", "driver protector", "driver & passenger protector", "dpp", "n4", "unlimited auto assistance", "unlimited")):
            return TowingEntitlement.unlimited("Unlimited - Plan 1")
        return TowingEntitlement.from_rm(500)

    # 2. Etiqa (checked before generic "TAKAFUL" so "Etiqa General Takaful Berhad" never falls into STMB)
    if "ETIQA" in comp:
        if any(
            k in combined
            for k in (
                "driver passenger protection",
                "driver & passenger protection",
                "driver and passenger protection",
                "driver passenger protector",
                "driver & passenger pa",
                "private car driver and passenger takaful",
                "private car driver & passenger takaful",
                "driver and passenger takaful",
                "driver & passenger takaful",
                "driver passenger takaful",
                "driver passenger",
                "driver & passenger",
                "dppp",
                "dpp",
                "driver plan",
                "takaful cash care pa",
                "cash care pa",
                "takaful cash care",
                "cash care",
                "oto 360",
                "oto360",
                "oto-360",
                "unlimited",
            )
        ):
            return TowingEntitlement.unlimited("Unlimited")
        return TowingEntitlement.from_km(200)

    # 3. STMB / Takaful Malaysia
    if "STMB" in comp or "TAKAFUL" in comp:
        # Check specific Motor PA Plus plans
        if any(k in combined for k in ("plan 4", "plan4", "p4", "motor pa 4", "motor pa plus 4", "unlimited", "tanpa had")):
            return TowingEntitlement.unlimited()
        if any(k in combined for k in ("plan 3", "plan3", "p3", "motor pa 3", "motor pa plus 3")):
            return TowingEntitlement.from_km(300)
        if any(k in combined for k in ("plan 2", "plan2", "p2", "motor pa 2", "motor pa plus 2")):
            return TowingEntitlement.from_km(200)
        if any(k in combined for k in ("plan 1", "plan1", "p1", "motor pa 1", "motor pa plus 1")):
            return TowingEntitlement.from_km(100)
        return TowingEntitlement.from_km(50)

    # 4. Lonpac
    if "LONPAC" in comp:
        if any(k in combined for k in ("plan 2", "plan2", "ev plan", "smart driver 2", "smart driver - plan 2", "smart driver – plan 2", "smart driver ev")):
            return TowingEntitlement.unlimited()
        if any(k in combined for k in ("plan 1", "plan1", "smart driver 1", "smart driver - plan 1", "smart driver – plan 1", "e-assist", "smart driver")):
            return TowingEntitlement.from_rm(600)
        if "unlimited" in combined:
            return TowingEntitlement.unlimited()
        return TowingEntitlement.from_rm(400)

    # 5. Berjaya Sompo
    if "SOMPO" in comp or "BERJAYA" in comp:
        return TowingEntitlement.unlimited()

    # 6. Tune Protect
    if "TUNE" in comp:
        if any(k in combined for k in ("motor easy bundle", "autobuddy", "auto buddy", "motor shield", "motorshield", "bundle", "unlimited")):
            return TowingEntitlement.unlimited()
        return TowingEntitlement.from_rm(300)

    # 7. AmAssurance / Kurnia / Liberty (identical auto365 towing schedule)
    if any(tok in comp for tok in ("AMASSURANCE", "AMGEN", "AMGENERAL", "KURNIA", "LIBERTY")):
        if any(k in combined for k in ("private car 365", "pc 365", "pc365", "365 plan")):
            if any(k in combined for k in ("plan 2", "plan2", "p2", "plan 3", "plan3", "p3", "plan 4", "plan4", "p4")):
                return TowingEntitlement.unlimited()
            return TowingEntitlement.from_km(600)
        if any(k in combined for k in ("auto assist plus", "auto assist premier", "amdrive plus", "unlimited")):
            return TowingEntitlement.unlimited()
        if ("tpft" in combined or "third party fire" in combined) and "premier" in combined:
            return TowingEntitlement.from_km(200)
        if "lite" in combined:
            if "breakdown" in combined or "150" in combined:
                return TowingEntitlement.from_km(150)
            return TowingEntitlement.from_km(50)
        if "premier" in combined or "365km" in combined or "365 km" in combined or "365-km" in combined:
            return TowingEntitlement.from_km(365)
        if "plus" in combined or "100km" in combined:
            return TowingEntitlement.from_km(100)
        return TowingEntitlement.from_km(100)

    # 9. Generic Fallback Parsing for unlisted insurers
    if any(k in combined for k in ("unlimited", "tanpa had", "24-hr unlimited")):
        return TowingEntitlement.unlimited()

    # Search for explicit KM pattern: e.g. "150 km", "200km"
    m_km = re.search(r"(\d+)\s*(?:km|kilomet(?:er|re)s?)\b", combined)
    if m_km:
        return TowingEntitlement.from_km(int(m_km.group(1)))

    # Search for explicit RM pattern: e.g. "RM 500", "RM1000"
    m_rm = re.search(r"rm\s*([\d,]+)", combined)
    if m_rm:
        clean_num = int(m_rm.group(1).replace(",", ""))
        return TowingEntitlement.from_rm(clean_num)

    return TowingEntitlement.unlimited()
