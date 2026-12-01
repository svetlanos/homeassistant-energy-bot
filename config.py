"""Завантаження налаштувань із .env."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent


@dataclass(frozen=True)
class Config:
    telegram_token: str
    allowed_chat_ids: frozenset[int]
    ha_url: str
    ha_token: str
    power_entity: str
    voltage_entity: str | None
    battery_entity: str | None
    debounce_seconds: float
    state_file: Path
    log_file: Path | None


def _required(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise SystemExit(f"Не задано обов'язкову змінну {name} у .env")
    return value


def _optional(name: str) -> str | None:
    value = os.getenv(name, "").strip()
    return value or None


def _path(value: str) -> Path:
    path = Path(value).expanduser()
    return path if path.is_absolute() else BASE_DIR / path


def load_config() -> Config:
    load_dotenv(BASE_DIR / ".env")

    try:
        chat_ids = frozenset(
            int(part) for part in _required("ALLOWED_CHAT_IDS").split(",") if part.strip()
        )
    except ValueError:
        raise SystemExit("ALLOWED_CHAT_IDS має містити числові chat_id через кому")

    try:
        debounce = float(os.getenv("DEBOUNCE_SECONDS", "60"))
    except ValueError:
        raise SystemExit("DEBOUNCE_SECONDS має бути числом")

    log_file = _optional("LOG_FILE")

    return Config(
        telegram_token=_required("TELEGRAM_TOKEN"),
        allowed_chat_ids=chat_ids,
        ha_url=_required("HA_URL").rstrip("/"),
        ha_token=_required("HA_TOKEN"),
        power_entity=_required("POWER_ENTITY"),
        voltage_entity=_optional("VOLTAGE_ENTITY"),
        battery_entity=_optional("BATTERY_ENTITY"),
        debounce_seconds=max(0.0, debounce),
        state_file=_path(os.getenv("STATE_FILE", "state.json")),
        log_file=_path(log_file) if log_file else None,
    )
