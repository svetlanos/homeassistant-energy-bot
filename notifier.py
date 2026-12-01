"""Черга сповіщень: повідомлення зберігаються у state.json, доки Telegram їх не прийме."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime

from aiogram import Bot
from aiogram.exceptions import (
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramNotFound,
    TelegramRetryAfter,
    TelegramUnauthorizedError,
)

from store import Store
from timefmt import utcnow

log = logging.getLogger(__name__)

RETRY_DELAYS = (5, 10, 30, 60)
# Якщо повідомлення пролежало в черзі довше, додаємо примітку про затримку.
LATE_AFTER_SECONDS = 120


class Notifier:
    def __init__(self, bot: Bot, store: Store, chat_ids: frozenset[int]) -> None:
        self._bot = bot
        self._store = store
        self._chat_ids = sorted(chat_ids)
        self._wakeup = asyncio.Event()
        if store.outbox:
            log.info("У черзі %d неотриманих повідомлень", len(store.outbox))
            self._wakeup.set()

    def send_all(self, text: str) -> None:
        created = utcnow().isoformat()
        for chat_id in self._chat_ids:
            self._store.outbox.append({"chat_id": chat_id, "text": text, "created": created})
        self._store.save()
        self._wakeup.set()

    async def run(self) -> None:
        attempt = 0
        while True:
            await self._wakeup.wait()
            self._wakeup.clear()

            while self._store.outbox:
                item = self._store.outbox[0]
                try:
                    await self._bot.send_message(item["chat_id"], self._render(item))
                except TelegramRetryAfter as exc:
                    await asyncio.sleep(exc.retry_after)
                    continue
                except (TelegramForbiddenError, TelegramBadRequest, TelegramNotFound) as exc:
                    log.error("Telegram відхилив повідомлення для %s: %s", item["chat_id"], exc)
                except TelegramUnauthorizedError as exc:
                    log.error("Telegram не приймає TELEGRAM_TOKEN: %s", exc)
                    await asyncio.sleep(RETRY_DELAYS[-1])
                    continue
                except Exception as exc:  # noqa: BLE001 — мережа, сервер Telegram тощо
                    delay = RETRY_DELAYS[min(attempt, len(RETRY_DELAYS) - 1)]
                    attempt += 1
                    log.warning("Не вдалося надіслати повідомлення (%r), повтор через %s с", exc, delay)
                    await asyncio.sleep(delay)
                    continue

                attempt = 0
                self._store.outbox.pop(0)
                self._store.save()

    @staticmethod
    def _render(item: dict) -> str:
        text = item["text"]
        try:
            created = datetime.fromisoformat(item["created"])
        except (KeyError, ValueError):
            return text
        if (utcnow() - created).total_seconds() > LATE_AFTER_SECONDS:
            text += "\n\n(надіслано із запізненням: не було зв'язку з Telegram)"
        return text
