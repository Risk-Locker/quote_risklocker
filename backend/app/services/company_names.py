"""Official Registered Corporate Names for Malaysian Insurers.

Grounded in official Bank Negara Malaysia (BNM) and General Insurance Association
of Malaysia (PIAM) registries.
"""

from __future__ import annotations

import re

OFFICIAL_INSURER_NAMES: dict[str, str] = {
    "QBE": "QBE Insurance (Malaysia) Berhad",
    "ETIQA": "Etiqa General Insurance Berhad",
    "STMB": "Syarikat Takaful Malaysia Am Berhad",
    "TAKAFUL_MALAYSIA": "Syarikat Takaful Malaysia Am Berhad",
    "TAKAFUL": "Syarikat Takaful Malaysia Am Berhad",
    "LONPAC": "Lonpac Insurance Bhd",
    "BERJAYA_SOMPO": "Berjaya Sompo Insurance Berhad",
    "SOMPO": "Berjaya Sompo Insurance Berhad",
    "TUNE": "Tune Insurance Malaysia Berhad",
    "TUNE_PROTECT": "Tune Insurance Malaysia Berhad",
    "AMASSURANCE": "AmAssurance",
    "AMGEN": "AmAssurance",
    "AMGENERAL": "AmGeneral Insurance Berhad",
    "KURNIA": "Kurnia Insurans (Malaysia) Berhad",
    "KURNIA_INSURANS": "Kurnia Insurans (Malaysia) Berhad",
    "ALLIANZ": "Allianz General Insurance Company (Malaysia) Berhad",
    "ZURICH": "Zurich General Insurance Malaysia Berhad",
    "AIG": "AIG Malaysia Insurance Berhad",
    "CHUBB": "Chubb Insurance Malaysia Berhad",
    "GENERALI": "Generali Insurance Malaysia Berhad",
    "AXA": "Generali Insurance Malaysia Berhad",
    "MSIG": "MSIG Insurance (Malaysia) Bhd",
    "PACIFIC_ORIENT": "Pacific & Orient Insurance Co. Berhad",
    "TOKIO_MARINE": "Tokio Marine Insurans (Malaysia) Berhad",
    "RHB": "RHB Insurance Berhad",
    "LIBERTY": "Liberty General Insurance Berhad",
    "MMIP": "Malaysian Motor Insurance Pool (MMIP)",
    "MALAYSIAN_MOTOR_INSURANCE_POOL": "Malaysian Motor Insurance Pool (MMIP)",
    "MALAYSIA_MOTOR_INSURANCE_POOL": "Malaysian Motor Insurance Pool (MMIP)",
}


def get_official_insurer_name(raw_name: str | None) -> str:
    """Normalizes any insurer code or raw string into its exact official registered legal corporate name."""
    if not raw_name:
        return "QBE Insurance (Malaysia) Berhad"
    clean = re.sub(r"[^A-Za-z0-9]", "_", raw_name.upper())

    if "MMIP" in clean or "MOTOR_INSURANCE_POOL" in clean:
        return OFFICIAL_INSURER_NAMES["MMIP"]

    if clean in OFFICIAL_INSURER_NAMES:
        return OFFICIAL_INSURER_NAMES[clean]

    for key, official in OFFICIAL_INSURER_NAMES.items():
        if key in clean:
            return official

    return raw_name if ("Berhad" in raw_name or "Bhd" in raw_name) else f"{raw_name} Berhad"


def get_insurer_short_name(raw_name: str | None) -> str:
    """Returns the short brand name used for section banners (e.g. 'QBE', 'Etiqa')."""
    if not raw_name:
        return "QBE"
    upper = raw_name.upper()
    if "MMIP" in upper or "MOTOR INSURANCE POOL" in upper:
        return "MMIP"
    if "QBE" in upper:
        return "QBE"
    if "ETIQA" in upper:
        return "Etiqa"
    if "TAKAFUL" in upper or "STMB" in upper:
        return "Takaful Malaysia"
    if "LONPAC" in upper:
        return "Lonpac"
    if "SOMPO" in upper:
        return "Berjaya Sompo"
    if "TUNE" in upper:
        return "Tune Protect"
    if "KURNIA" in upper:
        return "Kurnia"
    if "AMASSURANCE" in upper or "AMGEN" in upper:
        return "AmAssurance"
    if "ALLIANZ" in upper:
        return "Allianz"
    if "ZURICH" in upper:
        return "Zurich"
    if "LIBERTY" in upper:
        return "Liberty"
    if "MSIG" in upper:
        return "MSIG"
    if "CHUBB" in upper:
        return "Chubb"
    if "GENERALI" in upper or "AXA" in upper:
        return "Generali"
    if "RHB" in upper:
        return "RHB"
    first = re.split(r"[\s(]", raw_name)[0].strip()
    return first or "QBE"


def get_insurer_compact_name(raw_name: str | None) -> str:
    """Return concise operational short name (e.g. 'STMB', 'Sompo', 'Tune', 'AmGen', 'Liberty')."""
    if not raw_name or not str(raw_name).strip():
        return "Quote"
    raw = str(raw_name).strip()
    upper = raw.upper()
    if "MMIP" in upper or "MOTOR INSURANCE POOL" in upper:
        return "MMIP"
    if "QBE" in upper:
        return "QBE"
    if "ETIQA" in upper:
        return "Etiqa"
    if "TAKAFUL" in upper or "STMB" in upper:
        return "STMB"
    if "LONPAC" in upper:
        return "Lonpac"
    if "SOMPO" in upper:
        return "Sompo"
    if "TUNE" in upper:
        return "Tune"
    if "KURNIA" in upper:
        return "Kurnia"
    if "AMASSURANCE" in upper or "AMGEN" in upper:
        return "AmGen"
    if "ALLIANZ" in upper:
        return "Allianz"
    if "ZURICH" in upper:
        return "Zurich"
    if "LIBERTY" in upper:
        return "Liberty"
    if "MSIG" in upper:
        return "MSIG"
    if "CHUBB" in upper:
        return "Chubb"
    if "GENERALI" in upper or "AXA" in upper:
        return "Generali"
    if "RHB" in upper:
        return "RHB"
    if "TOKIO" in upper:
        return "Tokio Marine"
    if "PACIFIC" in upper or "P&O" in upper:
        return "P&O"
    if "AIG" in upper:
        return "AIG"
    return get_insurer_short_name(raw)


def display_staff_name(user: Any | None) -> str | None:
    """Resolve human staff name for display — never return a raw email string."""
    if user is None:
        return None
    raw_name = (getattr(user, "name", None) or "").strip()
    if raw_name and "@" not in raw_name:
        return raw_name
    raw_email = (getattr(user, "email", None) or "").strip()
    if not raw_email and "@" in raw_name:
        raw_email = raw_name
    if not raw_email:
        return None
    local = raw_email.split("@", 1)[0].strip()
    if not local:
        return None
    parts = [p for p in re.split(r"[._\-+]+", local) if p]
    return " ".join(p.capitalize() for p in parts) if parts else local.capitalize()

