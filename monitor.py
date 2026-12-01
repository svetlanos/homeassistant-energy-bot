"""Логіка відстеження світла: фільтр короткочасних змін і текст сповіщень."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import Callable

from store import Store
from timefmt import fmt_duration, fmt_time, parse_ha_time, utcnow

log = logging.getLogger(__name__)

ON_STATES = {"on"}
OFF_STATES = {"off"}


def parse_power(raw: str | None) -> bool | None:
    """True/False для on/off; None для unavailable, unknown та інших станів."""
    if raw in ON_STATES:
        return True
    if raw in OFF_STATES:
        return False
    return None


class PowerMonitor:
    def __init__(self, store: Store, notify: Callable[[str], None], debounce_seconds: float) -> None:
        self._store = store
        self._notify = notify
        self._debounce = debounce_seconds
        self._pending: asyncio.Task | None = None
        self._pending_value: bool | None = None

    def handle_state(self, state: dict) -> None:
        raw = state.get("state")
        value = parse_power(raw)
        if value is None:
            # unavailable / unknown: HA перезапускається або міст до інвертора впав.
            # Це не означає «світла немає», тож нічого не змінюємо.
            log.info("Стан сенсора %r ігнорую", raw)
            return

        now = utcnow()
        changed_at = parse_ha_time(state.get("last_changed")) or now
        if changed_at > now:
            changed_at = now  # годинник VM може трохи відставати чи поспішати

        if self._store.power is None:
            log.info("Перший запуск: світло %s з %s", "є" if value else "немає", changed_at)
            self._store.power = value
            self._store.since = changed_at
            self._store.save()
            return

        if value == self._store.power:
            if self._pending is not None:
                log.info("Короткочасна зміна скасована, стан повернувся")
            self._cancel_pending()
            return

        if self._pending is not None and self._pending_value == value:
            return  # вже чекаємо підтвердження саме цієї зміни

        self._cancel_pending()
        delay = self._debounce - (now - changed_at).total_seconds()
        if delay <= 0:
            self._confirm(value, changed_at)
            return

        log.info("Світло %s, чекаю %.0f с на підтвердження", "з'явилося" if value else "зникло", delay)
        self._pending_value = value
        self._pending = asyncio.get_running_loop().create_task(
            self._confirm_later(value, changed_at, delay)
        )

    def _cancel_pending(self) -> None:
        if self._pending is not None:
            self._pending.cancel()
        self._pending = None
        self._pending_value = None

    async def _confirm_later(self, value: bool, changed_at: datetime, delay: float) -> None:
        await asyncio.sleep(delay)
        self._pending = None
        self._pending_value = None
        self._confirm(value, changed_at)

    def _confirm(self, value: bool, changed_at: datetime) -> None:
        previous_since = self._store.since
        self._store.power = value
        self._store.since = changed_at
        self._store.save()

        if value:
            text = f"✅ Світло є з {fmt_time(changed_at)}"
            if previous_since is not None:
                outage = (changed_at - previous_since).total_seconds()
                text += f", не було {fmt_duration(outage)}"
        else:
            text = f"⚡ Світло зникло о {fmt_time(changed_at)}"

        log.info("Подія: %s", text)
        self._notify(text)
