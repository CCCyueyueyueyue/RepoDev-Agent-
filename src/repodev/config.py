"""Project-scoped model configuration."""

import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv


PROVIDER_KEY_ENV = {
    "anthropic": "ANTHROPIC_API_KEY",
    "dashscope": "DASHSCOPE_API_KEY",
    "deepseek": "DEEPSEEK_API_KEY",
    "openai": "OPENAI_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
}


class ConfigurationError(ValueError):
    """An invalid model setting with a message safe to show to the user."""


@dataclass(frozen=True)
class LiveModelSettings:
    model_name: str
    api_base: str | None = None
    timeout_seconds: int = 30

    @classmethod
    def from_env(cls, project_root: Path | None = None) -> "LiveModelSettings":
        root = Path.cwd() if project_root is None else project_root
        load_dotenv(root / ".env", override=False)

        model_name = os.getenv("REPODEV_MODEL", "dashscope/qwen3-coder-flash").strip()
        provider, _, model = model_name.partition("/")
        if provider not in PROVIDER_KEY_ENV or not model.strip():
            providers = ", ".join(PROVIDER_KEY_ENV)
            raise ConfigurationError(f"Set REPODEV_MODEL to provider/model using one of {providers}.")
        key_env = PROVIDER_KEY_ENV[provider]
        if not os.getenv(key_env, "").strip():
            raise ConfigurationError(f"Set {key_env} to use the selected model provider.")

        api_base = os.getenv("REPODEV_API_BASE", "").strip() or None
        if api_base:
            _validate_api_base(api_base)

        raw_timeout = os.getenv("REPODEV_MODEL_TIMEOUT_SECONDS", "30")
        try:
            timeout_seconds = int(raw_timeout)
        except ValueError:
            raise ConfigurationError("Set REPODEV_MODEL_TIMEOUT_SECONDS to a positive integer.") from None
        if timeout_seconds < 1:
            raise ConfigurationError("Set REPODEV_MODEL_TIMEOUT_SECONDS to a positive integer.")
        return cls(model_name=model_name, api_base=api_base, timeout_seconds=timeout_seconds)


def _validate_api_base(api_base: str) -> None:
    guidance = "Set REPODEV_API_BASE to an HTTPS or local HTTP service URL without credentials, query, or fragment."
    try:
        url = urlsplit(api_base)
        hostname = url.hostname
    except ValueError:
        raise ConfigurationError(guidance) from None
    local_http = url.scheme == "http" and hostname in {"localhost", "127.0.0.1", "::1"}
    has_credentials = url.username is not None or url.password is not None
    if not (url.scheme == "https" or local_http) or not hostname or has_credentials or url.query or url.fragment:
        raise ConfigurationError(guidance)
