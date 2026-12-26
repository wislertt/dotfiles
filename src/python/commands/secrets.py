from collections.abc import Mapping
from typing import ClassVar

from bakelib import FnoxSpace

# Names the scripts in src/bin read with `bake secret get`; the references live in fnox.toml
SECRET_KEYS = ("CLAUDE_GLM_AUTH_TOKEN",)


class SecretsMixin(FnoxSpace):
    fnox_secrets: ClassVar[tuple[str, ...]] = SECRET_KEYS
    fnox_seed_secrets: ClassVar[Mapping[str, str]] = {
        "FNOX_BWS_ACCESS_TOKEN": "Bitwarden access token",
    }
