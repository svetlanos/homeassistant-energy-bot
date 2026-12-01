"""Команди Telegram: /start і /status."""

from __future__ import annotations

import asyncio
import logging

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.types import Message

from config import Config
from ha_client import HAClient
from monitor import parse_power
from store import Store
from timefmt import fmt_duration, fmt_time, parse_ha_time, utcnow

log = logging.getLogger(__name__)

HELP_TEXT = (
    "Я стежу за світлом удома і пишу, коли воно зникає чи з'являється.\n\n"
    "/status — чи є світло зараз, напруга, заряд батареї"
)


def build_router(cfg: Config, ha: HAClient, store: Store) -> Router:
    root = Router(name="root")

    allowed = Router(name="allowed")
    allowed.message.filter(F.chat.id.in_(cfg.allowed_chat_ids))

    @allowed.message(CommandStart())
    @allowed.message(Command("help"))
    async def cmd_start(message: Message) -> None:
        await message.answer(HELP_TEXT)

    @allowed.message(Command("status"))
    async def cmd_status(message: Message) -> None:
        await message.answer(await build_status(cfg, ha, store))

    # Чужі chat_id: не відповідаємо, лише пишемо в лог, щоб було видно id для ALLOWED_CHAT_IDS.
    ignored = Router(name="ignored")

    @ignored.message()
    async def ignore(message: Message) -> None:
        if message.chat.id not in cfg.allowed_chat_ids:
            log.warning(
                "Ігнорую повідомлення від chat_id=%s (@%s)",
                message.chat.id,
                message.from_user.username if message.from_user else "?",
            )

    root.include_routers(allowed, ignored)
    return root


def _format_sensor(state: dict | None | Exception) -> str:
    if isinstance(state, Exception) or state is None:
        return "немає даних"
    value = state.get("state")
    if value in ("unavailable", "unknown", None):
        return "недоступно"
    unit = state.get("attributes", {}).get("unit_of_measurement", "")
    return f"{value} {unit}".strip()


async def build_status(cfg: Config, ha: HAClient, store: Store) -> str:
    entities = [cfg.power_entity]
    if cfg.voltage_entity:
        entities.append(cfg.voltage_entity)
    if cfg.battery_entity:
        entities.append(cfg.battery_entity)

    results = await asyncio.gather(*(ha.get_state(e) for e in entities), return_exceptions=True)
    power_state = results[0]
    extra = dict(zip(entities[1:], results[1:]))
    now = utcnow()
    lines: list[str] = []

    if isinstance(power_state, Exception):
        log.warning("Помилка запиту стану: %r", power_state)
        lines.append("⚠️ Home Assistant зараз недоступний.")
        if store.power is not None and store.since is not None:
            word = "світло є" if store.power else "світла немає"
            lines.append(
                f"Останнє відоме: {word} з {fmt_time(store.since, now)} "
                f"({fmt_duration((now - store.since).total_seconds())})"
            )
        return "\n".join(lines)

    value = parse_power(power_state.get("state") if power_state else None)
    if value is True:
        lines.append("✅ Світло є")
    elif value is False:
        lines.append("⚡ Світла немає")
    else:
        raw = power_state.get("state") if power_state else "сутність не знайдено"
        lines.append(f"❔ Стан мережі невідомий ({raw})")

    if cfg.voltage_entity:
        lines.append(f"Напруга на вході: {_format_sensor(extra[cfg.voltage_entity])}")
    if cfg.battery_entity:
        lines.append(f"Батарея: {_format_sensor(extra[cfg.battery_entity])}")

    if value is not None:
        if value == store.power and store.since is not None:
            since = store.since
        else:
            since = parse_ha_time(power_state.get("last_changed"))
        if since is not None:
            lines.append(
                f"Стан триває з {fmt_time(since, now)} ({fmt_duration((now - since).total_seconds())})"
            )

    if not ha.connected:
        lines.append("\n⚠️ Немає підписки на зміни в HA, сповіщення можуть запізнитися.")

    return "\n".join(lines)
