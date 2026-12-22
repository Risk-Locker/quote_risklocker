"""Non-Motor Studio package (`rl_nonmotor`)."""

from app.non_motor.studio.seed_catalog import ensure_studio_seeded
from app.non_motor.studio.studio_service import (
    create_insurance_class,
    create_template_row,
    create_template_section,
    delete_insurance_class,
    delete_template_row,
    delete_template_section,
    get_studio_bootstrap,
    list_studio_classes,
    reorder_template_rows,
    reorder_template_sections,
    update_insurance_class,
    update_template_row,
    update_template_section,
)
from app.non_motor.studio.template_resolver import resolve_blueprint_for_classes

__all__ = [
    "create_insurance_class",
    "create_template_row",
    "create_template_section",
    "delete_insurance_class",
    "delete_template_row",
    "delete_template_section",
    "ensure_studio_seeded",
    "get_studio_bootstrap",
    "list_studio_classes",
    "reorder_template_rows",
    "reorder_template_sections",
    "resolve_blueprint_for_classes",
    "update_insurance_class",
    "update_template_row",
    "update_template_section",
]
