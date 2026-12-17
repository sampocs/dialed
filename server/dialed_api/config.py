"""Settings, read from the environment once at startup."""

import os
from dataclasses import dataclass

DEFAULT_DATABASE_URL = "postgresql://postgres@127.0.0.1:5432/dialed"
DEFAULT_APPLE_BUNDLE_ID = "io.github.sampocs.dialed"
DEFAULT_APPLE_JWKS_URL = "https://appleid.apple.com/auth/keys"


@dataclass(frozen=True)
class Settings:
    """Everything the app reads from the environment."""

    database_url: str
    apple_bundle_id: str
    allow_dev_login: bool
    apple_jwks_url: str


def load() -> Settings:
    """Read the settings from the environment, with local-development defaults."""
    return Settings(
        database_url=os.environ.get("DATABASE_URL", DEFAULT_DATABASE_URL),
        apple_bundle_id=os.environ.get("APPLE_BUNDLE_ID", DEFAULT_APPLE_BUNDLE_ID),
        allow_dev_login=os.environ.get("ALLOW_DEV_LOGIN") == "1",
        apple_jwks_url=os.environ.get("APPLE_JWKS_URL", DEFAULT_APPLE_JWKS_URL),
    )
