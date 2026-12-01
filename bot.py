"""Точка входу: Telegram-бот «Чи є світло» для Home Assistant."""

from __future__ import annotations

import asyncio
import logging
import signal
import sys
from logging.handlers import RotatingFileHandler

import aiohttp
from aiogram import Bot, Dispatcher
from aiogram.types import BotCommand

from config import Config, load_config
from ha_client import HAClient
from handlers import build_router
from monitor import PowerMonitor
from notifier import Notifier
from store import Store

log = logging.getLogger("bot")

POLLING_RETRY_SECONDS = 15


def setup_logging(cfg: Config) -> None:
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    if cfg.log_file:
        cfg.log_file.parent.mkdir(parents=True, exist_ok=True)
        handler: logging.Handler = RotatingFileHandler(
            cfg.log_file, maxBytes=1_000_000, backupCount=5, encoding="utf-8"
        )
    else:
        handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(fmt)
    logging.basicConfig(level=logging.INFO, handlers=[handler])
    logging.getLogger("aiogram.event").setLevel(logging.WARNING)


async def run_polling(dp: Dispatcher, bot: Bot) -> None:
    """Long polling, що переживає відсутність інтернету на старті."""
    commands_set = False
    while True:
        try:
            if not commands_set:
                await bot.set_my_commands(
                    [
                        BotCommand(command="status", description="Чи є світло зараз"),
                        BotCommand(command="help", description="Довідка"),
                    ]
                )
                commands_set = True
            await dp.start_polling(bot, handle_signals=False, close_bot_session=False)
            return
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            log.warning("Telegram недоступний (%r), повтор через %s с", exc, POLLING_RETRY_SECONDS)
            await asyncio.sleep(POLLING_RETRY_SECONDS)


async def main() -> int:
    cfg = load_config()
    setup_logging(cfg)
    log.info("Старт бота. Дозволені chat_id: %s", sorted(cfg.allowed_chat_ids))

    store = Store(cfg.state_file)
    bot = Bot(cfg.telegram_token)

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)

    async with aiohttp.ClientSession() as session:
        ha = HAClient(cfg.ha_url, cfg.ha_token, session)
        notifier = Notifier(bot, store, cfg.allowed_chat_ids)
        monitor = PowerMonitor(store, notifier.send_all, cfg.debounce_seconds)

        dp = Dispatcher()
        dp.include_router(build_router(cfg, ha, store))

        tasks = {
            asyncio.create_task(ha.watch(cfg.power_entity, monitor.handle_state), name="ha-watch"),
            asyncio.create_task(notifier.run(), name="notifier"),
            asyncio.create_task(run_polling(dp, bot), name="telegram-polling"),
            asyncio.create_task(stop.wait(), name="stop-signal"),
        }

        done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        exit_code = 0
        for task in done:
            if task.get_name() == "stop-signal":
                log.info("Отримано сигнал зупинки")
                continue
            exc = task.exception()
            log.error("Задача %s несподівано завершилася: %r", task.get_name(), exc)
            exit_code = 1

        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
        await bot.session.close()

    log.info("Бот зупинено")
    return exit_code


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
