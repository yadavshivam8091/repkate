"""Development defaults must not survive a real deployment.

Every value guarded here previously failed SILENTLY. A missing DATABASE_URL
connected to localhost and the app looked healthy; a missing RUNTIME_API_TOKEN
left the credential-resolve endpoint — which returns plaintext provider
credentials — guarded by a string committed to this repository.

These tests exist so that changing a default breaks the build rather than
quietly widening what a production process will accept.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from repkate_backend.core.config import (
    _LOCAL_ONLY_DEFAULTS,
    _REQUIRED_OUTSIDE_LOCAL,
    Settings,
)


def settings(**overrides: object) -> Settings:
    """Build Settings ignoring any developer's local .env.

    Without this the suite reads whatever the machine happens to have, so it
    would pass on a laptop and fail in CI (or worse, the reverse).
    """
    return Settings(_env_file=None, **overrides)  # type: ignore[arg-type]


#: Enough to get past the guard; each test then re-introduces one bad value.
SAFE = {
    "app_env": "production",
    "credential_key1": "a-real-key",
    "secrets_encryption_key": "a-real-key",
    **{field: f"prod-{field}" for field in _LOCAL_ONLY_DEFAULTS},
}


def test_local_keeps_its_conveniences() -> None:
    """Nothing here should make development harder — that is the whole trade."""
    assert settings(app_env="local").app_env == "local"


def test_production_refuses_to_boot_with_a_default_secret() -> None:
    with pytest.raises(ValueError) as caught:
        settings(**{**SAFE, "runtime_api_token": _LOCAL_ONLY_DEFAULTS["runtime_api_token"]})

    # The message must name the field: an operator reading a crash loop needs to
    # know which variable to set, not that "something" is wrong.
    assert "runtime_api_token" in str(caught.value)


@pytest.mark.parametrize("field", sorted(_LOCAL_ONLY_DEFAULTS))
def test_every_guarded_default_is_actually_rejected(field: str) -> None:
    """The map is only a control if each entry really matches its declared default.

    A renamed field or an edited default would otherwise leave an entry that can
    never match, and the guard would pass while protecting nothing.
    """
    assert getattr(settings(app_env="local"), field) == _LOCAL_ONLY_DEFAULTS[field]

    with pytest.raises(ValueError):
        settings(**{**SAFE, field: _LOCAL_ONLY_DEFAULTS[field]})


@pytest.mark.parametrize("field", _REQUIRED_OUTSIDE_LOCAL)
def test_empty_is_rejected_outside_local(field: str) -> None:
    with pytest.raises(ValueError) as caught:
        settings(**{**SAFE, field: ""})

    assert field in str(caught.value)


def test_secrets_backend_is_not_treated_as_a_control() -> None:
    """`secrets_backend` offers vault/kms/sealedbox and NOTHING reads it.

    The vault uses Fernet unconditionally. Rejecting "env" here would be passed
    by setting SECRETS_BACKEND=sealedbox, which changes nothing — false
    assurance is worse than no check. Delete this test only when a second
    backend is genuinely implemented.
    """
    import repkate_backend.core.config as config_module

    source = Path(config_module.__file__).read_text()
    assert 'self.secrets_backend == "env"' not in source

    # Boots fine with the only implemented backend, as long as the real keys are set.
    assert settings(**{**SAFE, "secrets_backend": "env"}).app_env == "production"


def test_staging_is_guarded_too() -> None:
    """Staging holds real credentials for real providers; it is not a sandbox."""
    with pytest.raises(ValueError):
        settings(
            **{
                **SAFE,
                "app_env": "staging",
                "jwt_secret_key": _LOCAL_ONLY_DEFAULTS["jwt_secret_key"],
            }
        )


def test_a_fully_configured_production_boots() -> None:
    assert settings(**SAFE).app_env == "production"
