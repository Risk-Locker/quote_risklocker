"""WhatsApp Teaser Studio Service Facade.

Re-exports the cohesive Fact-Pack, Renderer, AI Stylist, and Persistence modules
to preserve clean imports across routers, packages, and tests.
"""

from __future__ import annotations

from app.services.marketing_comparison.whatsapp_teaser_ai import (
    _call_gemini_text,
    compile_style_to_template,
    generate_ai_teaser,
)
from app.services.marketing_comparison.whatsapp_teaser_factpack import (
    ALLOWED_TEMPLATE_TOKENS,
    ALLOWED_TOKEN_SET,
    BUILTIN_STYLE_MAP,
    BUILTIN_TEASER_STYLES,
    build_teaser_fact_pack,
    normalize_pricing_precision,
    normalize_teaser_options,
    verify_teaser_numbers,
)
from app.services.marketing_comparison.whatsapp_teaser_renderer import (
    render_blueprint,
    render_builtin_teaser,
)
from app.services.marketing_comparison.whatsapp_teaser_confirmed import (
    clear_confirmed_tenure_whatsapp_teaser,
    confirm_tenure_whatsapp_teaser,
    get_confirmed_tenure_teaser,
    get_quick_whatsapp_teaser,
    get_whatsapp_teaser_studio_state,
)
from app.services.marketing_comparison.whatsapp_teaser_store import (
    create_whatsapp_teaser_template,
    delete_whatsapp_teaser_template,
    list_whatsapp_teaser_templates,
    render_teaser_for_comparison,
    resolve_default_template,
    update_whatsapp_teaser_template,
)

__all__ = [
    "ALLOWED_TEMPLATE_TOKENS",
    "ALLOWED_TOKEN_SET",
    "BUILTIN_STYLE_MAP",
    "BUILTIN_TEASER_STYLES",
    "_call_gemini_text",
    "build_teaser_fact_pack",
    "clear_confirmed_tenure_whatsapp_teaser",
    "compile_style_to_template",
    "confirm_tenure_whatsapp_teaser",
    "create_whatsapp_teaser_template",
    "delete_whatsapp_teaser_template",
    "generate_ai_teaser",
    "get_confirmed_tenure_teaser",
    "get_quick_whatsapp_teaser",
    "get_whatsapp_teaser_studio_state",
    "list_whatsapp_teaser_templates",
    "normalize_pricing_precision",
    "normalize_teaser_options",
    "render_blueprint",
    "render_builtin_teaser",
    "render_teaser_for_comparison",
    "resolve_default_template",
    "update_whatsapp_teaser_template",
    "verify_teaser_numbers",
]
