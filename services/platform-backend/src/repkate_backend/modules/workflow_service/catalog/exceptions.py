"""Expected capability catalog failures."""

from __future__ import annotations

from repkate_backend.core.exceptions import ValidationError


class CapabilityCatalogDeployCheckError(ValidationError):
    code = "capability_catalog_deploy_check_failed"
