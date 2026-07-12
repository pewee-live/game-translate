"""Centralized configuration loaded from .env.

All user-tunable settings live in .env (see .env.example for documentation).
This module parses .env once at import time and exposes a typed `Config` object.

Usage:
    from config import config
    print(config.ocr_lang)
"""

import os

from dotenv import load_dotenv

# Load .env from the project root (same dir as this file).
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))


def _get_bool(key, default=False):
    val = os.getenv(key)
    if val is None:
        return default
    return val.strip().lower() in ("1", "true", "yes", "on")


def _get_int(key, default=0):
    try:
        return int(os.getenv(key, default))
    except (TypeError, ValueError):
        return default


def _get_float(key, default=0.0):
    try:
        return float(os.getenv(key, default))
    except (TypeError, ValueError):
        return default


def _get_str(key, default=""):
    return os.getenv(key, default)


def _get_list(key, default=None):
    """Parse a comma-separated string into a list of stripped items."""
    raw = os.getenv(key)
    if not raw:
        return default if default is not None else []
    return [item.strip() for item in raw.split(",") if item.strip()]


class Config:
    """Single source of truth for all runtime configuration."""

    # -- Proxy -------------------------------------------------------------
    use_proxy: bool = _get_bool("USE_PROXY", False)
    proxy_url: str = _get_str("PROXY_URL", "socks5://127.0.0.1:10808")

    # -- OCR ---------------------------------------------------------------
    ocr_lang: str = _get_str("OCR_LANG", "japan")  # japan / en / ch / korean
    ocr_min_confidence: float = _get_float("OCR_MIN_CONFIDENCE", 0.75)
    ocr_interval_ms: int = _get_int("OCR_INTERVAL_MS", 1000)

    # -- Translation -------------------------------------------------------
    translator_provider: str = _get_str("TRANSLATOR_PROVIDER", "mymemory")
    translator_api_key: str = _get_str("TRANSLATOR_API_KEY", "")
    translator_fallbacks: list = _get_list("TRANSLATOR_FALLBACKS", ["google"])

    # -- LLM (OpenAI-compatible) ------------------------------------------
    llm_base_url: str = _get_str("LLM_BASE_URL", "https://api.openai.com/v1")
    llm_api_key: str = _get_str("LLM_API_KEY", "")
    llm_model: str = _get_str("LLM_MODEL", "gpt-4o-mini")
    llm_temperature: float = _get_float("LLM_TEMPERATURE", 0.3)

    # -- Overlay -----------------------------------------------------------
    overlay_font_size: int = _get_int("OVERLAY_FONT_SIZE", 16)
    overlay_bottom_inset: int = _get_int("OVERLAY_BOTTOM_INSET", 24)
    overlay_max_height: int = _get_int("OVERLAY_MAX_HEIGHT", 280)
    overlay_min_width: int = _get_int("OVERLAY_MIN_WIDTH", 320)

    def llm_config_dict(self):
        """Return the LLM config in the dict shape translator.py expects."""
        return {
            "base_url": self.llm_base_url,
            "api_key": self.llm_api_key,
            "model": self.llm_model,
            "temperature": self.llm_temperature,
        }

    def __repr__(self):
        lines = [
            "Config(",
            "  proxy:         " + str(self.use_proxy) + (" (" + self.proxy_url + ")" if self.use_proxy else ""),
            "  ocr:           lang=" + self.ocr_lang + " conf>=" + str(self.ocr_min_confidence) + " interval=" + str(self.ocr_interval_ms) + "ms",
            "  translator:    " + self.translator_provider + " fallbacks=" + str(self.translator_fallbacks),
            "  llm:           " + self.llm_model + " @ " + self.llm_base_url + (" (key set)" if self.llm_api_key else " (no key)"),
            "  overlay:       font=" + str(self.overlay_font_size) + " inset=" + str(self.overlay_bottom_inset),
            ")",
        ]
        return "\n".join(lines)


config = Config()
